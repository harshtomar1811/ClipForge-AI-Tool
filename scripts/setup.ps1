# Installs packages and prepares the data folder. Safe to run again at any time.
. (Join-Path $PSScriptRoot 'common.ps1')

foreach ($program in 'uv', 'node', 'npm', 'docker', 'ffmpeg') {
    if (-not (Test-Program $program)) { throw "$program is missing. Run: .\clipforge check" }
}

Write-Title '1 of 6: Settings'
if (Test-Path -LiteralPath $EnvFile) { Write-Good '.env already exists and was not changed' }
else {
    Copy-Item -LiteralPath (Join-Path $RepoRoot '.env.example') -Destination $EnvFile
    Write-Good 'Created .env from .env.example'
}

Write-Title '2 of 6: Data folder'
New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
Write-Good $DataDir

Write-Title '3 of 6: Python 3.11 and backend packages'
Sync-Python
Write-Good "Installed in $env:UV_PROJECT_ENVIRONMENT"

Write-Title '4 of 6: Web packages'
Invoke-Program 'npm.cmd' @('ci', '--no-fund', '--no-audit') $FrontendRoot
Write-Good 'Installed in frontend\node_modules'
Save-PackageStamp

Write-Title '5 of 6: Redis and database'
Start-DockerIfNeeded
Invoke-Program 'docker' @('compose', '--file', $ComposeFile, 'up', '--detach', '--wait', 'redis')
Invoke-Program $PythonExe @('-m', 'alembic', 'upgrade', 'head') $BackendRoot
Write-Good 'Redis is running and the database is ready'

Write-Title '6 of 6: Secret check before each Git commit'
if ((Test-Program 'git') -and (Test-Path -LiteralPath (Join-Path $RepoRoot '.git'))) {
    Invoke-Program 'git' @('config', 'core.hooksPath', '.githooks')
    Write-Good 'Switched on'
}
else { Write-Note 'This folder is not a Git repository yet. Run "git init", then setup again.' }

Write-Host ''
Write-Host 'Setup finished.' -ForegroundColor Green
if (Test-Path -LiteralPath (Join-Path $DataDir 'models\turbo\model.json')) { Write-Host 'Next: .\clipforge start' }
else { Write-Host 'Next: .\clipforge models downloads the speech models, about 10 GB. Then: .\clipforge start' }
