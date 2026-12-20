---
name: freefall-desktop-control
description: >-
  Workflow for controlling the Windows desktop via the local Freefall MCP server
  (using Antigravity as the planner with no paid external APIs). Activate whenever
  the user asks to view the screen, click, type, or automate Windows desktop apps
  using Freefall.
---

# Freefall Desktop Control (Windows + Antigravity MCP)

Use the local Freefall MCP server as eyes and hands while Antigravity acts as
the planner (no external paid LLM API keys required).

## Workflow

1. **Observe first (`freefall_observe`)**:
   - Always capture and inspect the screen before clicking or typing.
   - Use `display=1..N` (`0` = cursor monitor) to target secondary monitors when needed; `freefall_observe` returns both active `display` and all available `displays`.
   - Pass `include_ui=True` on Windows apps to get exact JPEG pixel centers (`cx`, `cy`) of visible controls from Windows UI Automation instead of estimating coordinates by eye.
   - Never overwrite or type into an existing user file; open a new tab/window or confirm target focus first.
2. **Enable live mode only for real actions**:
   - Call `freefall_set_mode(mode="drive")` before executing real clicks or typing (requires `FREEFALL_MCP_LOCAL_LIVE=1`).
   - Remind the user not to touch the mouse or keyboard while `drive` actions run (user input triggers takeover pause; pressing `Esc` twice triggers the kill switch immediately).
   - Risky actions (closing windows, deleting items, shell commands, credentials, payments, sending) automatically trigger a native Windows Yes/No confirmation dialog (default **No**).
3. **Act fast and verify (`freefall_act` → `freefall_observe`)**:
   - **Skip slow taskbar clicks:** prefer direct launchers/URIs when available (`Start-Process` for apps, folders, URLs, or `steam://rungameid/<id>`) and keyboard shortcuts (`press h`, `ctrl+l`, `return`).
   - **Batch predictable steps:** combine known sequences (`click X Y`, `wait MS`, `click X2 Y2`) in a single `freefall_act` call instead of observing after every single click.
   - **Use lean screenshots:** inspect frames with `MediaResolution="low"` while navigating; switch to `"medium"` or `"high"` only when reading small text or final verification.
   - Use JPEG pixel coordinates from the latest frame and re-observe to confirm key state transitions.
4. **Always clean up and notify on completion**:
   - Return to `freefall_set_mode(mode="dry-run")` when finished so the Windows input hook is released cleanly.
   - **Always call `freefall_notify`** with `focus_antigravity=True` at the end of every live `drive` desktop task (even if stopped or failed) so Windows plays the completion sound, shows the tray notification, and brings Antigravity back to the front.
