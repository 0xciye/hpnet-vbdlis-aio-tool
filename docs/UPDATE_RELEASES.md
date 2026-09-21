# Signed Windows update releases

Production clients consume a signed JSON manifest. The GitHub workflow builds and tests the package, uploads the ZIP and checksum first, verifies their availability, uploads `update-manifest.json` last, and then synchronizes the signed metadata to the VPS control plane.

Keep `UPDATE_SIGNING_PRIVATE_KEY_B64` and `RELEASE_PUBLISH_TOKEN` only in the release environment. The launcher contains only the Ed25519 public key. Never publish the manifest before its package is available.

Production CI also requires `AUTHENTICODE_PFX_B64` and `AUTHENTICODE_PFX_PASSWORD`. The build signs and verifies the launcher, external updater, and three HPNet helper executables before smoke testing or packaging. The OpenJS `node.exe` keeps its vendor signature. A missing or invalid code-signing certificate stops the workflow before any GitHub Release is created. A local certificate-store signing environment may use `AUTHENTICODE_CERT_THUMBPRINT` instead.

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

Create production releases through `.github/workflows/auto-release.yml`; do not upload a hand-edited manifest. Keep client licensing and update configuration disabled until rollout licenses, support procedures, and the signed production package are ready.
