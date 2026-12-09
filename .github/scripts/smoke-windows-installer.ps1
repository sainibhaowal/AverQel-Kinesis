param(
    [Parameter(Mandatory)]
    [ValidateSet('x64', 'arm64')]
    [string] $Architecture
)
$ErrorActionPreference = 'Stop'
if (Get-NetTCPConnection -LocalPort 11001 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Desktop smoke port 11001 is already in use.'
}
$root = Join-Path $env:RUNNER_TEMP ("kinesis-install-" + [guid]::NewGuid())
$destination = Join-Path $root 'app'
$env:AVERQEL_HOME = Join-Path $root 'home'
$env:AKS_SKIP_MCP_CATALOG_SYNC = '1'
New-Item $root -ItemType Directory | Out-Null
$installer = Resolve-Path "release-assets/AverQel-Kinesis-windows-$Architecture.exe"
$setup = Start-Process -FilePath $installer.Path -ArgumentList "/S /D=$destination" -Wait -PassThru
if ($setup.ExitCode -ne 0) { throw "Installer exited with code $($setup.ExitCode)." }

$binary = Get-ChildItem -LiteralPath $destination -File |
    Where-Object { $_.Name -in @('AverQel Kinesis.exe', 'averqel-kinesis-desktop.exe') }
if (@($binary).Count -ne 1) { throw 'Expected one installed Kinesis executable.' }
foreach ($relativePath in @('app.asar', 'frontend/index.html', 'backend-runtime/averqel-backend/averqel-backend.exe')) {
    $payload = Get-Item -LiteralPath (Join-Path $destination "resources/$relativePath")
    if ($payload.Length -le 0) { throw "Empty package payload: $relativePath" }
}
$reader = [System.IO.BinaryReader]::new([System.IO.File]::OpenRead($binary.FullName))
try {
    if ($reader.ReadUInt16() -ne 0x5a4d) { throw 'Missing DOS executable header.' }
    $reader.BaseStream.Position = 0x3c
    $reader.BaseStream.Position = $reader.ReadInt32()
    if ($reader.ReadUInt32() -ne 0x4550) { throw 'Missing PE header.' }
    $expected = if ($Architecture -eq 'arm64') { 0xaa64 } else { 0x8664 }
    if ($reader.ReadUInt16() -ne $expected) { throw "Installed Electron is not $Architecture." }
} finally {
    $reader.Dispose()
}

$app = Start-Process -FilePath $binary.FullName -PassThru
try {
    $deadline = (Get-Date).AddMinutes(4)
    while ((Get-Date) -lt $deadline) {
        $app.Refresh()
        if ($app.HasExited) { throw "Installed application exited with code $($app.ExitCode)." }
        if ($app.MainWindowHandle -ne 0) {
            try {
                $response = Invoke-WebRequest http://127.0.0.1:11001/api/v1/health/ready -TimeoutSec 2
                if ($response.StatusCode -eq 200) { return }
            } catch {
                # The bundled API may still be starting.
            }
        }
        Start-Sleep -Seconds 2
    }
    throw 'The installed app did not open a window and start its local API.'
} finally {
    if (-not $app.HasExited) {
        if (-not $app.CloseMainWindow() -or -not $app.WaitForExit(15000)) {
            & taskkill /PID $app.Id /T /F
            throw 'The installed application did not close normally.'
        }
    }
    for ($i = 0; $i -lt 15; $i++) {
        if (-not (Get-NetTCPConnection -LocalPort 11001 -State Listen -ErrorAction SilentlyContinue)) {
            break
        }
        Start-Sleep -Seconds 1
    }
    if (Get-NetTCPConnection -LocalPort 11001 -State Listen -ErrorAction SilentlyContinue) {
        throw 'The packaged API is still listening after Electron shut down.'
    }
}
