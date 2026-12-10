<#
.SYNOPSIS
  Runs the agent behind a workflow contract (workflows/*.yaml) inside the tools container.

.EXAMPLE
  .\scripts\run_agent.ps1                                    # campaign budget guard, asking Auto Ontology (needs a compiled ontology)
  .\scripts\run_agent.ps1 -Evidence certified-sql            # run the certified pack SQL directly (no NVIDIA key needed)
  .\scripts\run_agent.ps1 -Workflow onboarding_unblocker -Evidence certified-sql
  .\scripts\run_agent.ps1 -Resume                            # carry out escalations a human has approved
#>
param(
    [string]$Workflow = "marketing_budget_guard",
    [ValidateSet("ontology", "certified-sql")][string]$Evidence = "ontology",
    [switch]$Resume
)
$ErrorActionPreference = "Stop"
$cmd = @("compose", "run", "--rm", "aoa-tools", "python", "agents/run.py", $Workflow, "--evidence", $Evidence)
if ($Resume) { $cmd += "--resume" }
& (Join-Path $PSScriptRoot "stack.ps1") @cmd
