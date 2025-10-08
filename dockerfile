# Dockerfile (Corregido)
FROM ollama/ollama:latest

RUN apt-get update && apt-get install -y python3 python3-pip

WORKDIR /app

COPY requirements.txt .
# AQUÍ ESTÁ EL CAMBIO: añadimos --break-system-packages
RUN pip3 install --no-cache-dir --break-system-packages -r requirements.txt

# Copiamos tu código, que está dentro de la carpeta 'app'
COPY ./app /app/app

# Copiamos los prompts también
COPY ./app/prompts /app/app/prompts

COPY entrypoint.sh /
RUN chmod +x /entrypoint.sh

# Usaremos el puerto 8080 de forma consistente
EXPOSE 8080

ENTRYPOINT ["/entrypoint.sh"]