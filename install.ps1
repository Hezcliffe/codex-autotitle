#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
Get-Command python,codex -ErrorAction Stop | Out-Null
python -I -B -c "import sys;sys.exit(0 if sys.version_info >= (3,11) else 1)"
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11 or newer is required.' }
$catalog = codex plugin marketplace add "$PSScriptRoot" --json
if ($LASTEXITCODE -ne 0) { throw 'Local marketplace registration failed.' }
if (($catalog | ConvertFrom-Json).marketplaceName -ne 'autotitle-local') {
    throw 'Unexpected marketplace.'
}
$installed = codex plugin add codex-autotitle@autotitle-local --json
if ($LASTEXITCODE -ne 0) { throw 'Plugin install failed.' }
$root = ($installed | ConvertFrom-Json).installedPath
$script = Join-Path $root 'autotitle.py'
foreach ($file in Get-ChildItem -LiteralPath (Join-Path $PSScriptRoot 'plugins/codex-autotitle') -Force -File -Recurse) {
    if ($file.Extension -notin '.py','.md','.json') { continue }
    $relative = $file.FullName.Substring((Join-Path $PSScriptRoot 'plugins/codex-autotitle').Length + 1)
    $copy = Join-Path $root $relative
    if ((Get-FileHash -LiteralPath $file.FullName).Hash -ne (Get-FileHash -LiteralPath $copy).Hash) {
        throw "Installed file mismatch: $relative"
    }
}
Write-Host "Installed and verified: $root"
$report = python -I -B -X utf8 "$script" doctor
if ($LASTEXITCODE -ne 0) { throw 'Installed, but local app-server diagnostics failed.' }
$info = $report | ConvertFrom-Json
$report | Write-Output
if (!$info.enabled -or !$info.async) { throw 'Asynchronous Stop hook not detected.' }
if ($info.trustStatus -notin 'trusted','managed') {
    Write-Warning 'Review the AutoTitle Stop hook in Codex (/hooks) before automatic updates can run.'
}
Write-Host 'Reload Codex to discover the six skills.'
