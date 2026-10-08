from pathlib import Path


def test_successful_build_replaces_old_staging_and_copies_default_zip_to_desktop():
    script = (Path(__file__).parents[1] / "build_release.ps1").read_text(encoding="utf-8-sig")
    assert "$productName = 'HPNet VBDLIS AIO Tool'" in script
    assert "[switch]$SkipDesktopCopy" in script
    assert "[switch]$ValidationOnly" in script
    assert "[switch]$RequireAuthenticode" in script
    assert "$env:SUITE_BUILD_INFO = $buildInfo" in script
    assert script.index("sync_notice_template.py") < script.index("run_tests.py")
    assert "[Environment]::GetFolderPath('Desktop')" in script
    assert "DESKTOP_COPY_PASS" in script
    assert "CHECKSUM_PASS" in script and "DESKTOP_CHECKSUM_PASS" in script
    assert '[IO.File]::WriteAllText($publicChecksum' in script
    assert '[Text.Encoding]::ASCII' in script
    assert "Get-ChildItem -LiteralPath $buildBase -Directory" in script
    assert "Get-ChildItem -LiteralPath $releaseBase -Directory" in script
    assert script.index("ZIP verification failed") < script.index("A successful release supersedes")
    assert script.index("if ($ValidationOnly)") < script.index("A successful release supersedes")
    assert "VALIDATION_RELEASE_PASS" in script and "VALIDATION_CHECKSUM_PASS" in script
    assert "sign_windows_binaries.ps1" in script


def test_packaged_launcher_contains_build_metadata_and_updater():
    root = Path(__file__).parents[1]
    spec = (root / "src/HPNET_VBDLIS_Tools.spec").read_text(encoding="utf-8")
    workflow = (root / ".github/workflows/auto-release.yml").read_text(encoding="utf-8")
    build_script = (root / "build_release.ps1").read_text(encoding="utf-8-sig")
    assert "'auto_update'" in spec and "SUITE_BUILD_INFO" in spec
    assert "tools/registration_builder/template" in spec
    assert "'launcher_ui/assets'" in spec
    for name in ("check", "chevron_down", "chevron_up"):
        for suffix in ("", "_dark"):
            assert (root / f"src/launcher_ui/assets/{name}{suffix}.svg").is_file()
    assert (root / "src/tools/registration_builder/template/Mau_so_21.docx").is_file()
    assert "workflow_dispatch:" in workflow
    assert "  push:" in workflow and "branches: [main]" in workflow
    assert "tags:" not in workflow  # Publishing a release tag must not start a second build.
    assert "contents: write" in workflow
    assert "HPNet.VBDLIS.AIO.Tool.zip.sha256" in workflow
    assert "UPDATE_SIGNING_PRIVATE_KEY_B64" in workflow
    assert "AUTHENTICODE_PFX_B64" in workflow and "AUTHENTICODE_PFX_PASSWORD" in workflow
    assert "vars.REQUIRE_AUTHENTICODE" in workflow
    assert "-RequireAuthenticode:$requireSigning" in workflow
    assert "sign_update_manifest.py" in workflow
    assert "Verify release key matches bundled launcher key" in workflow
    assert "UpdateManifest.from_dict(manifest).verify(public_key)" in workflow
    assert workflow.index("Verify release key matches bundled launcher key") < workflow.index("Publish package before manifest")
    assert workflow.index("Publish package before manifest") < workflow.index("gh release upload")
    assert workflow.index("gh release upload") < workflow.index("--draft=false --latest")
    assert "update-manifest.json" in workflow
    assert "RELEASE_PUBLISH_TOKEN" in workflow
    assert "GH_TOKEN: ${{ github.token }}" in workflow
    assert "/api/v1/updates/releases/upload" in workflow
    assert "^v\\d+\\.\\d+\\.\\d+$" in workflow
    assert "$releaseFloor = 'v3.0.0'" in workflow
    assert "gh release delete" not in workflow
    assert "fetch-depth: 0" in workflow and "--notes-file" in workflow
    assert "auto-$env:GITHUB_RUN_NUMBER" not in workflow
    updater = (root / "src/auto_update.py").read_text(encoding="utf-8")
    assert 'REMOTE_ASSET_NAME = "HPNet.VBDLIS.AIO.Tool.zip"' in updater
    assert "HPNet Updater.exe" in build_script
    assert (root / "src/HPNet_Updater.spec").is_file()
    signer = (root / "tools/sign_windows_binaries.ps1").read_text(encoding="utf-8-sig")
    assert "signtool.exe" in signer and "AUTHENTICODE_PASS" in signer
    assert "HPNet Updater.exe" in signer and "node.exe" not in signer
    assert "external_bootstrapper_started" in updater
