# Tests finished videos on this computer: size, sound, captions, encoders and speed.
. (Join-Path $PSScriptRoot 'common.ps1')

Assert-Ready
$env:PYTHONUTF8 = '1'
Push-Location -LiteralPath $BackendRoot
try { & $PythonExe -m clipforge.tools.check_render @args }
finally { Pop-Location }
exit $LASTEXITCODE
