# Build standalone Windows package and optional Inno Setup installer
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $Root

Write-Host "==> 1. Generating app icon..." -ForegroundColor Cyan
python scripts\generate_icon.py

Write-Host "==> 2. Cleaning previous build artifacts..." -ForegroundColor Cyan
if (Test-Path "$Root\build") { Remove-Item -Recurse -Force "$Root\build" }
if (Test-Path "$Root\dist") { Remove-Item -Recurse -Force "$Root\dist" }

$PyInstallerArgs = @(
    "--noconfirm",
    "--clean",
    "--onedir",
    "--windowed",
    "--name", "MediaDownloader",
    "--icon", "assets\app.ico",
    "--collect-all", "customtkinter",
    "--collect-all", "yt_dlp",
    "--collect-all", "playwright",
    "--collect-all", "cv2",
    "--hidden-import", "app.converter",
    "--hidden-import", "app.helpers",
    "--hidden-import", "app.threads_extractor",
    "--hidden-import", "app.vision",
    "--hidden-import", "app.ui.vision_page",
    "--add-data", "assets;assets"
)

$FfmpegBin = "$Root\vendor\ffmpeg\bin"
if (Test-Path "$FfmpegBin\ffmpeg.exe") {
    Write-Host "==> Found bundled FFmpeg at vendor\ffmpeg\bin, including in build..." -ForegroundColor Green
    $PyInstallerArgs += @("--add-binary", "$FfmpegBin\ffmpeg.exe;ffmpeg\bin")
    if (Test-Path "$FfmpegBin\ffprobe.exe") {
        $PyInstallerArgs += @("--add-binary", "$FfmpegBin\ffprobe.exe;ffmpeg\bin")
    }
} else {
    Write-Host "==> Note: vendor\ffmpeg\bin\ffmpeg.exe not found. App will still build, but MP3/1080p+ merge needs FFmpeg." -ForegroundColor Yellow
}

$PyInstallerArgs += "app\main.py"

Write-Host "==> 3. Running PyInstaller..." -ForegroundColor Cyan
python -m PyInstaller @PyInstallerArgs
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

Write-Host "==> 4. Creating portable ZIP archive..." -ForegroundColor Cyan
$ZipPath = "$Root\dist\MediaDownloader-Portable.zip"
$ProgressPreference = 'SilentlyContinue'
Compress-Archive -Path "$Root\dist\MediaDownloader" -DestinationPath $ZipPath -Force
Write-Host "    Created: $ZipPath" -ForegroundColor Green

Write-Host "==> 5. Checking for Inno Setup compiler (ISCC.exe)..." -ForegroundColor Cyan
$Iscc = Get-Command iscc -ErrorAction SilentlyContinue
if (-not $Iscc) {
    $Candidate = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    if (Test-Path $Candidate) {
        $Iscc = Get-Item $Candidate
    }
}

if ($Iscc) {
    $IsccPath = if ($Iscc.Source) { $Iscc.Source } else { $Iscc.FullName }
    Write-Host "==> Compiling installer with Inno Setup..." -ForegroundColor Cyan
    & $IsccPath "$Root\scripts\installer.iss"
    if ($LASTEXITCODE -eq 0) {
        Write-Host "    Installer created in dist\installer\" -ForegroundColor Green
    } else {
        Write-Warning "Inno Setup compilation failed with exit code $LASTEXITCODE"
    }
} else {
    Write-Host "==> Inno Setup not installed. To create a Setup.exe installer, install Inno Setup 6 and re-run this script." -ForegroundColor Yellow
}

Write-Host "`nDone! Build output is in: $Root\dist" -ForegroundColor Green
