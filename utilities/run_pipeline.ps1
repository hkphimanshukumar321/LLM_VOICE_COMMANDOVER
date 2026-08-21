# Launcher for Bhavana Voice Controller (Windows)
# Automatically checks Ollama server and launches the main voice pipeline

param (
    [string]$Port = "COM3",
    [int]$Baud = 115200,
    [string]$Model = "phi4-mini"
)

Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "  🎤 Bhavana Voice Controller Runner    " -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan

# 1. Ensure Ollama is running
$ollamaRunning = $false
try {
    $resp = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -Method Get -TimeoutSec 2 -ErrorAction Stop
    $ollamaRunning = $true
} catch {
    $ollamaRunning = $false
}

if (-not $ollamaRunning) {
    Write-Host "Starting Ollama server in background..." -ForegroundColor Yellow
    Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden
    Start-Sleep -Seconds 3
}

# 2. Export environment parameters
$env:BHAVANA_SERIAL_PORT = $Port
$env:BHAVANA_BAUD_RATE = "$Baud"
$env:BHAVANA_LLM_MODEL = $Model
$env:PYTHONPATH = "host"

# 3. Detect Vosk model path
if (Test-Path "host/models/vosk-model-small-en-us-0.15") {
    $env:BHAVANA_VOSK_MODEL = "host/models/vosk-model-small-en-us-0.15"
}

Write-Host "`nLaunching Pipeline on Port: $Port @ $Baud baud (Model: $Model)..." -ForegroundColor Green
Write-Host "Speak commands into your microphone: e.g., 'Turn on the LED', 'Switch off LED', 'Blink the LED'`n" -ForegroundColor Yellow

python -m src.main
