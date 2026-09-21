param(
    [string]$PythonPath,
    [string]$OutputDirectory
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
if (-not $PythonPath) { $PythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe' }
if (-not (Test-Path -LiteralPath $PythonPath -PathType Leaf)) {
    throw "Không tìm thấy Python build environment: $PythonPath"
}
if (-not $OutputDirectory) {
    $OutputDirectory = Join-Path $projectRoot 'artifacts\admin-account-tool'
}
[IO.Directory]::CreateDirectory($OutputDirectory) | Out-Null

$machineGuid = (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Cryptography' -Name MachineGuid).MachineGuid
$namespace = 'hpnet-admin-account-tool-v1:'
$bytes = [Text.Encoding]::UTF8.GetBytes($namespace + [string]$machineGuid)
$sha = [Security.Cryptography.SHA256]::Create()
try { $fingerprint = [Convert]::ToHexString($sha.ComputeHash($bytes)).ToLowerInvariant() }
finally { $sha.Dispose() }

$bindingDirectory = Join-Path $projectRoot 'build\admin-account-tool'
[IO.Directory]::CreateDirectory($bindingDirectory) | Out-Null
$bindingFile = Join-Path $bindingDirectory 'admin_tool_binding.txt'
[IO.File]::WriteAllText($bindingFile, $fingerprint, [Text.Encoding]::ASCII)

$source = Join-Path $projectRoot 'src\admin_account_tool.py'
$icon = Join-Path $projectRoot 'src\tools\vbdlis_excel_builder\resources\app_icon.ico'
$work = Join-Path $projectRoot 'build\admin-account-tool\pyinstaller'
$spec = Join-Path $projectRoot 'build\admin-account-tool\spec'
$pythonDirectory = Split-Path -Parent $PythonPath
$pythonBase = & $PythonPath -c 'import sys; print(sys.base_prefix)'
$windowsRoot = [Environment]::GetFolderPath('Windows')
$previousPath = $env:PATH
try {
    $env:PATH = [string]::Join(';', @($pythonDirectory, $pythonBase,
                                      (Join-Path $windowsRoot 'System32'), $windowsRoot))
    & $PythonPath -m PyInstaller --noconfirm --clean --onefile --windowed `
        --name 'HPNet Admin Account Tool' --icon $icon `
        --add-data "$bindingFile;." --distpath $OutputDirectory `
        --workpath $work --specpath $spec $source
    if ($LASTEXITCODE -ne 0) { throw "Build công cụ admin thất bại với mã $LASTEXITCODE." }
}
finally { $env:PATH = $previousPath }

$exe = Join-Path $OutputDirectory 'HPNet Admin Account Tool.exe'
if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) {
    throw "Không tìm thấy file EXE sau build: $exe"
}
$hash = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash.ToLowerInvariant()
[IO.File]::WriteAllText((Join-Path $OutputDirectory 'SHA256SUMS.txt'),
                        "$hash  HPNet Admin Account Tool.exe", [Text.Encoding]::ASCII)
Write-Host "ADMIN_TOOL_BUILD_PASS: $exe"
Write-Host "ADMIN_TOOL_SHA256: $hash"
Write-Host 'MACHINE_BINDING: current-machine-only'
