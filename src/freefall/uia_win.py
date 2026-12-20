"""Read-only Windows UI Automation inspector for interactive controls.

Uses built-in .NET UIAutomationClient via a fully static PowerShell script
(zero extra Python dependencies, no string interpolation of external input).
Coordinates are mapped into the active frame's JPEG pixel space so callers
can pass `cx`, `cy` directly to `freefall_act` click commands.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from ctypes import wintypes
from typing import Any

from .types import DisplayGeometry

CREATE_NO_WINDOW = 0x08000000
DEFAULT_MAX_ELEMENTS = 80
DEFAULT_TIMEOUT_S = 6.0

# Static PowerShell script: reads HWND and max count strictly from environment.
_UIA_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

$hwndVal = [Int64]$env:FREEFALL_UIA_HWND
$maxItems = [int]$env:FREEFALL_UIA_MAX
if ($hwndVal -le 0) {
    Write-Output '{"window":"","elements":[]}'
    exit 0
}

$el = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$hwndVal)
$winTitle = ''
try { $winTitle = $el.Current.Name } catch {}

$wanted = @(
    [System.Windows.Automation.ControlType]::Button,
    [System.Windows.Automation.ControlType]::Edit,
    [System.Windows.Automation.ControlType]::Hyperlink,
    [System.Windows.Automation.ControlType]::TabItem,
    [System.Windows.Automation.ControlType]::MenuItem,
    [System.Windows.Automation.ControlType]::CheckBox,
    [System.Windows.Automation.ControlType]::RadioButton,
    [System.Windows.Automation.ControlType]::ComboBox,
    [System.Windows.Automation.ControlType]::ListItem,
    [System.Windows.Automation.ControlType]::TreeItem
)

$typeConds = $wanted | ForEach-Object {
    New-Object System.Windows.Automation.PropertyCondition(
        [System.Windows.Automation.AutomationElement]::ControlTypeProperty, $_
    )
}
$orCond = New-Object System.Windows.Automation.OrCondition($typeConds)
$nodes = $el.FindAll([System.Windows.Automation.TreeScope]::Descendants, $orCond)

$items = New-Object System.Collections.Generic.List[object]
for ($i = 0; $i -lt $nodes.Count -and $items.Count -lt $maxItems; $i++) {
    $c = $nodes.Item($i)
    try {
        $cur = $c.Current
        if ($cur.IsOffscreen -or -not $cur.IsEnabled) { continue }
        $isPwd = $false
        try { $isPwd = [bool]$cur.IsPassword } catch {}
        $r = $cur.BoundingRectangle
        if ($r.Width -lt 4 -or $r.Height -lt 4 -or [double]::IsInfinity($r.Left) -or [double]::IsNaN($r.Left)) { continue }
        $typeName = $cur.ControlType.ProgrammaticName -replace '^ControlType\.', ''
        $name = ''
        if (-not $isPwd) {
            $name = ($cur.Name -replace '[\x00-\x1F\x7F]', ' ').Trim()
            if ($name.Length -gt 80) { $name = $name.Substring(0, 80) }
        }
        if (-not $name -and $typeName -notin @('Edit', 'ComboBox', 'CheckBox', 'RadioButton')) { continue }
        $items.Add([pscustomobject]@{
            type = $typeName
            name = $name
            left = [int][Math]::Round($r.Left)
            top = [int][Math]::Round($r.Top)
            width = [int][Math]::Round($r.Width)
            height = [int][Math]::Round($r.Height)
            password = $isPwd
        })
    } catch {
        continue
    }
}

[pscustomobject]@{
    window = (($winTitle -replace '[\x00-\x1F\x7F]', ' ').Trim())
    elements = $items
} | ConvertTo-Json -Compress -Depth 4
"""


def _foreground_hwnd() -> int:
    if sys.platform != "win32":
        return 0
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        hwnd = user32.GetForegroundWindow()
        return int(hwnd) if hwnd else 0
    except Exception:
        return 0


def map_rect_to_frame(
    rect: dict[str, Any],
    display: DisplayGeometry,
    frame_width: int,
    frame_height: int,
) -> dict[str, Any] | None:
    """Convert a virtual-screen rect into active frame JPEG pixels, or None if off this display."""
    left = float(rect["left"])
    top = float(rect["top"])
    width = float(rect["width"])
    height = float(rect["height"])
    right = left + width
    bottom = top + height

    disp_left = float(display.x)
    disp_top = float(display.y)
    disp_w = float(display.width_pt)
    disp_h = float(display.height_pt)
    if disp_w <= 0 or disp_h <= 0 or frame_width <= 0 or frame_height <= 0:
        return None

    # Discard elements that do not intersect the captured display.
    cl = max(left, disp_left)
    ct = max(top, disp_top)
    cr = min(right, disp_left + disp_w)
    cb = min(bottom, disp_top + disp_h)
    if cr - cl < 2 or cb - ct < 2:
        return None

    sx = frame_width / disp_w
    sy = frame_height / disp_h
    fx = int(round((cl - disp_left) * sx))
    fy = int(round((ct - disp_top) * sy))
    fw = max(1, int(round((cr - cl) * sx)))
    fh = max(1, int(round((cb - ct) * sy)))
    return {
        "type": str(rect.get("type", "")),
        "name": str(rect.get("name", "")),
        "x": fx,
        "y": fy,
        "w": fw,
        "h": fh,
        "cx": fx + fw // 2,
        "cy": fy + fh // 2,
        **({"password": True} if rect.get("password") else {}),
    }


def inspect_foreground_elements(
    display: DisplayGeometry,
    frame_width: int,
    frame_height: int,
    *,
    max_elements: int = DEFAULT_MAX_ELEMENTS,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    hwnd: int | None = None,
) -> dict[str, Any]:
    """Return foreground window title and visible interactive UI elements mapped to JPEG pixels."""
    if sys.platform != "win32":
        return {"window": "", "elements": [], "note": "UI Automation is Windows-only"}

    target_hwnd = _foreground_hwnd() if hwnd is None else int(hwnd)
    if target_hwnd <= 0:
        return {"window": "", "elements": []}

    env = os.environ.copy()
    env["FREEFALL_UIA_HWND"] = str(target_hwnd)
    env["FREEFALL_UIA_MAX"] = str(max(1, min(int(max_elements), 200)))

    try:
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", _UIA_PS_SCRIPT],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            creationflags=CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired:
        return {"window": "", "elements": [], "error": "ui_automation_timeout"}
    except Exception as exc:
        return {"window": "", "elements": [], "error": f"ui_automation_failed: {exc}"}

    raw = (proc.stdout or "").strip()
    if proc.returncode != 0 or not raw:
        return {"window": "", "elements": []}

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {"window": "", "elements": []}

    raw_elements = data.get("elements") or []
    if isinstance(raw_elements, dict):
        raw_elements = [raw_elements]

    mapped: list[dict[str, Any]] = []
    for item in raw_elements:
        if not isinstance(item, dict):
            continue
        el = map_rect_to_frame(item, display, frame_width, frame_height)
        if el is not None:
            mapped.append(el)

    return {
        "window": str(data.get("window", "")),
        "elements": mapped,
    }
