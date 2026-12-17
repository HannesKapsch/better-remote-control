# Removes Better Remote Control: stops the background app, deletes shortcuts, the power plan and the plugin.
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
& python (Join-Path $root 'app\ctl.py') quit
foreach ($p in @(
    (Join-Path ([Environment]::GetFolderPath('Startup')) 'Claude Mode.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Programs')) 'Claude Mode Einstellungen.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Desktop')) 'Claude Mode Einstellungen.lnk'))) {
    if (Test-Path $p) { Remove-Item $p }
}
powercfg /delete 6c1a0de5-3a1b-4c2d-9e8f-c1a0de000001 2>$null
$claude = (Get-Command claude -ErrorAction SilentlyContinue).Source
if (-not $claude) { $claude = Join-Path $env:USERPROFILE '.local\bin\claude.exe' }
if (Test-Path $claude) {
    & $claude plugin uninstall better-remote-control@better-remote-control
    & $claude plugin marketplace remove better-remote-control
}
Write-Host 'Better Remote Control removed. Settings stay in ~/.claude-mode (delete the folder if you want).'
