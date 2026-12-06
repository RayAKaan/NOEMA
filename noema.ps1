# Launch NOEMA locally. Run from this folder:
#
#   .\noema.ps1              # http://127.0.0.1:8000
#   .\noema.ps1 --open       # ...and open the browser
#   .\noema.ps1 --store D:\noema-data
#
# If PowerShell blocks the script, run once:
#   powershell -ExecutionPolicy Bypass -File .\noema.ps1
#
# Press Ctrl+C in this window to stop NOEMA cleanly. Your data is kept in .\data (or --store).

$ErrorActionPreference = "Stop"
$root = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
$py = Join-Path $root ".venv\Scripts\python.exe"

if (-not (Test-Path -LiteralPath $py)) {
    Write-Host "noema: Python environment not found at $py" -ForegroundColor Red
    Write-Host "Create it once with:" -ForegroundColor Yellow
    Write-Host "  python -m venv .venv"
    Write-Host "  .\.venv\Scripts\python.exe -m pip install -r requirements-ci.txt"
    exit 1
}

& $py (Join-Path $root "tools\noema_launch.py") @args
exit $LASTEXITCODE
