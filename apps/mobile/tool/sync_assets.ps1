$ErrorActionPreference = 'Stop'
$mobile = Split-Path -Parent $PSScriptRoot
$repo = (Resolve-Path -LiteralPath (Join-Path $mobile '..\..')).ProviderPath
$source = Join-Path $repo 'data\normalized'
$assets = Join-Path $mobile 'assets'
$names = @('beijing_route_candidate.json', 'official_operator_map.json')

foreach ($name in $names) {
    if (!(Test-Path -LiteralPath (Join-Path $source $name) -PathType Leaf)) {
        throw "Missing compiled asset: $name"
    }
}

New-Item -ItemType Directory -Path $assets -Force | Out-Null
foreach ($name in $names) {
    $inputPath = Join-Path $source $name
    $outputPath = Join-Path $assets $name
    Copy-Item -LiteralPath $inputPath -Destination $outputPath -Force
    if ((Get-FileHash -LiteralPath $inputPath).Hash -ne (Get-FileHash -LiteralPath $outputPath).Hash) {
        throw "Asset copy failed verification: $name"
    }
}
