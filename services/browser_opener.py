"""Utilidad para abrir enlaces externos en el navegador predeterminado y mostrarlo maximizado al frente."""

from __future__ import annotations

import json
import os
import re
import tempfile
import threading
import time
import webbrowser
from pathlib import Path
from typing import Any

SW_MAXIMIZE = 3
SW_RESTORE = 9
GW_OWNER = 4
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
DWMWA_CLOAKED = 14
HWND_TOPMOST = -1
HWND_NOTOPMOST = -2
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_SHOWWINDOW = 0x0040
ASFW_ANY = -1


def parse_browser_exe_names(command: str) -> set[str]:
    """Extrae los nombres de proceso (.exe) esperados desde el comando del registro de Windows."""
    text = str(command or "").strip()
    if not text:
        return set()
    match = re.search(r'"([^"]+\.exe)"|(\S+\.exe)', text, re.IGNORECASE)
    if not match:
        return set()
    exe_path = match.group(1) or match.group(2) or ""
    name = Path(exe_path).name.lower()
    if not name:
        return set()
    names = {name}
    if name == "launcher.exe" and "opera" in exe_path.lower():
        names.add("opera.exe")
    return names


def _query_shell_assoc_exes(scheme: str) -> set[str]:
    """Consulta la API Shell de Windows (soporta UserChoiceLatest en Windows 11 24H2+)."""
    if os.name != "nt":
        return set()
    try:
        import ctypes
        from ctypes import wintypes

        shlwapi = ctypes.windll.shlwapi
        for str_id in (2, 1):  # ASSOCSTR_EXECUTABLE, ASSOCSTR_COMMAND
            size = wintypes.DWORD(1024)
            buf = ctypes.create_unicode_buffer(size.value)
            hr = shlwapi.AssocQueryStringW(0, str_id, scheme, "open", buf, ctypes.byref(size))
            if hr == 0 and buf.value:
                names = parse_browser_exe_names(buf.value)
                if names:
                    return names
    except Exception:
        pass
    return set()


def get_default_browser_exes() -> set[str]:
    """Consulta el navegador predeterminado de Windows para enlaces http(s)."""
    if os.name != "nt":
        return set()

    for scheme in ("https", "http"):
        names = _query_shell_assoc_exes(scheme)
        if names:
            return names

    try:
        import winreg
    except ImportError:
        return set()

    for scheme in ("https", "http"):
        for subkey in (
            rf"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\{scheme}\UserChoiceLatest\ProgId",
            rf"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\{scheme}\UserChoice",
        ):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, subkey) as key:
                    prog_id, _ = winreg.QueryValueEx(key, "ProgId")
                prog_id = str(prog_id or "").strip()
                if not prog_id:
                    continue
                for root, sub in (
                    (winreg.HKEY_CURRENT_USER, rf"Software\Classes\{prog_id}\shell\open\command"),
                    (winreg.HKEY_CLASSES_ROOT, rf"{prog_id}\shell\open\command"),
                ):
                    try:
                        with winreg.OpenKey(root, sub) as cmd_key:
                            cmd, _ = winreg.QueryValueEx(cmd_key, "")
                        names = parse_browser_exe_names(str(cmd or ""))
                        if names:
                            return names
                    except OSError:
                        continue
            except OSError:
                continue
    return set()


def _is_window_cloaked(hwnd: int) -> bool:
    try:
        import ctypes
        from ctypes import wintypes

        dwmapi = ctypes.windll.dwmapi
        cloaked = wintypes.DWORD(0)
        rc = dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd),
            wintypes.DWORD(DWMWA_CLOAKED),
            ctypes.byref(cloaked),
            ctypes.sizeof(cloaked),
        )
        return rc == 0 and bool(cloaked.value)
    except Exception:
        return False


def _get_process_exe_name(pid: int) -> str:
    if not pid:
        return ""
    try:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ""
        try:
            buf_len = wintypes.DWORD(512)
            buf = ctypes.create_unicode_buffer(buf_len.value)
            if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
                return Path(buf.value).name.lower()
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        pass
    return ""


def _list_visible_browser_windows(
    target_exes: set[str] | None = None,
    excluded_hwnds: set[int] | None = None,
) -> list[int]:
    """Lista las ventanas principales visibles (en orden Z) que coinciden con el navegador."""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    excluded = excluded_hwnds or set()
    found: list[int] = []

    enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not hwnd or hwnd in excluded:
            return True
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.GetWindow(hwnd, GW_OWNER):
            return True
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if ex_style & WS_EX_TOOLWINDOW:
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title_buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buf, length + 1)
        title = title_buf.value.strip()
        if not title or "cv studio" in title.lower():
            return True
        if not user32.IsIconic(hwnd):
            rect = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return True
            if (rect.right - rect.left) <= 200 or (rect.bottom - rect.top) <= 150:
                return True
        if _is_window_cloaked(hwnd):
            return True
        if target_exes:
            pid = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            exe_name = _get_process_exe_name(int(pid.value))
            if exe_name not in target_exes:
                return True
        found.append(int(hwnd))
        return True

    user32.EnumWindows(enum_proc_type(_callback), 0)
    return found


def _maximize_and_focus_window(hwnd: int) -> None:
    """Restaura si estaba minimizada, maximiza y trae al frente la ventana indicada."""
    if os.name != "nt" or not hwnd:
        return
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    if not user32.IsWindow(hwnd):
        return

    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    if not user32.IsZoomed(hwnd):
        user32.ShowWindow(hwnd, SW_MAXIMIZE)

    fg_hwnd = user32.GetForegroundWindow()
    cur_tid = kernel32.GetCurrentThreadId()
    fg_tid = user32.GetWindowThreadProcessId(fg_hwnd, None) if fg_hwnd else 0
    target_tid = user32.GetWindowThreadProcessId(hwnd, None)

    attached_fg = False
    attached_target = False
    try:
        user32.AllowSetForegroundWindow(ASFW_ANY)
        if fg_tid and fg_tid != cur_tid:
            attached_fg = bool(user32.AttachThreadInput(cur_tid, fg_tid, True))
        if target_tid and target_tid not in (cur_tid, fg_tid):
            attached_target = bool(user32.AttachThreadInput(cur_tid, target_tid, True))

        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    finally:
        if attached_target:
            user32.AttachThreadInput(cur_tid, target_tid, False)
        if attached_fg:
            user32.AttachThreadInput(cur_tid, fg_tid, False)

    if user32.GetForegroundWindow() != hwnd:
        flags = SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW
        user32.SetWindowPos(hwnd, wintypes.HWND(HWND_TOPMOST), 0, 0, 0, 0, flags)
        user32.SetWindowPos(hwnd, wintypes.HWND(HWND_NOTOPMOST), 0, 0, 0, 0, flags)
        user32.SetForegroundWindow(hwnd)


def _focus_browser_after_open(
    target_exes: set[str],
    before_hwnds: list[int],
    excluded_hwnds: set[int],
) -> None:
    """Espera brevemente a que el navegador cargue/abra la pestaña, lo maximiza y lo enfoca."""
    before_set = set(before_hwnds)
    chosen_hwnd = 0

    for attempt in range(20):
        time.sleep(0.15 if attempt > 0 else 0.25)
        current = _list_visible_browser_windows(target_exes or None, excluded_hwnds)
        new_hwnds = [h for h in current if h not in before_set]
        if new_hwnds:
            chosen_hwnd = new_hwnds[0]
            break
        # Si ya había una ventana abierta del navegador, darle un instante para recibir la pestaña
        # y luego traer la ventana más reciente al frente y maximizada.
        if before_hwnds and attempt >= 2:
            for h in before_hwnds:
                if h in current:
                    chosen_hwnd = h
                    break
            if chosen_hwnd:
                break

    if not chosen_hwnd:
        return

    _maximize_and_focus_window(chosen_hwnd)
    # Reafirmar brevemente por si el navegador recién iniciado aplicó su tamaño guardado al arrancar.
    time.sleep(0.35)
    _maximize_and_focus_window(chosen_hwnd)


def open_url_in_default_browser(url: str) -> None:
    """Abre un enlace http(s) en el navegador predeterminado, maximizado y en primer plano."""
    if os.name != "nt":
        webbrowser.open(url)
        return

    import ctypes

    user32 = ctypes.windll.user32
    fg_hwnd = int(user32.GetForegroundWindow() or 0)
    excluded: set[int] = set()
    if fg_hwnd:
        length = user32.GetWindowTextLengthW(fg_hwnd)
        if length > 0:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(fg_hwnd, buf, length + 1)
            if "cv studio" in buf.value.lower():
                excluded.add(fg_hwnd)

    target_exes = get_default_browser_exes()
    before_hwnds = _list_visible_browser_windows(target_exes or None, excluded)

    rc = ctypes.windll.shell32.ShellExecuteW(None, "open", url, None, None, SW_MAXIMIZE)
    if rc <= 32:
        if hasattr(os, "startfile"):
            os.startfile(url)  # type: ignore[attr-defined]
        else:
            webbrowser.open(url)
            return

    threading.Thread(
        target=_focus_browser_after_open,
        args=(target_exes, before_hwnds, excluded),
        daemon=True,
    ).start()


_BROWSER_EXE_NAMES = {
    "msedge.exe",
    "chrome.exe",
    "brave.exe",
    "opera.exe",
    "vivaldi.exe",
    "chromium.exe",
}


def find_cv_studio_app_windows() -> list[int]:
    """Lista ventanas visibles de navegador que muestran CV Studio."""
    if os.name != "nt":
        return []
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found: list[int] = []
    enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _callback(hwnd: int, _lparam: int) -> bool:
        if not hwnd or not user32.IsWindowVisible(hwnd):
            return True
        if user32.GetWindow(hwnd, GW_OWNER):
            return True
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if ex_style & WS_EX_TOOLWINDOW:
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title_buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title_buf, length + 1)
        title = title_buf.value.strip().lower()
        if "cv studio" not in title:
            return True
        if _is_window_cloaked(hwnd):
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe_name = _get_process_exe_name(int(pid.value))
        if exe_name and exe_name not in _BROWSER_EXE_NAMES:
            return True
        found.append(int(hwnd))
        return True

    user32.EnumWindows(enum_proc_type(_callback), 0)
    return found


def focus_cv_studio_window() -> bool:
    """Si ya existe una ventana visible de CV Studio, la restaura y la enfoca conservando su tamaño."""
    hwnds = find_cv_studio_app_windows()
    if not hwnds:
        return False
    hwnd = hwnds[0]
    if os.name == "nt":
        import ctypes
        user32 = ctypes.windll.user32
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.BringWindowToTop(hwnd)
        user32.SetForegroundWindow(hwnd)
    return True


def window_state_path() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()) / "CVStudio"
    return base / "window_state.json"


def load_window_state(path: Path | None = None) -> dict[str, Any] | None:
    target = path or window_state_path()
    if not target.is_file():
        return None
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        w = int(data.get("width") or 0)
        h = int(data.get("height") or 0)
        x = int(data.get("x") or 0)
        y = int(data.get("y") or 0)
        maximized = bool(data.get("maximized"))
        if w < 480 or h < 360:
            w, h = 1440, 900
        return {"maximized": maximized, "width": w, "height": h, "x": x, "y": y}
    except Exception:
        return None


def save_window_state(state: dict[str, Any], path: Path | None = None) -> dict[str, Any]:
    target = path or window_state_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    clean = {
        "maximized": bool(state.get("maximized")),
        "width": max(480, int(state.get("width") or 1440)),
        "height": max(360, int(state.get("height") or 900)),
        "x": int(state.get("x") or 0),
        "y": int(state.get("y") or 0),
    }
    fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".win_state_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(clean, handle, ensure_ascii=False, indent=2)
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise
    return clean


def capture_cv_studio_window_state(path: Path | None = None) -> dict[str, Any] | None:
    """Lee el tamaño, posición y estado maximizado actual de la ventana CV Studio."""
    if os.name != "nt":
        return None
    hwnds = find_cv_studio_app_windows()
    if not hwnds:
        return None
    hwnd = hwnds[0]
    import ctypes
    from ctypes import wintypes

    class WINDOWPLACEMENT(ctypes.Structure):
        _fields_ = [
            ("length", wintypes.UINT),
            ("flags", wintypes.UINT),
            ("showCmd", wintypes.UINT),
            ("ptMinPosition", wintypes.POINT),
            ("ptMaxPosition", wintypes.POINT),
            ("rcNormalPosition", wintypes.RECT),
        ]

    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        return None  # no sobrescribir estado útil si está minimizada

    wp = WINDOWPLACEMENT()
    wp.length = ctypes.sizeof(WINDOWPLACEMENT)
    if not user32.GetWindowPlacement(hwnd, ctypes.byref(wp)):
        return None

    rc = wp.rcNormalPosition
    w = int(rc.right - rc.left)
    h = int(rc.bottom - rc.top)
    if w < 480 or h < 360:
        rect = wintypes.RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            w = max(480, int(rect.right - rect.left))
            h = max(360, int(rect.bottom - rect.top))
            x, y = int(rect.left), int(rect.top)
        else:
            w, h, x, y = 1440, 900, 40, 40
    else:
        x, y = int(rc.left), int(rc.top)

    state = {
        "maximized": bool(user32.IsZoomed(hwnd) or wp.showCmd == SW_MAXIMIZE),
        "width": w,
        "height": h,
        "x": x,
        "y": y,
    }
    return save_window_state(state, path=path)


def apply_saved_window_state(timeout_sec: float = 8.0, path: Path | None = None) -> bool:
    """Espera a que aparezca la ventana CV Studio recién abierta y aplica su tamaño/estado guardado."""
    if os.name != "nt":
        return False
    saved = load_window_state(path=path)
    if not saved:
        return False

    import ctypes
    user32 = ctypes.windll.user32
    deadline = time.time() + max(1.0, float(timeout_sec))
    hwnd = 0
    while time.time() < deadline:
        hwnds = find_cv_studio_app_windows()
        if hwnds:
            hwnd = hwnds[0]
            break
        time.sleep(0.25)
    if not hwnd:
        return False

    if saved["maximized"]:
        if not user32.IsZoomed(hwnd):
            user32.ShowWindow(hwnd, SW_MAXIMIZE)
    else:
        if user32.IsZoomed(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        user32.SetWindowPos(
            hwnd,
            0,
            int(saved["x"]),
            int(saved["y"]),
            int(saved["width"]),
            int(saved["height"]),
            0x0004 | SWP_SHOWWINDOW,  # SWP_NOZORDER | SWP_SHOWWINDOW
        )
    return True


def close_cv_studio_app_windows(timeout_sec: float = 1.0) -> int:
    """Cierra limpiamente solo las ventanas dedicadas (--app) de CV Studio, sin tocar el navegador personal."""
    if os.name != "nt":
        return 0
    import ctypes
    from ctypes import wintypes
    import subprocess

    try:
        out = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*CVStudio*window-profile*' } | Select-Object -ExpandProperty ProcessId",
            ],
            capture_output=True,
            text=True,
            timeout=6,
            creationflags=0x08000000,
        )
        pids = {
            int(line.strip())
            for line in (out.stdout or "").splitlines()
            if line.strip().isdigit()
        }
    except Exception:
        return 0

    if not pids:
        return 0

    user32 = ctypes.windll.user32
    WM_CLOSE = 0x0010
    closed = 0
    enum_proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _close_cb(hwnd: int, _lparam: int) -> bool:
        nonlocal closed
        if not hwnd or not user32.IsWindowVisible(hwnd):
            return True
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if int(pid.value) in pids:
            user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0)
            closed += 1
        return True

    user32.EnumWindows(enum_proc_type(_close_cb), 0)
    if closed and timeout_sec > 0:
        time.sleep(min(timeout_sec, 0.5))
    return closed
