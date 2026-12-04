# 1. Imagen base: un Linux minimo con Python 3.12
FROM python:3.12-slim
# 2. Que cada print() se muestre al instante en los registros
ENV PYTHONUNBUFFERED=1
# 3. Carpeta de trabajo dentro del contenedor
WORKDIR /app
# 4. Copiar primero solo la lista de librerias
COPY requirements.txt .
# 5. Instalar las librerias sin archivos temporales
RUN pip install --no-cache-dir -r requirements.txt
# 6. Copiar el script del agente
COPY agente_soporte.py .
# 7. Comando al arrancar (sin argumentos = modo continuo)
ENTRYPOINT ["python", "agente_soporte.py"]
