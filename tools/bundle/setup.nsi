; The .exe installer: only for this user, no administrator. Worlds, accounts and settings live in another folder and are never touched.
Unicode True
!include "MUI2.nsh"
!include "FileFunc.nsh"
!include "x64.nsh"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\IgorsBox"
Name "Igor's Box"
OutFile "${OUT}"
InstallDir "$LOCALAPPDATA\Programs\IgorsBox"
RequestExecutionLevel user
SetCompressor /SOLID lzma
BrandingText "Igor's Box ${VERSION}"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "Igor's Box"
VIAddVersionKey "FileDescription" "Igor's Box installer"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "GPL-3.0"
Var Update

!define MUI_ICON "${SRC}\app\igorsbox\assets\igorsbox.ico"
!define MUI_UNICON "${SRC}\app\igorsbox\assets\igorsbox.ico"
!define MUI_WELCOMEPAGE_TEXT "$(Welcome)"
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_FUNCTION OpenIt
!define MUI_FINISHPAGE_SHOWREADME
!define MUI_FINISHPAGE_SHOWREADME_TEXT "$(Desktop)"
!define MUI_FINISHPAGE_SHOWREADME_FUNCTION OnDesktop
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!insertmacro MUI_LANGUAGE "PortugueseBR"
LangString Welcome ${LANG_ENGLISH} "Minecraft, servers, datapacks and more in one place.$\r$\n$\r$\nEverything it needs comes along, and no administrator password is asked. If you already have Igor's Box, your worlds, accounts and settings stay as they are.$\r$\n$\r$\nClose Igor's Box before going on."
LangString Welcome ${LANG_PORTUGUESEBR} "Minecraft, servidores, datapacks e mais num lugar só.$\r$\n$\r$\nTudo o que ele precisa vem junto, e não pede senha de administrador. Se você já tem o Igor's Box, os seus mundos, contas e configurações ficam como estão.$\r$\n$\r$\nFeche o Igor's Box antes de continuar."
LangString Desktop ${LANG_ENGLISH} "Make a shortcut on the desktop"
LangString Desktop ${LANG_PORTUGUESEBR} "Criar um atalho na área de trabalho"
LangString IsOpen ${LANG_ENGLISH} "Igor's Box is still open. Close it and try again."
LangString IsOpen ${LANG_PORTUGUESEBR} "O Igor's Box ainda está aberto. Feche e tente de novo."
LangString Old ${LANG_ENGLISH} "Igor's Box needs Windows 10 or newer, 64-bit."
LangString Old ${LANG_PORTUGUESEBR} "O Igor's Box precisa do Windows 10 ou mais novo, de 64 bits."
LangString Kept ${LANG_ENGLISH} "Igor's Box was removed. Your worlds and settings were kept in $LOCALAPPDATA\IgorsBox. Delete that folder yourself only if you do not want them anymore."
LangString Kept ${LANG_PORTUGUESEBR} "O Igor's Box foi removido. Os seus mundos e configurações continuam em $LOCALAPPDATA\IgorsBox. Só apague essa pasta se não quiser mais nada disso."

Function .onInit
  StrCpy $INSTDIR "$LOCALAPPDATA\Programs\IgorsBox" ; the app looks for itself here, so /D= is not taken
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "$(Old)" /SD IDOK
    Abort
  ${EndIf}
  ${GetParameters} $0
  StrCpy $Update 0
  ClearErrors
  ${GetOptions} $0 "/UPDATE" $1
  ${IfNot} ${Errors}
    StrCpy $Update 1
  ${EndIf}
FunctionEnd

Function OpenIt
  SetOutPath "$INSTDIR\app"
  Exec '"$INSTDIR\python\pythonw.exe" -s -E "$INSTDIR\app\start.py"'
FunctionEnd

Function OnDesktop
  SetOutPath "$INSTDIR\app"
  CreateShortcut "$DESKTOP\Igor's Box.lnk" "$INSTDIR\python\pythonw.exe" '-s -E "$INSTDIR\app\start.py"' "$INSTDIR\igorsbox.ico"
FunctionEnd

; A folder in use cannot be renamed: that is how an open Igor's Box is noticed. It gets a minute to close.
!macro PutAway NAME
  ${If} ${FileExists} "$INSTDIR\${NAME}\*.*"
    RMDir /r "$INSTDIR\${NAME}.old"
    StrCpy $R0 0
    ${Do}
      ClearErrors
      Rename "$INSTDIR\${NAME}" "$INSTDIR\${NAME}.old"
      ${IfNot} ${Errors}
        ${ExitDo}
      ${EndIf}
      IntOp $R0 $R0 + 1
      StrCpy $R1 10
      ${If} $Update = 1
        StrCpy $R1 120
      ${EndIf}
      ${If} $R0 > $R1
        Call PutBack
        MessageBox MB_ICONEXCLAMATION "$(IsOpen)" /SD IDOK
        Abort "$(IsOpen)"
      ${EndIf}
      Sleep 500
    ${Loop}
  ${EndIf}
!macroend

!macro Restore NAME
  ${If} ${FileExists} "$INSTDIR\${NAME}.old\*.*"
  ${AndIfNot} ${FileExists} "$INSTDIR\${NAME}\*.*"
    Rename "$INSTDIR\${NAME}.old" "$INSTDIR\${NAME}"
  ${EndIf}
!macroend

Function PutBack
  !insertmacro Restore "python"
  !insertmacro Restore "venv"
  !insertmacro Restore "app"
  RMDir /r "$INSTDIR\new"
FunctionEnd

Section "Igor's Box"
  RMDir /r "$INSTDIR\new"
  SetOutPath "$INSTDIR\new"
  ClearErrors
  File /r "${SRC}\python"
  File /r "${SRC}\app"
  ${If} ${Errors}
    Call PutBack
    Abort
  ${EndIf}
  SetOutPath "$INSTDIR"
  !insertmacro PutAway "python"
  !insertmacro PutAway "venv" ; of the installation by script, which this one replaces
  !insertmacro PutAway "app"
  ClearErrors
  Rename "$INSTDIR\new\python" "$INSTDIR\python"
  Rename "$INSTDIR\new\app" "$INSTDIR\app"
  ${If} ${Errors}
    RMDir /r "$INSTDIR\python"
    RMDir /r "$INSTDIR\app"
    Call PutBack
    Abort
  ${EndIf}
  RMDir /r "$INSTDIR\new"
  RMDir /r "$INSTDIR\python.old"
  RMDir /r "$INSTDIR\venv.old"
  RMDir /r "$INSTDIR\app.old"
  Delete "$INSTDIR\install.ps1"
  Delete "$INSTDIR\update.ps1"
  Delete "$INSTDIR\update.bat"
  Delete "$INSTDIR\uninstall.ps1"
  Delete "$INSTDIR\uninstall.bat"
  Delete "$INSTDIR\requirements.txt"
  Delete "$INSTDIR\README.txt"
  CopyFiles /SILENT "$INSTDIR\app\igorsbox\assets\igorsbox.ico" "$INSTDIR\igorsbox.ico"
  FileOpen $0 "$INSTDIR\igorsbox-console.bat" w
  FileWrite $0 '@echo off$\r$\n"%~dp0python\python.exe" -s -E "%~dp0app\start.py"$\r$\npause$\r$\n'
  FileClose $0
  WriteUninstaller "$INSTDIR\uninstall.exe"
  SetOutPath "$INSTDIR\app"
  CreateShortcut "$SMPROGRAMS\Igor's Box.lnk" "$INSTDIR\python\pythonw.exe" '-s -E "$INSTDIR\app\start.py"' "$INSTDIR\igorsbox.ico"
  ${If} ${FileExists} "$DESKTOP\Igor's Box.lnk"
    Call OnDesktop
  ${EndIf}
  WriteRegStr HKCU "${KEY}" "DisplayName" "Igor's Box"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${KEY}" "Publisher" "Igor's Box"
  WriteRegStr HKCU "${KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\igorsbox.ico"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
  WriteRegStr HKCU "${KEY}" "QuietUninstallString" '"$INSTDIR\uninstall.exe" /S'
  WriteRegDWORD HKCU "${KEY}" "NoModify" 1
  WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
  WriteRegDWORD HKCU "${KEY}" "EstimatedSize" ${SIZE}
  ${If} $Update = 1
    Call OpenIt
  ${EndIf}
SectionEnd

Section "Uninstall"
  RMDir /r "$INSTDIR\python.old" ; left by an update that happened with it open
  RMDir /r "$INSTDIR\venv.old"
  RMDir /r "$INSTDIR\app.old"
  ClearErrors
  ${If} ${FileExists} "$INSTDIR\python\*.*"
    Rename "$INSTDIR\python" "$INSTDIR\python.old"
    ${If} ${Errors}
      MessageBox MB_ICONEXCLAMATION "$(IsOpen)" /SD IDOK
      Abort "$(IsOpen)"
    ${EndIf}
  ${EndIf}
  RMDir /r "$INSTDIR\python.old"
  RMDir /r "$INSTDIR\app"
  Delete "$INSTDIR\igorsbox.ico"
  Delete "$INSTDIR\igorsbox-console.bat"
  Delete "$INSTDIR\uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\Igor's Box.lnk"
  Delete "$DESKTOP\Igor's Box.lnk"
  DeleteRegKey HKCU "${KEY}"
  MessageBox MB_ICONINFORMATION "$(Kept)" /SD IDOK
SectionEnd
