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
    # an update that was cut off (the PC went off, say): finish it, or put the version before it back
    $state = Join-Path $root ".sfs-backup\state.json"
    $guard = Join-Path $root ".sfs-backup\guard.py"
    if ((Test-Path $state) -and (Test-Path $guard) -and
        ((Get-Content $state -Raw) -match '"state": "(applying|pending)"')) {
        $p = Start-Process -FilePath $py -ArgumentList "`"$guard`" --guard `"$root`" 8765" -WorkingDirectory $root `
            -WindowStyle Hidden -PassThru
        $p.WaitForExit(120000) | Out-Null
        for ($i = 0; $i -lt 40 -and -not (Test-Studio); $i++) { Start-Sleep -Milliseconds 250 }
    }
}
if (-not (Test-Studio)) {
    $log = Join-Path $root "editor\studio.log"
    Start-Process -FilePath $py -ArgumentList "`"$root\editor\server.py`"" -WorkingDirectory $root `
        -WindowStyle Hidden -RedirectStandardError $log
    for ($i = 0; $i -lt 40 -and -not (Test-Studio); $i++) { Start-Sleep -Milliseconds 250 }
}
Start-Process $url
