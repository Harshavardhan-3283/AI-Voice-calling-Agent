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
  # Prefer 127.0.0.1 over localhost: on Windows localhost can resolve to ::1 while some
  # services (e.g. stream) bind IPv4-only, which makes the tunnel look "up" but never answer.
  $p = Start-Process -FilePath $cloudflared -ArgumentList "tunnel --url http://127.0.0.1:$Port" `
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

function Test-TunnelRateLimited([string]$Service) {
  return (Read-Shared (Join-Path $Logs "$Service.log")) -match 'status 429|rate limit'
}

function Stop-TunnelProcess([string]$Service) {
  $pidFile = Join-Path $Logs "$Service.pid"
  if (-not (Test-Path $pidFile)) { return }
  $procId = 0
  [void][int]::TryParse((Get-Content $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1), [ref]$procId)
  if ($procId -gt 0) {
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
  }
}

# One quick tunnel at a time. Two requests in the same second are often answered with HTTP 429.
function Wait-TunnelUrl([string]$Service) {
  for ($i = 0; $i -lt 30; $i++) {
    $url = Get-TunnelUrl $Service
    if ($url) { return $url }
    if (Test-TunnelRateLimited $Service) { return '' }
    Start-Sleep -Seconds 1
  }
  return ''
}

function Start-TunnelRetry([string]$Service, [int]$Port) {
  for ($attempt = 1; $attempt -le 4; $attempt++) {
    Start-Tunnel $Service $Port
    $url = Wait-TunnelUrl $Service
    if ($url) { return $url }
    Stop-TunnelProcess $Service
    if (-not (Test-TunnelRateLimited $Service) -or $attempt -eq 4) { break }
    $wait = 20 * $attempt
    Write-Host "$Service was rate-limited by Cloudflare (429). Retrying in ${wait}s ($attempt/3)..." -ForegroundColor Yellow
    Start-Sleep -Seconds $wait
  }
  return ''
}

function Get-StatusCode([string]$Url) {
  try {
    # Quick tunnels often need >5s on first request after registration.
    return [int](Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 15 -ErrorAction Stop).StatusCode
  } catch {
    if ($_.Exception.Response) { return [int]$_.Exception.Response.StatusCode }
    return 0
  }
}

Write-Host 'Requesting the stream tunnel, then the API tunnel...'
$stream = Start-TunnelRetry 'tunnel-stream' 8765
$api = Start-TunnelRetry 'tunnel-api' 3000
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

# Local backends must be up; cloudflared returns 502/0 when nothing is listening on 3000/8765.
$localApi = Get-StatusCode 'http://127.0.0.1:3000/health'
$localStream = Get-StatusCode 'http://127.0.0.1:8765/healthz'
if ($localApi -ne 200 -or $localStream -ne 200) {
  Write-Host ("Local services not ready (api={0} stream={1}). Start them first:" -f $localApi, $localStream) -ForegroundColor Yellow
  Write-Host '  .\agent\scripts\start-all.ps1'
  Write-Host 'Or one step with fresh tunnels: .\agent\scripts\start-all.ps1 -WithTunnels'
  exit 1
}

# Quick tunnels often need a short warm-up after "Registered tunnel connection".
Start-Sleep -Seconds 5

$s = 0
$a = 0
for ($i = 0; $i -lt 40; $i++) {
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
if ($s -eq 502 -or $a -eq 502) {
  Write-Host '502 usually means cloudflared is up but Voice API (:3000) or Stream (:8765) is down.' -ForegroundColor Yellow
}
Write-Host 'Are the services running? .\agent\scripts\start-all.ps1 status'
Write-Host 'Preferred: .\agent\scripts\start-all.ps1 -WithTunnels'
exit 1
