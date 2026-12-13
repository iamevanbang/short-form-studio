# Short Form Studio: installs what setup\check.ps1 found missing. Only run it after the person has agreed.
#   powershell -NoProfile -ExecutionPolicy Bypass -File setup\install.ps1 -Python -FFmpeg -Packages -Model -Shortcut
# Each switch is one part; pass only the ones you need. Python and FFmpeg come from winget, which accepts each
# package's license agreement on the person's behalf (say so when asking them).
param([switch]$Python, [switch]$FFmpeg, [switch]$Packages, [switch]$Model, [switch]$Shortcut)
$ErrorActionPreference = 'Stop'
$app = Split-Path -Parent $PSScriptRoot
$failed = @()

function Update-PathFromRegistry {  # pick up what winget just installed, without reopening the terminal
    $m = [Environment]::GetEnvironmentVariable('Path', 'Machine'); $u = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$m;$u;$env:LOCALAPPDATA\Microsoft\WinGet\Links"
}
function Find-Python {
    foreach ($cand in @(@('py', '-3'), @('python'), @('python3'))) {
        $exe = $cand[0]; $a = @($cand | Select-Object -Skip 1)
        if (-not (Get-Command $exe -CommandType Application -ErrorAction SilentlyContinue)) { continue }
        $out = (& $exe @a -c "import sys; print(sys.version_info >= (3, 10)); print(sys.executable)") 2>$null
        if ($LASTEXITCODE -eq 0 -and $out -and $out[0] -eq 'True') { return $out[1] }
    }
    return $null
}
function Step($name, [scriptblock]$body) {
    Write-Output ''; Write-Output "== $name"
    try { & $body; Write-Output "   done: $name" } catch { Write-Output "   FAILED: $name - $($_.Exception.Message)"; $script:failed += $name }
}
function Invoke-Winget($id) {
    & winget install --exact --id $id --scope user --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
    if ($LASTEXITCODE -ne 0) {  # some packages have no per-user installer: try the default scope
        & winget install --exact --id $id --silent --accept-package-agreements --accept-source-agreements --disable-interactivity
    }
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne -1978335189) { throw "winget exited with $LASTEXITCODE" }  # -1978335189: already installed
    Update-PathFromRegistry
}

if ($Python) {
    Step 'Python 3.12 (winget: Python.Python.3.12)' {
        Invoke-Winget 'Python.Python.3.12'
        if (-not (Find-Python)) { throw 'installed, but Python 3.10+ still is not on PATH. Open a new terminal and run setup\check.ps1 again.' }
    }
}
if ($FFmpeg) {
    Step 'FFmpeg full build (winget: Gyan.FFmpeg)' {
        Invoke-Winget 'Gyan.FFmpeg'
        if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) { throw 'installed, but ffmpeg is not on PATH yet. Open a new terminal and run setup\check.ps1 again.' }
    }
}
$py = Find-Python
if ($Packages) {
    Step 'Python packages (requirements.txt)' {
        if (-not $py) { throw 'Python 3.10+ is needed first.' }
        & $py -m pip install --disable-pip-version-check -r (Join-Path $app 'requirements.txt')
        if ($LASTEXITCODE -ne 0) {
            & $py -m pip install --user --disable-pip-version-check -r (Join-Path $app 'requirements.txt')
            if ($LASTEXITCODE -ne 0) { throw "pip exited with $LASTEXITCODE" }
        }
    }
}
if ($Model) {
    Step 'Speech model small.en (~470 MB download)' {
        if (-not $py) { throw 'Python 3.10+ is needed first.' }
        & $py -c "from faster_whisper import WhisperModel; WhisperModel('small.en', device='cpu', compute_type='int8'); print('model ready')"
        if ($LASTEXITCODE -ne 0) { throw 'download failed' }
    }
}
if ($Shortcut) {
    Step 'Desktop shortcut' {
        $lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Short Form Studio.lnk'
        $s = (New-Object -ComObject WScript.Shell).CreateShortcut($lnk)
        $s.TargetPath = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
        $s.Arguments = "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$app\editor\launch.ps1`""
        $s.WorkingDirectory = $app
        $s.IconLocation = "$app\editor\logo.ico,0"
        $s.WindowStyle = 7
        $s.Description = 'Short Form Studio'
        $s.Save()
        Write-Output "   $lnk"
    }
}
Write-Output ''
if ($failed.Count) { Write-Output "Finished with problems: $($failed -join '; ')"; exit 1 } else { Write-Output 'All requested steps finished. Run setup\check.ps1 to confirm.' }
