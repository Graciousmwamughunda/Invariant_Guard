# Windows wrapper for scripts/run_all_experiments.py; all arguments are passed through.
#   .\scripts\run_all_experiments.ps1 --help
Set-Location (Join-Path $PSScriptRoot "..")
. (Join-Path $PSScriptRoot "_env.ps1")
$venvPy = Join-Path ".venv" "Scripts\python.exe"
& $venvPy "scripts\run_all_experiments.py" @args
exit $LASTEXITCODE
