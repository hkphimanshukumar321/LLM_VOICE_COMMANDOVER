#!/usr/bin/env bash
# Linux/macOS Full-Stack Bootstrap Script for Bhavana Voice Controller
# Run with: chmod +x utilities/bootstrap.sh && ./utilities/bootstrap.sh

set -e

echo "=========================================================="
echo "  🚀 Bhavana Voice Controller - Device Bootstrap (POSIX)  "
echo "=========================================================="

# 1. Check Python
echo -e "\n[1/5] Checking Python..."
if ! command -v python3 &> /dev/null; then
    echo "Python 3 is not installed. Please install Python 3.10+."
    exit 1
fi
python3 --version

# 2. Install Dependencies
echo -e "\n[2/5] Installing Python dependencies..."
pip install -r requirements.txt

# 3. Check / Install Ollama
echo -e "\n[3/5] Checking Ollama LLM runtime..."
if ! command -v ollama &> /dev/null; then
    echo "Installing Ollama..."
    curl -fsSL https://ollama.com/install.sh | sh
fi
echo "Pulling Phi-4-mini..."
ollama pull phi4-mini

# 4. Download Vosk
echo -e "\n[4/5] Downloading Vosk model..."
python3 utilities/download_vosk_model.py

# 5. Run Doctor
echo -e "\n[5/5] Running diagnostics..."
python3 utilities/device_doctor.py

echo -e "\n=========================================================="
echo "  🎉 Initialization Complete! "
echo "  To launch: ./utilities/run_pipeline.sh"
echo "=========================================================="
