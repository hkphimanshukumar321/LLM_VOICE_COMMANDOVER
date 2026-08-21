#!/usr/bin/env bash
# Bhavana Voice Controller - Test Case Runner (Linux/macOS)
# Usage:
#   ./test_cases/run_test.sh            # Dashboard mode (default)
#   ./test_cases/run_test.sh cli        # CLI flashlight test
#   ./test_cases/run_test.sh pipeline   # Full pipeline trace

set -e
MODE="${1:-dashboard}"

echo "========================================="
echo "  Bhavana RTOS - Test Case Runner"
echo "========================================="

# 1. Install extras
echo -e "\n[1/3] Checking dependencies..."
pip install opencv-python websockets 2>/dev/null || true

# 2. Check Ollama
echo -e "\n[2/3] Checking Ollama..."
if ! curl -s http://localhost:11434/api/tags > /dev/null 2>&1; then
    echo "Starting Ollama..."
    ollama serve > /dev/null 2>&1 &
    sleep 4
fi
echo "[OK] Ollama ready."

# 3. Launch
export PYTHONPATH="host"
echo -e "\n[3/3] Launching: $MODE"

case "$MODE" in
    dashboard)
        echo "Open http://localhost:8765 in Chrome"
        python3 test_cases/dashboard.py
        ;;
    cli)
        python3 test_cases/flashlight_test.py --text-mode
        ;;
    pipeline)
        python3 test_cases/pipeline_runner.py
        ;;
    *)
        echo "Unknown mode: $MODE"
        echo "Options: dashboard, cli, pipeline"
        exit 1
        ;;
esac
