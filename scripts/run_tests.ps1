# Run the complete test suite (original + research tests) and keep the log.
#   .\scripts\run_tests.ps1
#   .\scripts\run_tests.ps1 -k cascade       # extra pytest arguments are passed through
Set-Location (Join-Path $PSScriptRoot "..")
. (Join-Path $PSScriptRoot "_env.ps1")
if (Get-Command docker -ErrorAction SilentlyContinue) { docker compose up -d --wait postgres | Out-Null }
New-Item -ItemType Directory -Force -Path "results\tests" | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmssZ")
$venvPy = Join-Path ".venv" "Scripts\python.exe"
& $venvPy -m pytest -p no:cacheprovider -rfEs "--junitxml=results/tests/junit_$stamp.xml" @args 2>&1 |
    Tee-Object -FilePath "results\tests\pytest_$stamp.txt"
$code = $LASTEXITCODE
Write-Host "log: results\tests\pytest_$stamp.txt (exit $code)"
exit $code
