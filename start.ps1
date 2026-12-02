<#
.SYNOPSIS
  Starts CreatorPulse locally (no Docker): API on http://localhost:8000, dashboard on http://localhost:3000.
  Each part opens in its own window. Stop with .\stop.ps1 (or close both windows).
#>
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"

function Test-Port([int]$port) { [bool](Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) }

if (-not (Test-Path $python)) {
    Write-Host "First run: creating backend\.venv and installing requirements..."
    python -m venv (Join-Path $backend ".venv")
    & $python -m pip install --quiet --upgrade pip
    & $python -m pip install --quiet -r (Join-Path $backend "requirements.txt")
}
if (-not (Test-Path (Join-Path $frontend "node_modules"))) {
    Write-Host "First run: installing frontend packages..."
    Push-Location $frontend; try { npm install } finally { Pop-Location }
}

# Settings come from the root .env; child windows inherit these environment variables.
$envFile = Join-Path $root ".env"
if (Test-Path $envFile) {
    Get-Content $envFile | Where-Object { $_ -match '^\s*[A-Za-z_][A-Za-z0-9_]*\s*=' } | ForEach-Object {
        $key, $value = $_ -split '=', 2
        [Environment]::SetEnvironmentVariable($key.Trim(), $value.Trim().Trim('"'))
    }
}
if (-not $env:DATABASE_URL) { $env:DATABASE_URL = "sqlite:///./creatorpulse.db" }
$env:BACKEND_URL = "http://localhost:8000"

if (Test-Port 8000) {
    Write-Host "API already running on port 8000"
} else {
    Write-Host "Applying database migrations..."
    Push-Location $backend; try { & $python -m alembic upgrade head } finally { Pop-Location }
    Start-Process powershell -WorkingDirectory $backend -ArgumentList @(
        "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle = 'CreatorPulse API :8000'; & '$python' -m uvicorn app.main:app --port 8000"
    )
}
if (Test-Port 3000) {
    Write-Host "Dashboard already running on port 3000"
} else {
    Start-Process powershell -WorkingDirectory $frontend -ArgumentList @(
        "-NoExit", "-Command", "`$host.UI.RawUI.WindowTitle = 'CreatorPulse UI :3000'; npm run dev"
    )
}

Write-Host "Waiting for CreatorPulse to respond..."
$deadline = (Get-Date).AddSeconds(180)
while ((Get-Date) -lt $deadline) {
    try {
        Invoke-WebRequest "http://localhost:8000/docs" -UseBasicParsing -TimeoutSec 5 | Out-Null
        Invoke-WebRequest "http://localhost:3000" -UseBasicParsing -TimeoutSec 30 | Out-Null
        Write-Host "CreatorPulse is running:"
        Write-Host "  Dashboard: http://localhost:3000"
        Write-Host "  API docs:  http://localhost:8000/docs"
        Start-Process "http://localhost:3000"
        return
    } catch { Start-Sleep 3 }
}
Write-Warning "CreatorPulse did not respond within 3 minutes; check the 'CreatorPulse API' and 'CreatorPulse UI' windows."
