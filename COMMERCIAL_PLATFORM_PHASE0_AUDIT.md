# Commercial Platform — Phase 0 Audit

Audit date: 2026-09-21 (Asia/Bangkok)

## Safety and Git baseline

- Repository: `C:\Users\CiyE\Desktop\random stuff\hpnet-vbdlis-aio-tool`
- Remote: `origin = https://github.com/0xciye/hpnet-vbdlis-aio-tool.git`
- Starting branch: `main`
- Working branch: `feature/license-update-platform`
- `LOCAL_COMMIT`: `d800e662fca07d8b7ebcc99def10399f5f3a7184`
- `REMOTE_COMMIT` (`origin/main`): `d800e662fca07d8b7ebcc99def10399f5f3a7184`
- Latest tag and release: `v1.3.14`
- Release target commit: `d800e662fca07d8b7ebcc99def10399f5f3a7184`
- Local tracked changes before this audit: none.
- Local untracked content before this audit: `.codex-qa/` only. It is preserved and is not part of the product source.
- `git fetch --all --tags --prune` completed successfully.
- Local and remote histories are identical at the audit point. No upstream merge is required.

Backup created before source modification:

`C:\Users\CiyE\Desktop\hpnet-vbdlis-aio-tool-backups\20260921-103256`

The backup contains:

- `repository-all-refs.bundle`: verified Git bundle containing all refs and history.
- `codex-qa.zip`: copy of the pre-existing untracked `.codex-qa/` artifacts.
- `git-config.backup`: repository Git configuration.

## Merge strategy

1. Keep `main` and the existing working tree unchanged.
2. Implement incrementally on `feature/license-update-platform`.
3. Do not reset, overwrite, or remove `.codex-qa/`.
4. Preserve working launcher/tool behavior and add narrow integration boundaries.
5. Add updater diagnostics before changing update installation behavior.
6. Add failure-mode tests before replacing the current installer.
7. Keep the license server/admin application separate from desktop binaries, sharing only versioned API contracts and public verification keys.
8. Merge to `main` only after each independently deployable phase passes its regression and failure-injection gates.

## Existing architecture

### Desktop application

- Language: Python 3.14 for official builds.
- UI framework: PySide6/Qt.
- Launcher entry point: `src/launcher.py`.
- Shared launcher presentation: `src/launcher_ui/`.
- Python tools run as windows inside the launcher process.
- Three HPNet browser-automation tools run as separate executables. Their implementation is PowerShell WinForms plus Node.js/Playwright.
- Packaging: PyInstaller one-directory bundle described by `src/HPNET_VBDLIS_Tools.spec`.
- Release package: ZIP containing `HPNET & VBDLIS Tools/`, the launcher executable, and `_internal/` resources.

### Build and release

- Local release command: `build_release.ps1`.
- CI release workflow: `.github/workflows/auto-release.yml` on pushes to `main`.
- The workflow runs tests, builds with Python 3.14, creates a ZIP and SHA-256 file, then publishes the package before GitHub marks the release latest.
- Current GitHub release `v1.3.14` contains:
  - `HPNet.VBDLIS.AIO.Tool.zip` (111,574,002 bytes)
  - `HPNet.VBDLIS.AIO.Tool.zip.sha256`
- Independently downloaded release SHA-256:
  `f85efe17be5cd3a8dd4b675b2c50721f758049a8fa85d7a0ebb5ae3b9859728d`
- The checksum matches, and packaged `build_info.json` identifies version `v1.3.14` and the audited commit.

### Persistent data

- Launcher preferences use Qt `QSettings` under the current Windows user profile.
- Python tool settings and logs are primarily stored under `%APPDATA%` through `src/tools/runtime_paths.py` or tool-specific application-data folders.
- HPNet tool state is migrated to `%LOCALAPPDATA%\HPNet VBDLIS AIO Tool` by the current updater.
- User-selected source/output documents live outside the application bundle.
- The release bundle itself is intended to contain immutable application binaries/resources.
- There is no local application database in the current product.

### Authentication, licensing, server and database

The current repository contains no product license system, organization/customer model, activation/seat logic, signed offline lease, admin login, license API, server application, PostgreSQL schema, or production migration system. Browser-session files used by the HPNet automation tools are unrelated to commercial product licensing.

## Current updater architecture

The current implementation is concentrated in `src/auto_update.py` and integrated by `src/launcher.py`.

1. The launcher starts two background requests after startup: one for the latest version label and one for the update details.
2. GitHub Releases is the only source.
3. The client reads `/releases/latest`, requires a ZIP plus a companion SHA-256 asset, and compares numeric `major.minor.patch` tuples.
4. The ZIP is downloaded to a newly-created system temporary directory.
5. An interrupted request can resume within the same download call by sending an HTTP `Range` header.
6. The package hash and ZIP paths are checked, then the package is extracted into that temporary directory.
7. The launcher writes and starts a randomly named hidden PowerShell installer in `%TEMP%`, then exits.
8. The PowerShell script waits for/terminates related processes, deletes the current application directory, moves the staged directory into place, and launches the new executable.

## Root causes and failure boundaries in the old updater

### Directly observed

- The only updater log is a single shared `%TEMP%\hpnet-vbdlis-update.log`. It mixes real customer-style runs and automated tests, grows indefinitely, and lacks per-run identity.
- Real local updates from `v1.3.9` through `v1.3.13` succeeded on this machine. This proves the happy path only; it does not prove other Windows environments are safe.
- Existing test logs contain repeated install failures, but those entries are generated by test fixtures with intentionally missing metadata and are not evidence of a customer failure.
- No customer-machine failure log containing network, permission, locked-file, disk, antivirus, or restart details is available in this repository or the local updater log.
- Therefore a single customer failure cause cannot yet be honestly declared from evidence. The current logging is itself the main reason those failures cannot be diagnosed remotely.

### Confirmed by source inspection

- **Destructive replacement order:** the installer removes the current application directory before it knows the staged directory can be moved successfully. A failure can leave no runnable installation.
- **No rollback:** there is no retained known-good version, transactional swap, or automatic restoration.
- **No post-update health check:** successful file movement is treated as successful update even when the new launcher cannot initialize.
- **No persistent transaction state:** power loss or process termination during installation cannot be resumed or deterministically recovered.
- **No update mutex:** two launcher instances can attempt to update concurrently.
- **Permission failures:** the launcher only probes parent-directory write access. It has no standard UAC elevation continuation, so installations under protected folders fail.
- **Aggressive process handling:** related processes are force-terminated after a fixed wait instead of first requesting graceful shutdown; locked files and owning processes are not reported to the user.
- **PowerShell/EDR exposure:** update installation depends on a randomly named, hidden PowerShell script using `ExecutionPolicy Bypass`. This is a common enterprise antivirus/EDR blocking boundary and is not code-signed.
- **Temporary storage is not durable:** every update uses a new `%TEMP%` directory, and errors delete the partial download. Resume does not survive launcher restart or cleanup software.
- **Unsafe resume validation:** range resume does not validate ETag, Last-Modified, If-Range, or the returned Content-Range before appending.
- **Timeout policy:** GitHub API checks use an 8-second timeout. Downloading uses a single socket timeout plus a fixed 20-minute overall limit, with no separate connect/read policy suitable for slow links.
- **Retry policy:** retry delays are short and not the requested bounded exponential schedule; many failure classes are retried identically.
- **No free-space preflight:** package, extracted copy, backup, and temporary overhead are not calculated before downloading/installing.
- **No signed manifest:** the ZIP and its checksum come from the same release location. SHA-256 detects corruption but does not authenticate a release if both artifacts are replaced.
- **No structured manifest:** release policy, channel, architecture, minimum supported versions, required runtime, mandatory status, size, and disk requirements are absent.
- **GitHub-only dependency:** there is no primary/fallback update-source abstraction, private update domain, or CDN path.
- **No proxy/TLS classification:** networking relies on runtime defaults and turns proxy, DNS, TLS, HTTP, timeout, and rate-limit failures into generic exceptions.
- **No cache policy:** manifest requests do not explicitly prevent stale intermediary caches.
- **No architecture/runtime validation:** a package cannot declare or enforce OS architecture and prerequisite runtimes.
- **No long-path policy:** Windows extended-length path handling and maximum path preflight are absent.
- **No repair mode:** missing/corrupted binaries cannot be verified and repaired without a normal newer-version release.
- **No support bundle:** the UI cannot package redacted version, OS, state, and updater logs.
- **No structured error codes:** users receive a generic warning/raw exception, with no copy-details or open-log action.
- **No update telemetry:** administrators cannot see device version, last attempt, failure code, or rollback status.
- **Redundant startup traffic:** the launcher starts two GitHub API requests for overlapping version/update data, increasing rate-limit exposure and allowing inconsistent responses.
- **Backup cleanup conflict:** startup removes legacy `.previous` folders rather than retaining a verified known-good version.
- **Installer artifacts accumulate:** temporary PowerShell scripts are not reliably removed.

### Environment-dependent risks to reproduce in tests

- Program Files/UAC and read-only directories.
- Locked executables/DLLs and WMI process-enumeration restrictions.
- Defender, SmartScreen, third-party antivirus, and enterprise EDR blocking hidden PowerShell.
- Corporate proxy/PAC/authenticated proxy, VPN, DNS, TLS trust, and GitHub blocking/rate limiting.
- Slow/interrupted network, stale partial download, malformed HTTP Range response, CDN cache, and package 404/5xx.
- Insufficient system/temp/install-volume disk space.
- Unicode Vietnamese paths, spaces, apostrophes, long paths, OneDrive folders, and network shares.
- Reboot/power loss during download, extraction, deletion, move, and first launch.
- Wrong architecture, missing runtime, and invalid package metadata.

## Baseline verification

Command:

`\.venv\Scripts\python.exe -X utf8 run_tests.py --basetemp <isolated temp directory>`

Result:

- 443 tests passed.
- 4 tests skipped.
- 108 subtests passed.
- Duration: 36.36 seconds.

## Incremental implementation order

1. Add per-run structured updater diagnostics, redaction, error codes, and support-bundle generation without changing installation behavior.
2. Add signed structured manifests, semantic version/channel policy, source fallback, durable/resumable downloads, retry/timeouts, and disk/package validation.
3. Replace the PowerShell self-update path with a separately versioned external bootstrapper/updater, persistent transaction state, single-instance lock, staged swap, health check, rollback, and repair.
4. Build the PostgreSQL-backed license API and migration foundation, then test transactional seat allocation and signed offline leases.
5. Integrate device identity, activation, lease verification/cache, offline grace, and license UI into the launcher.
6. Build the secured admin dashboard, audit trail, update release management, device/update status, export, roles, and renewal workflows.
7. Add Docker/VPS deployment, HTTPS proxy configuration, backup/restore automation, monitoring, secret handling, and operations documentation.
8. Run the complete Windows failure matrix and final license/update end-to-end scenario before any production claim.

