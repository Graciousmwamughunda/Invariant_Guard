# Install InvariantGuard-Research on Windows (PowerShell 5.1+ or 7, Docker Desktop).
#   .\scripts\install.ps1              # venv + dependencies + .env + test database
#   .\scripts\install.ps1 -Research    # also start the persistent, tuned research database
param([switch]$Research)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

function Find-Python311 {
    # Returns the command line (exe + arguments) of a Python 3.11 interpreter.
    foreach ($line in @("py -3.11", "python3.11", "python")) {
        $parts = $line.Split(" ")
        $exe = $parts[0]
        $extra = @($parts | Select-Object -Skip 1)
        if (Get-Command $exe -ErrorAction SilentlyContinue) {
            # Windows PowerShell 5.1 turns any stderr line of a native command into a terminating
            # error under ErrorActionPreference=Stop (e.g. "py -3.11" listing the installed versions
            # when 3.11 is missing), so probe each candidate with errors non-terminating.
            $previous = $ErrorActionPreference
            $ErrorActionPreference = "Continue"
            try {
                $version = (& $exe @extra -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null | Out-String).Trim()
            } catch {
                $version = ""
            } finally {
                $ErrorActionPreference = $previous
            }
            if ($version -eq "3.11") { return $line }
        }
    }
    throw "Python 3.11 not found. Install Python 3.11 (64-bit) from https://www.python.org/downloads/release/python-3119/ (tick 'Add python.exe to PATH'), close and reopen PowerShell, and re-run."
}

$pyParts = (Find-Python311).Split(" ")
$pyExe = $pyParts[0]
$pyArgs = @($pyParts | Select-Object -Skip 1)
Write-Host "Using Python 3.11: $($pyParts -join ' ')"

# From here on, native tools (pip, docker) write progress to stderr; Windows PowerShell 5.1 would
# treat that as a terminating error, so failures are detected by exit code instead.
$ErrorActionPreference = "Continue"
function Invoke-Checked([string]$what, [scriptblock]$command) {
    & $command
    if ($LASTEXITCODE -ne 0) { Write-Error "$what failed (exit code $LASTEXITCODE)"; exit 1 }
}

if (-not (Test-Path ".venv")) { Invoke-Checked "creating .venv" { & $pyExe @pyArgs -m venv .venv } }
$venvPy = Join-Path ".venv" "Scripts\python.exe"
Invoke-Checked "upgrading pip" { & $venvPy -m pip install --upgrade pip }
Invoke-Checked "pip install" { & $venvPy -m pip install -r requirements.lock }
Invoke-Checked "installing the project" { & $venvPy -m pip install --no-deps -e . }
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env" }

if (Get-Command docker -ErrorAction SilentlyContinue) {
    Invoke-Checked "starting the test database" { docker compose up -d --wait postgres }
    if ($Research) { Invoke-Checked "starting the research database" { docker compose -f compose.research.yaml up -d --wait } }
} else {
    Write-Warning "Docker not found: install Docker Desktop or set DATABASE_URL in .env to a PostgreSQL 16 server."
}
. (Join-Path $PSScriptRoot "_env.ps1")
& $venvPy scripts\check_environment.py
Write-Host "Installed. Next: .\.venv\Scripts\python.exe -m jupyter lab notebooks\20_realdata_suite.ipynb"
