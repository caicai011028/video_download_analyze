$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

if (-not (Test-Path '.venv\Scripts\python.exe')) {
  python -m venv .venv
}

$py = '.venv\Scripts\python.exe'
& $py -c 'import fastapi, uvicorn, yt_dlp' 2>$null
if ($LASTEXITCODE -ne 0) {
  & $py -m pip install -r requirements.txt
}

& $py -m uvicorn app.main:app --host 0.0.0.0 --port 8000
