$ErrorActionPreference = 'Stop'

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$toolsRoot = Join-Path $repoRoot '.tools'
$ffmpegRoot = Join-Path $toolsRoot 'ffmpeg'
$ffmpegBin = Join-Path $ffmpegRoot 'bin'
$archive = Join-Path $toolsRoot 'ffmpeg-release-essentials.zip'
$expanded = Join-Path $toolsRoot 'expanded'
$archiveUrl = 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'
$expectedSha256 = 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd'

$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python) {
    throw 'Python 3.10 or newer is required. Install Python and rerun this script.'
}
$pythonVersion = & $python.Source -c 'import sys; print(sys.version_info[0] * 100 + sys.version_info[1])'
if ([int]$pythonVersion -lt 310) {
    throw "Python 3.10 or newer is required; found $pythonVersion."
}

$venvPython = Join-Path $repoRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    & $python.Source -m venv (Join-Path $repoRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the project virtual environment.' }
}
& $venvPython -m pip install --no-deps -e $repoRoot
if ($LASTEXITCODE -ne 0) { throw 'Could not install Rasterm into the project virtual environment.' }

New-Item -ItemType Directory -Force -Path $toolsRoot | Out-Null

$requiredTools = @('ffmpeg.exe', 'ffprobe.exe', 'ffplay.exe')
$ffmpegReady = ($requiredTools | ForEach-Object { Test-Path (Join-Path $ffmpegBin $_) } | Where-Object { -not $_ }).Count -eq 0
if (-not $ffmpegReady) {
    Write-Host 'Downloading the FFmpeg essentials build from the Windows build provider linked by ffmpeg.org...'
    Invoke-WebRequest -Uri $archiveUrl -OutFile $archive
    $actualSha256 = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualSha256 -ne $expectedSha256) {
        Remove-Item -LiteralPath $archive -Force
        throw "FFmpeg archive checksum mismatch. Expected $expectedSha256, got $actualSha256."
    }

    if (Test-Path -LiteralPath $expanded) {
        Remove-Item -LiteralPath $expanded -Recurse -Force
    }
    Expand-Archive -LiteralPath $archive -DestinationPath $expanded -Force
    $extractedBin = Get-ChildItem -LiteralPath $expanded -Directory | ForEach-Object {
        Join-Path $_.FullName 'bin'
    } | Where-Object { Test-Path (Join-Path $_ 'ffmpeg.exe') } | Select-Object -First 1
    if (-not $extractedBin) {
        throw 'The downloaded FFmpeg archive did not contain the expected executables.'
    }

    if (Test-Path -LiteralPath $ffmpegRoot) {
        Remove-Item -LiteralPath $ffmpegRoot -Recurse -Force
    }
    Move-Item -LiteralPath (Split-Path $extractedBin -Parent) -Destination $ffmpegRoot
    Remove-Item -LiteralPath $expanded -Recurse -Force
    Remove-Item -LiteralPath $archive -Force
}

foreach ($tool in $requiredTools) {
    if (-not (Test-Path (Join-Path $ffmpegBin $tool))) {
        throw "Missing required FFmpeg tool: $tool"
    }
}

$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
$pathEntries = @($userPath -split ';' | Where-Object { $_ })
if (-not ($pathEntries | Where-Object { $_.TrimEnd('\') -ieq $ffmpegBin.TrimEnd('\') })) {
    [Environment]::SetEnvironmentVariable('Path', (($pathEntries + $ffmpegBin) -join ';'), 'User')
}
$env:Path = "$ffmpegBin;$env:Path"

Write-Host ''
Write-Host 'Setup complete. FFmpeg, FFprobe, and FFplay are on your user PATH.'
Write-Host 'Activate the project environment with: .\.venv\Scripts\Activate.ps1'
Write-Host 'Then play a file with: rasterm "C:\path\to\video.mkv"'
