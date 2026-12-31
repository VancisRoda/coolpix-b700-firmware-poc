param(
    [Parameter(Mandatory = $true)][string]$OfficialV16Bin,
    [Parameter(Mandatory = $true)][string]$OutputBin
)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
python -m b700poc.build --stock $OfficialV16Bin --output $OutputBin
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
