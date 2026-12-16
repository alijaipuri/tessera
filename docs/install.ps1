# Tessera installer for Windows 10/11.
#
#   irm https://alijaipuri.github.io/tessera/install.ps1 | iex
#
# Downloads the latest Tessera-win-x64.exe, checks it against the release's SHA256SUMS.txt and runs
# the installer for the current user only (no admin rights). PowerShell downloads carry no
# "from the internet" mark, so Windows SmartScreen doesn't block it. Read this script first:
# it only downloads from github.com/alijaipuri/tessera.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$base = "https://github.com/alijaipuri/tessera/releases/latest/download"
$exe = "Tessera-win-x64.exe"
if (-not [Environment]::Is64BitOperatingSystem) { throw "Tessera needs 64-bit Windows." }

$tmp = Join-Path ([IO.Path]::GetTempPath()) ("tessera-" + [Guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    Write-Host "==> Downloading $exe" -ForegroundColor DarkYellow
    Invoke-WebRequest -UseBasicParsing -Uri "$base/$exe" -OutFile "$tmp\$exe"
    Invoke-WebRequest -UseBasicParsing -Uri "$base/SHA256SUMS.txt" -OutFile "$tmp\SHA256SUMS.txt"

    Write-Host "==> Verifying checksum" -ForegroundColor DarkYellow
    $line = Get-Content "$tmp\SHA256SUMS.txt" | Where-Object { $_ -match "\s\*?$([regex]::Escape($exe))$" } | Select-Object -First 1
    if (-not $line) { throw "No checksum for $exe in the release." }
    $want = ($line -split "\s+")[0].ToLower()
    $have = (Get-FileHash -Algorithm SHA256 "$tmp\$exe").Hash.ToLower()
    if ($want -ne $have) { throw "Checksum mismatch: expected $want, got $have. Nothing was installed." }
    Write-Host "    sha256 $have  ok"

    Get-Process Tessera -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Write-Host "==> Installing for $env:USERNAME" -ForegroundColor DarkYellow
    $p = Start-Process -FilePath "$tmp\$exe" -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CURRENTUSER" -Wait -PassThru
    if ($p.ExitCode -ne 0) { throw "The installer exited with code $($p.ExitCode)." }

    $app = Join-Path $env:LOCALAPPDATA "Programs\Tessera\Tessera.exe"
    if (Test-Path $app) {
        Write-Host "==> Installed. Opening Tessera..." -ForegroundColor DarkYellow
        Start-Process $app
    } else {
        Write-Host "==> Installed. Open Tessera from the Start menu."
    }
    Write-Host "`n  First launch downloads three weeks of market history and trains the models (about 5-10 minutes)."
    Write-Host "  Your data lives in %APPDATA%\Tessera. Uninstall from Settings > Apps."
}
finally {
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
