# Looks at this computer and lists what is missing. Changes nothing.
. (Join-Path $PSScriptRoot 'common.ps1')

$missing = @()

Write-Title 'This computer'
$system = Get-CimInstance Win32_OperatingSystem
$processor = Get-CimInstance Win32_Processor | Select-Object -First 1
$memoryGb = [math]::Round($system.TotalVisibleMemorySize / 1MB, 1)
Write-Good "$($system.Caption) (build $($system.BuildNumber))"
Write-Good "Processor: $($processor.Name.Trim()), $($processor.NumberOfLogicalProcessors) threads"
if ($memoryGb -ge 15) { Write-Good "Memory: $memoryGb GB" }
else { Write-Note "Memory: $memoryGb GB. 16 GB is recommended." }

$drive = New-Object System.IO.DriveInfo ([System.IO.Path]::GetPathRoot($DataDir))
$freeGb = [math]::Round($drive.AvailableFreeSpace / 1GB, 1)
if ($freeGb -ge 60) { Write-Good "Free disk space on $($drive.Name): $freeGb GB" }
else { Write-Note "Free disk space on $($drive.Name): $freeGb GB. At least 60 GB is recommended." }

Write-Title 'Graphics card'
if (Test-Program 'nvidia-smi') {
    $gpu = & nvidia-smi '--query-gpu=name,memory.total,driver_version' '--format=csv,noheader'
    if ($LASTEXITCODE -eq 0) { Write-Good "NVIDIA: $($gpu | Select-Object -First 1)" }
    else { Write-Note 'nvidia-smi gave an error. Update the NVIDIA driver.' }
}
else { Write-Note 'No NVIDIA driver found. ClipForge will use the CPU, which is slower.' }

Write-Title 'Programs'
$programs = @(
    @{ Name = 'git'; Label = 'Git'; Arguments = @('--version'); Winget = 'Git.Git' },
    @{ Name = 'uv'; Label = 'uv (installs Python 3.11 and packages)'; Arguments = @('--version'); Winget = 'astral-sh.uv' },
    @{ Name = 'node'; Label = 'Node.js'; Arguments = @('--version'); Winget = 'OpenJS.NodeJS.LTS' },
    @{ Name = 'ffmpeg'; Label = 'FFmpeg'; Arguments = @('-version'); Winget = 'Gyan.FFmpeg' },
    @{ Name = 'ffprobe'; Label = 'ffprobe'; Arguments = @('-version'); Winget = 'Gyan.FFmpeg' },
    @{ Name = 'docker'; Label = 'Docker Desktop'; Arguments = @('--version'); Winget = 'Docker.DockerDesktop' }
)
foreach ($program in $programs) {
    if (Test-Program $program.Name) {
        $arguments = $program.Arguments
        $version = & $program.Name @arguments | Select-Object -First 1
        Write-Good "$($program.Label): $version"
    }
    else {
        Write-Bad "$($program.Label) is not installed, or not on PATH"
        $missing += $program.Winget
    }
}
if (Test-Program 'node') {
    $nodeVersion = [version]((node --version).TrimStart('v'))
    if ($nodeVersion -lt [version]'22.22.2') {
        Write-Bad "Node.js $nodeVersion is too old. Version 22.22.2 or newer is needed."
        $missing += 'OpenJS.NodeJS.LTS'
    }
}
if (Test-Program 'docker') {
    if (Test-DockerRunning) { Write-Good 'Docker Desktop is running' }
    else { Write-Note 'Docker Desktop is not running. "start" opens it for you.' }
}

if (Test-Program 'ollama') { Write-Good "Ollama: $(ollama --version | Select-Object -First 1)" }
else {
    Write-Note 'Ollama is not installed. It judges clips and writes headlines. Install it with:'
    Write-Host '           winget install --exact --id Ollama.Ollama'
}

Write-Title 'Folders'
Write-Good "Code: $RepoRoot"
if ($RepoRoot -match 'OneDrive') {
    Write-Note 'The code folder syncs to OneDrive. Pause syncing before "setup", because it adds'
    Write-Note 'about 13,000 small files (250 MB) for the web page to frontend\node_modules.'
}
if ($DataDir -match 'OneDrive|Dropbox') { Write-Note "Data: $DataDir is synced to the cloud. Choose another folder in .env." }
else { Write-Good "Data: $DataDir" }

$wslConfig = Join-Path $env:USERPROFILE '.wslconfig'
if (-not (Test-Path -LiteralPath $wslConfig)) {
    Write-Note "Docker may use half of your memory. To limit it to 2 GB, create $wslConfig with:"
    Write-Host '           [wsl2]'
    Write-Host '           memory=2GB'
}

Write-Host ''
if ($missing.Count -gt 0) {
    Write-Host 'Install what is missing with these commands, then open a NEW terminal:' -ForegroundColor Yellow
    foreach ($package in ($missing | Select-Object -Unique)) { Write-Host "  winget install --exact --id $package" }
    exit 1
}
Write-Host 'Everything is installed. Next: .\clipforge setup' -ForegroundColor Green
