# Start all Agent Guard services locally on Windows (PowerShell 5.1+ or 7).
# Usage (from the repo root, venv activated):   .\scripts\run_all.ps1
# Ctrl+C stops every service. Logs go to .\logs\<name>.log
# Note: this file is ASCII-only on purpose (PowerShell 5.1 misreads UTF-8 without BOM).

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { $python = "python" }

$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
# Yvelaferi card payments go to the real Flitt sandbox (public test merchant, no keys).
# For the offline mock bank:  $env:STORE_PAYMENT_MODE = "mock"; .\scripts\run_all.ps1
if (-not $env:STORE_PAYMENT_MODE) { $env:STORE_PAYMENT_MODE = "flitt" }
Write-Host "Yvelaferi card payments: STORE_PAYMENT_MODE=$($env:STORE_PAYMENT_MODE)"
New-Item -ItemType Directory -Force -Path (Join-Path $root "logs") | Out-Null

$services = @(
    @{ Name = "mandate";  Args = @("-m", "uvicorn", "mandate.api:app", "--port", "8001") },
    @{ Name = "firewall"; Args = @("-m", "uvicorn", "firewall.api:app", "--port", "8002") },
    @{ Name = "payment";  Args = @("-m", "uvicorn", "payment_adapter.api:app", "--port", "8003") },
    @{ Name = "audit";    Args = @("-m", "uvicorn", "audit.api:app", "--port", "8004") },
    @{ Name = "store_a";  Args = @("-m", "merchants.server", "store_a") },
    @{ Name = "store_b";  Args = @("-m", "merchants.server", "store_b") },
    @{ Name = "store_c";  Args = @("-m", "merchants.server", "store_c") },
    @{ Name = "my_store"; Args = @("-m", "uvicorn", "server.app:create_app", "--factory", "--port", "8000"); Dir = "my-store" },
    @{ Name = "store_main"; Args = @("-m", "merchants.my_store") },
    @{ Name = "delivery"; Args = @("-m", "uvicorn", "server.app:create_app", "--factory", "--port", "8012"); Dir = "delivery-app" },
    @{ Name = "crypto";   Args = @("-m", "uvicorn", "server.app:create_app", "--factory", "--port", "8011"); Dir = "crypto-shop" },
    @{ Name = "ui";       Args = @("-m", "streamlit", "run", "ui/app.py", "--server.address", "127.0.0.1", "--server.port", "8501", "--server.headless", "true") }
)

$procs = @()
try {
    foreach ($s in $services) {
        $log = Join-Path $root "logs\$($s.Name).log"
        $err = Join-Path $root "logs\$($s.Name).err.log"
        $dir = if ($s.Dir) { Join-Path $root $s.Dir } else { $root }
        $p = Start-Process -FilePath $python -ArgumentList $s.Args -WorkingDirectory $dir `
            -NoNewWindow -PassThru -RedirectStandardOutput $log -RedirectStandardError $err
        $procs += $p
        Write-Host ("started {0,-9} pid {1}" -f $s.Name, $p.Id)
    }
    Write-Host ""
    Write-Host "Store    http://127.0.0.1:8000  (my-store)"
    Write-Host "Mandate  http://127.0.0.1:8001/docs"
    Write-Host "Firewall http://127.0.0.1:8002/docs"
    Write-Host "Payment  http://127.0.0.1:8003/docs"
    Write-Host "Audit    http://127.0.0.1:8004/docs"
    Write-Host "Stores   http://127.0.0.1:8101/mcp  http://127.0.0.1:8102/mcp  http://127.0.0.1:8103/mcp"
    Write-Host "UI       http://127.0.0.1:8501"
    Write-Host "Chqara   http://127.0.0.1:8012  (delivery + taxi, admin: /admin)"
    Write-Host "Crypto   http://127.0.0.1:8011  (crypto-shop)"
    Write-Host "Logs in .\logs   Press Ctrl+C to stop."
    while ($true) {
        foreach ($p in $procs) {
            if ($p.HasExited) { Write-Warning "process $($p.Id) exited (code $($p.ExitCode)); see .\logs" }
        }
        $procs = @($procs | Where-Object { -not $_.HasExited })
        if ($procs.Count -eq 0) { break }
        Start-Sleep -Seconds 2
    }
}
finally {
    foreach ($p in $procs) {
        if (-not $p.HasExited) {
            # /T kills the child tree (uvicorn/streamlit workers), /F forces it
            taskkill /PID $p.Id /T /F 2>$null | Out-Null
        }
    }
    Write-Host "all services stopped"
}
