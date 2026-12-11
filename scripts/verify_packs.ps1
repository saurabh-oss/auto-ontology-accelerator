<#
.SYNOPSIS
  Runs every certified KPI in semantic-packs/ against the warehouse and fails on
  semantic drift. Needs only the running Postgres container - no NVIDIA key.

.EXAMPLE
  .\scripts\verify_packs.ps1
  .\scripts\verify_packs.ps1 -Write    # record current results as the new golden values
  .\scripts\verify_packs.ps1 -Live     # data that moves: queries run, columns match, traps differ

  Goldens are compared on the synthetic warehouse, or on AOA_FIXTURE_DATABASE
  (a frozen copy of yours) when .env names one.
#>
$ErrorActionPreference = "Stop"
$cmd = @("compose", "run", "--rm", "aoa-tools", "python", "tools/packs.py", "verify")
if ($args | Where-Object { $_ -ieq "-Write" }) { $cmd += "--write" }
if ($args | Where-Object { $_ -ieq "-Live" }) { $cmd += "--live" }
& (Join-Path $PSScriptRoot "stack.ps1") @cmd
