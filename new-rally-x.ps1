param([string]$Action = 'check-env')
# Includes phase4-disk, phase4-disk-run and phase4-disk-test. Remaining
# arguments (for example --preset null-audio) pass unchanged to build.sh.
Push-Location -LiteralPath $PSScriptRoot
try {
    wsl bash scripts/build.sh $Action @args
    $status = $LASTEXITCODE
} finally {
    Pop-Location
}
if ($status -ne 0) { exit $status }
