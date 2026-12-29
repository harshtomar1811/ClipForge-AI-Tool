# Tests the pages in Chromium and Firefox, with the real backend and a video of its own.
# Your projects are not touched: the tests use other ports and a folder of their own.
# ClipForge may keep running meanwhile.
#   .\clipforge test-browser
#   .\clipforge test-browser --project=chromium
#   .\clipforge test-browser captions
. (Join-Path $PSScriptRoot 'common.ps1')

Assert-Ready
$env:CLIPFORGE_PYTHON = $PythonExe
$env:CLIPFORGE_BROWSER_TEST_DIR = Join-Path $DataDir 'checks\browser'
$env:PYTHONUTF8 = '1'

Write-Title 'Browsers for the tests (about 600 MB, only the first time)'
Invoke-Program 'npx.cmd' @('playwright', 'install', 'chromium', 'firefox') $FrontendRoot

Write-Title 'Tests in the browser. Preparing the test video takes about a minute.'
Push-Location -LiteralPath $FrontendRoot
try { & 'npx.cmd' playwright test @args }
finally { Pop-Location }
exit $LASTEXITCODE
