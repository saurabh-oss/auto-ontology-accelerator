<#
.SYNOPSIS
  Regenerates the website screenshots used in README.md (docs/images/site-*.png).

.DESCRIPTION
  Renders site/index.html in headless Edge or Chrome with animations settled
  (reduced-motion mode), measures where each section sits, and crops one image per
  section. Run it after changing anything in site/ so the README pictures match the
  live page. Nothing in site/ is modified; the page is measured in a temporary copy.

.EXAMPLE
  .\scripts\site_screenshots.ps1
  .\scripts\site_screenshots.ps1 -Width 1440
#>
param([int]$Width = 1280, [int]$HeroHeight = 832, [int]$Pad = 44)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Drawing

$root = Split-Path -Parent $PSScriptRoot
$site = Join-Path $root "site"
$out = Join-Path $root "docs\images"

# name, element the crop starts at, element it ends at (CSS selectors)
$shots = @(
    @("site-start-here", "#basics .section-head", "#decoder"),
    @("site-same-word", ".sub-head:has(+ .stories)", ".stories"),
    @("site-levels", ".primer-single:has(+ #ladder)", "#ladder"),
    @("site-ontology-ui", ".sub-head:has(+ #shots)", "#shots"),
    @("site-traps", "#problem .section-head", "#trap"),
    @("site-why", "#why .section-head", "#versus"),
    @("site-road", ".sub-head:has(+ #road)", "#road"),
    @("site-usecase-employee", "#uc-employee .uc-head", "#uc-employee .tour"),
    @("site-usecase-semantic", "#uc-semantic .uc-head", "#uc-semantic .tour"),
    @("site-architecture", "#architecture .section-head", ".arch"),
    @("site-gateway", "#gateway .section-head", "#sim-inspector"),
    @("site-policy", "#policy .section-head", ".policy"),
    @("site-workflows", "#workflows .section-head", "#contract"),
    @("site-autonomy", ".sub-head:has(+ #earn)", "#earn")
)

$browser = @(
    "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Microsoft\Edge\Application\msedge.exe",
    "$env:ProgramFiles\Google\Chrome\Application\chrome.exe",
    "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe"
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $browser) { throw "Neither Microsoft Edge nor Google Chrome was found." }

$work = Join-Path ([IO.Path]::GetTempPath()) ("aoa-site-" + [Guid]::NewGuid().ToString("N").Substring(0, 8))
Copy-Item -Recurse $site $work

try {
    # A probe appended to the temporary copy reports each element's position in the
    # same layout the screenshot is taken in.
    $pairs = ($shots | ForEach-Object { "['{0}','{1}','{2}']" -f $_[0], $_[1], $_[2] }) -join ","
    $probe = @"
<script>
window.addEventListener('load', function () {
  setTimeout(function () {
    var out = {};
    [$pairs].forEach(function (s) {
      var a = document.querySelector(s[1]), b = document.querySelector(s[2]);
      if (!a || !b) { out[s[0]] = null; return; }
      var ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect();
      out[s[0]] = [Math.round(Math.min(ra.top, rb.top) + window.scrollY),
                   Math.round(Math.max(ra.bottom, rb.bottom) + window.scrollY)];
    });
    out.total = document.documentElement.scrollHeight;
    var p = document.createElement('pre');
    p.hidden = true;
    p.textContent = 'AOA-OFFSETS' + JSON.stringify(out) + 'AOA-END';
    document.body.appendChild(p);
  }, 1200);
});
</script>
</body>
"@
    $index = Join-Path $work "index.html"
    $html = [IO.File]::ReadAllText($index)
    [IO.File]::WriteAllText($index, $html.Replace("</body>", $probe), (New-Object System.Text.UTF8Encoding($false)))

    $flags = @("--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-prefers-reduced-motion",
               "--force-device-scale-factor=1", "--virtual-time-budget=7000")
    $probeUrl = "file:///" + ($index -replace "\\", "/")
    $siteUrl = "file:///" + ((Join-Path $site "index.html") -replace "\\", "/")

    # The browser writes diagnostics to stderr; PowerShell 5.1 would treat them as errors.
    $ErrorActionPreference = "Continue"

    # Pass 1: measure in a window tall enough to hold any page, to learn the real height.
    $dom = & $browser @flags "--window-size=$Width,20000" "--dump-dom" $probeUrl 2>$null | Out-String
    if ($dom -notmatch "AOA-OFFSETS(\{.*?\})AOA-END") { throw "Could not measure the page." }
    $box = $Matches[1] | ConvertFrom-Json
    $pageHeight = [int]$box.total

    # Pass 2: the whole page in one image, then one crop per section.
    $full = Join-Path $work "full.png"
    & $browser @flags "--window-size=$Width,$pageHeight" "--screenshot=$full" $probeUrl 2>$null | Out-Null
    if (-not (Test-Path $full)) { throw "The browser did not produce a screenshot." }

    if (-not (Test-Path $out)) { New-Item -ItemType Directory -Force $out | Out-Null }

    # The hero is taken at a normal window height so the navigation shows its top-of-page state.
    $hero = Join-Path $out "site-hero.png"
    & $browser @flags "--window-size=$Width,$HeroHeight" "--screenshot=$hero" $siteUrl 2>$null | Out-Null

    $ErrorActionPreference = "Stop"
    $bmp = [System.Drawing.Bitmap]::FromFile($full)
    try {
        foreach ($shot in $shots) {
            $name = $shot[0]
            $range = $box.$name
            if (-not $range) { Write-Warning "$name`: selector not found, skipped"; continue }
            $top = [Math]::Max(0, [int]$range[0] - $Pad)
            $bottom = [Math]::Min($bmp.Height, [int]$range[1] + $Pad)
            $rect = New-Object System.Drawing.Rectangle 0, $top, $bmp.Width, ($bottom - $top)
            $part = $bmp.Clone($rect, [System.Drawing.Imaging.PixelFormat]::Format24bppRgb)
            $part.Save((Join-Path $out "$name.png"), [System.Drawing.Imaging.ImageFormat]::Png)
            $part.Dispose()
        }
    }
    finally { $bmp.Dispose() }

    Get-ChildItem (Join-Path $out "site-*.png") | ForEach-Object {
        $img = [System.Drawing.Image]::FromFile($_.FullName)
        "{0,-26} {1,5} x {2,-5} {3,7:N0} KB" -f $_.Name, $img.Width, $img.Height, ($_.Length / 1KB)
        $img.Dispose()
    }
}
finally {
    $ErrorActionPreference = "Continue"
    if (Test-Path $work) { Remove-Item -Recurse -Force $work -Confirm:$false }
}
