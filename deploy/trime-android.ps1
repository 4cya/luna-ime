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

# 内置主题各字母键盘的空格默认没有长按语音，这里统一绑定 VOICE_ASSIST。
$theme = Join-Path $TrimeSrc "app\src\main\assets\shared\trime.yaml"
$text = [System.IO.File]::ReadAllText($theme)
$plain = "{click: space, width: 30}"
if ($text.Contains($plain)) {
  $text = $text.Replace($plain, "{click: space, long_click: VOICE_ASSIST, width: 30}")
  [System.IO.File]::WriteAllText($theme, $text)
  Write-Host "已为宽度 30 的空格键绑定长按语音"
} else {
  Write-Host "空格键语音绑定已存在，跳过主题修补"
}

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
