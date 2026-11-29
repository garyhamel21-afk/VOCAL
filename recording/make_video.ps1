<#
.SYNOPSIS
  커버 이미지 한 장 + 음원 파일 → 유튜브 업로드용 MP4 (1920x1080, H.264 + AAC)

.EXAMPLE
  .\make_video.ps1 -Image .\03_믹스\cover.jpg -Audio .\03_믹스\곡명.mp3
  # → .\04_영상\곡명.mp4

.EXAMPLE
  .\make_video.ps1 -Image cover.png -Audio song.wav -Out C:\temp\final.mp4
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)] [string] $Image,
    [Parameter(Mandatory = $true)] [string] $Audio,
    [string] $Out,
    [int] $Width = 1920,
    [int] $Height = 1080,
    [string] $AudioBitrate = "192k"
)

$ErrorActionPreference = "Stop"

$ffmpeg = Get-Command ffmpeg -ErrorAction SilentlyContinue
if (-not $ffmpeg) {
    Write-Error "ffmpeg를 찾을 수 없습니다. 사용자 터미널에서 'winget install Gyan.FFmpeg' 로 설치하세요."
    exit 1
}

$Image = (Resolve-Path -LiteralPath $Image).Path
$Audio = (Resolve-Path -LiteralPath $Audio).Path

if (-not $Out) {
    $outDir = Join-Path $PSScriptRoot "04_영상"
    New-Item -ItemType Directory -Force -Path $outDir | Out-Null
    $Out = Join-Path $outDir ([IO.Path]::GetFileNameWithoutExtension($Audio) + ".mp4")
}
$outParent = Split-Path -Parent $Out
if ($outParent -and -not (Test-Path -LiteralPath $outParent)) {
    New-Item -ItemType Directory -Force -Path $outParent | Out-Null
}

# 이미지 비율이 달라도 검은 여백을 채워 WxH에 맞춘다
$vf = "scale=${Width}:${Height}:force_original_aspect_ratio=decrease,pad=${Width}:${Height}:(ow-iw)/2:(oh-ih)/2,format=yuv420p"

$args = @(
    "-y", "-hide_banner", "-loglevel", "error", "-stats",
    "-loop", "1", "-framerate", "2", "-i", $Image,
    "-i", $Audio,
    "-map", "0:v:0", "-map", "1:a:0",
    "-c:v", "libx264", "-tune", "stillimage", "-preset", "medium", "-crf", "20", "-r", "24",
    "-vf", $vf,
    "-c:a", "aac", "-b:a", $AudioBitrate, "-ar", "48000",
    "-movflags", "+faststart",
    "-shortest",
    $Out
)

Write-Host "이미지 : $Image"
Write-Host "음원   : $Audio"
Write-Host "출력   : $Out"
Write-Host ""

& $ffmpeg.Source @args
$code = $LASTEXITCODE

if ($code -ne 0 -or -not (Test-Path -LiteralPath $Out)) {
    Write-Error "ffmpeg 실패 (종료 코드 $code)"
    exit 1
}

$size = [math]::Round((Get-Item -LiteralPath $Out).Length / 1MB, 1)
Write-Host ""
Write-Host "[OK] $Out ($size MB)"
