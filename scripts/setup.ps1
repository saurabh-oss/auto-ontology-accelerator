<#
.SYNOPSIS
  One-time bootstrap for the Auto Ontology Accelerator on Windows.

.DESCRIPTION
  1. Checks Docker Desktop and git.
  2. Clones NVIDIA/auto-ontology into ./upstream/auto-ontology at the commit
     pinned in upstream.lock (nothing inside upstream/ is ever edited).
  3. Creates .env from .env.example: generates every secret and moves any host
     port that is already in use to a free one.

  Safe to re-run: an existing .env is kept unless -Force is given. Settings
  added to .env.example since it was made are appended to it (secrets
  generated); nothing already in it is changed.

.PARAMETER Force
  Regenerate .env even if it exists. Your model key is carried over; passwords
  are regenerated, so follow with:  .\scripts\stack.ps1 destroy
#>
[CmdletBinding()]
param([switch]$Force)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Write-Step($msg) { Write-Host "==> $msg" -ForegroundColor Cyan }

function New-Secret([int]$Length = 32) {
    # Alphanumeric only: these values are embedded in connection-string URLs.
    $chars = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789"
    $bytes = New-Object byte[] $Length
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    -join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] })
}

function Test-PortFree([int]$Port) {
    -not (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)
}

function Get-FreePort([int]$Preferred, [int[]]$Taken) {
    $port = $Preferred
    while ((-not (Test-PortFree $port)) -or ($Taken -contains $port)) { $port++ }
    $port
}

Write-Host "=== Auto Ontology Accelerator: setup ===" -ForegroundColor Cyan

# 1. Tooling --------------------------------------------------------------------
foreach ($tool in "docker", "git") {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "$tool is not on PATH. Install it (Docker Desktop / Git for Windows) and re-run."
    }
}
docker info --format "{{.ServerVersion}}" 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Docker is installed but the engine is not running. Start Docker Desktop and re-run." }

# 2. Upstream at the pinned commit ---------------------------------------------
$pin = (Get-Content "upstream.lock" -Raw).Trim()
$upstream = "upstream/auto-ontology"
$env:GIT_TERMINAL_PROMPT = "0"
if (-not (Test-Path "$upstream/.git")) {
    Write-Step "Cloning NVIDIA/auto-ontology into ./$upstream"
    New-Item -ItemType Directory -Force -Path "upstream" | Out-Null
    # autocrlf=false: Git for Windows defaults to converting LF to CRLF on checkout.
    # Upstream's images embed shell scripts, and a CRLF shebang makes the container
    # die with "entrypoint.sh: No such file or directory".
    git clone --quiet -c core.autocrlf=false https://github.com/NVIDIA/auto-ontology.git $upstream
    if ($LASTEXITCODE -ne 0) { throw "git clone failed." }
}
# Repair a clone made before this script existed (or by hand) with CRLF conversion on.
if ((git -C $upstream config --local --get core.autocrlf) -ne "false") {
    Write-Step "Re-checking out upstream with LF line endings (core.autocrlf was on)"
    git -C $upstream config --local core.autocrlf false
    git -C $upstream rm --cached -r -q .
    git -C $upstream reset --hard --quiet
    if ($LASTEXITCODE -ne 0) { throw "Could not normalise line endings in $upstream." }
}
$current = (git -C $upstream rev-parse HEAD).Trim()
if ($current -ne $pin) {
    Write-Step "Checking out pinned upstream commit $($pin.Substring(0, 12))"
    git -C $upstream fetch --quiet origin $pin
    if ($LASTEXITCODE -ne 0) { throw "Could not fetch pinned commit $pin from upstream." }
    git -C $upstream -c advice.detachedHead=false checkout --quiet $pin
    if ($LASTEXITCODE -ne 0) { throw "Could not check out $pin (local edits inside upstream/? It must stay unmodified)." }
} else {
    Write-Step "Upstream already at pinned commit $($pin.Substring(0, 12))"
}

# 3. .env ------------------------------------------------------------------------
if ((Test-Path ".env") -and -not $Force) {
    $have = @{}
    Get-Content ".env" | ForEach-Object { if ($_ -match '^([A-Z0-9_]+)=') { $have[$Matches[1]] = $true } }
    $added = @()
    Get-Content ".env.example" | ForEach-Object {
        if ($_ -match '^([A-Z0-9_]+)=(.*)$' -and -not $have.ContainsKey($Matches[1])) {
            $value = if ($Matches[2] -eq "GENERATED") { New-Secret 28 } else { $Matches[2] }
            $added += "$($Matches[1])=$value"
        }
    }
    if ($added.Count -gt 0) {
        $text = "`n# Added by setup.ps1 from a newer .env.example`n" + ($added -join "`n") + "`n"
        [System.IO.File]::AppendAllText((Join-Path $root ".env"), $text, (New-Object System.Text.UTF8Encoding($false)))
        Write-Step ".env kept; added $($added.Count) new setting(s): $(($added | ForEach-Object { $_.Split('=')[0] }) -join ', ')"
    } else {
        Write-Step ".env already exists and is complete - leaving it untouched (use -Force to regenerate)"
    }
} else {
    $keepKey = $null
    if (Test-Path ".env") {
        $m = Select-String -Path ".env" -Pattern '^DEFAULT_MODELS_API_KEY=(.+)$' | Select-Object -First 1
        if ($m -and $m.Matches[0].Groups[1].Value -notmatch 'REPLACE_WITH') { $keepKey = $m.Matches[0].Groups[1].Value }
    }

    $taken = @()
    $uiPort = Get-FreePort 3000 $taken;      $taken += $uiPort
    $gwPort = Get-FreePort 8080 $taken;      $taken += $gwPort
    $pgPort = Get-FreePort 5432 $taken;      $taken += $pgPort
    $paPort = Get-FreePort 5050 $taken

    $values = [ordered]@{
        AOA_UI_PORT                  = $uiPort
        AOA_GATEWAY_PORT             = $gwPort
        POSTGRES_PORT                = $pgPort
        AOA_PGADMIN_PORT             = $paPort
        APP_URL                      = "http://localhost:$uiPort"
        AUTO_ONTOLOGY_MCP_PUBLIC_URL = "http://localhost:$gwPort"
        POSTGRES_PASSWORD            = New-Secret 28
        AUTO_ONTOLOGY_ADMIN_PASSWORD = New-Secret 20
        AUTH_SECRET                  = New-Secret 48
        PGADMIN_PASSWORD             = New-Secret 20
        AOA_DW_READER_PASSWORD       = New-Secret 28
        AOA_LEDGER_PASSWORD          = New-Secret 28
    }
    if ($keepKey) { $values["DEFAULT_MODELS_API_KEY"] = $keepKey }

    $lines = Get-Content ".env.example" | ForEach-Object {
        if ($_ -match '^([A-Z_]+)=') {
            $name = $Matches[1]
            if ($values.Contains($name)) { "$name=$($values[$name])" } else { $_ }
        } else { $_ }
    }
    # UTF-8 without BOM and LF endings: Compose reads this file inside Linux containers.
    $text = ($lines -join "`n") + "`n"
    [System.IO.File]::WriteAllText((Join-Path $root ".env"), $text, (New-Object System.Text.UTF8Encoding($false)))

    Write-Step "Created .env (secrets generated; ports: UI $uiPort, gateway $gwPort, Postgres $pgPort)"
    foreach ($pair in @(@(3000, $uiPort, "UI"), @(8080, $gwPort, "gateway"), @(5432, $pgPort, "Postgres"))) {
        if ($pair[0] -ne $pair[1]) {
            Write-Host "    note: port $($pair[0]) is in use on this machine, $($pair[2]) moved to $($pair[1])" -ForegroundColor Yellow
        }
    }
}

New-Item -ItemType Directory -Force -Path "var/audit" | Out-Null

$hasKey = -not (Select-String -Path ".env" -Pattern '^DEFAULT_MODELS_API_KEY=(.*REPLACE_WITH.*)?$' -Quiet)
Write-Host ""
Write-Host "Setup complete. Next:" -ForegroundColor Green
if (-not $hasKey) {
    Write-Host "  1. Put your model key in .env  (DEFAULT_MODELS_API_KEY=nvapi-... from https://build.nvidia.com, or another provider's: see .env.example)"
} else {
    Write-Host "  1. Model key already present in .env"
}
Write-Host "  2. .\scripts\stack.ps1 up          # build + start everything, seeds the synthetic warehouse (AOA_DEMO_DATA)"
Write-Host "  3. .\scripts\bootstrap.ps1         # compile the ontology, create the agent account, apply KPI packs"
