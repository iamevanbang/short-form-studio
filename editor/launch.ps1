# Starts Short Form Studio (if it isn't already running) and opens it in your browser.
# Used by the desktop shortcut.
$url  = "http://127.0.0.1:8765"   # not "localhost": Windows PowerShell tries IPv6 first and times out
$root = Split-Path -Parent $PSScriptRoot   # the shorts folder

function Test-Studio {
    try { Invoke-WebRequest "$url/api/projects" -UseBasicParsing -TimeoutSec 2 | Out-Null; return $true }
    catch { return $false }
}

if (-not (Test-Studio)) {
    $py = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
    if (-not $py) { $py = (Get-Command python).Source }
    $log = Join-Path $root "editor\studio.log"
    Start-Process -FilePath $py -ArgumentList "`"$root\editor\server.py`"" -WorkingDirectory $root `
        -WindowStyle Hidden -RedirectStandardError $log
    for ($i = 0; $i -lt 40 -and -not (Test-Studio); $i++) { Start-Sleep -Milliseconds 250 }
}
Start-Process $url
