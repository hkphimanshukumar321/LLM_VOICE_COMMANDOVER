# Windows Full-Stack Bootstrap Script for Bhavana Voice Controller
# Run with: powershell -ExecutionPolicy Bypass -File utilities/bootstrap.ps1

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host "  🚀 Bhavana Voice Controller - Device Bootstrap (Windows) " -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Cyan

# 1. Check Python
Write-Host "`n[1/5] Checking Python installation..." -ForegroundColor Yellow
if (-not (Get-Command "python" -ErrorAction SilentlyContinue)) {
    Write-Error "Python is not installed. Please install Python 3.10+ from python.org."
    exit 1
}
$pyVer = python --version
Write-Host "Found: $pyVer" -ForegroundColor Green

# 2. Install Host Dependencies
Write-Host "`n[2/5] Installing Python dependencies..." -ForegroundColor Yellow
python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) {
    Write-Error "pip install failed."
    exit 1
}
Write-Host "Python dependencies installed successfully." -ForegroundColor Green

# 3. Setup Ollama
Write-Host "`n[3/5] Checking Ollama LLM runtime..." -ForegroundColor Yellow
if (-not (Get-Command "ollama" -ErrorAction SilentlyContinue)) {
    Write-Host "Installing Ollama via winget..." -ForegroundColor Yellow
    winget install Ollama.Ollama --accept-package-agreements --accept-source-agreements
}
Write-Host "Pulling Phi-4-mini model (3.8B)..." -ForegroundColor Yellow
ollama pull phi4-mini

# 4. Download Vosk Model
Write-Host "`n[4/5] Checking Vosk Speech Recognition Model..." -ForegroundColor Yellow
python utilities/download_vosk_model.py

# 5. Run Verification Suite
Write-Host "`n[5/5] Running Verification Diagnostics..." -ForegroundColor Yellow
python utilities/device_doctor.py

Write-Host "`n==========================================================" -ForegroundColor Green
Write-Host "  🎉 Initialization Complete! You are ready to run." -ForegroundColor Green
Write-Host "  To launch: powershell -ExecutionPolicy Bypass -File utilities/run_pipeline.ps1" -ForegroundColor Cyan
Write-Host "==========================================================" -ForegroundColor Green
