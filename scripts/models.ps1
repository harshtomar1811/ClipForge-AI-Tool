# Downloads the AI models. Examples:
#   .\clipforge models             the ones that ClipForge uses
#   .\clipforge models --list      only show what is installed
#   .\clipforge models language    only the language model, through Ollama
#   .\clipforge models large       one more, for a comparison
. (Join-Path $PSScriptRoot 'common.ps1')

Assert-Ready
$env:PYTHONUTF8 = '1'
Push-Location -LiteralPath $BackendRoot
try { & $PythonExe -m clipforge.tools.models @args }
finally { Pop-Location }
exit $LASTEXITCODE
