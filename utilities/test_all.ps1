# Automated Test Runner with Coverage Summary
Write-Host "=========================================" -ForegroundColor Cyan
Write-Host "  🧪 Bhavana RTOS - Running Test Suite   " -ForegroundColor Cyan
Write-Host "=========================================" -ForegroundColor Cyan

$env:PYTHONPATH = "host"
python -m pytest host/tests/ -v --tb=short --cov=host/src --cov-report=term-missing

if ($LASTEXITCODE -eq 0) {
    Write-Host "`n✅ All tests passed successfully!" -ForegroundColor Green
} else {
    Write-Host "`n❌ Some tests failed." -ForegroundColor Red
}
