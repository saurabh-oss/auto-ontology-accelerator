<#
.SYNOPSIS
  Reads the decision ledger: what each action proposed, what ran unattended and
  how approvers ruled. With "replay", re-decides the recorded proposals under a
  candidate policy without touching the live one.

.EXAMPLE
  .\scripts\autonomy.ps1                         # scorecard
  .\scripts\autonomy.ps1 replay var\candidate    # what would a changed policy have done?
#>

# No param() block on purpose: see stack.ps1.
$ErrorActionPreference = "Stop"
$rest = @($args | ForEach-Object { [string]$_ })
$cmd = @("compose", "run", "--rm", "aoa-tools", "python", "tools/autonomy.py")
if ($rest.Count -ge 2 -and $rest[0] -ieq "replay") {
    $cmd += @("replay", "--policies", ($rest[1] -replace "\\", "/"))
} else {
    $cmd += "scorecard"
}
& (Join-Path $PSScriptRoot "stack.ps1") @cmd
