# Runs one backend tool with the right Python environment, for example:
#   .\clipforge run alembic history
#   .\clipforge run pytest -k cancel
. (Join-Path $PSScriptRoot 'common.ps1')

if ($args.Count -eq 0) { throw 'Name a tool, for example: .\clipforge run pytest' }
Push-Location -LiteralPath $BackendRoot
try { & $PythonExe -m @args }
finally { Pop-Location }
exit $LASTEXITCODE
