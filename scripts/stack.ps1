<#
.SYNOPSIS
  Runs Docker Compose for the whole stack: unmodified upstream compose file plus
  the accelerator overlay.

.EXAMPLE
  .\scripts\stack.ps1 up            # build (if needed) and start
  .\scripts\stack.ps1 up -Tools     # also start pgAdmin
  .\scripts\stack.ps1 ps
  .\scripts\stack.ps1 logs aoa-gateway
  .\scripts\stack.ps1 restart       # recreate containers (after editing .env)
  .\scripts\stack.ps1 reseed        # drop and regenerate the synthetic warehouse
  .\scripts\stack.ps1 urls
  .\scripts\stack.ps1 models      # model-call statistics from the pacing gate (429s absorbed, waits)
  .\scripts\stack.ps1 down          # stop, keep data
  .\scripts\stack.ps1 destroy       # stop and DELETE all volumes (asks first; -Yes to skip)
  .\scripts\stack.ps1 compose <any docker compose arguments>
#>

# No param() block on purpose: PowerShell would bind pass-through flags such as
# "-a" or "-f" to this script's own parameters by prefix. Arguments are read raw.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$actions = "up", "down", "build", "ps", "logs", "restart", "reseed", "destroy", "urls", "models", "compose"
$action = if ($args.Count -gt 0) { [string]$args[0] } else { "up" }
if ($actions -notcontains $action) {
    throw "Unknown action '$action'. Use one of: $($actions -join ', ')."
}
$rest = @()
if ($args.Count -gt 1) { $rest = @($args[1..($args.Count - 1)] | ForEach-Object { [string]$_ }) }

# -Tools / -Yes are this script's own switches; everything else passes through.
$tools = $false
$yes = $false
if ($action -ne "compose") {
    $tools = [bool]($rest | Where-Object { $_ -ieq "-Tools" })
    $yes = [bool]($rest | Where-Object { $_ -ieq "-Yes" })
    $rest = @($rest | Where-Object { $_ -ine "-Tools" -and $_ -ine "-Yes" })
}

if (-not (Test-Path ".env")) { throw ".env not found. Run .\scripts\setup.ps1 first." }
if (-not (Test-Path "upstream/auto-ontology/docker-compose.yml")) { throw "Upstream not cloned. Run .\scripts\setup.ps1 first." }

$base = @(
    "compose", "-p", "aoa", "--env-file", ".env",
    "-f", "upstream/auto-ontology/docker-compose.yml",
    "-f", "docker-compose.accelerator.yml"
)
if ($tools) { $base += @("--profile", "tools") }
# The on-demand toolbox service lives behind the "run" profile.
if ($action -eq "compose" -or $action -eq "build") { $base += @("--profile", "run") }

function Invoke-Compose([string[]]$ComposeArgs) {
    & docker @base @ComposeArgs
    if ($LASTEXITCODE -ne 0) { throw "docker compose $($ComposeArgs -join ' ') failed (exit $LASTEXITCODE)." }
}

function Get-EnvValue([string]$Name) {
    $m = Select-String -Path ".env" -Pattern "^$Name=(.*)$" | Select-Object -First 1
    if ($m) { $m.Matches[0].Groups[1].Value } else { "" }
}

function Show-Urls {
    Write-Host ""
    Write-Host "  Web UI            $(Get-EnvValue 'APP_URL')" -ForegroundColor Green
    Write-Host "  Guardrail gateway $(Get-EnvValue 'AUTO_ONTOLOGY_MCP_PUBLIC_URL')   (MCP endpoint: /mcp, health: /health)" -ForegroundColor Green
    Write-Host "  Admin sign-in     $(Get-EnvValue 'AUTO_ONTOLOGY_ADMIN_EMAIL')  (password: AUTO_ONTOLOGY_ADMIN_PASSWORD in .env)"
    if ((Get-EnvValue 'DEFAULT_MODELS_API_KEY') -match 'REPLACE_WITH') {
        Write-Host "  NVIDIA key is still the placeholder: ingestion, compilation and chat will fail until it is set in .env and you run: .\scripts\stack.ps1 restart" -ForegroundColor Yellow
    }
}

switch ($action) {
    "up" {
        New-Item -ItemType Directory -Force -Path "var/audit", "var/registry" | Out-Null
        Invoke-Compose (@("up", "-d", "--build") + $rest)
        Show-Urls
    }
    "build"   { Invoke-Compose (@("build") + $rest) }
    "ps"      { Invoke-Compose (@("ps", "-a") + $rest) }
    "logs"    { Invoke-Compose (@("logs", "--tail", "200") + $rest) }
    "restart" { Invoke-Compose (@("up", "-d", "--force-recreate") + $rest); Show-Urls }
    "down"    { Invoke-Compose @("down") }
    "urls"    { Show-Urls }
    "compose" { Invoke-Compose $rest }
    "models" {
        $py = "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8090/stats').read().decode())"
        $raw = & docker exec aoa-model-gate python -c $py
        if ($LASTEXITCODE -ne 0) { throw "The model gate is not running. Start the stack first." }
        $raw | ConvertFrom-Json | ConvertTo-Json -Depth 5
    }
    "reseed" {
        $env:AOA_DW_FORCE_RELOAD = "1"
        try { Invoke-Compose @("run", "--rm", "aoa-seed") } finally { Remove-Item Env:AOA_DW_FORCE_RELOAD -ErrorAction SilentlyContinue }
        Write-Host "Warehouse regenerated. To re-ingest it: .\scripts\stack.ps1 restart ingestion-service" -ForegroundColor Yellow
    }
    "destroy" {
        if (-not $yes) {
            $answer = Read-Host "This deletes the Auto Ontology database, the compiled ontology and the synthetic warehouse. Type 'destroy' to continue"
            if ($answer -ne "destroy") { Write-Host "Cancelled."; return }
        }
        Invoke-Compose @("down", "-v", "--remove-orphans")
    }
}
