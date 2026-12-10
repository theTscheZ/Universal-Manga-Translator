$ErrorActionPreference = 'Stop'
Push-Location (Join-Path $PSScriptRoot '..')
try {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE) { throw 'Python 3.12 konnte die virtuelle Umgebung nicht erstellen.' }
    & .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw 'Python-Abhängigkeiten konnten nicht installiert werden.' }
    npm.cmd ci --ignore-scripts --no-audit --no-fund
    if ($LASTEXITCODE) { throw 'Übersetzungsmodelle konnten nicht installiert werden.' }
    & .\.venv\Scripts\python.exe scripts/setup_assets.py
    if ($LASTEXITCODE) { throw 'OCR-Daten, Laufzeit oder Schriften konnten nicht geladen werden.' }
} finally {
    Pop-Location
}
