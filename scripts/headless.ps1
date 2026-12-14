param(
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$CliArgs
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Push-Location (Join-Path $Root "backend")
try {
    if (-not $CliArgs -or $CliArgs.Count -eq 0) {
        uv run mediajosjis --help
    } else {
        uv run mediajosjis @CliArgs
    }
} finally {
    Pop-Location
}
