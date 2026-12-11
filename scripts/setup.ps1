#requires -Version 5.1
[CmdletBinding()]
param([switch]$SkipBergamot, [switch]$SkipCodex)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot

function Find-Program {
    param([string]$Name, [string[]]$Locations = @(), [scriptblock]$Validate)
    $fromPath = Get-Command $Name -CommandType Application -All -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty Source
    foreach ($candidate in (@($fromPath) + $Locations | Select-Object -Unique)) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) {
            if (!$Validate -or (& $Validate $candidate)) {
                return $candidate
            }
        }
    }
}

function Update-ProcessPath {
    # Installers change the registry, but this PowerShell keeps its original PATH.
    $paths = @(
        [Environment]::GetEnvironmentVariable('Path', 'Machine')
        [Environment]::GetEnvironmentVariable('Path', 'User')
        $env:Path
    )
    $env:Path = (($paths -split ';' | Where-Object { $_ } | Select-Object -Unique) -join ';')
}

function Install-WinGetPackage {
    param([string]$Id, [string[]]$Options = @())
    $winget = Find-Program 'winget.exe'
    if (!$winget) {
        throw 'WinGet fehlt. Installiere oder aktualisiere den App-Installer von Microsoft: https://aka.ms/getwinget'
    }
    Write-Host "Installiere $Id ..."
    & $winget install --id $Id --exact --source winget --silent --disable-interactivity `
        --accept-package-agreements --accept-source-agreements @Options
    if ($LASTEXITCODE -ne 0) {
        throw "WinGet konnte $Id nicht installieren (Code $LASTEXITCODE)."
    }
    Update-ProcessPath
}

function Test-Python312 {
    param([string]$Path)
    if (!$Path -or !(Test-Path -LiteralPath $Path -PathType Leaf) -or
        $Path -like '*\Microsoft\WindowsApps\*') {
        return $false
    }
    & $Path -c "import sys, sysconfig; sys.exit(0 if sys.version_info[:2] == (3, 12) and sysconfig.get_platform() == 'win-amd64' else 1)" 2>$null
    return $LASTEXITCODE -eq 0
}

function Find-Python312 {
    $launcher = Find-Program 'py.exe'
    if ($launcher) {
        $path = & $launcher -3.12-64 -c 'import sys; print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0 -and (Test-Python312 $path)) {
            return $path
        }
    }
    $locations = @()
    foreach ($hive in @('HKCU:', 'HKLM:')) {
        $key = Get-Item -LiteralPath "$hive\Software\Python\PythonCore\3.12\InstallPath" -ErrorAction SilentlyContinue
        if ($key) {
            $locations += $key.GetValue('ExecutablePath')
        }
    }
    $locations += Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'
    $locations += Join-Path $env:ProgramFiles 'Python312\python.exe'
    Find-Program 'python.exe' -Locations $locations -Validate { param($Path) Test-Python312 $Path }
}

function Find-Node {
    $locations = @(
        (Join-Path $env:ProgramFiles 'nodejs\node.exe')
        (Join-Path $env:LOCALAPPDATA 'Programs\nodejs\node.exe')
    )
    Find-Program 'node.exe' -Locations $locations -Validate {
        param($Path)
        $version = & $Path -p 'process.versions.node'
        $LASTEXITCODE -eq 0 -and $version -match '^(\d+)\.' -and
            [int]$Matches[1] -ge 20 -and
            (Test-Path -LiteralPath (Join-Path (Split-Path -Parent $Path) 'npm.cmd') -PathType Leaf)
    }
}

function Find-Codex {
    $nativeLocations = @(
        (Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\codex.exe')
        (Join-Path $env:ProgramFiles 'WinGet\Links\codex.exe')
    )
    $validate = {
        param($Path)
        try {
            $version = & $Path --version 2>$null
            $LASTEXITCODE -eq 0 -and [bool]($version -match '^codex-cli\s+\d+')
        } catch {
            $false
        }
    }
    $native = Find-Program 'codex.exe' -Locations $nativeLocations -Validate $validate
    if ($native) {
        return $native
    }
    Find-Program 'codex.cmd' -Locations @((Join-Path $env:APPDATA 'npm\codex.cmd')) -Validate $validate
}
function Ensure-Codex {
    $codex = Find-Codex
    if (!$codex) {
        Install-WinGetPackage 'OpenAI.Codex' -Options @('--scope', 'user', '--architecture', 'x64')
        $codex = Find-Codex
        if (!$codex) {
            throw 'Die Codex CLI wurde nach der Installation nicht gefunden. Starte das Setup erneut in einem neuen Fenster.'
        }
    }
    Write-Host "Codex CLI verfuegbar: $codex"
}
function Find-Tesseract {
    $locations = foreach ($directory in @(
        $env:ProgramFiles, ${env:ProgramFiles(x86)}, $env:LOCALAPPDATA,
        (Join-Path $env:LOCALAPPDATA 'Programs')
    )) {
        if ($directory) {
            Join-Path $directory 'Tesseract-OCR\tesseract.exe'
        }
    }
    Find-Program 'tesseract.exe' -Locations $locations -Validate {
        param($Path)
        $version = & $Path --version
        $LASTEXITCODE -eq 0 -and ($version | Select-Object -First 1) -match '^tesseract v?5\.'
    }
}

function Invoke-Checked {
    param([string]$Message, [string]$Program, [string[]]$ArgumentList)
    Write-Host $Message
    & $Program @ArgumentList
    if ($LASTEXITCODE -ne 0) {
        throw "$Message Fehlgeschlagen (Code $LASTEXITCODE)."
    }
}

if ($env:OS -ne 'Windows_NT' -or
    ($env:PROCESSOR_ARCHITEW6432 -ne 'AMD64' -and $env:PROCESSOR_ARCHITECTURE -ne 'AMD64')) {
    throw 'Dieses Setup ist fuer Windows 10/11 auf x64 ausgelegt.'
}
if (!(Test-Path -LiteralPath (Join-Path $root 'requirements.txt') -PathType Leaf)) {
    throw 'Bitte zuerst das vollstaendige Projekt entpacken und setup.cmd darin starten.'
}

Push-Location -LiteralPath $root
try {
    Update-ProcessPath
    $vcRuntime = Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64' -ErrorAction SilentlyContinue
    if ($vcRuntime.Installed -ne 1) {
        Install-WinGetPackage 'Microsoft.VCRedist.2015+.x64'
    }

    if (!$SkipCodex) {
        Ensure-Codex
    }
    $venv = Join-Path $root '.venv'
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    if (Test-Path -LiteralPath $venv) {
        if (!(Test-Python312 $venvPython)) {
            throw 'Die vorhandene .venv ist unbrauchbar. Benenne .venv um und starte das Setup erneut.'
        }
    } else {
        $python = Find-Python312
        if (!$python) {
            Install-WinGetPackage 'Python.Python.3.12' -Options @('--scope', 'user', '--architecture', 'x64')
            $python = Find-Python312
        }
        if (!$python) {
            throw 'Python 3.12 (x64) konnte nach der Installation nicht gefunden werden.'
        }
        Invoke-Checked 'Erstelle die Projektumgebung.' $python @('-m', 'venv', $venv)
    }

    $node = $null
    if (!$SkipBergamot) {
        $node = Find-Node
        if (!$node) {
            Install-WinGetPackage 'OpenJS.NodeJS.LTS' -Options @('--architecture', 'x64')
            $node = Find-Node
        }
        if (!$node) {
            throw 'Node.js ab Version 20 und npm.cmd wurden nicht gefunden.'
        }
    }

    $tesseract = Find-Tesseract
    if (!$tesseract) {
        Install-WinGetPackage 'tesseract-ocr.tesseract' -Options @('--architecture', 'x64')
        $tesseract = Find-Tesseract
    }
    if (!$tesseract) {
        throw 'Tesseract 5 wurde nach der Installation nicht gefunden.'
    }

    Invoke-Checked 'Installiere Python-Pakete.' $venvPython @('-m', 'pip', 'install', '--only-binary=:all:', '-r', 'requirements.txt')
    Invoke-Checked 'Pruefe Windows-Oberflaeche.' $venvPython @('-c', 'import tkinter')
    Invoke-Checked 'Richte Baberu fuer die Texterkennung ein.' $venvPython @('-m', 'manga_translator', 'baberu-install')
    if ($SkipBergamot) {
        Invoke-Checked 'Lade Tesseract-Sprachprofile und Schriften.' $venvPython @('scripts/setup_assets.py', '--skip-bergamot')
    } else {
        $nodeDirectory = Split-Path -Parent $node
        $env:Path = "$nodeDirectory;$env:Path"
        $npm = Join-Path $nodeDirectory 'npm.cmd'
        Invoke-Checked 'Installiere die Uebersetzungsmodelle.' $npm @('ci', '--ignore-scripts', '--no-audit', '--no-fund')
        Invoke-Checked 'Lade Tesseract-Sprachprofile, WASM und Schriften.' $venvPython @('scripts/setup_assets.py')
        Invoke-Checked 'Pruefe OCR, Uebersetzung und PDF-Export.' $venvPython @('scripts/smoke_test.py', '--node', $node, '--tesseract', $tesseract)
    }

    $settings = @{ node = $node; tesseract = $tesseract } | ConvertTo-Json
    $settingsPath = Join-Path $root '.assets\windows-tools.json'
    [IO.File]::WriteAllText($settingsPath, $settings, [Text.UTF8Encoding]::new($false))
    Write-Host 'Einrichtung erfolgreich. Oberflaeche: start.cmd. Kommandozeile: manga.cmd "C:\Manga\Kapitel.cbz" -o ".\out\Kapitel"'
} finally {
    Pop-Location
}
