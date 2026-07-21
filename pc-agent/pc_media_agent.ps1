<#
    home-sync PC agent  (runs on the gaming PC)

    Exposes this PC's Windows media state as JSON so the OnePlus 6 hub can poll
    it. Detects play/pause/title for anything using Windows' System Media
    Transport Controls: VLC, mpv, MPC-HC, Spotify, and browsers playing
    Netflix / YouTube / Prime / Disney+ (Edge, Chrome, Firefox).

    The phone just does:  GET http://<this-pc>:8787/state
    Response: {"state":"playing","title":"Interstellar","app":"vlc.exe"}
              {"state":"paused","title":"...","app":"..."}
              {"state":"idle"}

    RUN:
        Right-click -> Run with PowerShell   (or)
        powershell -ExecutionPolicy Bypass -File pc_media_agent.ps1

    First run may need ONE of:
      * run as Administrator, OR
      * one-time (as admin):  netsh http add urlacl url=http://+:8787/ user=Everyone
    Then it runs fine as a normal user.
#>

param(
    [int]$Port = 8787
)

Add-Type -AssemblyName System.Runtime.WindowsRuntime

# --- WinRT async bridge -----------------------------------------------------
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
                   $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]

function Await($op, $type) {
    $t = $asTaskGeneric.MakeGenericMethod($type).Invoke($null, @($op))
    $t.Wait(-1) | Out-Null
    $t.Result
}

$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media, ContentType = WindowsRuntime]
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties, Windows.Media, ContentType = WindowsRuntime]
$mgrType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]
$propType = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties]

$Manager = Await ($mgrType::RequestAsync()) ($mgrType)
if ($null -eq $Manager) { Write-Host "ERROR: could not get media manager"; exit 1 }

# PlaybackStatus enum -> our states
$StateMap = @{ 4 = 'playing'; 5 = 'paused'; 0 = 'idle'; 1 = 'idle'; 2 = 'stopped'; 3 = 'stopped' }

function Get-MediaState {
    $current = $Manager.GetCurrentSession()
    if ($null -eq $current) { return @{ state = 'idle' } }

    $info = $current.GetPlaybackInfo()
    $status = [int]$info.PlaybackStatus
    $state = $StateMap[$status]
    if (-not $state) { $state = 'idle' }

    $title = $null
    try {
        $p = Await ($current.TryGetMediaPropertiesAsync()) ($propType)
        if ($p) { $title = $p.Title }
    } catch {}

    $app = $current.SourceAppUserModelId
    return @{ state = $state; title = $title; app = $app }
}

function To-Json($h) {
    # tiny hand-rolled JSON so it works on every PowerShell version
    $parts = @()
    foreach ($k in $h.Keys) {
        $v = $h[$k]
        if ($null -eq $v) { $parts += """$k"":null" }
        else {
            $s = ([string]$v) -replace '\\', '\\' -replace '"', '\"'
            $parts += """$k"":""$s"""
        }
    }
    '{' + ($parts -join ',') + '}'
}

# --- HTTP server ------------------------------------------------------------
$listener = New-Object System.Net.HttpListener
$prefix = "http://+:$Port/"
try {
    $listener.Prefixes.Add($prefix)
    $listener.Start()
} catch {
    Write-Host "Could not bind $prefix as this user." -ForegroundColor Yellow
    Write-Host "Run once as admin:  netsh http add urlacl url=http://+:$Port/ user=Everyone" -ForegroundColor Yellow
    Write-Host "Falling back to localhost only (phone won't reach it)..." -ForegroundColor Yellow
    $listener = New-Object System.Net.HttpListener
    $listener.Prefixes.Add("http://localhost:$Port/")
    $listener.Start()
}

$ips = (Get-NetIPAddress -AddressFamily IPv4 |
        Where-Object { $_.IPAddress -like '192.168.*' -or $_.IPAddress -like '10.*' } |
        Select-Object -Expand IPAddress) -join ', '
Write-Host "home-sync PC agent listening on port $Port" -ForegroundColor Green
Write-Host "Phone should poll:  http://$ips`:$Port/state" -ForegroundColor Green
Write-Host "Ctrl+C to stop." -ForegroundColor DarkGray

while ($listener.IsListening) {
    try {
        $ctx = $listener.GetContext()
        $resp = $ctx.Response
        $resp.Headers.Add("Access-Control-Allow-Origin", "*")
        if ($ctx.Request.Url.AbsolutePath -eq '/state') {
            $json = To-Json (Get-MediaState)
        } else {
            $json = To-Json @{ ok = 'home-sync-pc-agent'; try = '/state' }
        }
        $buf = [Text.Encoding]::UTF8.GetBytes($json)
        $resp.ContentType = 'application/json'
        $resp.ContentLength64 = $buf.Length
        $resp.OutputStream.Write($buf, 0, $buf.Length)
        $resp.OutputStream.Close()
    } catch {
        Write-Host "req error: $($_.Exception.Message)" -ForegroundColor DarkYellow
    }
}
