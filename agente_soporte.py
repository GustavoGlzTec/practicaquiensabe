"""
Práctica: Mi Primer Agente de IA — Agente de Soporte con Python y Gemini
Práctica 2: Mi Agente en la Nube — versión lista para GitHub Actions

Lee las quejas del Google Form (guardadas en Google Sheets), las analiza con
Gemini (clasificación + sentimiento) y escribe el resultado en la misma hoja.

Uso:
    python agente_soporte.py             -> modo normal: revisa cada 15 min (Ctrl+C)
    python agente_soporte.py --una-vez   -> procesa los pendientes y termina (GitHub Actions)
"""

# =========================================================
# 4.2  IMPORTACIONES
# =========================================================
import json
import os
import sys                                           # [P2] leer --una-vez de sys.argv
import time

import schedule
import gspread
from dotenv import load_dotenv                       # [P2] leer la API Key del .env
from google import genai
from google.genai import types
from google.oauth2.credentials import Credentials    # [P2] sesión de Google sin navegador
from google.auth.transport.requests import Request   # [P2]


# =========================================================
# 4.3  CONFIGURACIÓN
# =========================================================
load_dotenv()   # [P2] en la computadora lee .env; en GitHub no existe y no pasa nada

ARCHIVO_CREDENCIALES = "client_secrets.json"
ARCHIVO_TOKEN = "authorized_user.json"          # se crea solo tras el primer login
NOMBRE_HOJA = "Respuestas de Quejas (Base de Datos)"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "PEGA_AQUI_TU_API_KEY")   # [P2] desde .env o Secret
MODELO_GEMINI = "gemini-3.5-flash"
INTERVALO_MINUTOS = 1

# Índices de columnas (1 = A, 2 = B, ...)
COL_NOMBRE = 2          # B
COL_COMENTARIO = 3      # C
COL_CLASIFICACION = 4   # D
COL_SENTIMIENTO = 5     # E
COL_EJECUTADO = 6       # F

MARCADOR_API_KEY = "PEGA_AQUI_TU_API_KEY"

# [P2] Los mismos permisos que pide gspread.oauth() por omisión
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# Cliente de Gemini (se inicializa en el bloque principal)
cliente_gemini = None


# =========================================================
# 4.4  CONECTAR CON GOOGLE SHEETS
# =========================================================
def conectar_sheets():
    """Autentica con OAuth 2.0 y devuelve la primera hoja del documento."""
    # [P2] En GitHub Actions el token llega en la variable de entorno GOOGLE_TOKEN_JSON
    token_json = os.getenv("GOOGLE_TOKEN_JSON")
    if token_json:
        info = json.loads(token_json)
        creds = Credentials.from_authorized_user_info(info, SCOPES)
        creds.refresh(Request())          # acceso nuevo con el refresh token, sin navegador
        gc = gspread.authorize(creds)
        return gc.open(NOMBRE_HOJA).sheet1

    # En la computadora: igual que en la Práctica 1 (navegador la primera vez)
    gc = gspread.oauth(
        credentials_filename=ARCHIVO_CREDENCIALES,
        authorized_user_filename=ARCHIVO_TOKEN,
    )
    documento = gc.open(NOMBRE_HOJA)
    return documento.sheet1


# =========================================================
# 4.5  ANALIZAR CON GEMINI
# =========================================================
def analizar_con_gemini(comentario):
    """Envía el comentario a Gemini y devuelve {'clasificacion': ..., 'sentimiento': ...}."""
    instruccion_sistema = (
        "Eres un analista de soporte al cliente. Tu única tarea es devolver una "
        "respuesta en formato JSON válido, sin texto adicional, sin explicaciones "
        "y sin bloques de código."
    )

    instruccion_usuario = f"""Analiza el siguiente comentario de un cliente.

1. Clasifícalo en UNA de estas categorías: "Ventas", "Soporte Técnico" o "Logística".
2. Detecta el sentimiento: "Positivo", "Negativo" o "Neutro".

Responde únicamente con este formato JSON:
{{"clasificacion": "<categoría>", "sentimiento": "<sentimiento>"}}

Comentario: \"\"\"{comentario}\"\"\""""

    respuesta = cliente_gemini.models.generate_content(
        model=MODELO_GEMINI,
        contents=instruccion_usuario,
        config=types.GenerateContentConfig(
            system_instruction=instruccion_sistema,
            temperature=0,
        ),
    )

    # Limpiar posibles bloques ``` o ```json alrededor del JSON
    texto = respuesta.text.strip()
    texto = texto.replace("```json", "").replace("```", "").strip()

    datos = json.loads(texto)  # puede lanzar json.JSONDecodeError
    return {
        "clasificacion": datos.get("clasificacion", "Sin clasificar"),
        "sentimiento": datos.get("sentimiento", "Sin sentimiento"),
    }


# =========================================================
# 4.6  AGENTE PRINCIPAL
# =========================================================
def ejecutar_agente():
    print("\n" + "=" * 55)
    print(f"[{time.strftime('%H:%M:%S')}] Revisando nuevas quejas...")

    # 1) Conectar
    try:
        hoja = conectar_sheets()
    except Exception as e:
        print(f"Error al conectar con Google Sheets: {e}")
        return False                      # [P2] GitHub marcará la ejecución en rojo

    # 2) Leer (omitimos la fila 1 de encabezados)
    filas = hoja.get_all_values()
    datos = filas[1:]

    procesadas = 0
    ya_procesadas = 0                     # [P2] para el resumen
    # La fila 2 de la hoja corresponde al primer dato
    for num_fila, fila in enumerate(datos, start=2):
        # Rellenar la fila por si viene más corta que 6 columnas
        fila = fila + [""] * (COL_EJECUTADO - len(fila))

        # 3) Filtrar: si la columna F ya dice "SI", se omite
        if fila[COL_EJECUTADO - 1].strip().upper() == "SI":
            ya_procesadas += 1
            continue

        nombre = fila[COL_NOMBRE - 1].strip() or "Anónimo"
        comentario = fila[COL_COMENTARIO - 1].strip()

        if not comentario:
            continue  # fila sin comentario, nada que analizar

        # 4) Analizar
        try:
            resultado = analizar_con_gemini(comentario)
        except json.JSONDecodeError:
            print(f"Fila {num_fila}: Gemini no devolvió un JSON válido. Se omite.")
            continue
        except Exception as e:
            print(f"Fila {num_fila}: error al consultar Gemini -> {e}")
            continue

        print(f"\nCliente: {nombre}")
        print(f"   Clasificación: {resultado['clasificacion']}")
        print(f"   Sentimiento:   {resultado['sentimiento']}")

        # 5) Escribir en D, E y F
        try:
            hoja.update_cell(num_fila, COL_CLASIFICACION, resultado["clasificacion"])
            hoja.update_cell(num_fila, COL_SENTIMIENTO, resultado["sentimiento"])
            hoja.update_cell(num_fila, COL_EJECUTADO, "SI")
            print("   Resultados escritos en Google Sheets.")
            procesadas += 1
        except Exception as e:
            print(f"   Error al escribir en la hoja: {e}")

        # Pausa breve para no rebasar el límite gratuito de Gemini
        time.sleep(5)

    if procesadas == 0:
        print("No hay quejas nuevas por procesar.")
    else:
        print(f"\nListo: {procesadas} queja(s) procesada(s).")
    print(f"Resumen: {ya_procesadas} fila(s) ya procesada(s), {procesadas} nueva(s).")  # [P2]
    return True                           # [P2] ciclo terminado con éxito


# =========================================================
# 4.7  PUNTO DE ENTRADA
# =========================================================
if __name__ == "__main__":
    # Validar API Key
    if GEMINI_API_KEY == MARCADOR_API_KEY or not GEMINI_API_KEY.strip():
        print("ERROR: Debes reemplazar GEMINI_API_KEY: ponla en el archivo .env "
              "(o en el Secret de GitHub).")
        raise SystemExit(1)

    # Validar archivo de credenciales  [P2] sólo si NO hay token en variable de entorno
    if not os.getenv("GOOGLE_TOKEN_JSON") and not os.path.exists(ARCHIVO_CREDENCIALES):
        print(f"ERROR: No se encontró '{ARCHIVO_CREDENCIALES}' en esta carpeta.")
        raise SystemExit(1)

    # Inicializar cliente de Gemini (variable global), con reintentos ante errores 503
    cliente_gemini = genai.Client(
        api_key=GEMINI_API_KEY.strip(),
        http_options=types.HttpOptions(retry_options=types.HttpRetryOptions(
            attempts=5, initial_delay=2.0, max_delay=30.0)),
    )

       # [P2] Modo "una vez": GitHub Actions lo despierta, procesa y termina
    if "--una-vez" in sys.argv:
        exito = ejecutar_agente()          # <- 8 espacios (dentro del if)
        sys.exit(0 if exito else 1)        # <- 8 espacios (dentro del if)

    print("Agente de Soporte iniciado.")   # <- 4 espacios (FUERA del if)
    print(f"Revisará la hoja cada {INTERVALO_MINUTOS} minutos. (Ctrl+C para detener)")

    ejecutar_agente()                      # <- 4 espacios

    schedule.every(INTERVALO_MINUTOS).minutes.do(ejecutar_agente)   # <- 4 espacios

    try:                                   # <- 4 espacios
        while True:
            schedule.run_pending()
            time.sleep(30)
    except KeyboardInterrupt:
        print("\nAgente detenido por el usuario.")