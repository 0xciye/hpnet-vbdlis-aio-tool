param(
    [Parameter(Mandatory=$true)][string]$AppFolder,
    [switch]$Require
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath $AppFolder).Path
$relativeTargets = @(
    'HPNET & VBDLIS Tools.exe',
    '_internal\HPNet Updater.exe',
    '_internal\nodes_tools\Downloader\HPNet PDF Downloader - VNEID APP\HPNet PDF Downloader.exe',
    '_internal\nodes_tools\Upload\HPNet Upload VB Du Thao - VNEID APP\HPNet Upload VB Du Thao.exe',
    '_internal\nodes_tools\Duyet\HPNet Duyet VB Du Thao - VNEID APP\HPNet Duyet VB Du Thao.exe'
)
$targets = foreach ($relative in $relativeTargets) {
    $target = Join-Path $root $relative
    if (-not (Test-Path -LiteralPath $target -PathType Leaf)) {
        throw "Thiếu binary cần ký: $relative"
    }
    $target
}

function Find-SignTool {
    $command = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($command) { return $command.Source }
    $sdk = 'C:\Program Files (x86)\Windows Kits\10\bin'
    $candidates = @(Get-ChildItem -LiteralPath $sdk -Filter signtool.exe -Recurse -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -match '\\x64\\signtool\.exe$' } |
        Sort-Object { [version]$_.Directory.Parent.Name } -Descending)
    if (-not $candidates) { throw 'Không tìm thấy signtool.exe trong Windows SDK.' }
    return $candidates[0].FullName
}

$thumbprint = [string]$env:AUTHENTICODE_CERT_THUMBPRINT
$pfxBase64 = [string]$env:AUTHENTICODE_PFX_B64
$pfxPassword = [string]$env:AUTHENTICODE_PFX_PASSWORD
$configured = -not [string]::IsNullOrWhiteSpace($thumbprint) -or
              -not [string]::IsNullOrWhiteSpace($pfxBase64)
if (-not $configured) {
    if ($Require) { throw 'Thiếu cấu hình certificate Authenticode bắt buộc.' }
    Write-Host 'AUTHENTICODE_SKIPPED: chưa cấu hình certificate.'
    return
}
if (-not [string]::IsNullOrWhiteSpace($thumbprint) -and
    -not [string]::IsNullOrWhiteSpace($pfxBase64)) {
    throw 'Chỉ cấu hình một trong AUTHENTICODE_CERT_THUMBPRINT hoặc AUTHENTICODE_PFX_B64.'
}

$signTool = Find-SignTool
$timestamp = if ($env:AUTHENTICODE_TIMESTAMP_URL) {
    $env:AUTHENTICODE_TIMESTAMP_URL
} else {
    'http://timestamp.digicert.com'
}
$certificateArgs = @()
$temporaryPfx = $null
try {
    if (-not [string]::IsNullOrWhiteSpace($thumbprint)) {
        $thumbprint = ($thumbprint -replace '\s', '').ToUpperInvariant()
        if ($thumbprint -notmatch '^[0-9A-F]{40}$') { throw 'Thumbprint Authenticode không hợp lệ.' }
        $certificateArgs = @('/sha1', $thumbprint)
    } else {
        if ([string]::IsNullOrWhiteSpace($pfxPassword)) { throw 'Thiếu AUTHENTICODE_PFX_PASSWORD.' }
        try { $pfxBytes = [Convert]::FromBase64String($pfxBase64) }
        catch { throw 'AUTHENTICODE_PFX_B64 không phải Base64 hợp lệ.' }
        $temporaryPfx = Join-Path ([IO.Path]::GetTempPath()) "hpnet-authenticode-$PID-$([guid]::NewGuid().ToString('N')).pfx"
        [IO.File]::WriteAllBytes($temporaryPfx, $pfxBytes)
        $certificateArgs = @('/f', $temporaryPfx, '/p', $pfxPassword)
    }

    foreach ($target in $targets) {
        & $signTool sign /fd SHA256 /tr $timestamp /td SHA256 @certificateArgs $target
        if ($LASTEXITCODE -ne 0) { throw "Không ký được binary: $target" }
        & $signTool verify /pa /all $target
        if ($LASTEXITCODE -ne 0) { throw "Chữ ký Authenticode không hợp lệ: $target" }
    }
    Write-Host "AUTHENTICODE_PASS: $($targets.Count) project binaries"
} finally {
    if ($temporaryPfx -and [IO.File]::Exists($temporaryPfx)) {
        [IO.File]::Delete($temporaryPfx)
    }
}
