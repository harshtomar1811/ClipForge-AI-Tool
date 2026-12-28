# Measures the vertical frames of your own clips.
. (Join-Path $PSScriptRoot 'common.ps1')

Assert-Ready
$env:PYTHONUTF8 = '1'
Push-Location -LiteralPath $BackendRoot
try { & $PythonExe -m clipforge.tools.evaluate_framing }
finally { Pop-Location }
exit $LASTEXITCODE
