param(
    [int]$Port = 1324,
    [Parameter(Mandatory = $true)][string]$CloudflaredPath
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$runtime = Join-Path $root '.runtime'
New-Item -ItemType Directory -Path $runtime -Force | Out-Null
if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
    throw "Port $Port is already in use; no existing process was stopped."
}
$python = Join-Path $root '.venv\Scripts\python.exe'
$serverDir = Join-Path $root 'uzmax_server'
$server = Start-Process -FilePath $python -ArgumentList @('public_access.py','--host','0.0.0.0','--port',"$Port") -WorkingDirectory $serverDir -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtime 'server.out.log') -RedirectStandardError (Join-Path $runtime 'server.err.log') -PassThru
$state = @{port=$Port;server_pid=$server.Id;local_url="http://127.0.0.1:$Port/"}
$state | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtime 'public-state.json') -Encoding UTF8
$ready = $false
for ($i=0; $i -lt 90; $i++) {
    if ($server.HasExited) { throw 'Server stopped. Read .runtime/server.err.log.' }
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/health" -TimeoutSec 2
        if ($health.status -eq 'ok') { $ready=$true; break }
    } catch {}
    Start-Sleep -Seconds 1
}
if (-not $ready) { throw 'Server has not become ready. Read .runtime/server.err.log.' }
$state.server_launcher_pid = $server.Id
$state.server_pid = (Get-NetTCPConnection -State Listen -LocalPort $Port | Select-Object -First 1).OwningProcess
$config = Join-Path $PSScriptRoot 'public-tunnel.yml'
$tunnel = Start-Process -FilePath $CloudflaredPath -ArgumentList @('--no-autoupdate','tunnel','--config',('"'+$config+'"'),'--url',"http://127.0.0.1:$Port",'--http-host-header','robomed-public.local','--protocol','http2','--metrics','127.0.0.1:0') -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runtime 'tunnel.out.log') -RedirectStandardError (Join-Path $runtime 'tunnel.err.log') -PassThru
$state.tunnel_pid = $tunnel.Id
$state | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtime 'public-state.json') -Encoding UTF8
for ($i=0; $i -lt 60; $i++) {
    if ($tunnel.HasExited) { throw 'Tunnel stopped. Read .runtime/tunnel.err.log.' }
    $log = Get-Content -LiteralPath (Join-Path $runtime 'tunnel.err.log') -Raw -ErrorAction SilentlyContinue
    if ($log -match 'https://[a-z0-9-]+\.trycloudflare\.com') {
        $state.public_url=$Matches[0]
        $state | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $runtime 'public-state.json') -Encoding UTF8
        [PSCustomObject]$state
        exit 0
    }
    Start-Sleep -Seconds 1
}
throw 'Tunnel link is not ready. Read .runtime/tunnel.err.log.'
