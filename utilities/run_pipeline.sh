#!/usr/bin/env bash
# Launcher for Bhavana Voice Controller (POSIX)

PORT="${1:-/dev/ttyUSB0}"
BAUD="${2:-115200}"
MODEL="${3:-phi4-mini}"

echo "========================================="
echo "  🎤 Bhavana Voice Controller Runner    "
echo "========================================="

# Ensure Ollama is running
if ! curl -s http://localhost:11434/api/tags > /dev/null; then
    echo "Starting Ollama server..."
    ollama serve > /dev/null 2>&1 &
    sleep 3
fi

export BHAVANA_SERIAL_PORT="$PORT"
export BHAVANA_BAUD_RATE="$BAUD"
export BHAVANA_LLM_MODEL="$MODEL"
export PYTHONPATH="host"

if [ -d "host/models/vosk-model-small-en-us-0.15" ]; then
    export BHAVANA_VOSK_MODEL="host/models/vosk-model-small-en-us-0.15"
fi

echo -e "\nLaunching Pipeline on Port: $PORT @ $BAUD baud..."
python3 -m src.main
