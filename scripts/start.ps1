# Starts everything in this terminal and opens the page. Ctrl+C stops it.
. (Join-Path $PSScriptRoot 'common.ps1')

if (-not (Test-Path -LiteralPath $PythonExe)) { throw 'ClipForge is not set up yet. Run: .\clipforge setup' }

Write-Title 'Starting Redis'
Start-DockerIfNeeded
Invoke-Program 'docker' @('compose', '--file', $ComposeFile, 'up', '--detach', '--wait', 'redis')

Write-Title 'Updating the database'
Invoke-Program $PythonExe @('-m', 'alembic', 'upgrade', 'head') $BackendRoot

Write-Title 'Starting ClipForge'
Push-Location -LiteralPath $BackendRoot
try { & $PythonExe -m clipforge.devserver @args }
finally { Pop-Location }
exit $LASTEXITCODE
