<#
.SYNOPSIS
  Creates a content directory: your own packs, policies, workflows, agents and
  sources.yaml, kept apart from the accelerator's code.

.DESCRIPTION
  Writes the layout and a sources.yaml template. Never overwrites a file that is
  already there, so it is safe to re-run. With -Example it also copies this
  repository's worked example (two packs, two policy files, two workflows and
  their agents) to start from.

  Then point the stack at it with one line in .env:
      AOA_CONTENT_DIR=<the directory>
  and, if Auto Ontology should read only your own warehouses:
      AOA_DEMO_DATA=false

.EXAMPLE
  .\scripts\init_content.ps1 ..\my-decision-content
  .\scripts\init_content.ps1 C:\work\decisions -Example
#>
param(
    [Parameter(Mandatory = $true)][string]$Path,
    [switch]$Example
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$template = Join-Path $root "tools\content-template"

$target = if ([IO.Path]::IsPathRooted($Path)) { $Path } else { Join-Path (Get-Location) $Path }
New-Item -ItemType Directory -Force -Path $target | Out-Null
$target = (Resolve-Path -LiteralPath $target).Path
if ($target.TrimEnd("\") -eq $root.TrimEnd("\")) { throw "That is this repository; its content is the worked example already." }

$written = 0
function Copy-New([string]$From, [string]$To) {
    if (Test-Path -LiteralPath $To) { Write-Host "  kept     $To"; return }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $To) | Out-Null
    Copy-Item -LiteralPath $From -Destination $To
    Write-Host "  created  $To"
    $script:written++
}

foreach ($dir in "semantic-packs", "policies", "workflows", "agents") {
    New-Item -ItemType Directory -Force -Path (Join-Path $target $dir) | Out-Null
}
Copy-New (Join-Path $template "README.md") (Join-Path $target "README.md")
if ($Example) {
    Copy-New (Join-Path $root "sources.yaml") (Join-Path $target "sources.yaml")
    foreach ($dir in "semantic-packs", "policies", "workflows") {
        Get-ChildItem (Join-Path $root $dir) -Filter *.yaml | ForEach-Object {
            Copy-New $_.FullName (Join-Path $target "$dir\$($_.Name)")
        }
    }
    # Workflow modules only: run.py and runtime.py are the shared loop, which stays here.
    Get-ChildItem (Join-Path $root "agents") -Filter *.py |
        Where-Object { $_.Name -ne "run.py" -and $_.Name -ne "runtime.py" } |
        ForEach-Object { Copy-New $_.FullName (Join-Path $target "agents\$($_.Name)") }
} else {
    Copy-New (Join-Path $template "sources.yaml") (Join-Path $target "sources.yaml")
}

$forward = $target -replace "\\", "/"
Write-Host ""
Write-Host "Content directory ready: $forward ($written file(s) written)" -ForegroundColor Green
Write-Host "  1. Add to .env:            AOA_CONTENT_DIR=$forward"
Write-Host "  2. Your own warehouse only: AOA_DEMO_DATA=false, and list it in sources.yaml"
Write-Host "  3. .\scripts\stack.ps1 up; .\scripts\bootstrap.ps1; then the verifiers (docs/PRODUCTION.md)"
