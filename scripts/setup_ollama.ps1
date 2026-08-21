# PowerShell setup script for Ollama & Phi-4-mini
Write-Host "=========================================" -ForegroundColor Cyan
Write-Host " Bhavana RTOS - Ollama LLM Environment Setup" -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan

# 1. Check if Ollama is installed
if (-not (Get-Command "ollama" -ErrorAction SilentlyContinue)) {
    Write-Host "Ollama not found. Installing via winget..." -ForegroundColor Yellow
    winget install Ollama.Ollama --accept-package-agreements --accept-source-agreements
    if ($LASTEXITCODE -ne 0) {
        Write-Error "Failed to install Ollama. Please download manually from https://ollama.com"
        exit 1
    }
}

Write-Host "Ollama is installed. Pulling recommended model (phi4-mini)..." -ForegroundColor Green
ollama pull phi4-mini

Write-Host "`nSetup complete! Start Ollama by running: ollama serve" -ForegroundColor Cyan
