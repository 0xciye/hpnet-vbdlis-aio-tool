param(
    [string]$Version,
    [string]$AppFolder,
    [string]$MakensisPath
)

$ErrorActionPreference = 'Stop'
$installerRoot = $PSScriptRoot
$projectRoot = Split-Path -Parent $installerRoot
$productFolder = 'HPNET & VBDLIS Tools'
$productExe = 'HPNET & VBDLIS Tools.exe'
$safeBuildRoot = [IO.Path]::GetFullPath((Join-Path $projectRoot 'build')).TrimEnd('\')

if (-not $AppFolder) {
    if (-not $Version) { throw 'Cần truyền -Version hoặc -AppFolder.' }
    $AppFolder = Join-Path (Join-Path (Join-Path $projectRoot 'release') $Version) $productFolder
}
if (-not (Test-Path -LiteralPath $AppFolder -PathType Container)) {
    throw "Không tìm thấy bản ứng dụng đã đóng gói: $AppFolder"
}
$AppFolder = (Resolve-Path -LiteralPath $AppFolder).Path
$required = @(
    (Join-Path $AppFolder $productExe),
    (Join-Path $AppFolder '_internal'),
    (Join-Path $AppFolder '_internal\HPNet Updater.exe'),
    (Join-Path $AppFolder '_internal\build_info.json'),
    (Join-Path $AppFolder '_internal\license_config.json'),
    (Join-Path $AppFolder '_internal\update_config.json')
)
foreach ($path in $required) {
    if (-not (Test-Path -LiteralPath $path)) { throw "Bản ứng dụng thiếu thành phần bắt buộc: $path" }
}

$buildInfo = Get-Content -Raw -LiteralPath (Join-Path $AppFolder '_internal\build_info.json') | ConvertFrom-Json
if (-not $Version) { $Version = [string]$buildInfo.version }
$buildInfoVersion = ([string]$buildInfo.version).TrimStart('v', 'V')
$requestedVersion = ([string]$Version).TrimStart('v', 'V')
if ($buildInfoVersion -ne $requestedVersion) {
    throw "Phiên bản build_info.json '$($buildInfo.version)' không khớp '$Version'."
}
$Version = $requestedVersion
if ($Version -notmatch '^(\d+)\.(\d+)\.(\d+)(?:-[0-9A-Za-z.-]+)?$') {
    throw 'Version phải theo SemVer, ví dụ 1.4.0 hoặc 1.4.0-preview.1.'
}
$numericVersion = "$($Matches[1]).$($Matches[2]).$($Matches[3]).0"

if (-not $MakensisPath) {
    $candidates = @(
        (Join-Path $projectRoot '.codex-qa\nsis-3.12\nsis-3.12\Bin\makensis.exe'),
        (Join-Path $env:ProgramFiles 'NSIS\makensis.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'NSIS\makensis.exe')
    )
    $MakensisPath = $candidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
        Select-Object -First 1
}
if (-not $MakensisPath -or -not (Test-Path -LiteralPath $MakensisPath -PathType Leaf)) {
    throw 'Không tìm thấy makensis.exe. Cài NSIS 3 hoặc truyền -MakensisPath.'
}

$safeVersion = $Version -replace '[^0-9A-Za-z.-]', '-'
$working = [IO.Path]::GetFullPath((Join-Path $safeBuildRoot "installer-$safeVersion"))
if (-not $working.StartsWith($safeBuildRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
    throw "Thư mục build installer không an toàn: $working"
}
if (Test-Path -LiteralPath $working) { [IO.Directory]::Delete($working, $true) }
[IO.Directory]::CreateDirectory($working) | Out-Null

$releaseRoot = Join-Path (Join-Path $projectRoot 'release') $Version
[IO.Directory]::CreateDirectory($releaseRoot) | Out-Null
$baseName = "HPNet-VBDLIS-AIO-Tool-Setup-$Version-x64"
$icon = Join-Path $projectRoot 'src\tools\vbdlis_excel_builder\resources\app_icon.ico'
$script = Join-Path $installerRoot 'setup.nsi'
$compiled = Join-Path $working "$baseName.exe"
$arguments = @(
    "/DAPP_VERSION=$Version",
    "/DAPP_VERSION_NUMERIC=$numericVersion",
    "/DAPP_SOURCE=$AppFolder",
    "/DOUTPUT_FILE=$compiled",
    "/DAPP_ICON=$icon",
    '/V4',
    $script
)
& $MakensisPath @arguments
if ($LASTEXITCODE -ne 0) { throw "NSIS build thất bại với mã $LASTEXITCODE." }

if (-not (Test-Path -LiteralPath $compiled -PathType Leaf)) {
    throw "NSIS không tạo bộ cài dự kiến: $compiled"
}
$destination = Join-Path $releaseRoot "$baseName.exe"
if (Test-Path -LiteralPath $destination) {
    throw "Bộ cài đã tồn tại; không ghi đè bản phát hành: $destination"
}
[IO.File]::Move($compiled, $destination)

$releaseFiles = Get-ChildItem -LiteralPath $releaseRoot -File |
    Where-Object { $_.Extension -in '.exe', '.zip' } | Sort-Object Name
$checksumLines = foreach ($file in $releaseFiles) {
    $hash = (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  $($file.Name)"
}
$checksumPath = Join-Path $releaseRoot 'SHA256SUMS.txt'
[IO.File]::WriteAllLines($checksumPath, $checksumLines, [Text.Encoding]::ASCII)
$installerHash = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash
$signature = Get-AuthenticodeSignature -LiteralPath $destination

Write-Host "INSTALLER_BUILD_PASS: $destination"
Write-Host "INSTALLER_SHA256: $installerHash"
Write-Host "INSTALLER_SIGNATURE: $($signature.Status)"
Write-Host "CHECKSUMS: $checksumPath"
