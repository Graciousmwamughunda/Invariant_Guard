# Windows wrapper for scripts/download_datasets.py; all arguments are passed through.
#   .\scripts\download_datasets.ps1 --help
Set-Location (Join-Path $PSScriptRoot "..")
. (Join-Path $PSScriptRoot "_env.ps1")
$venvPy = Join-Path ".venv" "Scripts\python.exe"
& $venvPy "scripts\download_datasets.py" @args
exit $LASTEXITCODE
