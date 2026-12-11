<#
.SYNOPSIS
  Prepares a running stack for a demonstration, and runs two short probes. See docs/DEMO.md.

.DESCRIPTION
  status     is the gateway up, what is in the decision ledger, which identities have credentials
  reset      start from an empty record: stop the gateway, move the decision ledger, the audit
             log and the agents' logs to var\archive\<time>\, start the gateway again. Nothing is
             deleted. Restarting also clears the gateway's in-memory budgets and daily totals.
  candidate  write a candidate policy to var\candidate\ for the replay step: the onboarding
             action switched from shadow to enforce, its backlog limit raised from 5 to 12.
             The live policy in policies\ is not touched.
  spoof      probe: the marketing agent's own token, first claiming to be someone else (refused),
             then declaring itself honestly (allowed).
  drift      probe: the marketing agent proposes a small budget shift whose evidence SQL leaves
             out a certified filter. The amount is inside every limit; the gateway still sends it
             to a human and names the missing rule. This records one escalation in the ledger.

.EXAMPLE
  .\scripts\demo.ps1 status
  .\scripts\demo.ps1 reset
  .\scripts\demo.ps1 candidate
  .\scripts\demo.ps1 spoof
  .\scripts\demo.ps1 drift
#>
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$stack = Join-Path $PSScriptRoot "stack.ps1"
$ledger = Join-Path $root "var\audit\decisions.jsonl"
. (Join-Path $PSScriptRoot "_settings.ps1")
$store = Get-DotEnvValue $root "AOA_LEDGER_STORE"
if (-not $store) { $store = "file" }
$action = if ($args.Count -gt 0) { [string]$args[0] } else { "status" }
$agent = "marketing.agent@example.com"

function Get-ProposalCount {
    if (-not (Test-Path $ledger)) { return 0 }
    return @(Get-Content $ledger | Where-Object { $_ -match '"event":"proposed"' }).Count
}

function Wait-Gateway {
    foreach ($attempt in 1..30) {
        $state = docker inspect --format "{{.State.Health.Status}}" aoa-gateway
        if ($state -eq "healthy") { return }
        Start-Sleep -Seconds 2
    }
    throw "The gateway did not become healthy. Check: .\scripts\stack.ps1 logs aoa-gateway"
}

function Get-GatewayUrl {
    if ($env:AOA_DEMO_GATEWAY) { return $env:AOA_DEMO_GATEWAY.TrimEnd("/") }
    $line = Get-Content (Join-Path $root ".env") | Where-Object { $_ -match "^AUTO_ONTOLOGY_MCP_PUBLIC_URL=" } | Select-Object -First 1
    if ($line) { return ($line -replace "^AUTO_ONTOLOGY_MCP_PUBLIC_URL=", "").Trim().TrimEnd("/") }
    return "http://localhost:8080"
}

function Get-AgentToken {
    $file = Join-Path $root "var\secrets\marketing.agent.json"
    if (-not (Test-Path $file)) { throw "No credentials for $agent. Run .\scripts\bootstrap.ps1 first." }
    return (Get-Content $file -Raw | ConvertFrom-Json).token
}

# Returns the status code and body whether or not the gateway refused the request.
function Invoke-Gateway([string]$Method, [string]$Path, [string]$Identity, [string]$Body) {
    $request = @{
        Method = $Method; Uri = "$(Get-GatewayUrl)$Path"; UseBasicParsing = $true
        Headers = @{ "x-api-key" = (Get-AgentToken); "x-auto-ontology-user-id" = $Identity }
    }
    if ($Body) { $request.Body = $Body; $request.ContentType = "application/json" }
    try {
        $response = Invoke-WebRequest @request
        return @{ Status = [int]$response.StatusCode; Body = $response.Content }
    } catch {
        $refused = $_.Exception.Response
        if (-not $refused) { throw }
        # Windows PowerShell has already read the stream once; rewind it to get the body.
        $stream = $refused.GetResponseStream()
        if ($stream.CanSeek) { $stream.Position = 0 }
        $body = (New-Object System.IO.StreamReader($stream)).ReadToEnd()
        if (-not $body -and $_.ErrorDetails) { $body = $_.ErrorDetails.Message }
        return @{ Status = [int]$refused.StatusCode; Body = $body }
    }
}

switch ($action) {
    "status" {
        $state = docker ps --filter "name=aoa-gateway" --format "{{.Status}}"
        if (-not $state) { $state = "not running  (start with .\scripts\stack.ps1 up)" }
        Write-Host "gateway:      $state"
        if ($store -eq "postgres") {
            Write-Host "ledger:       in Postgres (AOA_LEDGER_STORE=postgres); .\scripts\autonomy.ps1 shows what it holds"
        } else {
            Write-Host "ledger:       $(Get-ProposalCount) proposal(s) recorded in var\audit\decisions.jsonl"
        }
        $secrets = Join-Path $root "var\secrets"
        $names = if (Test-Path $secrets) { (Get-ChildItem $secrets -Filter *.json | ForEach-Object { $_.BaseName }) -join ", " } else { "" }
        if (-not $names) { $names = "none  (run .\scripts\bootstrap.ps1)" }
        Write-Host "credentials:  $names"
    }
    "reset" {
        if ($store -eq "postgres") {
            throw "reset archives the file ledger. The Postgres ledger (AOA_LEDGER_STORE=postgres) is append-only on purpose, and this script does not empty it."
        }
        $stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMdd-HHmmss")
        $archive = Join-Path $root "var\archive\$stamp"
        $files = @(
            Get-ChildItem (Join-Path $root "var\audit"), (Join-Path $root "var\agent") -Filter *.jsonl -ErrorAction SilentlyContinue |
                ForEach-Object { $_.FullName }
        )

        & $stack compose stop aoa-gateway
        if ($files) {
            New-Item -ItemType Directory -Force $archive | Out-Null
            foreach ($file in $files) { Move-Item $file $archive }
            Write-Host "Moved $($files.Count) file(s) to var\archive\$stamp"
        } else {
            Write-Host "Nothing to archive: the record is already empty."
        }
        & $stack compose up -d --no-deps aoa-gateway
        Wait-Gateway
        Write-Host "Gateway is up with an empty decision ledger." -ForegroundColor Green
    }
    "candidate" {
        $target = Join-Path $root "var\candidate"
        if (Test-Path $target) { Remove-Item -Recurse -Force $target }
        New-Item -ItemType Directory -Force $target | Out-Null
        Copy-Item (Join-Path $root "policies\*.yaml") $target

        $file = Join-Path $target "people_actions.yaml"
        $text = [System.IO.File]::ReadAllText($file)
        $changes = @(
            @("    mode: shadow", "    mode: enforce"),
            @("      - field: overdue_tasks                      # a handful is a slip; more is a systemic problem for the system's owner`n        max: 5",
              "      - field: overdue_tasks                      # a handful is a slip; more is a systemic problem for the system's owner`n        max: 12")
        )
        foreach ($change in $changes) {
            $found = ([regex]::Matches($text, [regex]::Escape($change[0]))).Count
            if ($found -ne 1) { throw "policies\people_actions.yaml has changed: expected one '$($change[0].Trim())', found $found. Edit var\candidate\people_actions.yaml by hand." }
            $text = $text.Replace($change[0], $change[1])
        }
        [System.IO.File]::WriteAllText($file, $text, (New-Object System.Text.UTF8Encoding($false)))
        Write-Host "Wrote var\candidate\  (onboarding_queue_escalation: mode enforce, backlog limit 12)."
        Write-Host "Replay it against the record:  .\scripts\autonomy.ps1 replay var\candidate"
    }
    "spoof" {
        Write-Host "1. The marketing agent's token, declaring itself to be cfo@example.com:"
        $lie = Invoke-Gateway "GET" "/usage" "cfo@example.com" ""
        Write-Host "   HTTP $($lie.Status)  $($lie.Body)"
        Write-Host "2. The same token, declaring itself honestly as ${agent}:"
        $truth = Invoke-Gateway "GET" "/usage" $agent ""
        Write-Host "   HTTP $($truth.Status)  $($truth.Body)"
    }
    "drift" {
        $certified = "attr_mdl_cd = 'LAST_TOUCH' AND deal_stg_cd = 'CLOSED_WON'"
        $drifted = "attr_mdl_cd = 'LAST_TOUCH'"
        $sql = "SELECT cmpgn_id, SUM(attr_rev_usd) AS revenue FROM mktg_gold.fct_crm_conv WHERE $drifted GROUP BY cmpgn_id"
        $proposal = @{
            action = "campaign_budget_shift"
            params = @{
                source_campaign = "CMP-1010"; target_campaign = "CMP-1011"
                shift_amount_usd = 2000; source_budget_usd = 100000; confidence_score = 0.99
                rationale = "Demonstration: revenue computed without the closed-won filter."
                evidence_sql = $sql
            }
        } | ConvertTo-Json -Depth 4
        Write-Host "Proposal:   move `$2,000 from CMP-1010 to CMP-1011 (2% of a `$100,000 budget, confidence 0.99)"
        Write-Host "Certified:  revenue counts rows WHERE $certified"
        Write-Host "Evidence:   $sql"
        $answer = Invoke-Gateway "POST" "/policy/evaluate" $agent $proposal
        if ($answer.Status -ne 200) { throw "The gateway answered HTTP $($answer.Status): $($answer.Body)" }
        $decision = $answer.Body | ConvertFrom-Json
        Write-Host ""
        Write-Host "Decision:   $($decision.decision)  (id $($decision.decision_id.Substring(0, 8)))" -ForegroundColor Yellow
        foreach ($reason in $decision.reasons) { Write-Host "  - $reason" }
    }
    default { throw "Unknown action '$action'. Use: status, reset, candidate, spoof, drift." }
}
