# Install DIA agent skill adapters (Windows)
# Safe to rerun. Requires: py -3
$ErrorActionPreference = "Stop"
$Root = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent
Set-Location $Root
py -3 scripts/governance/install_skills.py
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Skill adapters installed successfully."
