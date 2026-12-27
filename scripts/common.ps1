# Shared by all scripts. Written for Windows PowerShell 5.1, which every Windows
# 10 and 11 computer has. Plain English letters only: version 5.1 misreads others.

Set-StrictMode -Version 2.0
$ErrorActionPreference = 'Stop'

$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendRoot = Join-Path $RepoRoot 'backend'
$FrontendRoot = Join-Path $RepoRoot 'frontend'
$EnvFile = Join-Path $RepoRoot '.env'
$ComposeFile = Join-Path $RepoRoot 'compose.dev.yaml'

function Write-Good([string]$Text) { Write-Host '  [ OK ] ' -ForegroundColor Green -NoNewline; Write-Host $Text }
function Write-Note([string]$Text) { Write-Host '  [NOTE] ' -ForegroundColor Yellow -NoNewline; Write-Host $Text }
function Write-Bad([string]$Text) { Write-Host '  [MISS] ' -ForegroundColor Red -NoNewline; Write-Host $Text }
function Write-Title([string]$Text) { Write-Host ''; Write-Host $Text -ForegroundColor Cyan }

function Get-Setting([string]$Name, [string]$Default) {
    # Reads one value from .env. A real environment variable wins, as in Python.
    $fromSystem = [Environment]::GetEnvironmentVariable($Name)
    if ($fromSystem) { return $fromSystem }
    if (Test-Path -LiteralPath $EnvFile) {
        foreach ($line in Get-Content -LiteralPath $EnvFile -Encoding UTF8) {
            if ($line -match "^\s*$Name\s*=\s*(.+?)\s*$") { return $Matches[1].Trim('"', "'") }
        }
    }
    return $Default
}

function Test-Program([string]$Name) {
    return $null -ne (Get-Command $Name -CommandType Application -ErrorAction SilentlyContinue)
}

function Invoke-Program([string]$Name, [string[]]$Arguments, [string]$Folder = $RepoRoot) {
    # Runs a program in a folder and stops the script if it fails.
    Push-Location -LiteralPath $Folder
    try {
        & $Name @Arguments
        if ($LASTEXITCODE -ne 0) {
            throw "This command failed with code ${LASTEXITCODE}: $Name $($Arguments -join ' ')"
        }
    }
    finally { Pop-Location }
}

function Test-DockerRunning {
    if (-not (Test-Program 'docker')) { return $false }
    # Docker writes warnings to its error stream. They must not stop the script.
    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'SilentlyContinue'
    try { docker info 2>$null | Out-Null; return $LASTEXITCODE -eq 0 }
    finally { $ErrorActionPreference = $previous }
}

function Start-DockerIfNeeded {
    if (Test-DockerRunning) { return }
    $desktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (-not (Test-Path -LiteralPath $desktop)) {
        throw 'Docker Desktop is not installed. Run: winget install Docker.DockerDesktop'
    }
    Write-Host '  Starting Docker Desktop. The first start can take a few minutes...'
    Start-Process -FilePath $desktop
    $end = (Get-Date).AddMinutes(4)
    while ((Get-Date) -lt $end) {
        Start-Sleep -Seconds 3
        if (Test-DockerRunning) { return }
    }
    throw 'Docker Desktop did not start in time. Open it, wait until it says "running", then try again.'
}

$DataDir = Get-Setting 'CLIPFORGE_DATA_DIR' (Join-Path "$env:SystemDrive\" 'ClipForgeData')

# Keep the Python environment out of OneDrive. It holds thousands of files, and
# several gigabytes for the AI libraries.
$env:UV_PROJECT_ENVIRONMENT = Join-Path $DataDir 'venv'
$PythonExe = Join-Path $DataDir 'venv\Scripts\python.exe'

# Setup remembers which package lists it installed. Start compares them, so a
# missing package gives a clear message and not a Python error.
$StampFile = Join-Path $DataDir 'installed-packages.txt'

function Get-PackageStamp {
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    try {
        $lists = @((Join-Path $BackendRoot 'uv.lock'), (Join-Path $FrontendRoot 'package-lock.json'))
        $parts = foreach ($list in $lists) {
            [BitConverter]::ToString($hasher.ComputeHash([IO.File]::ReadAllBytes($list)))
        }
        return $parts -join ' '
    }
    finally { $hasher.Dispose() }
}

function Save-PackageStamp { [IO.File]::WriteAllText($StampFile, (Get-PackageStamp)) }

function Test-PackageStamp {
    return (Test-Path -LiteralPath $StampFile) -and ([IO.File]::ReadAllText($StampFile) -eq (Get-PackageStamp))
}

function Assert-Ready {
    if (-not (Test-Path -LiteralPath $PythonExe)) { throw 'ClipForge is not set up yet. Run: .\clipforge setup' }
    if (-not (Test-PackageStamp)) { throw 'ClipForge needs new packages. Run: .\clipforge setup' }
}

function Sync-Python {
    # Installs the Python packages from the lock file. PyTorch comes in two builds:
    # the normal one for Windows uses only the processor. The one for NVIDIA cards has
    # its own download address, so it is installed separately, in the same version.
    $sync = @('sync', '--locked', '--python', '3.11')
    if (-not (Test-Program 'nvidia-smi')) {
        Invoke-Program 'uv' $sync $BackendRoot
        Write-Note 'No NVIDIA card found. Speech models will use the processor, which is much slower.'
        return
    }
    Invoke-Program 'uv' ($sync + @('--inexact', '--no-install-package', 'torch')) $BackendRoot

    $project = [IO.File]::ReadAllText((Join-Path $BackendRoot 'pyproject.toml'))
    if ($project -notmatch '"torch==([0-9.]+)"') { throw 'pyproject.toml does not name a PyTorch version.' }
    $version = "$($Matches[1])+cu126"
    if (Test-Path -LiteralPath (Join-Path $DataDir "venv\Lib\site-packages\torch-$version.dist-info")) { return }
    Write-Host "  Downloading PyTorch $version for your graphics card, about 2.5 GB..."
    Invoke-Program 'uv' @('pip', 'install', '--python', $PythonExe, '--no-deps', '--index-url', 'https://download.pytorch.org/whl/cu126', "torch==$version") $BackendRoot
}
