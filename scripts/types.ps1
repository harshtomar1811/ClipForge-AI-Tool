# Updates the TypeScript types after a change to the API.
. (Join-Path $PSScriptRoot 'common.ps1')

Invoke-Program $PythonExe @('-m', 'clipforge.api.export_schema') $BackendRoot
Invoke-Program 'npm.cmd' @('run', '--silent', 'generate:api') $FrontendRoot
Write-Good 'frontend\src\api\schema.d.ts is up to date'
