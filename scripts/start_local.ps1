<#
.SYNOPSIS
    Starts the Business Decision Intelligence (BDI) local development stack.
.DESCRIPTION
    Ensures PostgreSQL 16 (port 5435) is running via Docker Compose if needed,
    launches FastAPI (port 8003) and Nuxt 3 (port 3003), verifies service
    health endpoints, and prints live operational status.
#>
[CmdletBinding()]
param(
    [switch]$SkipPostgres,
    [switch]$SeedIfEmpty,
    [switch]$ProductionPreview,
    [switch]$Wait,
    [int]$PostgresPort = 5435,
    [int]$BackendPort = 8003,
    [int]$FrontendPort = 3003
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$PythonExe = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$FrontendDir = Join-Path $RepoRoot "frontend"
$EnvFile = Join-Path $RepoRoot ".env"
$EnvExample = Join-Path $RepoRoot ".env.example"

function Test-TcpPort {
    param(
        [string]$HostName = "127.0.0.1",
        [int]$Port
    )
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $async = $client.BeginConnect($HostName, $Port, $null, $null)
        if ($async.AsyncWaitHandle.WaitOne(500, $false)) {
            $client.EndConnect($async)
            return $true
        }
        return $false
    }
    catch {
        return $false
    }
    finally {
        $client.Close()
    }
}

function Wait-HttpReady {
    param(
        [string]$Url,
        [int]$TimeoutSeconds = 60,
        [System.Diagnostics.Process]$Process = $null
    )
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        if ($null -ne $Process -and $Process.HasExited) {
            return $false
        }
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($resp.StatusCode -ge 200 -and $resp.StatusCode -lt 400) {
                return $true
            }
        }
        catch {
            Start-Sleep -Milliseconds 750
        }
    }
    return $false
}

if (-not (Test-Path $PythonExe)) {
    throw "Python virtual environment not found at '$PythonExe'. Create it with: py -3.12 -m venv .venv && .\.venv\Scripts\python.exe -m pip install -r requirements.txt"
}

if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "[setup] Created .env from .env.example" -ForegroundColor Cyan
}

$startedProcesses = @()
$backendStdout = Join-Path $env:TEMP "bdi-backend-$BackendPort.out.log"
$backendStderr = Join-Path $env:TEMP "bdi-backend-$BackendPort.err.log"
$frontendStdout = Join-Path $env:TEMP "bdi-frontend-$FrontendPort.out.log"
$frontendStderr = Join-Path $env:TEMP "bdi-frontend-$FrontendPort.err.log"

try {
    # 1. PostgreSQL 16 (port 5435)
    if (-not $SkipPostgres) {
        if (Test-TcpPort -Port $PostgresPort) {
            Write-Host "[postgres] PostgreSQL already listening on 127.0.0.1:$PostgresPort" -ForegroundColor Green
        }
        else {
            Write-Host "[postgres] Starting PostgreSQL 16 container (port $PostgresPort)..." -ForegroundColor Cyan
            Push-Location $RepoRoot
            try {
                & docker compose up -d postgres
                if ($LASTEXITCODE -ne 0) {
                    throw "docker compose up -d postgres failed with exit code $LASTEXITCODE"
                }
            }
            finally {
                Pop-Location
            }

            $pgDeadline = (Get-Date).AddSeconds(60)
            $pgReady = $false
            while ((Get-Date) -lt $pgDeadline) {
                $healthStatus = ""
                try {
                    $rawStatus = & docker inspect --format "{{.State.Health.Status}}" bdi-postgres 2>$null
                    if ($null -ne $rawStatus) {
                        $healthStatus = ("$rawStatus").Trim()
                    }
                }
                catch {
                    $healthStatus = ""
                }
                if ($healthStatus -eq "healthy" -and (Test-TcpPort -Port $PostgresPort)) {
                    $pgReady = $true
                    break
                }
                Start-Sleep -Seconds 1
            }
            if (-not $pgReady) {
                throw "PostgreSQL did not become healthy on port $PostgresPort within 60 seconds."
            }
            Write-Host "[postgres] PostgreSQL 16 is healthy on 127.0.0.1:$PostgresPort" -ForegroundColor Green
        }
    }

    # 2. FastAPI Backend (port 8003)
    $backendHealthUrl = "http://127.0.0.1:$BackendPort/api/health"
    $backendProc = $null
    if (Wait-HttpReady -Url $backendHealthUrl -TimeoutSeconds 2) {
        Write-Host "[backend]  FastAPI already healthy at $backendHealthUrl" -ForegroundColor Green
    }
    else {
        Write-Host "[backend]  Starting FastAPI on http://127.0.0.1:$BackendPort ..." -ForegroundColor Cyan
        $backendProc = Start-Process -FilePath $PythonExe `
            -ArgumentList @("-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "$BackendPort") `
            -WorkingDirectory $RepoRoot `
            -RedirectStandardOutput $backendStdout `
            -RedirectStandardError $backendStderr `
            -WindowStyle Hidden `
            -PassThru
        $startedProcesses += $backendProc

        if (-not (Wait-HttpReady -Url $backendHealthUrl -TimeoutSeconds 45 -Process $backendProc)) {
            $errTail = if (Test-Path $backendStderr) { (Get-Content $backendStderr -Tail 20) -join "`n" } else { "" }
            throw "FastAPI failed to become healthy at $backendHealthUrl.`n$errTail"
        }
        Write-Host "[backend]  FastAPI started (PID $($backendProc.Id))" -ForegroundColor Green
    }

    $health = Invoke-RestMethod -Uri $backendHealthUrl -UseBasicParsing -TimeoutSec 5
    $loadedScenarios = @($health.loaded_scenarios)
    if ($SeedIfEmpty -and $loadedScenarios.Count -eq 0) {
        Write-Host "[seed]     No scenarios loaded; generating seed=42 fixtures, loading PostgreSQL, and writing benchmark cache..." -ForegroundColor Cyan
        Push-Location $RepoRoot
        try {
            & $PythonExe -m data_gen.generator --seed 42
            if ($LASTEXITCODE -ne 0) { throw "data_gen.generator failed with exit code $LASTEXITCODE" }
            & $PythonExe -m data_gen.load_scenario --all --replace
            if ($LASTEXITCODE -ne 0) { throw "data_gen.load_scenario failed with exit code $LASTEXITCODE" }
            & $PythonExe -m eval.run_benchmark --modes with_challenge without_challenge --write-cache
            if ($LASTEXITCODE -ne 0) { throw "eval.run_benchmark failed with exit code $LASTEXITCODE" }
        }
        finally {
            Pop-Location
        }
        $health = Invoke-RestMethod -Uri $backendHealthUrl -UseBasicParsing -TimeoutSec 5
        $loadedScenarios = @($health.loaded_scenarios)
    }

    # 3. Nuxt 3 Frontend (port 3003)
    $frontendUrl = "http://127.0.0.1:$FrontendPort"
    $frontendProc = $null
    if (Wait-HttpReady -Url $frontendUrl -TimeoutSeconds 2) {
        Write-Host "[frontend] Nuxt 3 already reachable at $frontendUrl" -ForegroundColor Green
    }
    else {
        $npmCmd = (Get-Command npm.cmd -ErrorAction Stop).Source
        if (-not (Test-Path (Join-Path $FrontendDir "node_modules"))) {
            Write-Host "[frontend] Installing frontend dependencies (npm install)..." -ForegroundColor Cyan
            Push-Location $FrontendDir
            try {
                & $npmCmd install
                if ($LASTEXITCODE -ne 0) { throw "npm install failed with exit code $LASTEXITCODE" }
            }
            finally {
                Pop-Location
            }
        }

        $env:NUXT_PUBLIC_API_BASE = "http://127.0.0.1:$BackendPort"
        $env:HOST = "127.0.0.1"
        $env:PORT = "$FrontendPort"
        $env:NITRO_HOST = "127.0.0.1"
        $env:NITRO_PORT = "$FrontendPort"

        if ($ProductionPreview) {
            Write-Host "[frontend] Building Nuxt 3 production bundle..." -ForegroundColor Cyan
            Push-Location $FrontendDir
            try {
                & $npmCmd run build
                if ($LASTEXITCODE -ne 0) { throw "npm run build failed with exit code $LASTEXITCODE" }
            }
            finally {
                Pop-Location
            }
            $nodeExe = (Get-Command node -ErrorAction Stop).Source
            $serverEntry = Join-Path $FrontendDir ".output\server\index.mjs"
            Write-Host "[frontend] Starting Nuxt 3 production server on $frontendUrl ..." -ForegroundColor Cyan
            $frontendProc = Start-Process -FilePath $nodeExe `
                -ArgumentList @($serverEntry) `
                -WorkingDirectory $FrontendDir `
                -RedirectStandardOutput $frontendStdout `
                -RedirectStandardError $frontendStderr `
                -WindowStyle Hidden `
                -PassThru
        }
        else {
            Write-Host "[frontend] Starting Nuxt 3 dev server on $frontendUrl ..." -ForegroundColor Cyan
            if ($FrontendPort -eq 3003) {
                $frontendProc = Start-Process -FilePath $npmCmd `
                    -ArgumentList @("run", "dev") `
                    -WorkingDirectory $FrontendDir `
                    -RedirectStandardOutput $frontendStdout `
                    -RedirectStandardError $frontendStderr `
                    -WindowStyle Hidden `
                    -PassThru
            }
            else {
                $npxCmd = (Get-Command npx.cmd -ErrorAction Stop).Source
                $frontendProc = Start-Process -FilePath $npxCmd `
                    -ArgumentList @("nuxt", "dev", "--host", "127.0.0.1", "--port", "$FrontendPort") `
                    -WorkingDirectory $FrontendDir `
                    -RedirectStandardOutput $frontendStdout `
                    -RedirectStandardError $frontendStderr `
                    -WindowStyle Hidden `
                    -PassThru
            }
        }
        $startedProcesses += $frontendProc

        if (-not (Wait-HttpReady -Url $frontendUrl -TimeoutSeconds 90 -Process $frontendProc)) {
            $errTail = if (Test-Path $frontendStderr) { (Get-Content $frontendStderr -Tail 25) -join "`n" } else { "" }
            throw "Nuxt 3 failed to respond at $frontendUrl within 90 seconds.`n$errTail"
        }
        Write-Host "[frontend] Nuxt 3 started (PID $($frontendProc.Id))" -ForegroundColor Green
    }

    # 4. Health Summary Output
    $scenarioList = if ($loadedScenarios.Count -gt 0) {
        ($loadedScenarios -join ", ")
    }
    else {
        "(none - run .\scripts\run_checks.ps1 -ReloadData)"
    }
    $deptList = if (@($health.registered_departments).Count -gt 0) { (@($health.registered_departments) -join ", ") } else { "n/a" }

    Write-Host ""
    Write-Host "============================================================" -ForegroundColor DarkCyan
    Write-Host "  Business Decision Intelligence (BDI) - Local Stack Ready  " -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor DarkCyan
    Write-Host ("  PostgreSQL 16 : 127.0.0.1:{0} (status: {1})" -f $PostgresPort, $health.database)
    Write-Host ("  FastAPI       : http://127.0.0.1:{0} (health: {1})" -f $BackendPort, $health.status)
    Write-Host ("  OpenAPI Docs  : http://127.0.0.1:{0}/docs" -f $BackendPort)
    Write-Host ("  Nuxt 3 Web UI : http://127.0.0.1:{0}" -f $FrontendPort)
    Write-Host ("  Scenarios     : {0}" -f $scenarioList)
    Write-Host ("  Departments   : {0}" -f $deptList)
    Write-Host ("  Feature Flags : live_llm={0}, live_signals={1}" -f $health.live_llm_enabled, $health.live_signals_enabled)
    if ($startedProcesses.Count -gt 0) {
        $pids = ($startedProcesses | ForEach-Object { $_.Id }) -join ", "
        Write-Host ("  Started PIDs  : {0}" -f $pids)
        Write-Host ("  Logs          : {0} | {1}" -f $backendStdout, $frontendStdout)
        Write-Host ("  Stop Command  : Stop-Process -Id {0} -Force" -f $pids)
    }
    Write-Host "============================================================" -ForegroundColor DarkCyan

    if ($Wait -and $startedProcesses.Count -gt 0) {
        Write-Host "Press Ctrl+C to stop services started by this script..." -ForegroundColor Yellow
        while ($true) {
            Start-Sleep -Seconds 2
            foreach ($p in $startedProcesses) {
                if ($p.HasExited) {
                    throw "Managed process PID $($p.Id) exited unexpectedly with code $($p.ExitCode)."
                }
            }
        }
    }
}
finally {
    if ($Wait -and $startedProcesses.Count -gt 0) {
        Write-Host "`n[shutdown] Stopping managed BDI processes..." -ForegroundColor Yellow
        foreach ($p in $startedProcesses) {
            if ($null -ne $p -and -not $p.HasExited) {
                Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
            }
        }
    }
}
