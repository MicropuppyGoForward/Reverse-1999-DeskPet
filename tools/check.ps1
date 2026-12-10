param(
    [switch]$Ui
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "== Python compile =="
$files = Get-ChildItem -File -Filter *.py | Select-Object -ExpandProperty Name
python -m py_compile @files
if ($LASTEXITCODE -ne 0) {
    Write-Host "[FAIL] py_compile"
    exit 1
}
Write-Host "[ OK ] py_compile ($($files.Count) files)"

Write-Host "== Smoke checks =="
$smokeArgs = @("tools\smoke.py")
if ($Ui) { $smokeArgs += "--ui" }
python @smokeArgs
if ($LASTEXITCODE -ne 0) {
    Write-Host "[FAIL] smoke"
    exit 1
}

Write-Host "== Git hygiene (advisory) =="
git status --short 2>$null | ForEach-Object { Write-Host $_ }
Write-Host "All checks passed."
exit 0
