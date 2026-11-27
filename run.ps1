# One poll pass. This is what Task Scheduler runs.
# Logs to poll.log so a silent failure at 3am is still diagnosable.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
try {
    $out = & "$root\.venv\Scripts\python.exe" -m radar.cli poll 2>&1 | Out-String
    Add-Content -Path "$root\poll.log" -Value "[$stamp]`n$out" -Encoding utf8
} catch {
    Add-Content -Path "$root\poll.log" -Value "[$stamp] FAILED: $_" -Encoding utf8
    exit 1
}
