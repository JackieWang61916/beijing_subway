param([string]$BundleDirectory)
$ErrorActionPreference = 'Stop'
$mobile = Split-Path -Parent $PSScriptRoot
$repo = (Resolve-Path -LiteralPath (Join-Path $mobile '..\..')).ProviderPath
if (-not $BundleDirectory) {
    $BundleDirectory = Join-Path $repo 'data\releases\beijing-p0-2026-12-29-13-airport'
}
$source = (Resolve-Path -LiteralPath $BundleDirectory).ProviderPath
Push-Location -LiteralPath $repo
try {
    python -X utf8 -m tools.data_pipeline.sync_p0_bundle $source
    if ($LASTEXITCODE -ne 0) { throw "Offline bundle verification failed." }
} finally {
    Pop-Location
}
