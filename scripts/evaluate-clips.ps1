# Compares the suggested clips with the moments that you marked with a star.
. (Join-Path $PSScriptRoot 'common.ps1')

Assert-Ready
$env:PYTHONUTF8 = '1'
Push-Location -LiteralPath $BackendRoot
try { & $PythonExe -m clipforge.tools.evaluate_clips }
finally { Pop-Location }
exit $LASTEXITCODE
