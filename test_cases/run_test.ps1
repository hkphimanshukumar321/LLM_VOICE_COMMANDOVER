# Bhavana Voice Controller - Test Case Runner (Windows)
# Launches the full pipeline test with the rich dashboard UI
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File test_cases/run_test.ps1
#   powershell -ExecutionPolicy Bypass -File test_cases/run_test.ps1 -Mode cli
#   powershell -ExecutionPolicy Bypass -File test_cases/run_test.ps1 -Mode pipeline

param (
    [ValidateSet("dashboard", "cli", "pipeline")]
    [string]$Mode = "dashboard"
)

Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "  Bhavana RTOS - Test Case Runner        " -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan

# 1. Check dependencies
Write-Host "`n[1/3] Checking dependencies..." -ForegroundColor Yellow
$missing = @()

python -c "import cv2" 2>$null
if ($LASTEXITCODE -ne 0) { $missing += "opencv-python" }

python -c "import websockets" 2>$null
if ($LASTEXITCODE -ne 0) { $missing += "websockets" }

if ($missing.Count -gt 0) {
    Write-Host "Installing missing packages: $($missing -join ', ')..." -ForegroundColor Yellow
    pip install $missing
}
Write-Host "[OK] Dependencies ready." -ForegroundColor Green

# 2. Check Ollama
Write-Host "`n[2/3] Checking Ollama server..." -ForegroundColor Yellow
$ollamaUp = $false
try {
    $resp = Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -Method Get -TimeoutSec 2 -ErrorAction Stop
    $ollamaUp = $true
    Write-Host "[OK] Ollama is running." -ForegroundColor Green
} catch {
    Write-Host "Ollama not running. Starting in background..." -ForegroundColor Yellow
    Start-Process -FilePath "ollama" -ArgumentList "serve" -WindowStyle Hidden
    Start-Sleep -Seconds 4
    Write-Host "[OK] Ollama started." -ForegroundColor Green
}

# 3. Launch selected mode
Write-Host "`n[3/3] Launching test: $Mode" -ForegroundColor Yellow

$env:PYTHONPATH = "host"

switch ($Mode) {
    "dashboard" {
        Write-Host "`nStarting rich dashboard UI..." -ForegroundColor Cyan
        Write-Host "Open http://localhost:8765 in your browser (Chrome recommended)" -ForegroundColor Green
        Write-Host "Use the MIC button or type commands in the input box" -ForegroundColor Green
        Write-Host "Press Ctrl+C to stop`n" -ForegroundColor Yellow
        python test_cases/dashboard.py
    }
    "cli" {
        Write-Host "`nStarting CLI flashlight test..." -ForegroundColor Cyan
        Write-Host "Speak into your microphone or type commands" -ForegroundColor Green
        Write-Host "Press Ctrl+C to stop`n" -ForegroundColor Yellow
        python test_cases/flashlight_test.py --text-mode
    }
    "pipeline" {
        Write-Host "`nRunning full pipeline trace..." -ForegroundColor Cyan
        python test_cases/pipeline_runner.py
    }
}
