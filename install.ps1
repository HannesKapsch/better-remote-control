# Better Remote Control installer: background app autostart, shortcuts for the settings panel, Claude Code plugin.
# Run from a normal PowerShell window:  powershell -ExecutionPolicy Bypass -File install.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$app = Join-Path $root 'app'

$py = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $py) { throw 'Python 3.10+ is required (python.org). It must be on PATH.' }
$pyw = Join-Path (Split-Path $py) 'pythonw.exe'

# Optional extras: measurements (psutil), chart images (matplotlib), screenshots (Pillow), tray icon (pystray).
# Without them Claude Mode still works; the status commands then fall back to text.
& $py -m pip install --user --disable-pip-version-check -q -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { Write-Host 'Optional packages could not be installed - continuing without them.' }
if (-not (Test-Path $pyw)) { $pyw = $py }

function New-Shortcut($path, $target, $arguments, $description) {
    $s = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
    $s.TargetPath = $target
    $s.Arguments = $arguments
    $s.WorkingDirectory = $app
    $s.Description = $description
    $s.IconLocation = "$env:SystemRoot\System32\powercpl.dll,0"
    $s.Save()
}

# Remember this folder: the plugin copy in Claude's cache starts the app from here.
$home2 = Join-Path $env:USERPROFILE '.claude-mode'
New-Item -ItemType Directory -Force $home2 | Out-Null
[IO.File]::WriteAllText((Join-Path $home2 'app_dir.txt'), $app)

$startup = [Environment]::GetFolderPath('Startup')
$programs = [Environment]::GetFolderPath('Programs')
$desktop = [Environment]::GetFolderPath('Desktop')
New-Shortcut (Join-Path $startup 'Claude Mode.lnk') $pyw "`"$app\daemon.pyw`"" 'Claude Mode background app'
New-Shortcut (Join-Path $programs 'Claude Mode Einstellungen.lnk') $pyw "`"$app\settings.pyw`"" 'Claude Mode settings'
New-Shortcut (Join-Path $desktop 'Claude Mode Einstellungen.lnk') $pyw "`"$app\settings.pyw`"" 'Claude Mode settings'
Write-Host 'Shortcuts created (autostart, Start menu, desktop).'

# Start the background app now (outside any Claude session, so it keeps running).
& $py (Join-Path $app 'ctl.py') start

$claude = (Get-Command claude -ErrorAction SilentlyContinue).Source
if (-not $claude) { $claude = Join-Path $env:USERPROFILE '.local\bin\claude.exe' }
if (Test-Path $claude) {
    # 1.0/1.1 were published as 'claude-mode': remove that install first (errors ignored if absent)
    $ErrorActionPreference = 'Continue'
    & $claude plugin uninstall claude-mode@claude-mode 2>$null | Out-Null
    & $claude plugin marketplace remove claude-mode 2>$null | Out-Null
    & $claude plugin marketplace add $root
    & $claude plugin install better-remote-control@better-remote-control
    Write-Host 'Plugin installed. Start a new Claude session (or /reload-plugins) and type /cm help'
} else {
    Write-Host "Claude Code CLI not found. In Claude Code run:  /plugin marketplace add $root  then  /plugin install better-remote-control@better-remote-control"
}
