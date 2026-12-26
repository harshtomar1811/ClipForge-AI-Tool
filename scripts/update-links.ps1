# Installs the newest yt-dlp. YouTube changes often, and old versions then stop working.
. (Join-Path $PSScriptRoot 'common.ps1')

Assert-Ready

Write-Title 'Looking for a newer downloader'
$packages = @('yt-dlp', 'yt-dlp-ejs', 'deno') | ForEach-Object { '--upgrade-package'; $_ }
Invoke-Program 'uv' (@('lock') + $packages) $BackendRoot

Write-Title 'Installing it'
Invoke-Program 'uv' @('sync', '--locked', '--python', '3.11') $BackendRoot
Save-PackageStamp

Write-Host ''
Write-Host 'Done. Start ClipForge again, then press "Try again" in your project.' -ForegroundColor Green
Write-Host 'If backend\uv.lock changed, include it in your next Git commit.'
