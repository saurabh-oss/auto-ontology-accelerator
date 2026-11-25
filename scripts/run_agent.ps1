<#
.SYNOPSIS
  Runs the marketing diagnostic agent inside the tools container.

.EXAMPLE
  .\scripts\run_agent.ps1                          # ask Auto Ontology through the gateway (needs a compiled ontology)
  .\scripts\run_agent.ps1 -Evidence certified-sql  # run the certified pack SQL directly (no NVIDIA key needed)
#>
param([ValidateSet("ontology", "certified-sql")][string]$Evidence = "ontology")
$ErrorActionPreference = "Stop"
$cmd = @("compose", "run", "--rm", "aoa-tools", "python", "agents/marketing_diagnostic_agent.py", "--evidence", $Evidence)
& (Join-Path $PSScriptRoot "stack.ps1") @cmd
