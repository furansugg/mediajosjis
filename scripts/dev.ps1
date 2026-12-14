$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

Write-Host "Starting MediaJosJis Backend (FastAPI) & Frontend (Vite/Bun)..." -ForegroundColor Cyan

$backend = Start-Process -FilePath "uv" -ArgumentList @("run", "mediajosjis", "server", "--host", "127.0.0.1", "--port", "8000", "--reload") -WorkingDirectory (Join-Path $Root "backend") -NoNewWindow -PassThru
$frontend = Start-Process -FilePath "bun" -ArgumentList @("run", "dev") -WorkingDirectory (Join-Path $Root "frontend") -NoNewWindow -PassThru

Write-Host "Backend API : http://127.0.0.1:8000" -ForegroundColor Green
Write-Host "Web UI      : http://127.0.0.1:5173" -ForegroundColor Green
Write-Host "Press Ctrl+C to stop both services." -ForegroundColor Yellow

try {
    Wait-Process -Id $backend.Id, $frontend.Id
} finally {
    if (!$backend.HasExited) { Stop-Process -Id $backend.Id -Force -ErrorAction SilentlyContinue }
    if (!$frontend.HasExited) { Stop-Process -Id $frontend.Id -Force -ErrorAction SilentlyContinue }
}
