<#
.SYNOPSIS
  Checks that Auto Ontology still holds every certified KPI as certified: each
  pack metric is compared with the SQL attribute of the same name, and any
  difference fails, with whether the numbers differ today and who changed it.
  Needs the running stack and a compiled ontology.

.EXAMPLE
  .\scripts\verify_ontology.ps1
#>
$ErrorActionPreference = "Stop"
& (Join-Path $PSScriptRoot "stack.ps1") compose run --rm aoa-tools python tools/ontology.py verify
