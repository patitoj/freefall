# Freefall Desktop Control — Antigravity Plugin

Bundles the local Windows Freefall MCP server (`freefall-desktop`), the `freefall-desktop-control` skill, and desktop safety rules into a single Antigravity plugin.

## Included Components
- **MCP Server (`mcp_config.json`):** launches `freefall mcp` with `FREEFALL_MCP_LOCAL_LIVE=1` (exposing `freefall_observe`, `freefall_act`, `freefall_set_mode`, `freefall_notify`, etc.).
- **Skill (`skills/freefall-desktop-control/SKILL.md`):** step-by-step workflow for multi-monitor observation, UI Automation clicking, batched actions, and completion alerts.
- **Rules (`rules/AGENTS.md`):** guardrails requiring observation before acting, preserving open user files, and always notifying when done.

## Installation (Windows)
Run the installer from the root of this repository:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install-antigravity-plugin.ps1
```

See [README_ANTIGRAVITY.md](../README_ANTIGRAVITY.md) for full documentation, environment variables, and safety details.
