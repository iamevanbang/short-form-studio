# Short Form Studio: checks this computer for everything the studio needs. Changes nothing.
#   powershell -NoProfile -ExecutionPolicy Bypass -File setup\check.ps1
# Prints a readable report, then one line starting with SFS_CHECK_JSON for an AI assistant to read.
$ErrorActionPreference = 'SilentlyContinue'
$app = Split-Path -Parent $PSScriptRoot
$r = [ordered]@{}
function Add-Item($key, $ok, $detail, $need) { $r[$key] = [ordered]@{ ok = [bool]$ok; detail = "$detail"; need = $need } }

# Windows + winget (installs Python and FFmpeg)
$os = [Environment]::OSVersion.Version
Add-Item 'windows' ($os.Major -ge 10) "Windows $($os.Major).$($os.Minor) build $($os.Build)" 'Windows 10 or 11'
$wg = (& winget --version) 2>$null
Add-Item 'winget' ([bool]$wg) $(if ($wg) { "winget $wg" } else { 'not found' }) 'winget (App Installer from the Microsoft Store), used to install Python and FFmpeg'

# Python 3.10+ (skip the Microsoft Store placeholder that only opens the Store)
$py = $null; $pyVer = $null
foreach ($cand in @(@('py', '-3'), @('python'), @('python3'))) {
    $exe = $cand[0]; $args_ = @($cand | Select-Object -Skip 1)
    $cmd = Get-Command $exe -CommandType Application | Select-Object -First 1
    if (-not $cmd) { continue }
    $v = (& $exe @args_ -c "import sys; print('%d.%d.%d' % sys.version_info[:3]); print(sys.executable)") 2>$null
    if ($LASTEXITCODE -eq 0 -and $v) { $pyVer = $v[0]; $py = $v[1]; break }
}
$pyOk = $false
if ($pyVer) { $p = $pyVer.Split('.'); $pyOk = ([int]$p[0] -eq 3 -and [int]$p[1] -ge 10) }
Add-Item 'python' $pyOk $(if ($pyVer) { "Python $pyVer at $py" } else { 'not found' }) 'Python 3.10 or newer'

# pip packages + tkinter (the folder picker in Settings)
$missing = @(); $pkgDetail = 'needs Python first'
if ($pyOk) {
    $probe = @"
import importlib, json
mods = {'faster-whisper': 'faster_whisper', 'numpy': 'numpy', 'fonttools': 'fontTools', 'opencv-python': 'cv2', 'tkinter (comes with Python)': 'tkinter'}
out = {}
for pkg, mod in mods.items():
    try:
        m = importlib.import_module(mod); out[pkg] = getattr(m, '__version__', 'ok')
    except Exception:
        out[pkg] = None
print(json.dumps(out))
"@
    $res = (& $py -c $probe) 2>$null | ConvertFrom-Json
    $have = @()
    foreach ($prop in $res.PSObject.Properties) { if ($prop.Value) { $have += "$($prop.Name) $($prop.Value)" } else { $missing += $prop.Name } }
    $pkgDetail = if ($missing.Count) { "missing: $($missing -join ', ')" } else { $have -join ', ' }
}
Add-Item 'packages' ($pyOk -and $missing.Count -eq 0) $pkgDetail 'faster-whisper, numpy, fonttools, opencv-python (requirements.txt)'
$r['packages']['missing'] = $missing

# FFmpeg with libass (draws the captions and titles)
$ff = Get-Command ffmpeg -CommandType Application | Select-Object -First 1
$fp = Get-Command ffprobe -CommandType Application | Select-Object -First 1
$ffOk = $false; $ffDetail = 'not found'
if ($ff -and $fp) {
    $ver = ((& ffmpeg -hide_banner -version) 2>$null | Select-Object -First 1)
    $hasAss = [bool]((& ffmpeg -hide_banner -filters) 2>$null | Select-String -Pattern '\sass\s')
    $ffOk = $hasAss
    $ffDetail = "$ver$(if (-not $hasAss) { ' (built WITHOUT libass: captions cannot be drawn)' })"
} elseif ($ff) { $ffDetail = 'ffmpeg found but ffprobe is missing' }
Add-Item 'ffmpeg' $ffOk $ffDetail 'FFmpeg with libass (the "full" build)'

# Blotato ContentSkills (themes, effects engine, sounds): comes with the studio, nothing to install. Is it all there?
$cs = Join-Path $app 'third_party\contentskills\library'
$csMissing = @('themes\index.json', '_shared\effects_engine.py', '_shared\sfx\catalog.json', '_shared\safe-zone.json' | Where-Object { -not (Test-Path (Join-Path $cs $_)) })
Add-Item 'contentskills' ($csMissing.Count -eq 0) $(if ($csMissing.Count) { "files missing: $($csMissing -join ', ') (download the studio again)" } else { 'included with the studio' }) 'Blotato ContentSkills: themes, effects and sounds (part of the download)'

# The styles every new studio starts with
$styleCount = @(Get-ChildItem (Join-Path $app 'presets\styles') -Filter 'ref-*.json').Count
Add-Item 'styles' ($styleCount -gt 0) $(if ($styleCount) { "$styleCount ready-made styles included" } else { 'presets\styles is missing (download the studio again)' }) 'the ready-made caption and title styles (part of the download)'

# Speech model (downloaded once, about 470 MB)
$hub = if ($env:HF_HOME) { Join-Path $env:HF_HOME 'hub' } elseif ($env:HUGGINGFACE_HUB_CACHE) { $env:HUGGINGFACE_HUB_CACHE } else { Join-Path $HOME '.cache\huggingface\hub' }
$model = Join-Path $hub 'models--Systran--faster-whisper-small.en'
$modelOk = Test-Path (Join-Path $model 'snapshots')
Add-Item 'model' $modelOk $(if ($modelOk) { "downloaded ($model)" } else { 'not downloaded yet (without it, the first import has to download it and seems stuck)' }) 'speech model small.en (~470 MB, recommended now)'

# Free disk space where the projects will go
$drive = (Get-Item $HOME).PSDrive
$freeGB = [math]::Round($drive.Free / 1GB, 1)
Add-Item 'disk' ($freeGB -ge 5) "$freeGB GB free on $($drive.Name):" 'at least 5 GB free (videos are big)'

# Desktop shortcut + is the studio running?
$lnk = Join-Path ([Environment]::GetFolderPath('Desktop')) 'Short Form Studio.lnk'
Add-Item 'shortcut' (Test-Path $lnk) $(if (Test-Path $lnk) { $lnk } else { 'none yet' }) 'desktop shortcut (optional)'
$running = $false
try { Invoke-WebRequest 'http://127.0.0.1:8765/api/projects' -UseBasicParsing -TimeoutSec 2 | Out-Null; $running = $true } catch {}
Add-Item 'running' $running $(if ($running) { 'yes, at http://127.0.0.1:8765' } else { 'not running' }) 'informational'

# Report
$aiFound = @(foreach ($t in 'claude', 'codex') { if (Get-Command $t -ErrorAction SilentlyContinue) { $t } elseif (($t -eq 'claude') -and ((Test-Path "$HOME\.local\bin\claude.exe") -or (Get-ChildItem "$env:LOCALAPPDATA\Claude-Data\claude_*\claude-code\*\*\claude.exe" -ErrorAction SilentlyContinue))) { $t } })
Add-Item 'ai' ($aiFound.Count -gt 0) $(if ($aiFound) { "found: $($aiFound -join ', ')" } else { 'none (copy & paste to any AI chat works without one)' }) 'Claude Code or Codex for asking from inside the studio (optional, never installed by setup)'

$required = 'windows', 'python', 'packages', 'ffmpeg', 'contentskills', 'styles', 'disk'
$ready = -not ($required | Where-Object { -not $r[$_].ok })
Write-Output ''
Write-Output 'Short Form Studio: system check'
Write-Output '--------------------------------'
foreach ($k in $r.Keys) {
    $tag = if ($r[$k].ok) { '[ OK ]' } elseif ($required -contains $k) { '[NEED]' } else { '[ -- ]' }
    Write-Output ("{0} {1,-13} {2}" -f $tag, $k, $r[$k].detail)
}
Write-Output ''
Write-Output $(if ($ready) { 'Ready: everything required is installed.' } else { 'Not ready yet: see the [NEED] lines.' })
$out = [ordered]@{ ready = $ready; app = $app; python = $py; checks = $r }
Write-Output ('SFS_CHECK_JSON ' + ($out | ConvertTo-Json -Depth 5 -Compress))

exit 0
