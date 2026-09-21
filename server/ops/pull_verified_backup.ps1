[CmdletBinding()]
param(
    [ValidateSet('Pull','Restore')][string]$Mode = 'Pull',
    [string]$RemoteHost = '160.191.50.191',
    [string]$RemoteUser = 'root',
    [string]$SshKey = (Join-Path $env:USERPROFILE '.ssh\hpnet_vps'),
    [string]$DestinationRoot = (Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'HPNet License Backups'),
    [string]$RestoreFrom,
    [string]$RestoreTo
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Add-Type -AssemblyName System.Security

$magic = [Text.Encoding]::ASCII.GetBytes('HPNETBK1')
$stateDir = Join-Path $DestinationRoot '.state'
$keyFile = Join-Path $stateDir 'master-key.dpapi'
$remoteScript = '/opt/hpnet-license-platform/server/ops/export_backup.sh'

function Get-MasterKey {
    New-Item -ItemType Directory -Force -Path $stateDir | Out-Null
    if (Test-Path -LiteralPath $keyFile -PathType Leaf) {
        $protected = [IO.File]::ReadAllBytes($keyFile)
        return [Security.Cryptography.ProtectedData]::Unprotect(
            $protected, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
    }
    $key = [byte[]]::new(64)
    $random = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $random.GetBytes($key) } finally { $random.Dispose() }
    $protected = [Security.Cryptography.ProtectedData]::Protect(
        $key, $null, [Security.Cryptography.DataProtectionScope]::CurrentUser)
    $temporary = "$keyFile.tmp.$PID"
    [IO.File]::WriteAllBytes($temporary, $protected)
    [IO.File]::Move($temporary, $keyFile)
    return $key
}

function Test-EqualBytes([byte[]]$Left, [byte[]]$Right) {
    if ($Left.Length -ne $Right.Length) { return $false }
    $difference = 0
    for ($index = 0; $index -lt $Left.Length; $index++) {
        $difference = $difference -bor ($Left[$index] -bxor $Right[$index])
    }
    return $difference -eq 0
}

function Protect-Backup([string]$Source, [string]$Target, [byte[]]$MasterKey) {
    $aesKey = [byte[]]$MasterKey[0..31]
    $hmacKey = [byte[]]$MasterKey[32..63]
    $aes = [Security.Cryptography.Aes]::Create()
    $aes.KeySize = 256
    $aes.Mode = [Security.Cryptography.CipherMode]::CBC
    $aes.Padding = [Security.Cryptography.PaddingMode]::PKCS7
    $aes.Key = $aesKey
    $aes.GenerateIV()
    $sourceStream = [IO.File]::OpenRead($Source)
    $targetStream = [IO.File]::Create($Target)
    try {
        $targetStream.Write($magic, 0, $magic.Length)
        $targetStream.Write($aes.IV, 0, $aes.IV.Length)
        $encryptor = $aes.CreateEncryptor()
        $crypto = [Security.Cryptography.CryptoStream]::new(
            $targetStream, $encryptor, [Security.Cryptography.CryptoStreamMode]::Write, $true)
        try {
            $sourceStream.CopyTo($crypto)
            $crypto.FlushFinalBlock()
        } finally {
            $crypto.Dispose()
            $encryptor.Dispose()
        }
        $targetStream.Flush($true)
    } finally {
        $sourceStream.Dispose()
        $targetStream.Dispose()
        $aes.Dispose()
    }
    $hmac = [Security.Cryptography.HMACSHA256]::new($hmacKey)
    $payload = [IO.File]::OpenRead($Target)
    try { $authentication = $hmac.ComputeHash($payload) }
    finally { $payload.Dispose(); $hmac.Dispose() }
    $append = [IO.File]::Open($Target, [IO.FileMode]::Append, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try { $append.Write($authentication, 0, $authentication.Length); $append.Flush($true) }
    finally { $append.Dispose() }
}

function Unprotect-Backup([string]$Source, [string]$Target, [byte[]]$MasterKey) {
    $aesKey = [byte[]]$MasterKey[0..31]
    $hmacKey = [byte[]]$MasterKey[32..63]
    $input = [IO.File]::OpenRead($Source)
    try {
        $headerLength = $magic.Length + 16
        if ($input.Length -le ($headerLength + 32)) { throw 'Invalid encrypted backup file.' }
        $payloadLength = $input.Length - 32
        $hmac = [Security.Cryptography.HMACSHA256]::new($hmacKey)
        try {
            $buffer = [byte[]]::new(1MB)
            $remaining = $payloadLength
            while ($remaining -gt 0) {
                $wanted = [int][Math]::Min($buffer.Length, $remaining)
                $read = $input.Read($buffer, 0, $wanted)
                if ($read -le 0) { throw 'Encrypted backup file is truncated.' }
                [void]$hmac.TransformBlock($buffer, 0, $read, $buffer, 0)
                $remaining -= $read
            }
            [void]$hmac.TransformFinalBlock([byte[]]::new(0), 0, 0)
            $stored = [byte[]]::new(32)
            if ($input.Read($stored, 0, 32) -ne 32 -or -not (Test-EqualBytes $hmac.Hash $stored)) {
                throw 'Backup HMAC is invalid; the file may be corrupt or modified.'
            }
        } finally { $hmac.Dispose() }

        $input.Position = 0
        $actualMagic = [byte[]]::new($magic.Length)
        if ($input.Read($actualMagic, 0, $actualMagic.Length) -ne $actualMagic.Length -or
            -not (Test-EqualBytes $magic $actualMagic)) { throw 'Invalid encrypted backup format.' }
        $iv = [byte[]]::new(16)
        if ($input.Read($iv, 0, 16) -ne 16) { throw 'Backup IV is missing.' }
        $ciphertextLength = $payloadLength - $headerLength
        $aes = [Security.Cryptography.Aes]::Create()
        $aes.KeySize = 256
        $aes.Mode = [Security.Cryptography.CipherMode]::CBC
        $aes.Padding = [Security.Cryptography.PaddingMode]::PKCS7
        $aes.Key = $aesKey
        $aes.IV = $iv
        $output = [IO.File]::Create($Target)
        $decryptor = $aes.CreateDecryptor()
        $crypto = [Security.Cryptography.CryptoStream]::new(
            $output, $decryptor, [Security.Cryptography.CryptoStreamMode]::Write, $true)
        try {
            $remaining = $ciphertextLength
            while ($remaining -gt 0) {
                $wanted = [int][Math]::Min($buffer.Length, $remaining)
                $read = $input.Read($buffer, 0, $wanted)
                if ($read -le 0) { throw 'Backup ciphertext is truncated.' }
                $crypto.Write($buffer, 0, $read)
                $remaining -= $read
            }
            $crypto.FlushFinalBlock()
            $output.Flush($true)
        } finally {
            $crypto.Dispose(); $decryptor.Dispose(); $output.Dispose(); $aes.Dispose()
        }
    } finally { $input.Dispose() }
}

function Copy-Snapshot([string]$Source, [string]$Directory, [string]$Name) {
    New-Item -ItemType Directory -Force -Path $Directory | Out-Null
    $target = Join-Path $Directory $Name
    if (-not (Test-Path -LiteralPath $target -PathType Leaf)) {
        $temporary = "$target.copying"
        Copy-Item -LiteralPath $Source -Destination $temporary
        Move-Item -LiteralPath $temporary -Destination $target
    }
}

function Remove-OldSnapshots([string]$Directory, [int]$Keep) {
    if (-not (Test-Path -LiteralPath $Directory -PathType Container)) { return }
    $root = [IO.Path]::GetFullPath($Directory).TrimEnd('\') + '\'
    $old = @(Get-ChildItem -LiteralPath $Directory -File -Filter '*.dump.enc' |
        Sort-Object LastWriteTimeUtc -Descending | Select-Object -Skip $Keep)
    foreach ($item in $old) {
        $full = [IO.Path]::GetFullPath($item.FullName)
        if (-not $full.StartsWith($root, [StringComparison]::OrdinalIgnoreCase)) {
            throw "Unsafe retention path: $full"
        }
        Remove-Item -LiteralPath $full -Force
        Remove-Item -LiteralPath "$full.json" -Force -ErrorAction SilentlyContinue
    }
}

New-Item -ItemType Directory -Force -Path $DestinationRoot, $stateDir | Out-Null
$masterKey = Get-MasterKey
if ($masterKey.Length -ne 64) { throw 'Invalid local backup key.' }

if ($Mode -eq 'Restore') {
    if (-not $RestoreFrom -or -not $RestoreTo) { throw 'Restore requires -RestoreFrom and -RestoreTo.' }
    $source = (Resolve-Path -LiteralPath $RestoreFrom).Path
    $target = [IO.Path]::GetFullPath($RestoreTo)
    if (Test-Path -LiteralPath $target) { throw "Restore target already exists: $target" }
    try {
        Unprotect-Backup $source $target $masterKey
        $metadataPath = "$source.json"
        if (Test-Path -LiteralPath $metadataPath -PathType Leaf) {
            $metadata = Get-Content -LiteralPath $metadataPath -Raw | ConvertFrom-Json
            $actual = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($actual -ne [string]$metadata.source_sha256) {
                throw 'Restored SHA-256 does not match the source dump.'
            }
        }
    } catch {
        Remove-Item -LiteralPath $target -Force -ErrorAction SilentlyContinue
        throw
    }
    Write-Output "OFFSITE_RESTORE_PASS path=$target"
    return
}

$lockPath = Join-Path $stateDir 'pull.lock'
$lock = $null
$download = $null
$verification = $null
$remoteName = $null
$remote = "$RemoteUser@$RemoteHost"
try {
    try { $lock = [IO.File]::Open($lockPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None) }
    catch [IO.IOException] { throw 'Another offsite backup process is already running.' }
    if (-not (Test-Path -LiteralPath $SshKey -PathType Leaf)) { throw "SSH key not found: $SshKey" }
    $ssh = Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe'
    $scp = Join-Path $env:SystemRoot 'System32\OpenSSH\scp.exe'
    $lines = & $ssh -o BatchMode=yes -o ConnectTimeout=20 -i $SshKey $remote "sh $remoteScript prepare"
    if ($LASTEXITCODE -ne 0) { throw 'VPS failed to prepare the backup.' }
    $details = @{}
    foreach ($line in $lines) {
        if ($line -match '^([a-z0-9_]+)=(.+)$') { $details[$matches[1]] = $matches[2] }
    }
    if (@('name','path','sha256','size').Where({ -not $details.ContainsKey($_) }).Count) {
        throw 'VPS returned incomplete backup export details.'
    }
    $remoteName = [string]$details['name']
    if ($remoteName -notmatch '^hpnet-\d{8}T\d{6}Z\.dump$' -or
        [string]$details['path'] -ne "/tmp/offsite-$remoteName" -or
        [string]$details['sha256'] -notmatch '^[0-9a-f]{64}$' -or
        [string]$details['size'] -notmatch '^\d+$') { throw 'Invalid backup export details returned by VPS.' }

    $daily = Join-Path $DestinationRoot 'daily'
    New-Item -ItemType Directory -Force -Path $daily | Out-Null
    $encrypted = Join-Path $daily "$remoteName.enc"
    $metadataPath = "$encrypted.json"
    if ((Test-Path -LiteralPath $encrypted -PathType Leaf) -and
        (Test-Path -LiteralPath $metadataPath -PathType Leaf)) {
        $existing = Get-Content -LiteralPath $metadataPath -Raw | ConvertFrom-Json
        if ([string]$existing.source_sha256 -eq [string]$details['sha256'] -and
            (Get-FileHash -LiteralPath $encrypted -Algorithm SHA256).Hash.ToLowerInvariant() -eq
                [string]$existing.encrypted_sha256) {
            Write-Output "OFFSITE_BACKUP_ALREADY_PRESENT path=$encrypted"
            return
        }
    }

    $download = Join-Path $stateDir ".$remoteName.downloading"
    $verification = Join-Path $stateDir ".$remoteName.verification"
    & $scp -o BatchMode=yes -o ConnectTimeout=20 -i $SshKey "${remote}:$($details['path'])" $download
    if ($LASTEXITCODE -ne 0) { throw 'Failed to download the backup from VPS.' }
    if ((Get-Item -LiteralPath $download).Length -ne [int64]$details['size'] -or
        (Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash.ToLowerInvariant() -ne
            [string]$details['sha256']) { throw 'Downloaded backup size or SHA-256 does not match the VPS.' }

    $partial = "$encrypted.partial"
    Protect-Backup $download $partial $masterKey
    Unprotect-Backup $partial $verification $masterKey
    if ((Get-FileHash -LiteralPath $verification -Algorithm SHA256).Hash.ToLowerInvariant() -ne
        [string]$details['sha256']) { throw 'Backup verification failed after encryption.' }
    if (Test-Path -LiteralPath $encrypted) { Remove-Item -LiteralPath $encrypted -Force }
    Move-Item -LiteralPath $partial -Destination $encrypted
    $record = [ordered]@{
        source_name = $remoteName
        source_sha256 = [string]$details['sha256']
        source_size = [int64]$details['size']
        encrypted_sha256 = (Get-FileHash -LiteralPath $encrypted -Algorithm SHA256).Hash.ToLowerInvariant()
        created_at = [DateTime]::UtcNow.ToString('o')
        encryption = 'AES-256-CBC+HMAC-SHA256; key protected by Windows DPAPI CurrentUser'
    }
    $record | ConvertTo-Json | Set-Content -LiteralPath $metadataPath -Encoding UTF8

    $now = Get-Date
    if ($now.DayOfWeek -eq [DayOfWeek]::Sunday) {
        Copy-Snapshot $encrypted (Join-Path $DestinationRoot 'weekly') $encrypted.Substring($encrypted.LastIndexOf('\') + 1)
        Copy-Snapshot $metadataPath (Join-Path $DestinationRoot 'weekly') $metadataPath.Substring($metadataPath.LastIndexOf('\') + 1)
    }
    if ($now.Day -eq 1) {
        Copy-Snapshot $encrypted (Join-Path $DestinationRoot 'monthly') $encrypted.Substring($encrypted.LastIndexOf('\') + 1)
        Copy-Snapshot $metadataPath (Join-Path $DestinationRoot 'monthly') $metadataPath.Substring($metadataPath.LastIndexOf('\') + 1)
    }
    Remove-OldSnapshots $daily 7
    Remove-OldSnapshots (Join-Path $DestinationRoot 'weekly') 4
    Remove-OldSnapshots (Join-Path $DestinationRoot 'monthly') 3
    Write-Output "OFFSITE_BACKUP_PASS path=$encrypted sha256=$($record.encrypted_sha256)"
} finally {
    if ($remoteName -and $remoteName -match '^hpnet-\d{8}T\d{6}Z\.dump$') {
        & (Join-Path $env:SystemRoot 'System32\OpenSSH\ssh.exe') -o BatchMode=yes -o ConnectTimeout=20 `
            -i $SshKey $remote "sh $remoteScript cleanup $remoteName" | Out-Null
    }
    foreach ($temporary in @($download, $verification)) {
        if ($temporary -and (Test-Path -LiteralPath $temporary -PathType Leaf)) {
            Remove-Item -LiteralPath $temporary -Force
        }
    }
    if ($lock) { $lock.Dispose() }
    Remove-Item -LiteralPath $lockPath -Force -ErrorAction SilentlyContinue
}
