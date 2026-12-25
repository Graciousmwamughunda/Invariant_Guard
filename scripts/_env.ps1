# Load .env into the current PowerShell session (KEY=VALUE lines, # comments).
$envFile = Join-Path (Join-Path $PSScriptRoot "..") ".env"
if (Test-Path $envFile) {
    Get-Content $envFile | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $key, $value = $line.Split("=", 2)
            Set-Item -Path ("Env:" + $key.Trim()) -Value $value.Trim()
        }
    }
}
