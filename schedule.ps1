# Registers intern-radar as a Windows scheduled task that polls every 15 minutes,
# starting at logon, whether or not a terminal is open.
#
#   powershell -ExecutionPolicy Bypass -File .\schedule.ps1
#   powershell -ExecutionPolicy Bypass -File .\schedule.ps1 -Remove
#
param(
    [int]$Minutes = 15,
    [switch]$Remove
)

$name = "InternRadar"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

if ($Remove) {
    Unregister-ScheduledTask -TaskName $name -Confirm:$false
    Write-Host "removed scheduled task '$name'"
    exit 0
}

$action = New-ScheduledTaskAction -Execute "powershell.exe" `
    -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$root\run.ps1`""

# Repetition needs a duration; a very long one is the documented way to say "forever".
$trigger = New-ScheduledTaskTrigger -AtLogOn
$trigger.Repetition = (New-ScheduledTaskTrigger -Once -At (Get-Date) `
    -RepetitionInterval (New-TimeSpan -Minutes $Minutes) `
    -RepetitionDuration (New-TimeSpan -Days 3650)).Repetition

$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable `
    -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 10)

Register-ScheduledTask -TaskName $name -Action $action -Trigger $trigger `
    -Settings $settings -Description "Polls ATS job boards for new intern postings" -Force | Out-Null

Write-Host "registered '$name' - polls every $Minutes minutes from next logon."
Write-Host "run it now with:  Start-ScheduledTask -TaskName $name"
