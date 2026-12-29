; Luna 输入法 Windows 独立安装包（基于 Weasel 0.18.0 源码构建）
!include "MUI2.nsh"
!include "LogicLib.nsh"

Unicode True
SetCompressor /SOLID lzma

!define PRODUCT_NAME "Luna 输入法"
!define PRODUCT_VERSION "0.1.0"
!define WEASEL_VERSION "0.18.0"

Name "${PRODUCT_NAME} ${PRODUCT_VERSION}"
OutFile "Luna-${PRODUCT_VERSION}-win-x64-setup.exe"
InstallDir "$PROGRAMFILES64\Rime\weasel-${WEASEL_VERSION}"
InstallDirRegKey HKLM "Software\Rime\Weasel" "WeaselRoot"
RequestExecutionLevel admin

!define MUI_ICON "luna.ico"
!define MUI_UNICON "luna.ico"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"

Section "Luna" SecMain
  SectionIn RO

  WriteRegStr HKLM "Software\Rime\Weasel" "InstallDir" "$PROGRAMFILES64\Rime"

  IfFileExists "$INSTDIR\WeaselServer.exe" 0 +2
    ExecWait '"$INSTDIR\WeaselServer.exe" /quit'

  SetOutPath "$INSTDIR"
  File "app\WeaselServer.exe"
  File "app\WeaselDeployer.exe"
  File "app\weasel.dll"
  File "app\weaselx64.dll"
  File "app\rime.dll"
  File "app\WinSparkle.dll"
  File "app\7z.exe"
  File "app\7z.dll"
  File "app\curl.exe"
  File "app\curl-ca-bundle.crt"
  File "app\WeaselSetup.exe"
  File "app\WeaselLanguageProfile.ps1"
  File "app\7-zip-license.txt"
  File "app\COPYING-curl.txt"
  File "app\LICENSE.txt"
  File "app\README.txt"
  File "app\start_service.bat"
  File "app\stop_service.bat"
  File "app\rime-install.bat"
  File "app\rime-install-config.bat"
  File "app\Luna设置.exe"
  SetOutPath "$INSTDIR\Win32"
  File "app\Win32\WeaselServer.exe"
  File "app\Win32\WeaselDeployer.exe"
  File "app\Win32\rime.dll"
  File "app\Win32\WinSparkle.dll"
  SetOutPath "$INSTDIR\data"
  File /r "app\data\*.*"

  ; 白霜方案与词库、Lua、译文词表写入用户 Rime 目录
  SetOutPath "$APPDATA\Rime"
  File /r "rime\*.*"

  ; 仓库工作副本（设置界面、同步、统计、部署脚本）写入用户 Rime 目录
  SetOutPath "$APPDATA\Rime\shared"
  File /r "user\shared\*.*"
  SetOutPath "$APPDATA\Rime\deploy"
  File /r "user\deploy\*.*"
  SetOutPath "$APPDATA\Rime\tools"
  File /r "user\tools\*.*"
  SetOutPath "$APPDATA\Rime\windows"
  File /r "user\windows\*.*"

  ; Luna 自定义配置覆盖到用户 Rime 根目录
  SetOutPath "$APPDATA\Rime"
  File "user\shared\custom_phrase.txt"
  File "user\shared\default.custom.yaml"
  File "user\shared\rime_frost.custom.yaml"
  File /oname=weasel.custom.yaml "user\windows\weasel.custom.yaml"
  SetOutPath "$APPDATA\Rime\lua"
  File "user\shared\lua\luna_scene.lua"
  SetOutPath "$APPDATA\Rime\scenes"
  File "user\shared\scenes\*.dict.yaml"

  ; 注册 TSF 输入法并首次部署；Deployer 依赖运行中的 WeaselServer
  DetailPrint "正在注册输入法..."
  ExecWait '"$INSTDIR\WeaselSetup.exe" /s' $0
  Exec '"$INSTDIR\WeaselServer.exe"'
  Sleep 2000
  DetailPrint "正在部署白霜方案与 Luna 配置（首次可能需要 1 分钟）..."
  ExecWait '"$INSTDIR\WeaselDeployer.exe" /deploy' $1

  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LunaIME" "DisplayName" "${PRODUCT_NAME}"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LunaIME" "DisplayIcon" "$INSTDIR\WeaselServer.exe"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LunaIME" "DisplayVersion" "${PRODUCT_VERSION}"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LunaIME" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LunaIME" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LunaIME" "Publisher" "Luna"
  WriteRegDWORD HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LunaIME" "NoModify" 1
  WriteRegDWORD HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LunaIME" "NoRepair" 1
  WriteUninstaller "$INSTDIR\uninstall.exe"

  SetRegView 64
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Run" "WeaselServer" '"$INSTDIR\WeaselServer.exe"'
  SetRegView 32

  SetShellVarContext all
  CreateDirectory "$SMPROGRAMS\${PRODUCT_NAME}"
  CreateShortCut "$SMPROGRAMS\${PRODUCT_NAME}\Luna 设置.lnk" "$INSTDIR\Luna设置.exe"
  CreateShortCut "$SMPROGRAMS\${PRODUCT_NAME}\重新部署.lnk" "$INSTDIR\WeaselDeployer.exe" "/deploy"
  CreateShortCut "$SMPROGRAMS\${PRODUCT_NAME}\用户配置文件夹.lnk" "$APPDATA\Rime"
  CreateShortCut "$SMPROGRAMS\${PRODUCT_NAME}\卸载.lnk" "$INSTDIR\uninstall.exe"

SectionEnd

Section "Uninstall"
  ExecWait '"$INSTDIR\WeaselServer.exe" /quit'
  ExecWait '"$INSTDIR\WeaselSetup.exe" /u'

  DeleteRegKey HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\LunaIME"
  DeleteRegKey HKLM "Software\Rime\Weasel"
  SetRegView 64
  DeleteRegValue HKLM "Software\Microsoft\Windows\CurrentVersion\Run" "WeaselServer"
  SetRegView 32

  Delete "$INSTDIR\Luna设置.exe"
  Delete "$INSTDIR\WeaselServer.exe"
  Delete "$INSTDIR\WeaselDeployer.exe"
  Delete "$INSTDIR\WeaselSetup.exe"
  Delete "$INSTDIR\WeaselLanguageProfile.ps1"
  Delete "$INSTDIR\weasel.dll"
  Delete "$INSTDIR\weaselx64.dll"
  Delete "$INSTDIR\rime.dll"
  Delete "$INSTDIR\WinSparkle.dll"
  Delete "$INSTDIR\7z.exe"
  Delete "$INSTDIR\7z.dll"
  Delete "$INSTDIR\curl.exe"
  Delete "$INSTDIR\curl-ca-bundle.crt"
  Delete "$INSTDIR\7-zip-license.txt"
  Delete "$INSTDIR\COPYING-curl.txt"
  Delete "$INSTDIR\LICENSE.txt"
  Delete "$INSTDIR\README.txt"
  Delete "$INSTDIR\start_service.bat"
  Delete "$INSTDIR\stop_service.bat"
  Delete "$INSTDIR\rime-install.bat"
  Delete "$INSTDIR\rime-install-config.bat"
  Delete "$INSTDIR\uninstall.exe"
  RMDir /r "$INSTDIR\Win32"
  RMDir /r "$INSTDIR\data"
  RMDir "$INSTDIR"

  SetShellVarContext all
  RMDir /r "$SMPROGRAMS\${PRODUCT_NAME}"
SectionEnd
