<#
.SYNOPSIS
  Checks every workflow contract in workflows/ and rehearses it on the synthetic
  warehouse: the agent's logic on certified SQL, decided by the gateway's own
  policy engine. Needs only the running Postgres container - no NVIDIA key.

.EXAMPLE
  .\scripts\verify_workflows.ps1
  .\scripts\verify_workflows.ps1 -Static    # consistency checks only
#>
$ErrorActionPreference = "Stop"
$cmd = @("compose", "run", "--rm", "aoa-tools", "python", "tools/workflows.py", "verify")
if ($args | Where-Object { $_ -ieq "-Static" }) { $cmd += "--static" }
& (Join-Path $PSScriptRoot "stack.ps1") @cmd
