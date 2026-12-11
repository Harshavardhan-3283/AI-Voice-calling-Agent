<#
==============================================================================
Unified Stack Launcher for Telugu AI Voice Agent & CRM Platform (Windows)

PowerShell version of start-all.sh. Run it from PowerShell (not Git Bash or WSL).

Launches:
  1. PostgreSQL & Redis (Docker)
  2. Voice API Server (Port 3000)
  3. Python Audio Stream Server (Port 8765)
  4. Dialer & Call Queue Worker
  5. CRM FastAPI Backend (Port 8000)
  6. CRM Super Admin & Training Room Frontend (Port 3001)
  7. CRM Client Portal Frontend (Port 3002; any port but 3001 opens the client app)
  With -WithTunnels: first the two cloudflared tunnels (start-tunnels.ps1), so phone calls work.

Services run in the background. Output: agent\logs\<name>.log and <name>.err.log.

Usage (from the repo root):
  .\agent\scripts\start-all.ps1                 # Start all services and show status
  .\agent\scripts\start-all.ps1 -WithTunnels    # Start new public tunnels, then all services
  .\agent\scripts\start-all.ps1 stop            # Stop all services and tunnels
  .\agent\scripts\start-all.ps1 status          # Show live health status of all services
  .\agent\scripts\start-all.ps1 restart         # Stop and restart all services (add -WithTunnels for new tunnels)
  .\agent\scripts\start-all.ps1 logs [name]     # Last lines of every log, or follow one (api, stream, worker, ...)

If Windows refuses to run scripts, allow them once: Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
==============================================================================
#>
param(
  [Parameter(Position = 0)]
  [ValidateSet('start', 'stop', 'status', 'restart', 'logs')]
  [string]$Command = 'start',
  [Parameter(Position = 1)]
  [string]$Name = '',
  [switch]$WithTunnels
)

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'

$Root = Split-Path -Parent $PSScriptRoot
# CRM checkout: $env:CRM_DIR, else agent-repo\ inside this project, else the parent folder
# (when this project is the agent\ folder of the CRM repo).
$CrmDir = $env:CRM_DIR
if (-not $CrmDir) {
  if (Test-Path (Join-Path $Root 'agent-repo\backend')) { $CrmDir = Join-Path $Root 'agent-repo' }
  elseif (Test-Path (Join-Path $Root '..\backend\app\main.py')) { $CrmDir = (Resolve-Path (Join-Path $Root '..')).Path }
  else { $CrmDir = '' }
}
$Logs = Join-Path $Root 'logs'
New-Item -ItemType Directory -Force -Path $Logs | Out-Null

$Services = @('api', 'stream', 'worker', 'crm-backend', 'crm-admin', 'crm-client')
$Tunnels = @('tunnel-stream', 'tunnel-api')
$Ports = @(3000, 3001, 3002, 8000, 8765)
$StreamPython = Join-Path $Root 'agent\.venv\Scripts\python.exe'

function Write-Line([string]$Service, [string]$Status, [string]$Detail) {
  $color = 'Red'
  if ($Status -eq 'OK' -or $Status -eq 'RUNNING') { $color = 'Green' }
  elseif ($Status -eq 'STARTING') { $color = 'Yellow' }
  Write-Host ('  * {0,-16} ' -f $Service) -NoNewline
  Write-Host ('[{0,-7}]' -f $Status) -ForegroundColor $color -NoNewline
  Write-Host " $Detail"
}

function Get-SavedPid([string]$Service) {
  $file = Join-Path $Logs "$Service.pid"
  if (-not (Test-Path $file)) { return $null }
  $id = 0
  if ([int]::TryParse(("" + (Get-Content -Path $file -TotalCount 1)).Trim(), [ref]$id)) { return $id }
  return $null
}

function Test-Alive([string]$Service) {
  $id = Get-SavedPid $Service
  if (-not $id) { return $false }
  return [bool](Get-Process -Id $id -ErrorAction SilentlyContinue)
}

function Test-Http([string]$Url, [int]$TimeoutSec = 2) {
  try {
    $r = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec $TimeoutSec -ErrorAction Stop
    return ($r.StatusCode -ge 200 -and $r.StatusCode -lt 400)
  } catch {
    return $false
  }
}

function Wait-Http([string]$Url, [int]$MaxAttempts = 30) {
  for ($i = 0; $i -lt $MaxAttempts; $i++) {
    if (Test-Http $Url 1) { return $true }
    Start-Sleep -Milliseconds 500
  }
  return $false
}

# PUBLIC_* tunnel addresses only; never used for secrets.
function Get-EnvValue([string]$Key) {
  $envFile = Join-Path $Root '.env'
  if (-not (Test-Path $envFile)) { return '' }
  foreach ($line in [System.IO.File]::ReadAllLines($envFile)) {
    if ($line.StartsWith("$Key=")) { return $line.Substring($Key.Length + 1).Trim() }
  }
  return ''
}

function Test-Docker {
  if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { return $false }
  & docker info *> $null
  return ($LASTEXITCODE -eq 0)
}

function Test-Postgres {
  & docker exec voice_agent_postgres pg_isready -U postgres -d voice_agent *> $null
  return ($LASTEXITCODE -eq 0)
}

function Test-Redis {
  $out = & docker exec voice_agent_redis redis-cli ping 2> $null
  return (("" + $out).Trim() -eq 'PONG')
}

# Kills a process and its children (vite, uvicorn's reloader and npx spawn child processes).
function Stop-Tree([int]$Id) {
  & taskkill.exe /PID $Id /T /F *> $null
}

function Get-PortOwners {
  $conns = Get-NetTCPConnection -LocalPort $Ports -State Listen -ErrorAction SilentlyContinue
  return @($conns | Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -gt 0 })
}

# uvicorn --reload / multiprocessing can leave a worker holding the socket after the
# parent PID dies; Windows still attributes LISTEN to the dead parent (e.g. 64400).
function Clear-GhostPortHolders([switch]$Quiet) {
  $ghostParents = @()
  foreach ($port in $Ports) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $conn) { continue }
    $owner = [int]$conn.OwningProcess
    if ($owner -le 0) { continue }
    if (-not (Get-Process -Id $owner -ErrorAction SilentlyContinue)) {
      $ghostParents += $owner
    }
  }
  $ghostParents = @($ghostParents | Select-Object -Unique)
  if ($ghostParents.Count -eq 0) { return }

  foreach ($deadParent in $ghostParents) {
    $orphans = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object {
      $_.CommandLine -and (
        $_.CommandLine -match ("parent_pid={0}\b" -f $deadParent) -or
        ($_.Name -match 'python' -and $_.CommandLine -match 'multiprocessing\.spawn' -and $_.CommandLine -match ("parent_pid={0}\b" -f $deadParent))
      )
    }
    foreach ($o in $orphans) {
      if (-not $Quiet) {
        Write-Host ("  Clearing orphan worker PID {0} (dead parent {1})" -f $o.ProcessId, $deadParent) -ForegroundColor Yellow
      }
      Stop-Tree ([int]$o.ProcessId)
    }
  }
  Start-Sleep -Milliseconds 800
}

function Stop-All([switch]$IncludeTunnels, [switch]$Quiet) {
  if (-not $Quiet) { Write-Host ''; Write-Host 'Stopping all services...' -ForegroundColor Yellow }
  $names = $Services
  if ($IncludeTunnels) { $names = $Services + $Tunnels }
  foreach ($service in $names) {
    $id = Get-SavedPid $service
    if ($id) {
      if (Get-Process -Id $id -ErrorAction SilentlyContinue) {
        Stop-Tree $id
        if (-not $Quiet) { Write-Host ('  Stopped {0,-14} (PID {1})' -f $service, $id) }
      }
      Remove-Item -Force (Join-Path $Logs "$service.pid") -ErrorAction SilentlyContinue
    }
  }

  # Ensure no orphan node/python processes remain on key ports (other programs are left alone)
  foreach ($id in (Get-PortOwners)) {
    $p = Get-Process -Id $id -ErrorAction SilentlyContinue
    if ($p -and $p.ProcessName -match '^(node|python)') { Stop-Tree $id }
  }
  Clear-GhostPortHolders -Quiet:$Quiet

  if (-not $Quiet) { Write-Host 'All services stopped cleanly.' -ForegroundColor Green }
}

function Assert-PortsFree {
  Clear-GhostPortHolders
  $busy = @()
  foreach ($port in $Ports) {
    $conn = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($conn) {
      $p = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
      # Dead owning PID with no reclaimable orphan = ignore (stale TCP row)
      if (-not $p) { continue }
      $busy += ('  port {0} is used by {1} (PID {2})' -f $port, $p.ProcessName, $conn.OwningProcess)
    }
  }
  if ($busy.Count -gt 0) {
    Write-Host '  x These ports are needed by the platform but are in use by other programs:' -ForegroundColor Red
    $busy | ForEach-Object { Write-Host $_ }
    Write-Host '    Close those programs (or Stop-Process -Id <PID>) and run this again.'
    exit 1
  }
}

# Starts one hidden background process with its own environment variables and log files.
function Start-StackProcess([string]$Service, [string]$FilePath, [string]$Arguments, [string]$WorkingDirectory, [hashtable]$Environment = @{}) {
  $saved = @{}
  foreach ($key in $Environment.Keys) {
    $saved[$key] = [Environment]::GetEnvironmentVariable($key, 'Process')
    [Environment]::SetEnvironmentVariable($key, [string]$Environment[$key], 'Process')
  }
  try {
    $p = Start-Process -FilePath $FilePath -ArgumentList $Arguments -WorkingDirectory $WorkingDirectory `
      -RedirectStandardOutput (Join-Path $Logs "$Service.log") -RedirectStandardError (Join-Path $Logs "$Service.err.log") `
      -WindowStyle Hidden -PassThru
    Set-Content -Path (Join-Path $Logs "$Service.pid") -Value $p.Id
  } finally {
    foreach ($key in $saved.Keys) { [Environment]::SetEnvironmentVariable($key, $saved[$key], 'Process') }
  }
}

function Show-Tunnel([string]$Label, [string]$Service, [string]$EnvKey, [string]$HealthPath) {
  if (-not (Test-Alive $Service)) {
    Write-Line $Label 'DOWN' 'Not running (start with -WithTunnels, or start-tunnels.ps1)'
    return
  }
  $url = Get-EnvValue $EnvKey
  if ($url -and (Test-Http "$url$HealthPath" 5)) { Write-Line $Label 'OK' "$url ($EnvKey)" }
  else { Write-Line $Label 'STARTING' "$url (not answering yet; new addresses can take a minute)" }
}

function Show-Status {
  Write-Host ''
  Write-Host '=== Platform Services Health Status ===' -ForegroundColor White

  # 1. Docker Postgres
  if (Test-Postgres) { Write-Line 'PostgreSQL' 'OK' 'Port 5434 (docker container: voice_agent_postgres)' }
  else { Write-Line 'PostgreSQL' 'FAIL' 'Container voice_agent_postgres is not ready' }

  # 2. Docker Redis
  if (Test-Redis) { Write-Line 'Redis' 'OK' 'Port 6379 (docker container: voice_agent_redis)' }
  else { Write-Line 'Redis' 'FAIL' 'Container voice_agent_redis is not responding' }

  # 3. Voice API
  if (Test-Http 'http://127.0.0.1:3000/health') { Write-Line 'Voice API' 'OK' 'http://localhost:3000 (Health: OK)' }
  elseif (Test-Alive 'api') { Write-Line 'Voice API' 'STARTING' "PID $(Get-SavedPid 'api') (Starting up...)" }
  else { Write-Line 'Voice API' 'DOWN' "Not running (see $Logs\api.err.log)" }

  # 4. Stream Server
  if (Test-Http 'http://127.0.0.1:8765/healthz') { Write-Line 'Stream Server' 'OK' 'ws://localhost:8765 (Health: OK)' }
  elseif (Test-Alive 'stream') { Write-Line 'Stream Server' 'STARTING' "PID $(Get-SavedPid 'stream')" }
  else { Write-Line 'Stream Server' 'DOWN' "Not running (see $Logs\stream.err.log)" }

  # 5. Dialer Worker
  if (Test-Alive 'worker') { Write-Line 'Dialer Worker' 'RUNNING' "PID $(Get-SavedPid 'worker')" }
  else { Write-Line 'Dialer Worker' 'DOWN' "Not running (see $Logs\worker.err.log)" }

  # 6. CRM Backend
  if (Test-Http 'http://127.0.0.1:8000/docs') { Write-Line 'CRM Backend' 'OK' 'http://localhost:8000 (Docs: /docs)' }
  elseif (Test-Alive 'crm-backend') { Write-Line 'CRM Backend' 'STARTING' "PID $(Get-SavedPid 'crm-backend')" }
  else { Write-Line 'CRM Backend' 'DOWN' "Not running (see $Logs\crm-backend.err.log)" }

  # 7. CRM Admin Frontend
  if (Test-Http 'http://127.0.0.1:3001') { Write-Line 'CRM Admin UI' 'OK' 'http://localhost:3001 (Training Room & Dashboard)' }
  elseif (Test-Alive 'crm-admin') { Write-Line 'CRM Admin UI' 'STARTING' "PID $(Get-SavedPid 'crm-admin')" }
  else { Write-Line 'CRM Admin UI' 'DOWN' "Not running (see $Logs\crm-admin.log)" }

  # 8. CRM Client Portal Frontend
  if (Test-Http 'http://127.0.0.1:3002/login') { Write-Line 'CRM Client UI' 'OK' 'http://localhost:3002/login (Client portal)' }
  elseif (Test-Alive 'crm-client') { Write-Line 'CRM Client UI' 'STARTING' "PID $(Get-SavedPid 'crm-client')" }
  else { Write-Line 'CRM Client UI' 'DOWN' "Not running (see $Logs\crm-client.log)" }

  # 9-10. Public tunnels (needed for real phone calls)
  Show-Tunnel 'Tunnel (stream)' 'tunnel-stream' 'PUBLIC_STREAM_URL' '/healthz'
  Show-Tunnel 'Tunnel (api)' 'tunnel-api' 'PUBLIC_API_URL' '/health'
  Write-Host ''
}

function Start-All {
  Write-Host '====================================================' -ForegroundColor Cyan
  Write-Host '   Starting Voice Agent & CRM Platform Services    ' -ForegroundColor Cyan
  Write-Host '====================================================' -ForegroundColor Cyan

  $node = Get-Command node -ErrorAction SilentlyContinue
  if (-not $node) { Write-Host '  x Node.js not found. Install it: winget install -e --id OpenJS.NodeJS.LTS' -ForegroundColor Red; exit 1 }
  $node = $node.Source
  if (-not (Test-Path $StreamPython)) {
    Write-Host "  x Voice worker Python not found at $StreamPython" -ForegroundColor Red
    Write-Host '    Create it once: cd agent\agent; uv venv --python 3.11; uv pip install -r requirements.txt httpx'
    exit 1
  }

  # 1. Start Docker prerequisites if needed
  Write-Host ''
  Write-Host '[1/6] Checking Databases (PostgreSQL & Redis)...' -ForegroundColor White
  if (-not (Test-Docker)) {
    $dockerDesktop = Join-Path $env:ProgramFiles 'Docker\Docker\Docker Desktop.exe'
    if (Test-Path $dockerDesktop) {
      Write-Host '  Starting Docker Desktop...'
      Start-Process -FilePath $dockerDesktop | Out-Null
      for ($i = 0; $i -lt 60 -and -not (Test-Docker); $i++) { Start-Sleep -Seconds 2 }
    }
    if (-not (Test-Docker)) { Write-Host '  x Docker is not running. Start Docker Desktop and run this again.' -ForegroundColor Red; exit 1 }
  }
  if (-not (Test-Postgres)) {
    & docker start voice_agent_postgres voice_agent_redis *> $null
    if ($LASTEXITCODE -ne 0) { & docker compose -f (Join-Path $Root 'infra\docker-compose.yml') up -d }
    Start-Sleep -Seconds 2
  }
  Write-Host '  OK Database containers are running.' -ForegroundColor Green

  # 2. Apply Voice API DB migrations & build TypeScript API
  Write-Host ''
  Write-Host '[2/6] Migrating & Building Voice API...' -ForegroundColor White
  Push-Location (Join-Path $Root 'api')
  & npm.cmd run migrate *> $null
  $migrateOk = ($LASTEXITCODE -eq 0)
  if (-not $migrateOk) {
    Pop-Location
    Write-Host '  x Failed to run Voice API migrations. Run "npm run migrate" in agent\api to see the errors.' -ForegroundColor Red
    exit 1
  }
  & npm.cmd run build *> $null
  $buildOk = ($LASTEXITCODE -eq 0)
  Pop-Location
  if (-not $buildOk) { Write-Host '  x Failed to build Voice API. Run "npm run build" in agent\api to see the errors.' -ForegroundColor Red; exit 1 }
  Write-Host '  OK Voice API migrations and build completed.' -ForegroundColor Green

  # Stop any stale processes before spawning, then make sure no other program holds our ports
  Stop-All -Quiet
  Start-Sleep -Seconds 1
  Assert-PortsFree

  # Tunnels first: they write PUBLIC_STREAM_URL / PUBLIC_API_URL, which the services read at start
  if ($WithTunnels) {
    Write-Host ''
    Write-Host '      Starting public tunnels (cloudflared)...' -ForegroundColor White
    & (Join-Path $PSScriptRoot 'start-tunnels.ps1') -SkipCheck
    if ($LASTEXITCODE -ne 0) { Write-Host '  ! Tunnels did not start; phone calls will not work (see agent\logs\tunnel-*.log).' -ForegroundColor Yellow }
  }

  # Python writes Telugu text to its logs; without UTF-8 mode Windows' default code page fails on it
  $pythonEnv = @{ PYTHONUTF8 = '1'; PYTHONUNBUFFERED = '1' }

  # 3. Start Voice API Server (Port 3000)
  Write-Host ''
  Write-Host '[3/6] Starting Voice API Server on port 3000...' -ForegroundColor White
  Start-StackProcess 'api' $node 'dist\index.js' (Join-Path $Root 'api') @{ PORT = '3000' }

  # 4. Start Dialer Worker
  Write-Host '[4/6] Starting Dialer Worker...' -ForegroundColor White
  Start-StackProcess 'worker' $node 'dist\dialer\worker.js' (Join-Path $Root 'api')

  # 5. Start Python Stream Server (Port 8765)
  Write-Host '[5/6] Starting Stream Server on port 8765...' -ForegroundColor White
  Start-StackProcess 'stream' $StreamPython '-m agent.call_stream --host 127.0.0.1 --port 8765' $Root `
    ($pythonEnv + @{ API_BASE_URL = 'http://127.0.0.1:3000'; RECORD_CALLS = 'true' })

  # 6-7. CRM (only if a CRM checkout was found, see CRM_DIR)
  if ($CrmDir) {
    # 6. Start CRM Backend (Port 8000)
    Write-Host '[6/6] Starting CRM Backend (FastAPI port 8000)...' -ForegroundColor White
    $crmPython = Join-Path $CrmDir 'backend\.venv\Scripts\python.exe'
    if (Test-Path $crmPython) {
      # Voice API always listens on 3000 in this launcher — override stale .env values (e.g. :3100)
      # so Instant Call hits the live service instead of ConnectError → misleading 502 in the UI.
      Start-StackProcess 'crm-backend' $crmPython 'run.py' (Join-Path $CrmDir 'backend') ($pythonEnv + @{
        USE_FIREBASE_DB = 'false'
        VOICE_API_URL = 'http://127.0.0.1:3000'
        VOICE_PLATFORM_URL = 'http://127.0.0.1:3000'
      })
    } else {
      Write-Host "  ! CRM backend Python not found at $crmPython" -ForegroundColor Yellow
      Write-Host '    Create it once: cd backend; uv venv --python 3.11; uv pip install -r requirements.txt'
    }

    # 7-8. Start CRM Admin (3001) and Client Portal (3002) frontends.
    # --strictPort: fail visibly instead of silently moving to another port.
    $frontend = Join-Path $CrmDir 'frontend'
    if (Test-Path (Join-Path $frontend 'node_modules\vite\bin\vite.js')) {
      Write-Host '      Starting CRM Admin Frontend (Vite port 3001)...' -ForegroundColor White
      Start-StackProcess 'crm-admin' $node 'node_modules\vite\bin\vite.js --port 3001 --strictPort' $frontend @{ CI = 'true' }
      Write-Host '      Starting CRM Client Portal (Vite port 3002)...' -ForegroundColor White
      Start-StackProcess 'crm-client' $node 'node_modules\vite\bin\vite.js --port 3002 --strictPort' $frontend @{ CI = 'true' }
    } else {
      Write-Host '  ! CRM frontend packages missing. Run once: cd frontend; npm install' -ForegroundColor Yellow
    }
  } else {
    Write-Host '[6/6] No CRM checkout found (set CRM_DIR), skipping CRM backend and frontend.' -ForegroundColor DarkGray
  }

  # Wait for critical services to answer HTTP health checks
  Write-Host ''
  Write-Host 'Waiting for endpoints to be ready...' -ForegroundColor DarkGray
  Wait-Http 'http://127.0.0.1:3000/health' | Out-Null
  Wait-Http 'http://127.0.0.1:8765/healthz' | Out-Null
  if ($CrmDir) {
    Wait-Http 'http://127.0.0.1:8000/docs' | Out-Null
    Wait-Http 'http://127.0.0.1:3001' | Out-Null
    Wait-Http 'http://127.0.0.1:3002/login' | Out-Null
  }
  if ($WithTunnels) {
    $streamUrl = Get-EnvValue 'PUBLIC_STREAM_URL'
    $apiUrl = Get-EnvValue 'PUBLIC_API_URL'
    if ($streamUrl) { Wait-Http "$streamUrl/healthz" 40 | Out-Null }
    if ($apiUrl) { Wait-Http "$apiUrl/health" 40 | Out-Null }
  }

  # Show live health dashboard
  Show-Status

  Write-Host '====================================================' -ForegroundColor Green
  Write-Host '   All Voice & CRM Platform Services Are Running!  ' -ForegroundColor Green
  Write-Host '====================================================' -ForegroundColor Green
  Write-Host '  CRM Super Admin & Training Room: http://localhost:3001'
  Write-Host '  CRM Client Portal:              http://localhost:3002/login'
  Write-Host '  CRM Backend Swagger Docs:       http://localhost:8000/docs'
  Write-Host '  Voice Agent API Health:         http://localhost:3000/health'
  Write-Host '  Stream Server WebSocket:        ws://localhost:8765'
  Write-Host ''
  Write-Host "  Logs directory: $Logs\" -ForegroundColor DarkGray
  if (-not $WithTunnels -and -not (Test-Alive 'tunnel-api')) {
    Write-Host '  No public tunnels: phone calls will fail. Start with: .\agent\scripts\start-all.ps1 -WithTunnels' -ForegroundColor Yellow
  }
  Write-Host '  To stop all services: .\agent\scripts\start-all.ps1 stop' -ForegroundColor DarkGray
  Write-Host '  To check status:      .\agent\scripts\start-all.ps1 status' -ForegroundColor DarkGray
  Write-Host ''
}

switch ($Command) {
  'start' { Start-All }
  'stop' { Stop-All -IncludeTunnels }
  'status' { Show-Status }
  'restart' {
    Stop-All
    Start-Sleep -Seconds 1
    Start-All
  }
  'logs' {
    if ($Name) {
      Get-Content -Path (Join-Path $Logs "$Name.log") -Tail 50 -Wait -Encoding UTF8
    } else {
      foreach ($f in (Get-ChildItem -Path $Logs -Filter '*.log' | Sort-Object Name)) {
        Write-Host "==> $($f.Name) <==" -ForegroundColor Cyan
        Get-Content -Path $f.FullName -Tail 15 -Encoding UTF8
      }
      Write-Host ''
      Write-Host 'Follow one log: .\agent\scripts\start-all.ps1 logs api   (api, stream, worker, crm-backend, crm-admin, crm-client; errors: api.err, stream.err, ...)' -ForegroundColor DarkGray
    }
  }
}
