param(
    [switch]$SkipTests,
    [switch]$CopyPortableToDesktop
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$releaseVersion = (Get-Content -LiteralPath (Join-Path $Root 'package.json') -Raw | ConvertFrom-Json).version

function Remove-BuildDirectory([string]$Target) {
    $resolvedTarget = [IO.Path]::GetFullPath($Target)
    $resolvedRoot = [IO.Path]::GetFullPath($Root).TrimEnd('\', '/') + [IO.Path]::DirectorySeparatorChar
    if (!$resolvedTarget.StartsWith($resolvedRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to remove a build directory outside the workspace: $resolvedTarget"
    }
    if (Test-Path -LiteralPath $resolvedTarget) {
        if ((Get-Item -LiteralPath $resolvedTarget -Force).LinkType) { throw "Refusing to remove a linked build directory: $resolvedTarget" }
        Remove-Item -LiteralPath $resolvedTarget -Recurse -Force
    }
}

if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) {
    $env:PATH = "$env:USERPROFILE\.cargo\bin;$env:PATH"
}

Write-Host "==> 1. Staging portable Node.js runtime + trimmed playwright-core" -ForegroundColor Cyan
$nodeExe = (Get-Command node.exe -ErrorAction Stop).Source
$resBin = Join-Path $Root "src-tauri\resources\bin"
$resWorker = Join-Path $Root "src-tauri\resources\worker"
New-Item -ItemType Directory -Force -Path $resBin, $resWorker | Out-Null
Copy-Item -LiteralPath $nodeExe -Destination (Join-Path $resBin "node.exe") -Force

Write-Host "==> 2. Building hpnet-worker sidecar" -ForegroundColor Cyan
Push-Location (Join-Path $Root "hpnet-worker")
try {
    & node "node_modules\typescript\bin\tsc" --noEmit
    if ($LASTEXITCODE -ne 0) { throw "hpnet-worker tsc failed" }
    if (-not $SkipTests) {
        & node "node_modules\vitest\vitest.mjs" run
        if ($LASTEXITCODE -ne 0) { throw "hpnet-worker tests failed" }
    }
    & node "build.mjs"
    if ($LASTEXITCODE -ne 0) { throw "hpnet-worker build failed" }
    Copy-Item -LiteralPath "dist\hpnet-worker.cjs" -Destination (Join-Path $resWorker "hpnet-worker.cjs") -Force

    $pwSrc = Join-Path (Get-Location) "node_modules\playwright-core"
    $pwDst = Join-Path $resWorker "node_modules\playwright-core"
    Remove-BuildDirectory $pwDst
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $pwDst) | Out-Null
    Copy-Item -Recurse -Force $pwSrc $pwDst
    foreach ($trim in @("lib\vite", "types", "lib\tools\skills", "lib\tools\dashboard")) {
        $p = Join-Path $pwDst $trim
        Remove-BuildDirectory $p
    }
} finally {
    Pop-Location
}

Write-Host "==> 3. Running frontend typecheck, tests, and Vite build" -ForegroundColor Cyan
& node "node_modules\typescript\bin\tsc" --noEmit
if ($LASTEXITCODE -ne 0) { throw "Frontend tsc failed" }
if (-not $SkipTests) {
    & node "node_modules\vitest\vitest.mjs" run
    if ($LASTEXITCODE -ne 0) { throw "Frontend vitest failed" }
}
& node "node_modules\vite\bin\vite.js" build
if ($LASTEXITCODE -ne 0) { throw "Vite build failed" }

if (-not $SkipTests) {
    Write-Host "==> 4. Running Rust cargo test" -ForegroundColor Cyan
    Push-Location (Join-Path $Root "src-tauri")
    try {
        & cargo test
        if ($LASTEXITCODE -ne 0) { throw "Rust cargo test failed" }
    } finally {
        Pop-Location
    }
}

Write-Host "==> 5. Building Tauri v2 production binary + NSIS installer" -ForegroundColor Cyan
& node "node_modules\@tauri-apps\cli\tauri.js" build
if ($LASTEXITCODE -ne 0) { throw "Tauri build failed" }

Write-Host "==> 6. Packaging Portable ZIP and SHA256SUMS.txt" -ForegroundColor Cyan
$releaseDir = Join-Path $Root "release"
New-Item -ItemType Directory -Force -Path $releaseDir | Out-Null
$nsisExe = Get-ChildItem -Path (Join-Path $Root "src-tauri\target\release\bundle\nsis") -Filter "*-setup.exe" | Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $nsisExe) { throw "NSIS setup executable not found" }
$destSetup = Join-Path $releaseDir $nsisExe.Name
Copy-Item -LiteralPath $nsisExe.FullName -Destination $destSetup -Force

$portableStage = Join-Path $releaseDir "portable_stage"
Remove-BuildDirectory $portableStage
$appStage = Join-Path $portableStage "HPNET-VBDLIS-Suite-v$releaseVersion"
New-Item -ItemType Directory -Force -Path $appStage | Out-Null
Copy-Item -LiteralPath (Join-Path $Root "src-tauri\target\release\hpnet-vbdlis-suite.exe") -Destination $appStage -Force
Copy-Item -Recurse -Force (Join-Path $Root "src-tauri\resources") (Join-Path $appStage "resources")
$portableZip = Join-Path $releaseDir "HPNET-VBDLIS-Suite-v$releaseVersion-Portable.zip"
if (Test-Path $portableZip) { Remove-Item -Force $portableZip }
Compress-Archive -Path (Join-Path $appStage "*") -DestinationPath $portableZip -CompressionLevel Optimal

$sumLines = @(
    "$((Get-FileHash -LiteralPath $destSetup -Algorithm SHA256).Hash)  $($nsisExe.Name)",
    "$((Get-FileHash -LiteralPath $portableZip -Algorithm SHA256).Hash)  $(Split-Path -Leaf $portableZip)"
)
$sumLines | Set-Content -LiteralPath (Join-Path $releaseDir "SHA256SUMS.txt") -Encoding ascii

if ($CopyPortableToDesktop) {
    $desktopDir = Join-Path ([Environment]::GetFolderPath("Desktop")) "HPNET VBDLIS Suite v$releaseVersion Portable"
    if (Test-Path -LiteralPath $desktopDir) { $desktopDir += "_$(Get-Date -Format 'yyyyMMdd_HHmmss')" }
    Copy-Item -Recurse -Force $appStage $desktopDir
    Write-Host "Updated Desktop portable copy: $desktopDir" -ForegroundColor Green
}

Remove-BuildDirectory $portableStage
Write-Host "==> Build complete! Artifacts in $releaseDir" -ForegroundColor Green
Get-Content (Join-Path $releaseDir "SHA256SUMS.txt")
