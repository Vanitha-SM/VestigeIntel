# One-time setup on Windows (PowerShell):  .\setup.ps1     then:  .\.venv\Scripts\python.exe run.py
$ErrorActionPreference = "Stop"
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# Chromium for screenshots (optional; capture still works without it, the record says so)
.\.venv\Scripts\python.exe -m playwright install chromium
Write-Host "`nSetup complete. Start with:  .\.venv\Scripts\python.exe run.py   then open http://127.0.0.1:8000"
