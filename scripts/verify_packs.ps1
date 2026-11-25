<#
.SYNOPSIS
  Runs every certified KPI in semantic-packs/ against the warehouse and fails on
  semantic drift. Needs only the running Postgres container - no NVIDIA key.

.EXAMPLE
  .\scripts\verify_packs.ps1
  .\scripts\verify_packs.ps1 -Write    # record current results as the new golden values
#>
$ErrorActionPreference = "Stop"
$cmd = @("compose", "run", "--rm", "aoa-tools", "python", "tools/packs.py", "verify")
if ($args | Where-Object { $_ -ieq "-Write" }) { $cmd += "--write" }
& (Join-Path $PSScriptRoot "stack.ps1") @cmd
