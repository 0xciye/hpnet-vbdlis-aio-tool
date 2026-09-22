# Signed Windows update releases

Production clients consume a signed JSON manifest from the VPS. The GitHub repository is private: CI builds the installer/ZIP on every commit to `main`, uploads private workflow/release artifacts for the owner, then uploads the verified binaries and manifest to the VPS control plane. Customers never need GitHub access or a GitHub token.

Keep `UPDATE_SIGNING_PRIVATE_KEY_B64` and `RELEASE_PUBLISH_TOKEN` only in the release environment. The launcher contains only the Ed25519 public key. The `/api/v1/updates/releases/upload` endpoint stores both binaries first and publishes the VPS release only after size/SHA-256 validation.

The workflow verifies every generated manifest against the public key bundled in
`src/update_config.json` before uploading any release asset. A private-key rotation must therefore
update the launcher public key and the VPS signing key in a coordinated release; never bypass this
gate or disable signature verification.

Authenticode is optional because the current deployment has no commercial code-signing certificate. With no certificate, CI publishes an unsigned application and Windows SmartScreen may warn on machines that have not established reputation; manifest Ed25519 and package SHA-256 still protect update authenticity and integrity. If a certificate is purchased later, set `AUTHENTICODE_PFX_B64`, `AUTHENTICODE_PFX_PASSWORD`, and repository variable `REQUIRE_AUTHENTICODE=true`. The build will then sign and verify the launcher, external updater, and three HPNet helper executables before packaging. A local certificate-store environment may instead use `AUTHENTICODE_CERT_THUMBPRINT`.

## Compatibility fields

- `architecture`: `win-x64` or `win-arm64`.
- `minimum_os`: `Windows 10`, `Windows 11`, an optional build such as `Windows 10 build 19045`, or a numeric value such as `Windows 10.0.19045`.
- `required_runtime`: optional semicolon/comma-separated tokens: `webview2`, `vcredist-x64`, `vcredist-arm64`, or `dotnet-desktop>=8.0`.
- `required_disk_space`: total staging requirement calculated by the signing tool.

The launcher rejects a signed package before download when the architecture, Windows version, or declared runtime does not match. It checks free space on the durable download/staging volume before download, then calculates the staged application size and checks the installation volume again. The external bootstrapper repeats the installation-volume check immediately before copying files.

The **Sửa chữa** action deliberately accepts the same signed version as the installed version, downloads or reuses its verified package, stages it, and hands it to the same external bootstrapper. It never falls back to an unsigned package and does not delete `%APPDATA%`/`%LOCALAPPDATA%` user settings, license cache, logs, or generated documents.

## Release gate

Run the repository test suite with the project virtual environment and importlib collection mode:

```powershell
$env:PYTHONPATH = 'src'
.\.venv\Scripts\python.exe -m pytest -q --import-mode=importlib
```

Before publishing, run a non-destructive packaged dry run with a unique ID:

```powershell
.\build_release.ps1 -ReleaseId validation-YYYYMMDD-HHMMSS -SkipDesktopCopy -ValidationOnly
```

This leaves the verified package under `release/<ID>/` for inspection and does not replace the stable ZIP, copy to Desktop, or recycle older build/release artifacts.

Run the packaged update transaction against that folder before release:

```powershell
.\.venv\Scripts\python.exe tools\run_updater_e2e.py `
  --folder 'release\<ID>\HPNET & VBDLIS Tools'
```

The harness installs through the production transaction code, launches the frozen application health check, then removes one required resource from an isolated staged copy and proves the previous version is restored with transaction state `ROLLED_BACK`. All destructive work stays inside a uniquely created temporary directory.

After publishing a preview to the `internal` channel, validate the real HTTPS path without
changing the stable customer channel:

```powershell
.\.venv\Scripts\python.exe tools\run_network_update_e2e.py
```

This verifies the production Ed25519 manifest, downloads the package from the VPS, checks
SHA-256, extracts to an isolated staging directory, and then repeats the packaged install,
health-check rollback, locked-file diagnosis, and frozen-bootstrapper checks.

Create production releases through `.github/workflows/auto-release.yml`; do not upload a hand-edited manifest. The customer build now enables license validation and signed stable updates; keep the server kill switch off until a mandatory security or compatibility update is actually required.
