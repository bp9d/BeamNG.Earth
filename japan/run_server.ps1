# Starts the world server with this checkout's Japan settings (japan/RUN_SERVER.md; run_server.bat runs this).
# The cache settings live here, not upstream's files: the download cache's folder and cap (earthd's own
# --cache-dir / --cache-cap) and the built tiles' cache (revisit.MAX_MB, only the BNE_REVISIT_MB environment
# variable sets it: 2 GB otherwise), the variable set for this server process only.
#
# -Ground: the ground's colours. "photos" (here the default): the aerial photos, GSI's seamless photo (z18) in Japan
# and the grass tint over it (japan/jpveg.py). "generated": upstream's default since 1.11.0 (10 m Sentinel-2 and the
# map, no photo fetched: GSI's photo is not used). The game's settings page "Ground" is not read when earthd.py is
# started directly (only upstream's launcher and start.py read it), so it is chosen here. BNE_GEN_GROUND set by hand
# wins. Both share one cache folder (the switch is in the cache keys).
#
#   powershell -ExecutionPolicy Bypass -File japan\run_server.ps1
#   powershell -ExecutionPolicy Bypass -File japan\run_server.ps1 -Ground generated
#   powershell -ExecutionPolicy Bypass -File japan\run_server.ps1 -CacheDir D:\bne-cache -CacheCapGb 200
#   powershell -ExecutionPolicy Bypass -File japan\run_server.ps1 --offline     (earthd's own options pass through)
param(
    [string]$CacheDir = $(if ($env:BNE_JP_CACHE_DIR) { $env:BNE_JP_CACHE_DIR } else { "E:\Cache\beamng-earth" }),
    [double]$CacheCapGb = 100,
    [int]$RevisitMb = 20000,
    [string]$UserDir = "$env:LOCALAPPDATA\BeamNG\BeamNG.drive\current",
    [ValidateSet("photos", "generated")]
    [string]$Ground = "photos"
)
$Rest = @($args)          # (earthd's own options: no [Parameter] attributes, so -File leaves "--x" here)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "no $py (run install.py first)" }
New-Item -ItemType Directory -Force $CacheDir | Out-Null

# The game's settings page sends its "Download cache size" when it connects, and the server takes it over
# --cache-cap: say so when it is smaller.
$settings = Join-Path $UserDir "settings\beamngEarth.json"
if (Test-Path $settings) {
    try {
        $gb = (Get-Content $settings -Raw | ConvertFrom-Json).cacheCapGb
        if ($null -ne $gb -and $gb -ne 0 -and $gb -lt $CacheCapGb) {
            Write-Warning ("the game's settings page has Download cache size $gb GB: the server takes that once the " +
                           "game connects. Set it to $CacheCapGb there (or 0: unlimited).")
        }
    } catch { }
}

$env:BNE_REVISIT_MB = "$RevisitMb"
if ($env:BNE_GEN_GROUND) {
    Write-Host "ground: BNE_GEN_GROUND=$env:BNE_GEN_GROUND set by hand (-Ground $Ground not applied)"
} elseif ($Ground -eq "photos") {
    $env:BNE_GEN_GROUND = "off"
}
$groundSay = if ($env:BNE_GEN_GROUND -in @("off", "0", "false", "no")) { "aerial photos (GSI in Japan)" } else { "generated" }
Write-Host "BeamNG.Earth server: ground $groundSay | cache $CacheDir ($CacheCapGb GB) | built tiles $RevisitMb MB"
Write-Host "user dir $UserDir | extra options: $($Rest -join ' ')"
$rest = $Rest
& $py (Join-Path $root "server\earthd.py") `
    --user-dir $UserDir `
    --cache-dir $CacheDir --cache-cap $CacheCapGb `
    --deshadow full --near-visual detail `
    --airports on --sea on --trees on --buildings on --gas-stations on `
    @rest
exit $LASTEXITCODE
