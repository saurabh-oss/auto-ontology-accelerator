<#
.SYNOPSIS
  Runs the agent behind a workflow contract (workflows/*.yaml) in its own container.

.DESCRIPTION
  The agent runs in the aoa-agent container, not the tools container: it reaches
  only the gateway and the warehouse (read-only role), and the only credential it
  holds is its own API token, mounted from var/credentials/ by this script.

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
$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "_settings.ps1")
$content = Get-ContentDir $root

$contract = Join-Path $content "workflows/$Workflow.yaml"
if (-not (Test-Path $contract)) {
    $known = (Get-ChildItem (Join-Path $content "workflows") -Filter *.yaml | ForEach-Object { $_.BaseName }) -join ", "
    throw "No workflow contract '$Workflow' in $content/workflows. Known: $known"
}
# The agent's identity, from the contract's "agent:" block.
$text = [IO.File]::ReadAllText($contract)
$found = [regex]::Match($text, '(?m)^agent:[ \t]*\r?\n(?:[ \t]+.*\r?\n)*?[ \t]+identity:[ \t]*([^\s#]+)')
if (-not $found.Success) { throw "$contract names no agent identity." }
$identity = $found.Groups[1].Value
$credentials = Join-Path $root ("var\credentials\" + $identity.Split("@")[0] + ".json")
if (-not (Test-Path $credentials)) {
    throw "No credentials for $identity in var\credentials. Run .\scripts\bootstrap.ps1 first (it is safe to re-run)."
}

New-Item -ItemType Directory -Force -Path (Join-Path $root "var\agent") | Out-Null
$mount = ((Resolve-Path $credentials).Path -replace "\\", "/") + ":/run/aoa/credentials.json:ro"
$cmd = @("compose", "run", "--rm", "-v", $mount, "aoa-agent", "python", "agents/run.py", $Workflow, "--evidence", $Evidence)
if ($Resume) { $cmd += "--resume" }
& (Join-Path $PSScriptRoot "stack.ps1") @cmd
