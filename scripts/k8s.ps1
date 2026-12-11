<#
.SYNOPSIS
  Operates the accelerator on Kubernetes (docs/KUBERNETES.md). Same commands as: scripts/aoa k8s ...

.EXAMPLE
  .\scripts\k8s.ps1 content                         # content directory -> ConfigMaps
  .\scripts\k8s.ps1 images -Registry registry.example.com/aoa -Tag 0.1.0 -Push
  .\scripts\k8s.ps1 bootstrap                       # run the bootstrap Job, print its log
  .\scripts\k8s.ps1 agent marketing_budget_guard    # run a workflow's agent now
  .\scripts\k8s.ps1 approve list
  .\scripts\k8s.ps1 approve approve 3f2a9c1e --note "Agreed with finance"
  .\scripts\k8s.ps1 autonomy                        # the scorecard, from the Postgres ledger
  Add -Namespace <ns> and -Release <name> when they are not kubectl's default and "aoa".
#>
param(
    [Parameter(Position = 0)]
    [ValidateSet("content", "images", "bootstrap", "agent", "approve", "autonomy")]
    [string]$Action,
    [string]$Namespace = "",
    [string]$Release = "aoa",
    [string]$Prefix = "aoa-content",
    [string]$Registry = "",
    [string]$Tag = "",
    [switch]$Push,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Rest = @()
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
. (Join-Path $PSScriptRoot "_settings.ps1")
if (-not $Action) { Get-Help $MyInvocation.MyCommand.Path -Examples; exit 1 }

# Text to and from kubectl is UTF-8 without a byte-order mark, so files and notes
# keep any non-ASCII characters. Windows PowerShell 5.1 takes these from the
# session, not the script, so they are set there and put back at the end.
$savedEncodings = @($global:OutputEncoding, [Console]::InputEncoding, [Console]::OutputEncoding)
$utf8 = New-Object System.Text.UTF8Encoding $false
$global:OutputEncoding = $utf8
[Console]::InputEncoding = $utf8
[Console]::OutputEncoding = $utf8

function Invoke-Kube {
    $all = @()
    if ($Namespace) { $all += @("-n", $Namespace) }
    & kubectl @($all + $args)
}

# kubectl <verb> -f - with a manifest on its standard input.
function Send-Manifest([string]$Verb, [string]$Manifest) {
    $all = @()
    if ($Namespace) { $all += @("-n", $Namespace) }
    $Manifest | & kubectl @($all + @($Verb, "-f", "-"))
}

function Assert-Ok([string]$What) {
    if ($LASTEXITCODE -ne 0) { throw "$What failed (exit $LASTEXITCODE)." }
}

# The chart's object names (aoa.fullname in deploy/helm/aoa-accelerator).
function Get-FullName {
    if ($Release -like "*aoa*") { return $Release }
    "$Release-aoa"
}

function Assert-CronJob([string]$Name) {
    Invoke-Kube get cronjob $Name -o name | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "No CronJob $Name. Is the chart installed as release '$Release'? (-Release, -Namespace)" }
}

# Waits for a Job, prints its log, and fails if it did not succeed.
function Wait-Job([string]$Job) {
    $state = ""
    for ($i = 0; $i -lt 120; $i++) {
        $state = (Invoke-Kube get job $Job -o "jsonpath={.status.succeeded}/{.status.failed}") -join ""
        if ($state -match '^1/' -or $state -match '/[1-9]') { break }
        Start-Sleep -Seconds 5
    }
    Invoke-Kube logs "job/$Job" --all-containers --tail=-1
    if ($state -notmatch '^1/') { throw "job/$Job did not succeed (succeeded/failed: $state)" }
}

function Start-FromCronJob([string]$CronJob) {
    Assert-CronJob $CronJob
    $job = "$CronJob-" + [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    Invoke-Kube create job $job "--from=cronjob/$CronJob" | Out-Null
    Assert-Ok "Creating job/$job"
    Write-Host "started job/$job"
    Wait-Job $job
}

# A one-off command in the tools image (approvals, the scorecard), as a Job made
# from the chart's suspended operator CronJob with the arguments filled in.
function Start-ToolJob([string[]]$Arguments) {
    $cronJob = (Get-FullName) + "-operator"
    Assert-CronJob $cronJob
    $job = "$cronJob-" + [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    $manifest = (Invoke-Kube create job $job "--from=cronjob/$cronJob" --dry-run=client -o json) -join "`n"
    Assert-Ok "Rendering job/$job"
    $json = ($Arguments | ForEach-Object { ConvertTo-Json -InputObject ([string]$_) -Compress }) -join ", "
    $manifest = $manifest.Replace('"__AOA_ARGS__"', $json)
    Send-Manifest create $manifest | Out-Null
    Assert-Ok "Creating job/$job"
    Wait-Job $job
}

try {
switch ($Action) {
    "content" {
        # One ConfigMap per part of the content directory; replaced in place.
        $content = Get-ContentDir $Root
        foreach ($part in @("semantic-packs", "policies", "workflows", "agents", "sources")) {
            if ($part -eq "sources") {
                $path = "$content/sources.yaml"
                if (-not (Test-Path -LiteralPath $path)) { throw "$content has no sources.yaml" }
                $from = "--from-file=sources.yaml=$path"
            } else {
                $path = "$content/$part"
                if (-not (Test-Path -LiteralPath $path -PathType Container)) { throw "$content has no $part/ folder" }
                $from = "--from-file=$path"
            }
            $yaml = (Invoke-Kube create configmap "$Prefix-$part" $from --dry-run=client -o yaml) -join "`n"
            Assert-Ok "Rendering configmap/$Prefix-$part"
            Send-Manifest apply $yaml | Out-Null
            Assert-Ok "Applying configmap/$Prefix-$part"
            Write-Host "configmap/$Prefix-$part  from $path"
        }
        Write-Host "The gateway reads changed policies within about a minute; agents read the rest when they next run."
    }
    "images" {
        if (-not $Registry) { throw "Usage: .\scripts\k8s.ps1 images -Registry <registry/prefix> [-Tag <tag>] [-Push]" }
        if (-not $Tag) { $Tag = (& git -C $Root rev-parse --short=12 HEAD); Assert-Ok "git rev-parse" }
        $images = @(
            @{ Name = "aoa-gateway"; Args = @("mcp-gateway") },
            @{ Name = "aoa-model-gate"; Args = @("model-gate") },
            @{ Name = "aoa-tools"; Args = @("-f", "tools/Dockerfile", ".") }
        )
        Push-Location $Root
        try {
            foreach ($image in $images) {
                & docker build -t "$Registry/$($image.Name):$Tag" @($image.Args)
                Assert-Ok "Building $($image.Name)"
            }
            if ($Push) {
                foreach ($image in $images) {
                    & docker push "$Registry/$($image.Name):$Tag"
                    Assert-Ok "Pushing $($image.Name)"
                }
            }
        } finally { Pop-Location }
        Write-Host ""
        Write-Host "For the chart:"
        Write-Host "  --set images.gateway.repository=$Registry/aoa-gateway --set images.gateway.tag=$Tag"
        Write-Host "  --set images.modelGate.repository=$Registry/aoa-model-gate --set images.modelGate.tag=$Tag"
        Write-Host "  --set images.tools.repository=$Registry/aoa-tools --set images.tools.tag=$Tag"
    }
    "bootstrap" { Start-FromCronJob ((Get-FullName) + "-bootstrap") }
    "agent" {
        if ($Rest.Count -lt 1) { throw "Usage: .\scripts\k8s.ps1 agent <workflow>" }
        Start-FromCronJob ((Get-FullName) + "-agent-" + $Rest[0].Replace("_", "-"))
    }
    "approve" {
        if ($Rest.Count -eq 0) { $Rest = @("list") }
        Start-ToolJob (@("tools/approve.py") + $Rest)
    }
    "autonomy" { Start-ToolJob @("tools/autonomy.py", "scorecard") }
}
} finally {
    $global:OutputEncoding = $savedEncodings[0]
    [Console]::InputEncoding = $savedEncodings[1]
    [Console]::OutputEncoding = $savedEncodings[2]
}
