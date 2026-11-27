# Starts the world server with this checkout's Japan settings (japan/RUN_SERVER.md).
# The cache settings live here, not upstream's files: the download cache's folder and cap (earthd's own
# --cache-dir / --cache-cap) and the built tiles' cache (revisit.MAX_MB, only the BNE_REVISIT_MB environment
# variable sets it: 2 GB otherwise), the variable set for this server process only.
#
#   powershell -ExecutionPolicy Bypass -File japan\run_server.ps1
#   powershell -ExecutionPolicy Bypass -File japan\run_server.ps1 -CacheDir D:\bne-cache -CacheCapGb 200
#   powershell -ExecutionPolicy Bypass -File japan\run_server.ps1 --offline     (earthd's own options pass through)
param(
    [string]$CacheDir = $(if ($env:BNE_JP_CACHE_DIR) { $env:BNE_JP_CACHE_DIR } else { "E:\Cache\beamng-earth" }),
    [double]$CacheCapGb = 100,
    [int]$RevisitMb = 20000,
    [string]$UserDir = "$env:LOCALAPPDATA\BeamNG\BeamNG.drive\current"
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
$rest = $Rest
& $py (Join-Path $root "server\earthd.py") `
    --user-dir $UserDir `
    --cache-dir $CacheDir --cache-cap $CacheCapGb `
    --deshadow full --near-visual detail `
    --airports on --sea on --trees on --buildings on --gas-stations on `
    @rest
exit $LASTEXITCODE
