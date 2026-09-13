[CmdletBinding()]
param(
    [string]$SqlFile = (Join-Path $PSScriptRoot "..\sql\normalize_unsw_nb15.sql"),
    [string]$BronzePath = (Join-Path $PSScriptRoot "..\datasets\unsw-nb15\bronze\source_system=unsw_nb15\data.parquet"),
    [string]$SilverPath = (Join-Path $PSScriptRoot "..\datasets\unsw-nb15\silver\source_system=unsw_nb15\data.parquet"),
    [string]$DuckDbCommand = "duckdb"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Convert-ToSqlLiteral([string]$Value) {
    return $Value.Replace("'", "''").Replace("\", "/")
}

if (-not (Test-Path -LiteralPath $SqlFile -PathType Leaf)) {
    throw "SQL file not found: $SqlFile"
}
if (-not (Test-Path -LiteralPath $BronzePath -PathType Leaf)) {
    throw "Bronze Parquet not found: $BronzePath"
}

$resolvedSilverPath = [IO.Path]::GetFullPath($SilverPath)
$silverDirectory = Split-Path -Parent $resolvedSilverPath
New-Item -ItemType Directory -Force -Path $silverDirectory | Out-Null

$sql = Get-Content -LiteralPath $SqlFile -Raw
$sql = $sql.Replace("{{BRONZE_PATH}}", (Convert-ToSqlLiteral $BronzePath))
$sql = $sql.Replace("{{SILVER_PATH}}", (Convert-ToSqlLiteral $resolvedSilverPath))

& $DuckDbCommand -c $sql
if ($LASTEXITCODE -ne 0) {
    throw "DuckDB CLI failed with exit code $LASTEXITCODE"
}

Write-Host "SQL completed successfully."
Write-Host "Output: $resolvedSilverPath"
