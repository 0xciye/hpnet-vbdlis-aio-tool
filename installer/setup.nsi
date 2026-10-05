Unicode true

!ifndef APP_VERSION
  !error "APP_VERSION is required"
!endif
!ifndef APP_VERSION_NUMERIC
  !error "APP_VERSION_NUMERIC is required"
!endif
!ifndef APP_SOURCE
  !error "APP_SOURCE is required"
!endif
!ifndef OUTPUT_FILE
  !error "OUTPUT_FILE is required"
!endif
!ifndef APP_ICON
  !error "APP_ICON is required"
!endif

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "WinVer.nsh"
!include "x64.nsh"

!define APP_NAME "HPNet VBDLIS AIO Tool"
!define APP_EXE "HPNET & VBDLIS Tools.exe"
!define APP_ID "{A33865AA-1B0D-4505-8B18-3E15CC97D1AC}"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APP_ID}"

Name "${APP_NAME} ${APP_VERSION}"
OutFile "${OUTPUT_FILE}"
InstallDir "$PROGRAMFILES64\${APP_NAME}"
InstallDirRegKey HKLM "${UNINSTALL_KEY}" "InstallLocation"
RequestExecutionLevel admin
SetCompressor /SOLID lzma
SetCompressorDictSize 64
BrandingText "HPNet"
Icon "${APP_ICON}"
UninstallIcon "${APP_ICON}"
XPStyle on
ManifestDPIAware true
ManifestDPIAwareness PerMonitorV2

VIProductVersion "${APP_VERSION_NUMERIC}"
VIAddVersionKey /LANG=1066 "ProductName" "${APP_NAME}"
VIAddVersionKey /LANG=1066 "CompanyName" "HPNet"
VIAddVersionKey /LANG=1066 "LegalCopyright" "Copyright 2026 HPNet"
VIAddVersionKey /LANG=1066 "FileDescription" "Bộ cài ${APP_NAME}"
VIAddVersionKey /LANG=1066 "FileVersion" "${APP_VERSION}"
VIAddVersionKey /LANG=1066 "ProductVersion" "${APP_VERSION}"

!define MUI_ABORTWARNING
!define MUI_ICON "${APP_ICON}"
!define MUI_UNICON "${APP_ICON}"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Vietnamese"

LangString DESC_Core ${LANG_VIETNAMESE} "Các tệp bắt buộc của phần mềm."
LangString DESC_Desktop ${LANG_VIETNAMESE} "Tạo biểu tượng ngoài màn hình Desktop."

Function .onInit
  SetRegView 64
  ${IfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP|MB_OK "Phần mềm chỉ hỗ trợ Windows 10/11 64-bit (AMD64)." /SD IDOK
    Abort
  ${EndIf}
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP|MB_OK "Phần mềm chỉ hỗ trợ Windows 10/11 64-bit (AMD64)." /SD IDOK
    Abort
  ${EndIf}

  ReadRegStr $0 HKLM "${UNINSTALL_KEY}" "UninstallString"
  ${If} $0 != ""
    ; A previous updater can leave the uninstall registry entry behind after
    ; the uninstaller itself has been removed. Treat that stale entry as an
    ; already-uninstalled version so a fresh setup can repair the installation.
    IfFileExists "$INSTDIR\Uninstall.exe" 0 stale_uninstall_entry
    DetailPrint "Đang gỡ phiên bản cũ trước khi nâng cấp..."
    ExecWait '$0 /S _?=$INSTDIR' $1
    ${If} $1 != 0
      MessageBox MB_ICONSTOP|MB_OK "Không thể gỡ phiên bản cũ (mã $1). Hãy đóng phần mềm rồi thử lại." /SD IDOK
      Abort
    ${EndIf}
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
    IfFileExists "$INSTDIR\*.*" 0 +3
      MessageBox MB_ICONSTOP|MB_OK "Một số tệp phiên bản cũ vẫn đang được sử dụng. Hãy đóng phần mềm rồi thử lại." /SD IDOK
      Abort
    Goto uninstall_entry_checked
stale_uninstall_entry:
    DetailPrint "Không tìm thấy trình gỡ phiên bản cũ; dọn mục đăng ký còn sót..."
    DeleteRegKey HKLM "${UNINSTALL_KEY}"
uninstall_entry_checked:
  ${EndIf}
FunctionEnd

Function un.onInit
  SetRegView 64
FunctionEnd

Section "Phần mềm HPNet VBDLIS" Core
  SectionIn RO
  SetShellVarContext all
  SetOutPath "$INSTDIR"
  SetOverwrite on
  File /r "${APP_SOURCE}\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateDirectory "$SMPROGRAMS\${APP_NAME}"
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0
  CreateShortcut "$SMPROGRAMS\${APP_NAME}\Gỡ cài đặt.lnk" "$INSTDIR\Uninstall.exe"

  WriteRegStr HKLM "${UNINSTALL_KEY}" "DisplayName" "${APP_NAME}"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "Publisher" "HPNet"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "URLInfoAbout" "https://license.ciyetools.me"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "HelpLink" "https://license.ciyetools.me/support"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\${APP_EXE}"
  WriteRegStr HKLM "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${UNINSTALL_KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKLM "${UNINSTALL_KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Section "Biểu tượng ngoài Desktop" Desktop
  SetShellVarContext all
  CreateShortcut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}" "" "$INSTDIR\${APP_EXE}" 0
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${Core} $(DESC_Core)
  !insertmacro MUI_DESCRIPTION_TEXT ${Desktop} $(DESC_Desktop)
!insertmacro MUI_FUNCTION_DESCRIPTION_END

Section "Uninstall"
  SetShellVarContext all
  Delete "$DESKTOP\${APP_NAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APP_NAME}"
  DeleteRegKey HKLM "${UNINSTALL_KEY}"
  RMDir /r "$INSTDIR"
  ; Dữ liệu, cấu hình và license trong AppData được giữ nguyên.
SectionEnd
