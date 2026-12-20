# Freefall Desktop Control Rules

- When automating the Windows desktop via Freefall MCP, always call `freefall_observe` before executing any `freefall_act` command.
- Never overwrite, modify, or type into an already open user document without opening a fresh tab/window or getting explicit user confirmation.
- At the end of any `drive` desktop task (whether succeeded, stopped, or failed), always return Freefall to `dry-run` and call `freefall_notify` with `focus_antigravity=True` so the user knows it is safe to touch the mouse and keyboard again.
