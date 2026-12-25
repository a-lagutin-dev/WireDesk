Unicode true
Target amd64-unicode
!include "MUI2.nsh"
!include "LogicLib.nsh"
Name "WireDesk 0.2 Alpha"
OutFile "dist/WireDesk-Setup-0.2-x64.exe"
InstallDir "$PROGRAMFILES64\WireDesk"
RequestExecutionLevel admin
SetCompressor /SOLID lzma
!define REGKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\WireDesk"
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Установка WireDesk 0.2 Alpha"
!define MUI_WELCOMEPAGE_TEXT "WireGuard и AmneziaWG уже включены в приложение.$\r$\n$\r$\nПеред установкой закройте WireDesk и отключите активные туннели WireDesk. Для интерфейса нужен Microsoft Edge WebView2 Runtime.$\r$\n$\r$\nНажмите «Установить», чтобы продолжить."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "WireDesk установлен"
!define MUI_FINISHPAGE_TEXT "Откройте WireDesk через меню «Пуск». Нажмите «Импорт .conf», выберите профиль и проверьте настройки.$\r$\n$\r$\nДля запуска туннеля потребуются права администратора."
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Russian"
!macro checkTunnel
 SetRegView 64
 SetShellVarContext all
 ReadRegStr $0 HKLM "SYSTEM\CurrentControlSet\Services\WireGuardTunnel$$WDWG" "ImagePath"
 ReadRegStr $1 HKLM "SYSTEM\CurrentControlSet\Services\AmneziaWGTunnel$$WDAWG" "ImagePath"
 ${If} $0 != ""
 ${OrIf} $1 != ""
   MessageBox MB_ICONSTOP "Сначала отключите туннель WireDesk." /SD IDOK
   Abort
 ${EndIf}
!macroend
Function .onInit
 !insertmacro checkTunnel
FunctionEnd
Function un.onInit
 !insertmacro checkTunnel
FunctionEnd
Section
 SetOutPath "$INSTDIR"
 File "build\WireDesk.exe"
 File "THIRD_PARTY.txt"
 File "LICENSE"
 File "START.txt"
 WriteUninstaller "$INSTDIR\Uninstall.exe"
 CreateShortcut "$SMPROGRAMS\WireDesk.lnk" "$INSTDIR\WireDesk.exe"
 WriteRegStr HKLM "${REGKEY}" "DisplayName" "WireDesk 0.2 Alpha"
 WriteRegStr HKLM "${REGKEY}" "DisplayVersion" "0.2.0"
 WriteRegStr HKLM "${REGKEY}" "DisplayIcon" "$INSTDIR\WireDesk.exe"
 WriteRegStr HKLM "${REGKEY}" "InstallLocation" "$INSTDIR"
 WriteRegStr HKLM "${REGKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
 WriteRegDWORD HKLM "${REGKEY}" "NoModify" 1
 WriteRegDWORD HKLM "${REGKEY}" "NoRepair" 1
SectionEnd
Section "Uninstall"
 Delete "$INSTDIR\WireDesk.exe"
 IfFileExists "$INSTDIR\WireDesk.exe" 0 +3
 MessageBox MB_ICONSTOP "Закройте WireDesk и повторите удаление." /SD IDOK
 Abort
 Delete "$SMPROGRAMS\WireDesk.lnk"
 DeleteRegKey HKLM "${REGKEY}"
 Delete "$INSTDIR\THIRD_PARTY.txt"
 Delete "$INSTDIR\LICENSE"
 Delete "$INSTDIR\START.txt"
 Delete "$INSTDIR\Uninstall.exe"
 RMDir "$INSTDIR"
SectionEnd
