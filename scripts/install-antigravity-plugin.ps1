<#
.SYNOPSIS
    Installs the Freefall Desktop Control Antigravity plugin on Windows.

.DESCRIPTION
    1. Creates (or reuses) a local Python virtual environment in `.venv` and installs Freefall.
    2. Copies `antigravity-plugin/` to `%USERPROFILE%\.gemini\config\plugins\freefall-desktop`.
    3. Points the installed plugin's `mcp_config.json` directly to `.venv\Scripts\freefall.exe`
       so no global PATH modification is required.

.PARAMETER SkipVenv
    Skip creating `.venv` and running `pip install -e .` (use an existing `.venv`).
#>
param(
    [switch]$SkipVenv
)

$ErrorActionPreference = 'Stop'

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pluginSrc = Join-Path $repoRoot 'antigravity-plugin'
$venvDir = Join-Path $repoRoot '.venv'
$pythonExe = Join-Path $venvDir 'Scripts\python.exe'
$freefallExe = Join-Path $venvDir 'Scripts\freefall.exe'
$pluginDest = Join-Path $env:USERPROFILE '.gemini\config\plugins\freefall-desktop'

if (-not (Test-Path $pluginSrc)) {
    throw "Plugin source folder not found: $pluginSrc"
}

if (-not $SkipVenv) {
    if (-not (Test-Path $pythonExe)) {
        Write-Host "[1/3] Creating Python virtual environment in $venvDir ..."
        & python -m venv $venvDir
        if ($LASTEXITCODE -ne 0) { throw "Failed to create Python virtual environment." }
    }
    Write-Host "[2/3] Installing Freefall (editable) into .venv ..."
    & $pythonExe -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { throw "Failed to upgrade pip." }
    & $pythonExe -m pip install -e $repoRoot
    if ($LASTEXITCODE -ne 0) { throw "Failed to install Freefall." }
}

if (-not (Test-Path $freefallExe)) {
    throw "freefall.exe not found at $freefallExe. Re-run without -SkipVenv."
}

Write-Host "[3/3] Installing Antigravity plugin into $pluginDest ..."
if (Test-Path $pluginDest) {
    Remove-Item -Recurse -Force $pluginDest
}
New-Item -ItemType Directory -Force -Path (Split-Path $pluginDest -Parent) | Out-Null
Copy-Item -Recurse -Force $pluginSrc $pluginDest

# Write exact local executable path into the installed plugin copy (forward slashes for JSON).
$mcpConfigPath = Join-Path $pluginDest 'mcp_config.json'
$mcpConfig = Get-Content $mcpConfigPath -Raw -Encoding UTF8 | ConvertFrom-Json
$mcpConfig.mcpServers.'freefall-desktop'.command = ($freefallExe -replace '\\', '/')
$mcpConfig | ConvertTo-Json -Depth 6 | Set-Content -Path $mcpConfigPath -Encoding UTF8

Write-Host ""
Write-Host "Freefall Desktop Control plugin installed successfully!"
Write-Host "  Plugin path : $pluginDest"
Write-Host "  MCP binary  : $freefallExe"
Write-Host ""
Write-Host "Next steps in Antigravity:"
Write-Host "  1. If you previously added a standalone 'freefall' entry in ~/.gemini/config/mcp_config.json, remove it to avoid duplicate servers."
Write-Host "  2. Reload Window (Ctrl+Shift+P -> Reload Window) or restart Antigravity."
Write-Host "  3. Ask Antigravity: 'Observe my screen with Freefall and list my monitors'."
