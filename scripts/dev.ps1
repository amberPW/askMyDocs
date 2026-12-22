param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173,
    [switch]$Reload
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Backend = Join-Path $Root "backend"
$Frontend = Join-Path $Root "frontend"
$Python = Join-Path $Backend ".venv\Scripts\python.exe"

if (-not (Test-Path $Python)) {
    throw "Backend virtual environment not found. Run .\scripts\setup.ps1 first."
}
if (-not (Test-Path (Join-Path $Root ".env"))) {
    Copy-Item (Join-Path $Root ".env.example") (Join-Path $Root ".env")
    Write-Host "Created .env from .env.example (zero-key demo mode)." -ForegroundColor Yellow
}

$env:VITE_DEV_API_TARGET = "http://127.0.0.1:$BackendPort"
$uvicornArgs = @(
    "-m", "uvicorn", "app.main:app",
    "--host", "127.0.0.1",
    "--port", "$BackendPort"
)
if ($Reload) {
    $uvicornArgs += "--reload"
}

Write-Host "Starting backend  -> http://127.0.0.1:$BackendPort" -ForegroundColor Cyan
Write-Host "Starting frontend -> http://127.0.0.1:$FrontendPort" -ForegroundColor Cyan
$backendProcess = Start-Process -FilePath $Python -ArgumentList $uvicornArgs `
    -WorkingDirectory $Backend -PassThru -NoNewWindow

try {
    Push-Location $Frontend
    try {
        npm run dev -- --host 127.0.0.1 --port $FrontendPort
    }
    finally {
        Pop-Location
    }
}
finally {
    if ($backendProcess -and -not $backendProcess.HasExited) {
        Stop-Process -Id $backendProcess.Id -Force -ErrorAction SilentlyContinue
    }
}
