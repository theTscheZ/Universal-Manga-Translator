"""Remember the main window separately from the translation preferences."""

import json
import os
from tempfile import NamedTemporaryFile
from tkinter import TclError


def _win_metrics():
    from ctypes import windll
    metrics = windll.user32.GetSystemMetrics
    # Sizeable frame, padded border, and normal titlebar, in system-DPI pixels.
    border_x = metrics(32) + metrics(92)
    border_y = metrics(33) + metrics(92)
    return 2 * border_x, 2 * border_y + metrics(4)


def work_areas(root):
    """Return monitor work areas as (left, top, right, bottom) pixel tuples."""
    if os.name == "nt":
        from ctypes import POINTER, Structure, WINFUNCTYPE, byref, sizeof, windll
        from ctypes.wintypes import BOOL, DWORD, HDC, HMONITOR, LPARAM, LPRECT, RECT

        class MonitorInfo(Structure):
            _fields_ = [("size", DWORD), ("monitor", RECT), ("work", RECT), ("flags", DWORD)]

        callback_type = WINFUNCTYPE(BOOL, HMONITOR, HDC, LPRECT, LPARAM)
        user32 = windll.user32
        user32.GetMonitorInfoW.argtypes = (HMONITOR, POINTER(MonitorInfo))
        user32.EnumDisplayMonitors.argtypes = (HDC, LPRECT, callback_type, LPARAM)
        areas = []

        @callback_type
        def add(monitor, *_):
            info = MonitorInfo()
            info.size = sizeof(info)
            if user32.GetMonitorInfoW(monitor, byref(info)):
                frame = info.work
                area = (frame.left, frame.top, frame.right, frame.bottom)
                areas.insert(0 if info.flags & 1 else len(areas), area)
            return True

        if user32.EnumDisplayMonitors(None, None, add, 0) and areas:
            return areas
    return [(0, 0, root.winfo_screenwidth(), root.winfo_screenheight())]


def fit_geometry(saved, areas, minimum=(740, 450), decoration=(0, 0)):
    """Clamp client size and the full frame position onto a current work area."""
    if (not isinstance(saved, (tuple, list)) or len(saved) != 4
            or any(type(value) is not int or abs(value) > 1_000_000 for value in saved)
            or min(saved[2:]) < 1):
        saved = None
    x, y, width, height = saved or (0, 0, 1220, 780)
    dx, dy = decoration

    def overlap(area):
        left, top, right, bottom = area
        return (max(0, min(right, x + width + dx) - max(left, x))
                * max(0, min(bottom, y + height + dy) - max(top, y)))

    area = max(areas, key=overlap) if saved else areas[0]
    visible = bool(saved and overlap(area))
    left, top, right, bottom = area
    width = max(1, min(right - left - dx, max(minimum[0], width)))
    height = max(1, min(bottom - top - dy, max(minimum[1], height)))
    if not visible:
        x = (left + right - width - dx) // 2
        y = (top + bottom - height - dy) // 2
    x = max(left, min(x, right - width - dx))
    y = max(top, min(y, bottom - height - dy))
    return x, y, width, height


def _window_origin(root):
    if os.name == "nt":
        from ctypes import byref, windll
        from ctypes.wintypes import BOOL, HWND, LPRECT, RECT, UINT
        user32 = windll.user32
        user32.GetAncestor.argtypes = (HWND, UINT)
        user32.GetAncestor.restype = HWND
        user32.GetWindowRect.argtypes = (HWND, LPRECT)
        user32.GetWindowRect.restype = BOOL
        # The HWND exposed by Tk is the client, not the decorated top-level.
        frame = RECT()
        if user32.GetWindowRect(user32.GetAncestor(root.winfo_id(), 2), byref(frame)):
            return frame.left, frame.top
    # Explicitly signed offsets are returned by Tk even on some multi-monitor WMs.
    offsets = root.geometry().split("+", 1)
    if len(offsets) == 2:
        try:
            x, y = offsets[1].split("+", 1)
            return int(x), int(y)
        except ValueError:
            pass
    return root.winfo_x(), root.winfo_y()


class WindowGeometry:
    def __init__(self, root, path):
        self.root, self.path = root, path
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                data = {}
        except (OSError, ValueError):
            data = {}
        self.maximized = data.get("maximized") is not False
        self.normal = fit_geometry(data.get("normal"), work_areas(root), root.minsize(),
                                   _win_metrics() if os.name == "nt" else (12, 38))
        x, y, width, height = self.normal
        minimum_width, minimum_height = root.minsize()
        root.minsize(min(minimum_width, width), min(minimum_height, height))
        # The explicit '+' selects coordinates relative to the virtual origin;
        # e.g. '+-1440' is absolute and not Tk's right-anchored '-1440'.
        root.geometry(f"{width}x{height}+{x}+{y}")
        root.bind("<Configure>", self._remember, add="+")
        root.protocol("WM_DELETE_WINDOW", self.close)

    def show(self):
        if self.maximized:
            try:
                self.root.state("zoomed")
            except TclError:
                # X11 window managers implement native maximize as a WM attribute.
                try:
                    self.root.attributes("-zoomed", True)
                except TclError:
                    pass
        # Tk/Windows keeps ZoomState when deiconifying a withdrawn window.
        self.root.deiconify()

    def _remember(self, event=None):
        root = self.root
        if (event is not None and event.widget is not root) or not root.winfo_ismapped():
            return
        state = root.state()
        if state not in {"normal", "zoomed"}:
            return
        maximized = state == "zoomed"
        if os.name != "nt" and not maximized:
            try:
                maximized = bool(root.attributes("-zoomed"))
            except TclError:
                pass
        self.maximized = maximized
        if not maximized:
            width, height = root.winfo_width(), root.winfo_height()
            if width > 1 and height > 1:
                self.normal = (*_window_origin(root), width, height)

    def close(self):
        self._remember()
        temporary = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                    prefix=f".{self.path.name}.", delete=False) as handle:
                temporary = handle.name
                json.dump({"maximized": self.maximized, "normal": self.normal}, handle)
            os.replace(temporary, self.path)
            temporary = None
        except OSError:
            # An unwritable preferences directory must not prevent closing.
            pass
        finally:
            if temporary is not None:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
            self.root.destroy()
