<#
.SYNOPSIS
  Shared settings, dot-sourced by stack.ps1 and run_agent.ps1. Does nothing on its own.
#>

function Get-DotEnvValue([string]$Root, [string]$Name) {
    $path = Join-Path $Root ".env"
    if (-not (Test-Path $path)) { return "" }
    $m = Select-String -Path $path -Pattern "^$Name=(.*)$" | Select-Object -First 1
    if (-not $m) { return "" }
    $m.Matches[0].Groups[1].Value.Trim().Trim('"').Trim("'")
}

# Where packs, policies, workflows, agents and sources.yaml live: AOA_CONTENT_DIR
# from the environment or .env (relative to the repository), else the repository,
# whose content is the worked example. Returned absolute, with forward slashes.
function Get-ContentDir([string]$Root) {
    $value = $env:AOA_CONTENT_DIR
    if (-not $value) { $value = Get-DotEnvValue $Root "AOA_CONTENT_DIR" }
    if (-not $value) { return ($Root -replace "\\", "/") }
    if (-not [IO.Path]::IsPathRooted($value)) { $value = Join-Path $Root $value }
    if (-not (Test-Path -LiteralPath $value -PathType Container)) {
        throw "AOA_CONTENT_DIR '$value' does not exist. Create it with: .\scripts\init_content.ps1 '$value'"
    }
    (Resolve-Path -LiteralPath $value).Path -replace "\\", "/"
}

# The synthetic warehouse (docker-compose.demo.yml) is on unless AOA_DEMO_DATA=false.
function Test-DemoData([string]$Root) {
    $value = $env:AOA_DEMO_DATA
    if (-not $value) { $value = Get-DotEnvValue $Root "AOA_DEMO_DATA" }
    -not ($value -match '^(false|0|no|off)$')
}
