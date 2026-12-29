# 把 android/trime/overlay 覆盖到 Trime v3.3.13 源码副本并构建 Debug APK。
# 前置：Trime 源码已初始化子模块（git submodule update --init --recursive）、JDK 17、Android SDK（NDK 30.0.16248370、build-tools 37.0.0）、PATH 中有 python3。
param(
  [string]$TrimeSrc = "D:\agent\.tmp\trime-src",
  [string]$Abi = "x86_64",
  [string]$JdkHome = "C:\Program Files\Java\jdk-17.0.12"
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$overlay = Join-Path $root "android\trime\overlay"
$aarName = "sherpa-onnx-2.0.4.aar"
$aarUrl = "https://github.com/k2-fsa/sherpa-onnx/releases/download/v2.0.4/$aarName"

Copy-Item -Path "$overlay\*" -Destination $TrimeSrc -Recurse -Force

# 内置主题：空格长按绑定语音、上滑切换场景，并注册 LunaScene 预设键。
$theme = Join-Path $TrimeSrc "app\src\main\assets\shared\trime.yaml"
$text = [System.IO.File]::ReadAllText($theme)
if (-not $text.Contains("LunaScene:")) {
  $entry = "  LunaScene: {label: 场景, send: FUNCTION, command: luna_scene}"
  if ($text.Contains("preset_keys:`r`n")) {
    $text = $text.Replace("preset_keys:`r`n", "preset_keys:`r`n$entry`r`n")
  } else {
    $text = $text.Replace("preset_keys:`n", "preset_keys:`n$entry`n")
  }
}
$plain = "{click: space, width: 30}"
if ($text.Contains($plain)) {
  $text = $text.Replace($plain, "{click: space, long_click: VOICE_ASSIST, swipe_up: LunaScene, width: 30}")
}
$voiceOnly = "long_click: VOICE_ASSIST, width: 30}"
if ($text.Contains($voiceOnly)) {
  $text = $text.Replace($voiceOnly, "long_click: VOICE_ASSIST, swipe_up: LunaScene, width: 30}")
}
[System.IO.File]::WriteAllText($theme, $text)
Write-Host "内置主题已绑定空格长按语音与上滑场景切换"

$libs = Join-Path $TrimeSrc "app\libs"
$aar = Join-Path $libs $aarName
if (-not (Test-Path $aar)) {
  New-Item -ItemType Directory -Force -Path $libs | Out-Null
  curl.exe -sL --max-time 600 -o $aar $aarUrl
  if ($LASTEXITCODE -ne 0) { throw "下载 $aarName 失败" }
}

$env:JAVA_HOME = $JdkHome
$env:PATH = "$JdkHome\bin;$env:PATH"
$env:BUILD_ABI = $Abi
Push-Location $TrimeSrc
try {
  & .\gradlew.bat :app:assembleDebug --console=plain
  if ($LASTEXITCODE -ne 0) { throw "Gradle 构建失败，退出码 $LASTEXITCODE" }
} finally {
  Pop-Location
}
Get-ChildItem (Join-Path $TrimeSrc "app\build\outputs\apk\debug") -Filter "*.apk" | ForEach-Object { $_.FullName }
