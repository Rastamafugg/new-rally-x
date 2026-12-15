param([string]$Action = 'check-env')
Push-Location -LiteralPath $PSScriptRoot
try {
    wsl bash scripts/build.sh $Action @args
    $status = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($status -ne 0) { exit $status }
