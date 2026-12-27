# Compares the installed speech models on the sentences that you checked.
. (Join-Path $PSScriptRoot 'common.ps1')

Assert-Ready
$env:PYTHONUTF8 = '1'
Push-Location -LiteralPath $BackendRoot
try { & $PythonExe -m clipforge.tools.evaluate }
finally { Pop-Location }
exit $LASTEXITCODE
