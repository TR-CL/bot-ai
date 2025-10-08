#!/bin/bash
set -e

# --- CONFIGURACIÓN DE MODELOS ---
# Opción 1: Usar un solo modelo multimodal para todo
MODEL_TEXT="gemma3:12b"
MODEL_VISION="gemma3:12b"

# Opción 2: Usar dos modelos especializados
# MODEL_TEXT="llama3.1:8b-instruct-q4_K_M"
# MODEL_VISION="llava:7b-v1.6-mistral-q5_K_M"

API_PORT=8080

# 1. Iniciar Ollama en segundo plano
echo "Iniciando Ollama server..."
/bin/ollama serve &
OLLAMA_PID=$!
sleep 5

# 2. Descargar modelo(s) de forma inteligente
echo "Descargando modelo de texto: $MODEL_TEXT..."
ollama pull "$MODEL_TEXT"

if [ "$MODEL_TEXT" != "$MODEL_VISION" ]; then
  echo "Descargando modelo de visión: $MODEL_VISION..."
  ollama pull "$MODEL_VISION"
else
  echo "El modelo de visión es el mismo que el de texto, no se requiere descarga adicional."
fi

# 3. Warm-up del/los modelo(s)
echo "Realizando warm-up del modelo de texto..."
curl http://localhost:11434/api/generate -d '{
  "model": "'"$MODEL_TEXT"'", "prompt": "warmup", "stream": false
}' > /dev/null 2>&1

echo "Warm-up del modelo de visión..."
if [ "$MODEL_TEXT" != "$MODEL_VISION" ]; then
    curl http://localhost:11434/api/chat -d '{
        "model": "'"$MODEL_VISION"'", "messages": [{"role": "user", "content": "warmup"}], "stream": false
    }' > /dev/null 2>&1
fi
echo "Modelo(s) cargado(s) en la GPU."

# 4. Iniciar tu API de FastAPI
echo "Iniciando API de FastAPI en el puerto $API_PORT..."
uvicorn app.main:app --host 0.0.0.0 --port $API_PORT