param(
    [string]$Python = "python",
    [switch]$SkipFrontend
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$VenvPython = Join-Path $Backend ".venv\Scripts\python.exe"

function Invoke-Step {
    param([string]$Label, [string]$Executable, [string[]]$Arguments, [string]$WorkDir)
    Write-Host ""
    Write-Host "==> $Label" -ForegroundColor Cyan
    Push-Location $WorkDir
    try {
        & $Executable @Arguments
        if ($LASTEXITCODE -ne 0) {
            throw "$Label failed with exit code $LASTEXITCODE"
        }
    }
    finally {
        Pop-Location
    }
}

if (-not (Test-Path (Join-Path $Root ".env"))) {
    Copy-Item (Join-Path $Root ".env.example") (Join-Path $Root ".env")
    Write-Host "Created .env from .env.example (zero-key demo mode)." -ForegroundColor Green
}

if (-not (Test-Path $VenvPython)) {
    Invoke-Step -Label "Creating backend virtual environment" -Executable $Python `
        -Arguments @("-m", "venv", (Join-Path $Backend ".venv")) -WorkDir $Backend
}

Invoke-Step -Label "Installing backend dependencies" -Executable $VenvPython `
    -Arguments @("-m", "pip", "install", "--upgrade", "pip") -WorkDir $Backend
Invoke-Step -Label "Installing backend requirements" -Executable $VenvPython `
    -Arguments @("-m", "pip", "install", "-r", "requirements-dev.txt") -WorkDir $Backend

if (-not $SkipFrontend) {
    Invoke-Step -Label "Installing frontend dependencies" -Executable "npm" `
        -Arguments @("ci", "--no-audit", "--no-fund") -WorkDir $Frontend
}

Write-Host ""
Write-Host "Setup complete. Start PostgreSQL (pgvector), then run scripts\dev.ps1." -ForegroundColor Green
Write-Host "Tip: 'docker compose up -d db' starts only the database for native Windows development."
