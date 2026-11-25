<#
.SYNOPSIS
  Configures a running stack: PII detection, semantic compilation, the agent's
  non-admin account and API token, and the certified KPI packs.
  Idempotent - run it again after compilation finishes to apply the packs.
#>
$ErrorActionPreference = "Stop"
$stack = Join-Path $PSScriptRoot "stack.ps1"
$run = @("compose", "run", "--rm", "aoa-tools", "python", "tools/bootstrap.py")
& $stack @run
