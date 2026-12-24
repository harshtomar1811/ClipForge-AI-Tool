# Runs every check and test, and shows a summary at the end.
. (Join-Path $PSScriptRoot 'common.ps1')

if (-not (Test-Path -LiteralPath $PythonExe)) { throw 'ClipForge is not set up yet. Run: .\clipforge setup' }

Write-Title 'Starting Redis and a temporary PostgreSQL'
Start-DockerIfNeeded
Invoke-Program 'docker' @('compose', '--file', $ComposeFile, '--profile', 'test', 'up', '--detach', '--wait')

$steps = @(
    @{ Label = 'No secrets in the code'; Program = $PythonExe; Arguments = @('scripts\check_secrets.py'); Folder = $RepoRoot },
    @{ Label = 'Backend format'; Program = $PythonExe; Arguments = @('-m', 'ruff', 'format', '--check', '.'); Folder = $BackendRoot },
    @{ Label = 'Backend lint'; Program = $PythonExe; Arguments = @('-m', 'ruff', 'check', '.'); Folder = $BackendRoot },
    @{ Label = 'Backend types'; Program = $PythonExe; Arguments = @('-m', 'mypy'); Folder = $BackendRoot },
    @{ Label = 'Backend tests'; Program = $PythonExe; Arguments = @('-m', 'pytest'); Folder = $BackendRoot },
    @{ Label = 'Frontend format'; Program = 'npm.cmd'; Arguments = @('run', '--silent', 'format:check'); Folder = $FrontendRoot },
    @{ Label = 'Frontend lint'; Program = 'npm.cmd'; Arguments = @('run', '--silent', 'lint'); Folder = $FrontendRoot },
    @{ Label = 'Frontend types'; Program = 'npm.cmd'; Arguments = @('run', '--silent', 'typecheck'); Folder = $FrontendRoot },
    @{ Label = 'Frontend tests'; Program = 'npm.cmd'; Arguments = @('run', '--silent', 'test'); Folder = $FrontendRoot }
)
$failed = @()
foreach ($step in $steps) {
    Write-Title $step.Label
    # Keep going after a failure, so one run shows every problem.
    try { Invoke-Program $step.Program $step.Arguments $step.Folder }
    catch { $failed += $step.Label }
}

Write-Title 'Removing the temporary PostgreSQL'
Invoke-Program 'docker' @('compose', '--file', $ComposeFile, '--profile', 'test', 'rm', '--stop', '--force', 'postgres-test')

Write-Title 'Summary'
foreach ($step in $steps) {
    if ($failed -contains $step.Label) { Write-Host "  [FAIL] $($step.Label)" -ForegroundColor Red }
    else { Write-Good $step.Label }
}
if ($failed.Count -gt 0) { exit 1 }
