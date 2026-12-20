"""Read-only Windows UI Automation inspector for interactive controls.

Uses built-in .NET UIAutomationClient via a fully static PowerShell script
(zero extra Python dependencies, no string interpolation of external input).
Coordinates are captured in Per-Monitor-V2 physical pixels and mapped into the
active frame's JPEG pixel space so callers can pass `cx`, `cy` directly to
`freefall_act` click commands.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
from ctypes import wintypes
from typing import Any

from ._win32 import ensure_dpi_aware
from .notify_win import _powershell_exe
from .types import DisplayGeometry

CREATE_NO_WINDOW = 0x08000000
DWMWA_CLOAKED = 14
DEFAULT_MAX_ELEMENTS = 80
DEFAULT_TIMEOUT_S = 5.0

# Static PowerShell script: reads HWND and max count strictly from environment
# variables. Forces UTF-8 stdout (PowerShell 5.1 defaults to OEM codepages like
# CP850, which would corrupt Spanish accents), enables Per-Monitor-V2 DPI awareness
# so BoundingRectangle matches physical display pixels, and uses a single cached
# FindAll query (CacheRequest + IsOffscreen/IsEnabled native filter) for speed.
_UIA_PS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class FreefallDpi {
    [DllImport("user32.dll")] public static extern bool SetProcessDpiAwarenessContext(IntPtr value);
    [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
}
"@
try {
    if (-not [FreefallDpi]::SetProcessDpiAwarenessContext([IntPtr](-4))) {
        [void][FreefallDpi]::SetProcessDPIAware()
    }
} catch {
    try { [void][FreefallDpi]::SetProcessDPIAware() } catch {}
}

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

$hwndVal = [Int64]$env:FREEFALL_UIA_HWND
$maxItems = [int]$env:FREEFALL_UIA_MAX

if ($hwndVal -le 0) {
    Write-Output '{"window":"","elements":[]}'
    exit 0
}

$root = [System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]$hwndVal)
$winTitle = ''
try { $winTitle = $root.Current.Name } catch {}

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
$visibleCond = New-Object System.Windows.Automation.AndCondition(
    $orCond,
    (New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::IsOffscreenProperty, $false)),
    (New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::IsEnabledProperty, $true))
)

$cache = New-Object System.Windows.Automation.CacheRequest
$cache.Add([System.Windows.Automation.AutomationElement]::NameProperty)
$cache.Add([System.Windows.Automation.AutomationElement]::ControlTypeProperty)
$cache.Add([System.Windows.Automation.AutomationElement]::BoundingRectangleProperty)
$cache.Add([System.Windows.Automation.AutomationElement]::IsPasswordProperty)
$cache.TreeScope = [System.Windows.Automation.TreeScope]::Element

$scope = $cache.Activate()
try {
    $nodes = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $visibleCond)
} finally {
    $scope.Dispose()
}

$namelessOk = @('Edit', 'ComboBox', 'CheckBox', 'RadioButton')
$items = New-Object System.Collections.Generic.List[object]
for ($i = 0; $i -lt $nodes.Count -and $items.Count -lt $maxItems; $i++) {
    $c = $nodes.Item($i)
    try {
        $cur = $c.Cached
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
        if (-not $name -and ($namelessOk -notcontains $typeName)) { continue }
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
    truncated = ($nodes.Count -gt $items.Count -and $items.Count -ge $maxItems)
} | ConvertTo-Json -Compress -Depth 4
"""


def _rect_intersects_display(left: int, top: int, right: int, bottom: int, display: DisplayGeometry) -> bool:
    cl = max(float(left), float(display.x))
    ct = max(float(top), float(display.y))
    cr = min(float(right), float(display.x) + float(display.width_pt))
    cb = min(float(bottom), float(display.y) + float(display.height_pt))
    return (cr - cl) >= 20 and (cb - ct) >= 20


def _window_for_display(display: DisplayGeometry) -> int:
    """Return the foreground HWND if it overlaps `display`, else the topmost visible
    non-minimized, non-cloaked top-level window intersecting `display`."""
    if sys.platform != "win32":
        return 0
    try:
        ensure_dpi_aware()
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
        enum_proc_t = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [enum_proc_t, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.GetForegroundWindow.argtypes = []
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        user32.IsWindowVisible.restype = wintypes.BOOL
        user32.IsIconic.argtypes = [wintypes.HWND]
        user32.IsIconic.restype = wintypes.BOOL
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        dwmapi.DwmGetWindowAttribute.argtypes = [
            wintypes.HWND,
            wintypes.DWORD,
            ctypes.c_void_p,
            wintypes.DWORD,
        ]
        dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long

        def _is_cloaked(hwnd: int) -> bool:
            cloaked = wintypes.DWORD(0)
            hr = dwmapi.DwmGetWindowAttribute(
                wintypes.HWND(hwnd),
                wintypes.DWORD(DWMWA_CLOAKED),
                ctypes.byref(cloaked),
                ctypes.sizeof(cloaked),
            )
            return hr == 0 and cloaked.value != 0

        def _matches_display(hwnd: int) -> bool:
            if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                return False
            if _is_cloaked(hwnd):
                return False
            rect = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return False
            return _rect_intersects_display(rect.left, rect.top, rect.right, rect.bottom, display)

        fg = int(user32.GetForegroundWindow() or 0)
        if fg and _matches_display(fg):
            return fg

        found: list[int] = []

        @enum_proc_t
        def enum_cb(hwnd: int, _lparam: int) -> bool:
            if user32.GetWindowTextLengthW(hwnd) > 0 and _matches_display(hwnd):
                found.append(int(hwnd))
                return False
            return True

        user32.EnumWindows(enum_cb, 0)
        return found[0] if found else fg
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
    fx = max(0, min(frame_width - 1, int(round((cl - disp_left) * sx))))
    fy = max(0, min(frame_height - 1, int(round((ct - disp_top) * sy))))
    fw = max(1, min(frame_width - fx, int(round((cr - cl) * sx))))
    fh = max(1, min(frame_height - fy, int(round((cb - ct) * sy))))
    return {
        "type": str(rect.get("type", "")),
        "name": str(rect.get("name", "")),
        "x": fx,
        "y": fy,
        "w": fw,
        "h": fh,
        "cx": min(frame_width - 1, fx + fw // 2),
        "cy": min(frame_height - 1, fy + fh // 2),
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
    """Return the topmost window on `display` and its visible interactive UI elements
    mapped into JPEG pixel coordinates."""
    if sys.platform != "win32":
        return {"window": "", "elements": [], "note": "UI Automation is Windows-only"}

    target_hwnd = _window_for_display(display) if hwnd is None else int(hwnd)
    if target_hwnd <= 0:
        return {"window": "", "elements": []}

    env = os.environ.copy()
    env["FREEFALL_UIA_HWND"] = str(target_hwnd)
    env["FREEFALL_UIA_MAX"] = str(max(1, min(int(max_elements), 200)))

    try:
        proc = subprocess.run(
            [_powershell_exe(), "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", _UIA_PS_SCRIPT],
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

    out: dict[str, Any] = {
        "window": str(data.get("window", "")),
        "elements": mapped,
    }
    if data.get("truncated"):
        out["truncated"] = True
    return out
