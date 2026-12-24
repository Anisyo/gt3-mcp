# gt3-mcp one-step installer (Windows). Run install.cmd, or:
#   powershell -ExecutionPolicy Bypass -File install.ps1 [-HarvestFrom 'D:\Projects','C:\GOT'] [-NoRegister] [-Uninstall]
# Needs internet the first time. No admin rights, no git, no Python needed beforehand:
# uv (user install) fetches a 64-bit Python 3.12 for the MCP server and a 32-bit one for the worker
# that loads GT Designer3's zipmgr.dll / COM server. GT Designer3 (GOT2000) must be installed.
param(
    [string[]]$HarvestFrom,   # folders with .GTX projects: collect library part images + meter template
    [switch]$NoRegister,      # build only, do not touch Claude Code's MCP list
    [switch]$Uninstall        # remove the gt3 registration and the two venvs
)
$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Repo

function Step($t) { Write-Host "`n== $t" -ForegroundColor Cyan }
function Ok($t)   { Write-Host "   OK  $t" -ForegroundColor Green }
function Warn($t) { Write-Host "   !!  $t" -ForegroundColor Yellow }
function Run($exe, [string[]]$a) {
    & $exe @a
    if ($LASTEXITCODE -ne 0) { throw "$exe $($a -join ' ') failed (exit $LASTEXITCODE)" }
}

$claude = Get-Command claude -ErrorAction SilentlyContinue

if ($Uninstall) {
    Step 'Uninstall'
    if ($claude) { & claude mcp remove gt3 -s user 2>$null | Out-Null; Ok 'gt3 removed from Claude Code (user scope)' }
    foreach ($d in '.venv', '.venv32') { if (Test-Path $d) { Remove-Item -Recurse -Force $d; Ok "$d deleted" } }
    Write-Host "`nDone. The repo folder itself was left in place."
    exit 0
}

Step 'Checks'
$gtd = 'C:\Program Files (x86)\MELSOFT\GTD3_2000\App'
$zip = Join-Path $gtd 'zipmgr.dll'
if (Test-Path (Join-Path $gtd 'GTD3_2000.exe')) { Ok "GT Designer3 $((Get-Item (Join-Path $gtd 'GTD3_2000.exe')).VersionInfo.FileVersion)" }
else { Warn "GT Designer3 (GOT2000) not found in $gtd : only gt3_device_codec / gt3_parts will work" }
if (-not (Test-Path $zip)) { Warn 'zipmgr.dll not found: .GTX files cannot be opened on this PC' }
if ($claude) { Ok "Claude Code: $($claude.Source)" }
elseif (-not $NoRegister) { Warn 'claude not on PATH: the build runs, registration is printed for you to run later' }

Step 'uv'
$uv = Get-Command uv -ErrorAction SilentlyContinue
if (-not $uv) {
    Write-Host '   installing uv (astral.sh, user folder)...'
    Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
    $env:Path = "$env:USERPROFILE\.local\bin;$env:Path"
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if (-not $uv) { throw 'uv install failed. Install it by hand: https://docs.astral.sh/uv/' }
}
$uv = $uv.Source
Ok (& $uv --version)

$Py64 = 'cpython-3.12-windows-x86_64-none'
$Py32 = 'cpython-3.12-windows-x86-none'

Step 'Python 3.12 64-bit (server) + 32-bit (GT Designer3 worker)'
Run $uv @('python', 'install', $Py64, $Py32)

Step 'Server venv (.venv)'
if (-not (Test-Path '.venv\Scripts\python.exe')) { Run $uv @('venv', '.venv', '--python', $Py64) }
$exe = Join-Path $Repo '.venv\Scripts\gt3-mcp.exe'
if (Test-Path $exe) {
    Run $uv @('pip', 'install', '--python', '.venv\Scripts\python.exe', '-r', 'pyproject.toml')
} else {
    Run $uv @('pip', 'install', '--python', '.venv\Scripts\python.exe', '-e', '.')
}
Run '.venv\Scripts\python.exe' @('-c', 'import gt3mcp.server')
Ok $exe

Step '32-bit worker venv (.venv32, no packages)'
if (-not (Test-Path '.venv32\Scripts\python.exe')) { Run $uv @('venv', '.venv32', '--python', $Py32) }
$bits = & '.venv32\Scripts\python.exe' -c 'import sys; print(64 if sys.maxsize > 2**32 else 32)'
if ($bits -ne '32') { throw ".venv32 is $bits-bit, expected 32" }
Ok '.venv32 is 32-bit (found automatically by the server)'

Step 'Self-test (device codec + library parts)'
$t = & '.venv32\Scripts\python.exe' -I -c "import sys; sys.path.insert(0, r'$Repo\gt3mcp'); import gt3dev, gtx; print(gt3dev.encode('D100'))"
if ($t -ne '83.640/i') { throw "self-test failed: $t" }
Ok "codec D100 -> $t"

Step 'Library parts (images are not shipped: harvested from this PC''s .GTX projects)'
if ($HarvestFrom) {
    $py = "import sys, json; sys.path.insert(0, r'$Repo\gt3mcp'); from harvest import harvest; " +
          "print(json.dumps(harvest(sys.argv[1:])))"
    $r = & '.venv32\Scripts\python.exe' -I -c $py @HarvestFrom | ConvertFrom-Json
    Ok "$($r.projects_scanned) projects scanned, $($r.parts_total) parts, meter template: $($r.meter_template) -> $($r.assets)"
} else {
    Warn 'skipped. Later: install.cmd -HarvestFrom <project folder>, or ask Claude to run gt3_harvest'
}

Step 'Register with Claude Code'
$addArgs = @('mcp', 'add', 'gt3', '--scope', 'user', '--', $exe)
if ($NoRegister) {
    Warn "skipped (-NoRegister). To register: claude $($addArgs -join ' ')"
} elseif (-not $claude) {
    Warn "claude not found. Run this after installing Claude Code:`n       claude $($addArgs -join ' ')"
} else {
    & claude mcp remove gt3 -s user 2>$null | Out-Null
    Run 'claude' $addArgs
    Ok 'gt3 registered (user scope)'
}

Write-Host "`nDone. Restart Claude Code and type /mcp: gt3 should show as connected." -ForegroundColor Green
Write-Host 'Update later: replace the repo files, run install.cmd again, restart Claude Code.'
