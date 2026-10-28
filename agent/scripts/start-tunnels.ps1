<#
Starts the two cloudflared quick tunnels (stream server 8765, voice API 3000), writes their
addresses into agent\.env as PUBLIC_STREAM_URL and PUBLIC_API_URL, and checks that both answer.
PowerShell version of start-tunnels.sh.

Quick-tunnel addresses change on every start, and the voice API and stream server read them
only when they start. So either:
  .\agent\scripts\start-all.ps1 -WithTunnels        # tunnels, then all services (one step)
or:
  .\agent\scripts\start-tunnels.ps1                 # services already running
  .\agent\scripts\start-all.ps1 restart

Usage: .\agent\scripts\start-tunnels.ps1 [-SkipCheck]
  -SkipCheck  only start the tunnels and write the addresses (start-all.ps1 uses this,
              because the services are not running yet)
#>
param([switch]$SkipCheck)

$ProgressPreference = 'SilentlyContinue'
$Root = Split-Path -Parent $PSScriptRoot
$Logs = Join-Path $Root 'logs'
New-Item -ItemType Directory -Force -Path $Logs | Out-Null
$EnvFile = Join-Path $Root '.env'

$cloudflared = $null
$cmd = Get-Command cloudflared -ErrorAction SilentlyContinue
if ($cmd) {
  $cloudflared = $cmd.Source
} else {
  foreach ($candidate in @("${env:ProgramFiles(x86)}\cloudflared\cloudflared.exe", "$env:ProgramFiles\cloudflared\cloudflared.exe")) {
    if (Test-Path $candidate) { $cloudflared = $candidate; break }
  }
}
if (-not $cloudflared) {
  Write-Host 'cloudflared not found. Install it: winget install -e --id Cloudflare.cloudflared' -ForegroundColor Red
  exit 1
}

# Stop earlier tunnels (their addresses are dead once a new tunnel starts)
Get-Process -Name cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 1

function Start-Tunnel([string]$Service, [int]$Port) {
  $log = Join-Path $Logs "$Service.log"
  $out = Join-Path $Logs "$Service.out.log"
  Remove-Item -Force $log, $out -ErrorAction SilentlyContinue
  # cloudflared logs to stderr, which is where the tunnel address appears
  $p = Start-Process -FilePath $cloudflared -ArgumentList "tunnel --url http://localhost:$Port" `
    -RedirectStandardError $log -RedirectStandardOutput $out -WindowStyle Hidden -PassThru
  Set-Content -Path (Join-Path $Logs "$Service.pid") -Value $p.Id
}

# Reads a log that cloudflared still has open for writing
function Read-Shared([string]$Path) {
  if (-not (Test-Path $Path)) { return '' }
  try {
    $fs = [System.IO.File]::Open($Path, 'Open', 'Read', 'ReadWrite')
    try { return (New-Object System.IO.StreamReader($fs)).ReadToEnd() } finally { $fs.Dispose() }
  } catch {
    return ''
  }
}

function Get-TunnelUrl([string]$Service) {
  $m = [regex]::Match((Read-Shared (Join-Path $Logs "$Service.log")), 'https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com')
  if ($m.Success) { return $m.Value }
  return ''
}

function Get-StatusCode([string]$Url) {
  try {
    return [int](Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 5 -ErrorAction Stop).StatusCode
  } catch {
    if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
    return 0
  }
}

Start-Tunnel 'tunnel-stream' 8765
Start-Tunnel 'tunnel-api' 3000

$stream = ''
$api = ''
for ($i = 0; $i -lt 40; $i++) {
  if (-not $stream) { $stream = Get-TunnelUrl 'tunnel-stream' }
  if (-not $api) { $api = Get-TunnelUrl 'tunnel-api' }
  if ($stream -and $api) { break }
  Start-Sleep -Seconds 1
}
if (-not $stream -or -not $api) {
  Write-Host "tunnel addresses not found, see $Logs\tunnel-*.log" -ForegroundColor Red
  exit 1
}

# Replace PUBLIC_STREAM_URL / PUBLIC_API_URL in agent\.env (UTF-8 without BOM, other lines kept as they are)
$utf8 = New-Object System.Text.UTF8Encoding($false)
$lines = @()
if (Test-Path $EnvFile) { $lines = [System.IO.File]::ReadAllLines($EnvFile, $utf8) }
$kept = @($lines | Where-Object { -not ($_.StartsWith('PUBLIC_STREAM_URL=') -or $_.StartsWith('PUBLIC_API_URL=')) })
$kept += "PUBLIC_STREAM_URL=$stream"
$kept += "PUBLIC_API_URL=$api"
[System.IO.File]::WriteAllLines($EnvFile, [string[]]$kept, $utf8)

Write-Host "stream: $stream"
Write-Host "api:    $api"

if ($SkipCheck) { exit 0 }

$s = 0
$a = 0
for ($i = 0; $i -lt 30; $i++) {
  $s = Get-StatusCode "$stream/healthz"
  $a = Get-StatusCode "$api/health"
  if ($s -eq 200 -and $a -eq 200) {
    Write-Host 'both tunnels answer 200' -ForegroundColor Green
    Write-Host 'Restart the services so they use these addresses: .\agent\scripts\start-all.ps1 restart'
    exit 0
  }
  Start-Sleep -Seconds 2
}
Write-Host "tunnels not answering yet: stream=$s api=$a" -ForegroundColor Yellow
Write-Host 'Are the services running? .\agent\scripts\start-all.ps1 status'
exit 1
