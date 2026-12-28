# Tests the vertical frame on a film of drawn people, on this computer.
. (Join-Path $PSScriptRoot 'common.ps1')

Assert-Ready
$env:PYTHONUTF8 = '1'
Push-Location -LiteralPath $BackendRoot
try { & $PythonExe -m clipforge.tools.check_framing @args }
finally { Pop-Location }
exit $LASTEXITCODE
