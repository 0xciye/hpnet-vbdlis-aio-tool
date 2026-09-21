from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_installer_targets_program_files_and_the_real_launcher():
    script = (ROOT / "installer/setup.nsi").read_text(encoding="utf-8")
    assert r'InstallDir "$PROGRAMFILES64\${APP_NAME}"' in script
    assert r'CreateShortcut "$DESKTOP\${APP_NAME}.lnk" "$INSTDIR\${APP_EXE}"' in script
    assert "RequestExecutionLevel admin" in script
    assert "${AtLeastWin10}" in script
    assert "${RunningX64}" in script
    assert "_internal" not in script.split("CreateShortcut", 1)[1]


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


def test_installer_support_links_use_the_live_https_origin():
    script = (ROOT / "installer/setup.nsi").read_text(encoding="utf-8")
    assert '"URLInfoAbout" "https://license.ciyetools.me"' in script
    assert '"HelpLink" "https://license.ciyetools.me/support"' in script
    assert '"https://ciyetools.me' not in script
