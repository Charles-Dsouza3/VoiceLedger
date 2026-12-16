$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$existing = Join-Path $PSScriptRoot "..\..\work\venv\Scripts\python.exe"
$model = Join-Path $PSScriptRoot "..\..\work\small"
if (Test-Path $existing) {
    $python = (Resolve-Path $existing).Path
    if (Test-Path "$model\model.bin") { $env:WHISPER_MODEL_SIZE = (Resolve-Path $model).Path }
}
if (!(Test-Path $python)) {
    python -m venv .venv
    if ($LASTEXITCODE) { throw "Python 3.11 is required" }
    & $python -m pip install -r backend/requirements.txt
    if ($LASTEXITCODE) { throw "Dependency installation failed" }
}
Get-Command ffmpeg -ErrorAction Stop | Out-Null
Set-Location frontend
if (!(Test-Path node_modules/next)) {
    npm.cmd ci
    if ($LASTEXITCODE) { throw "npm ci failed" }
}
if (!(Test-Path .next/BUILD_ID)) {
    npm.cmd run build
    if ($LASTEXITCODE) { throw "Frontend build failed" }
}
$api = Start-Process -FilePath $python -WorkingDirectory "$PSScriptRoot\backend" -ArgumentList "-m uvicorn app.local:app --host 127.0.0.1 --port 8000" -WindowStyle Hidden -PassThru
try {
    Write-Host "Open http://127.0.0.1:3000 once both services are ready. Press Ctrl+C to stop."
    npm.cmd start
} finally {
    if (!$api.HasExited) { Stop-Process -Id $api.Id }
}
