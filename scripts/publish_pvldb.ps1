# Assemble the public InvariantGuard-PVLDB repository folder from a finished run.
#
#   powershell -ExecutionPolicy Bypass -File D:\InvariantGuard-PVLDB\scripts\publish_pvldb.ps1
#
# Copies code, tests, config, docs, notebooks and pvldb_results/ from $Src into a NEW folder $Dst
# (an existing $Dst is renamed, never overwritten), then checks it and writes two zips next to it:
#   <Dst>.zip         everything (for the repository)
#   <Dst>-review.zip  the same without pvldb_results\data (small, for review / upload in a chat)
# Never copied: .venv, downloaded datasets (IMDb *.tsv.gz, Stack Exchange *.7z, BIRD dumps),
# model files (*.gguf), pickles, the working results\ tree, pvldb_results.previous-*.
param(
    [string]$Src = "D:\InvariantGuard-PVLDB",
    [string]$Dst = "D:\InvariantGuard-PVLDB-publish"
)
$ErrorActionPreference = "Stop"
if (-not (Test-Path "$Src\pvldb_results\README.md")) { throw "no pvldb_results\README.md in $Src - run the notebook's collect step first" }
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
if (Test-Path $Dst) { Rename-Item $Dst "$Dst.old-$stamp"; Write-Host "existing $Dst kept as $Dst.old-$stamp" }
New-Item -ItemType Directory -Path $Dst | Out-Null

$xf = @("*.pyc", "*.7z", "*.tsv.gz", "*.tsv", "*.gguf", "*.pkl", "*.pkl.gz", "*.part", "download.log", ".env")
$xd = @("__pycache__", ".hypothesis", ".pytest_cache", ".ipynb_checkpoints", "*.egg-info",
        "$Src\scripts\quarantine", "$Src\datasets\stackexchange\work", "$Src\datasets\imdb\raw",
        "$Src\datasets\bird_interact\raw\lite", "$Src\datasets\bird_interact\raw\full",
        "$Src\datasets\tpce\flat_files", "$Src\datasets\tpce\egen")

function Copy-Dir([string]$rel) {
    if (-not (Test-Path "$Src\$rel")) { Write-Host "  (missing, skipped) $rel"; return }
    robocopy "$Src\$rel" "$Dst\$rel" /E /NFL /NDL /NJH /NJS /NP /XF $xf /XD $xd | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed for $rel (code $LASTEXITCODE)" }
    Write-Host "  copied $rel"
}

Write-Host "Copying from $Src to $Dst"
foreach ($d in @("src", "scripts", "tests", "config", "docs", "notebooks", "pvldb_results",
                 "datasets\ig_bench", "datasets\schema_fixtures", "datasets\existing_fixtures", "datasets\tpce",
                 "datasets\stackexchange", "datasets\imdb", "datasets\bird_interact")) { Copy-Dir $d }
foreach ($f in @("README.md", ".gitignore", "pyproject.toml", "requirements.lock", "compose.yaml",
                 "compose.research.yaml", "compose.crash.yaml", "Dockerfile", ".env.example", ".python-version",
                 "INSTALL.md", "CHANGELOG.md", "LICENSE", "models\MODELS.md", "models\PUT_FILES_HERE.md")) {
    if (Test-Path "$Src\$f") {
        $target = Join-Path $Dst $f
        New-Item -ItemType Directory -Force -Path (Split-Path $target) | Out-Null
        Copy-Item "$Src\$f" $target
    } else { Write-Host "  (missing, skipped) $f" }
}

$textTypes = @("*.md", "*.json", "*.jsonl", "*.csv", "*.txt", "*.log", "*.ipynb", "*.py", "*.yaml", "*.yml", "*.xml", "*.html", "*.sha256")

Write-Host ""
Write-Host "=== Removing user and computer name (publish copy only) ==="
$repl = [ordered]@{}
if ($env:USERNAME -and $env:USERNAME.Length -ge 3) { $repl[$env:USERNAME] = "user" }
if ($env:COMPUTERNAME -and $env:COMPUTERNAME.Length -ge 3) { $repl[$env:COMPUTERNAME] = "host" }
$short = ($env:USERNAME -replace '[^A-Za-z0-9]', '')
if ($short.Length -gt 6) { $repl[$short.Substring(0, 6) + "~1"] = "USER~1" }   # 8.3 form, e.g. C:\Users\ABCDEF~1
$utf8 = New-Object System.Text.UTF8Encoding($false)
$changed = 0
$textFiles = Get-ChildItem $Dst -Recurse -File -Include $textTypes
foreach ($f in $textFiles) {
    $s = [System.IO.File]::ReadAllText($f.FullName)
    $t = $s
    foreach ($k in $repl.Keys) { $t = [regex]::Replace($t, [regex]::Escape($k), $repl[$k], [System.Text.RegularExpressions.RegexOptions]::IgnoreCase) }
    if ($t -cne $s) { [System.IO.File]::WriteAllText($f.FullName, $t, $utf8); $changed++ }
}
Write-Host "  replaced in $changed file(s)"
$out = "$Dst\pvldb_results"
$lines = Get-ChildItem $out -Recurse -File | Where-Object { $_.Name -ne "MANIFEST.sha256" } | Sort-Object FullName | ForEach-Object {
    "{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.FullName.Substring($out.Length + 1).Replace('\', '/')
}
[System.IO.File]::WriteAllText("$out\MANIFEST.sha256", ($lines -join "`n") + "`n", $utf8)
Write-Host "  MANIFEST.sha256 rebuilt ($($lines.Count) files)"
Write-Host ""
Write-Host "=== Checks ==="
$bad = Get-ChildItem $Dst -Recurse -File -Include *.gguf, *.pkl, *.pkl.gz, *.7z, *.tsv.gz, *.tsv, *.part
if ($bad) { $bad | ForEach-Object { Write-Host "  NOT ALLOWED: $($_.FullName)" }; throw "forbidden files copied - nothing zipped" }
Write-Host "  OK: no model, IMDb, Stack Exchange archive or pickle files"

$big = Get-ChildItem $Dst -Recurse -File | Where-Object { $_.Length -gt 95MB }
if ($big) { $big | ForEach-Object { Write-Host ("  TOO BIG for GitHub: {0} ({1:N0} MB)" -f $_.FullName, ($_.Length / 1MB)) } }
else { Write-Host "  OK: no file over 95 MB" }

$bird = Get-ChildItem "$Dst\pvldb_results" -Recurse -File -Filter "LLM_BIRD.md"
if ($bird) { Write-Host "  OK: BIRD report present ($($bird.Count) copies)" } else { Write-Host "  NOTE: no LLM_BIRD.md in pvldb_results (BIRD not collected)" }
if (-not (Test-Path "$Dst\LICENSE")) { Write-Host "  TODO: no LICENSE file - add one to $Dst before publishing" }

$personal = @($repl.Keys)
$text = Get-ChildItem $Dst -Recurse -File -Include $textTypes
foreach ($p in $personal) {
    $hits = $text | Select-String -SimpleMatch -Pattern $p -List
    if ($hits) {
        Write-Host "  STILL FOUND: '$p' appears in $($hits.Count) file(s), e.g.:"
        $hits | Select-Object -First 10 | ForEach-Object { Write-Host "     $($_.Path)" }
    } else { Write-Host "  OK: user/computer name '$p' no longer found" }
}

$files = Get-ChildItem $Dst -Recurse -File
Write-Host ("  {0} files, {1:N2} GB" -f $files.Count, (($files | Measure-Object Length -Sum).Sum / 1GB))

Write-Host ""
Write-Host "=== Zips ==="
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = "$Dst.zip"; $review = "$Dst-review.zip"
foreach ($z in @($zip, $review)) { if (Test-Path $z) { Rename-Item $z "$z.old-$stamp" } }
[System.IO.Compression.ZipFile]::CreateFromDirectory($Dst, $zip, [System.IO.Compression.CompressionLevel]::Optimal, $true)
$tmpRoot = "$Dst.review-tmp-$stamp"; $tmp = "$tmpRoot\InvariantGuard-PVLDB-publish"   # on D:, not C:
robocopy $Dst $tmp /E /NFL /NDL /NJH /NJS /NP /XD "$Dst\pvldb_results\data" | Out-Null
if ($LASTEXITCODE -ge 8) { throw "robocopy failed for the review copy" }
[System.IO.Compression.ZipFile]::CreateFromDirectory($tmp, $review, [System.IO.Compression.CompressionLevel]::Optimal, $true)
Remove-Item -Recurse -Force $tmpRoot
Write-Host ("  {0}  ({1:N0} MB)" -f $zip, ((Get-Item $zip).Length / 1MB))
Write-Host ("  {0}  ({1:N0} MB)" -f $review, ((Get-Item $review).Length / 1MB))
Write-Host "Done. Folder for the repository: $Dst"
