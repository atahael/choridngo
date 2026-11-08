# Start only this checkout's API and Next.js processes; Ctrl+C stops both trees.
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
$nextPath = Join-Path $projectRoot 'frontend\node_modules\next\dist\bin\next'
$nodePath = (Get-Command node -ErrorAction Stop).Source
if (-not (Test-Path -LiteralPath $pythonPath)) { throw 'Create .venv and install backend dependencies first; see README.md.' }
if (-not (Test-Path -LiteralPath $nextPath)) { throw 'Run npm ci inside frontend first; see README.md.' }
# Next.js does not read a parent-directory .env. Import just its server-side
# upstream setting as data; never execute a configuration file as a script.
$envFilePath = Join-Path $projectRoot '.env'
if (-not $env:BACKEND_URL -and (Test-Path -LiteralPath $envFilePath)) {
    $upstreamLine = Get-Content -LiteralPath $envFilePath | Where-Object { $_ -match '^\s*BACKEND_URL\s*=' } | Select-Object -Last 1
    if ($upstreamLine) {
        $upstreamValue = ($upstreamLine -split '=', 2)[1].Trim().Trim('"').Trim("'")
        if ($upstreamValue) { $env:BACKEND_URL = $upstreamValue }
    }
}
$logPath = Join-Path $projectRoot '.logs'
New-Item -ItemType Directory -Path $logPath -Force | Out-Null
$apiProcess = $null
$webProcess = $null
try {
    $apiProcess = Start-Process -FilePath $pythonPath -ArgumentList @('-m', 'uvicorn', 'backend.main:app', '--host', '127.0.0.1', '--port', '8000') -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logPath 'api.out.log') -RedirectStandardError (Join-Path $logPath 'api.err.log')
    $webProcess = Start-Process -FilePath $nodePath -ArgumentList @(('"' + $nextPath + '"'), 'dev', '--hostname', '127.0.0.1', '--port', '3000') -WorkingDirectory (Join-Path $projectRoot 'frontend') -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logPath 'frontend.out.log') -RedirectStandardError (Join-Path $logPath 'frontend.err.log')
    Write-Host 'Choridngo: http://localhost:3000'
    Write-Host 'API docs:  http://127.0.0.1:8000/docs'
    Write-Host 'Logs: .logs/ | Press Ctrl+C to stop both services.'
    while (-not $apiProcess.HasExited -and -not $webProcess.HasExited) { Start-Sleep -Seconds 1 }
    throw 'A service exited. Inspect .logs/api.err.log and .logs/frontend.err.log.'
}
finally {
    foreach ($process in @($apiProcess, $webProcess)) {
        if ($null -ne $process -and -not $process.HasExited) {
            # Stop the exact process trees created above, including Next.js workers.
            & taskkill.exe /PID $process.Id /T /F 2>$null | Out-Null
        }
    }
}
