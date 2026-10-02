from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_windows_powershell_scripts_with_unicode_have_utf8_bom():
    scripts = list(ROOT.rglob("*.ps1"))
    affected = []
    for script in scripts:
        payload = script.read_bytes()
        if any(byte >= 0x80 for byte in payload) and not payload.startswith(b"\xef\xbb\xbf"):
            affected.append(str(script.relative_to(ROOT)))
    assert affected == [], f"Windows PowerShell 5.1 cannot safely decode: {affected}"


def test_installer_targets_program_files_and_the_real_launcher():
    script = (ROOT / "installer/setup.nsi").read_text(encoding="utf-8")
    assert r'InstallDir "$PROGRAMFILES64\${APP_NAME}"' in script
    assert r'CreateShortcut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"' in script
    assert "RequestExecutionLevel admin" in script
    assert "${AtLeastWin10}" in script
    assert "${RunningX64}" in script
    assert "_internal" not in script.split("CreateShortcut", 1)[1]
    assert "MUI_FINISHPAGE_RUN" not in script

    inno = (ROOT / "installer/setup.iss").read_text(encoding="utf-8")
    assert "postinstall skipifsilent runasoriginaluser" in inno


def test_installer_build_validates_inputs_and_generates_sha256():
    build = (ROOT / "installer/build-installer.ps1").read_text(encoding="utf-8")
    for required in ("HPNet Updater.exe", "build_info.json", "license_config.json",
                     "update_config.json"):
        assert required in build
    assert "Get-FileHash" in build and "SHA256SUMS.txt" in build
    assert "makensis.exe" in build and "không ghi đè bản phát hành" in build


def test_uninstall_does_not_delete_per_user_data():
    script = (ROOT / "installer/setup.nsi").read_text(encoding="utf-8")
    assert "$LOCALAPPDATA" not in script and "$APPDATA" not in script
    assert "Dữ liệu, cấu hình và license trong AppData được giữ nguyên" in script


def test_upgrade_uninstalls_old_version_and_refuses_locked_leftovers():
    script = (ROOT / "installer/setup.nsi").read_text(encoding="utf-8")
    assert 'ReadRegStr $0 HKLM "${UNINSTALL_KEY}" "UninstallString"' in script
    assert "ExecWait '$0 /S _?=$INSTDIR' $1" in script
    assert "/SD IDOK" in script
    assert 'IfFileExists "$INSTDIR\\*.*"' in script
    assert "Function un.onInit" in script


def test_installer_smoke_workflow_covers_upgrade_and_appdata_preservation():
    smoke = (ROOT / "installer/smoke-test.ps1").read_text(encoding="utf-8")
    workflow = (ROOT / ".github/workflows/installer-smoke.yml").read_text(encoding="utf-8")
    assert "obsolete.bin" in smoke and "fixture-version.txt" in smoke
    assert "LOCALAPPDATA" in smoke and "INSTALLER_SMOKE_PASS" in smoke
    assert "Máy này đã có HPNet" in smoke
    assert "CommonDesktopDirectory" in smoke and "CommonPrograms" in smoke
    assert "InstallLocation" in smoke and "DisplayVersion" in smoke
    assert "Program Files" in smoke and "Installed Apps" in smoke
    assert ".\\installer\\smoke-test.ps1" in workflow
    assert "timeout-minutes: 10" in workflow


def test_installer_support_links_use_the_live_https_origin():
    script = (ROOT / "installer/setup.nsi").read_text(encoding="utf-8")
    assert '"URLInfoAbout" "https://license.ciyetools.me"' in script
    assert '"HelpLink" "https://license.ciyetools.me/support"' in script
    assert '"https://ciyetools.me' not in script
