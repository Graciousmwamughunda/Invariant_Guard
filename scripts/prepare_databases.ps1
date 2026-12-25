# Windows wrapper for scripts/prepare_databases.py; all arguments are passed through.
#   .\scripts\prepare_databases.ps1 --help
Set-Location (Join-Path $PSScriptRoot "..")
. (Join-Path $PSScriptRoot "_env.ps1")
$venvPy = Join-Path ".venv" "Scripts\python.exe"
& $venvPy "scripts\prepare_databases.py" @args
exit $LASTEXITCODE
