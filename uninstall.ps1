#Requires -Version 5.1
$ErrorActionPreference = 'Stop'
codex plugin remove codex-autotitle@autotitle-local
if ($LASTEXITCODE -ne 0) { throw 'Plugin removal failed.' }
codex plugin marketplace remove autotitle-local
if ($LASTEXITCODE -ne 0) { throw 'Local marketplace removal failed.' }
Write-Host 'Removed AutoTitle. Local settings and history remain in CODEX_HOME/autotitle.'
