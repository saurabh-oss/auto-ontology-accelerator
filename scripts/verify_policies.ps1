<#
.SYNOPSIS
  Runs every action policy in policies/ against the scenarios it carries, and
  fails if a bound is never tripped by one. Needs no warehouse and no NVIDIA key.

.EXAMPLE
  .\scripts\verify_policies.ps1
#>
$ErrorActionPreference = "Stop"
& (Join-Path $PSScriptRoot "stack.ps1") compose run --rm aoa-tools python tools/policies.py verify
