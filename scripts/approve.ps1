<#
.SYNOPSIS
  Rules on escalated actions as a human approver, through the gateway.

.EXAMPLE
  .\scripts\approve.ps1 list
  .\scripts\approve.ps1 approve 3f2a9c1e --note "Agreed with finance"
  .\scripts\approve.ps1 reject 3f2a9c1e --note "Wait for the quarter to close"
#>

# No param() block on purpose: arguments pass straight through to the tool.
$ErrorActionPreference = "Stop"
$rest = @($args | ForEach-Object { [string]$_ })
if ($rest.Count -eq 0) { $rest = @("list") }
$cmd = @("compose", "run", "--rm", "aoa-tools", "python", "tools/approve.py") + $rest
& (Join-Path $PSScriptRoot "stack.ps1") @cmd
