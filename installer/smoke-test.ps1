param(
    [string]$MakensisPath,
    [switch]$BuildOnly
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$work = Join-Path $root '.codex-qa\installer-smoke'
$installDir = Join-Path $work 'Cài đặt thử nghiệm'
$productFolder = 'HPNET & VBDLIS Tools'
$uninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{A33865AA-1B0D-4505-8B18-3E15CC97D1AC}'

$registry = [Microsoft.Win32.RegistryKey]::OpenBaseKey(
    [Microsoft.Win32.RegistryHive]::LocalMachine,
    [Microsoft.Win32.RegistryView]::Registry64
)
try {
    if ($registry.OpenSubKey($uninstallKey)) {
        throw 'Máy này đã có HPNet VBDLIS AIO Tool; smoke test từ chối đụng vào bản cài thật.'
    }
} finally {
    $registry.Dispose()
}

if (Test-Path -LiteralPath $work) { [IO.Directory]::Delete($work, $true) }
[IO.Directory]::CreateDirectory($work) | Out-Null

function New-Fixture([string]$Version) {
    $folder = Join-Path $work "fixture-$Version\$productFolder"
    $internal = Join-Path $folder '_internal'
    [IO.Directory]::CreateDirectory($internal) | Out-Null
    Copy-Item -LiteralPath "$env:WINDIR\System32\where.exe" -Destination (Join-Path $folder 'HPNET & VBDLIS Tools.exe')
    Copy-Item -LiteralPath "$env:WINDIR\System32\where.exe" -Destination (Join-Path $internal 'HPNet Updater.exe')
    @{ version = $Version } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $internal 'build_info.json') -Encoding utf8
    '{}' | Set-Content -LiteralPath (Join-Path $internal 'license_config.json') -Encoding ascii
    '{}' | Set-Content -LiteralPath (Join-Path $internal 'update_config.json') -Encoding ascii
    $Version | Set-Content -LiteralPath (Join-Path $folder 'fixture-version.txt') -Encoding ascii
    return $folder
}

if (-not $BuildOnly) {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw 'Installer smoke test cần chạy từ PowerShell đã được nâng quyền Administrator.'
    }
}

$versions = @('9.9.0-ci.1', '9.9.0-ci.2')
$releaseDirs = $versions | ForEach-Object { Join-Path $root "release\$_" }
foreach ($releaseDir in $releaseDirs) {
    if (Test-Path -LiteralPath $releaseDir) { [IO.Directory]::Delete($releaseDir, $true) }
}
$installers = @()
foreach ($version in $versions) {
    $fixture = New-Fixture $version
    & (Join-Path $PSScriptRoot 'build-installer.ps1') -Version $version -AppFolder $fixture -MakensisPath $MakensisPath | Out-Null
    $installers += Join-Path $root "release\$version\HPNet-VBDLIS-AIO-Tool-Setup-$version-x64.exe"
}
if ($BuildOnly) {
    Write-Host 'INSTALLER_SMOKE_BUILD_PASS'
    exit 0
}

$sentinel = Join-Path $env:LOCALAPPDATA "HPNet VBDLIS AIO Tool\installer-smoke-$([guid]::NewGuid()).txt"
[IO.Directory]::CreateDirectory((Split-Path -Parent $sentinel)) | Out-Null
'preserve' | Set-Content -LiteralPath $sentinel -Encoding ascii
function Invoke-Installer([string]$Path, [string[]]$Arguments, [string]$Label) {
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = $Path
    $start.UseShellExecute = $false
    foreach ($argument in $Arguments) { $null = $start.ArgumentList.Add($argument) }
    $process = [Diagnostics.Process]::Start($start)
    if (-not $process.WaitForExit(120000)) {
        $process.Kill($true)
        throw "$Label quá 120 giây và đã được dừng."
    }
    if ($process.ExitCode -ne 0) { throw "$Label thất bại: $($process.ExitCode)" }
}
try {
    Invoke-Installer $installers[0] @('/S', "/D=$installDir") 'Cài mới'
    'obsolete' | Set-Content -LiteralPath (Join-Path $installDir 'obsolete.bin') -Encoding ascii

    Invoke-Installer $installers[1] @('/S', "/D=$installDir") 'Nâng cấp'
    if (Test-Path -LiteralPath (Join-Path $installDir 'obsolete.bin')) { throw 'Nâng cấp còn sót file phiên bản cũ.' }
    if ((Get-Content -Raw -LiteralPath (Join-Path $installDir 'fixture-version.txt')).Trim() -ne $versions[1]) {
        throw 'Nâng cấp không cài đúng phiên bản mới.'
    }

    $uninstaller = Join-Path $installDir 'Uninstall.exe'
    Invoke-Installer $uninstaller @('/S') 'Gỡ cài đặt'
    if (Test-Path -LiteralPath $installDir) { throw 'Gỡ cài đặt còn sót thư mục chương trình.' }
    if (-not (Test-Path -LiteralPath $sentinel)) { throw 'Gỡ cài đặt đã xóa dữ liệu AppData.' }
    Write-Host 'INSTALLER_SMOKE_PASS'
} finally {
    if (Test-Path -LiteralPath $sentinel) { Remove-Item -LiteralPath $sentinel -Force }
    foreach ($releaseDir in $releaseDirs) {
        if (Test-Path -LiteralPath $releaseDir) { [IO.Directory]::Delete($releaseDir, $true) }
    }
}
