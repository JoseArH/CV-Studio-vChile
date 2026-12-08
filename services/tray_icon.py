"""Icono nativo en la bandeja del sistema de Windows (área de notificación).

Usa la API Win32 (`Shell_NotifyIconW` vía `ctypes`) sin dependencias externas,
mostrando el icono de CV Studio junto al reloj de Windows para que el usuario pueda
reabrir la aplicación, abrir la carpeta de PDFs o detener el servidor y liberar RAM.
"""

from __future__ import annotations

import atexit
from dataclasses import dataclass
import os
from pathlib import Path
import threading
from typing import Callable

ID_STATUS = 1001
ID_OPEN_APP = 1002
ID_OPEN_FOLDER = 1003
ID_STOP_SERVER = 1004


@dataclass(frozen=True)
class TrayMenuItem:
    """Representación declarativa de una opción del menú de bandeja."""

    item_id: int
    label: str
    enabled: bool = True
    is_default: bool = False
    separator_before: bool = False


def build_tray_tooltip(port: int, version: str = "") -> str:
    """Construye el texto breve al pasar el cursor sobre el icono de bandeja."""
    ver = f" v{version.lstrip('vV')}" if str(version or "").strip() else ""
    text = f"CV Studio{ver} — Servidor activo (puerto {int(port)})"
    return text[:127]


def build_tray_menu_items(port: int) -> list[TrayMenuItem]:
    """Devuelve las opciones del menú contextual del icono en la bandeja de Windows."""
    return [
        TrayMenuItem(
            item_id=ID_STATUS,
            label=f"CV Studio · Servidor activo (puerto {int(port)})",
            enabled=False,
        ),
        TrayMenuItem(
            item_id=ID_OPEN_APP,
            label="Abrir CV Studio",
            enabled=True,
            is_default=True,
            separator_before=True,
        ),
        TrayMenuItem(
            item_id=ID_OPEN_FOLDER,
            label="Abrir carpeta de PDFs",
            enabled=True,
        ),
        TrayMenuItem(
            item_id=ID_STOP_SERVER,
            label="Cerrar CV Studio (detener servidor)",
            enabled=True,
            separator_before=True,
        ),
    ]


class WindowsTrayIcon:
    """Controla el icono de CV Studio en la bandeja del sistema de Windows."""

    def __init__(
        self,
        *,
        port: int,
        icon_path: Path | str | None = None,
        version: str = "",
        on_open_app: Callable[[], None] | None = None,
        on_open_folder: Callable[[], None] | None = None,
        on_stop_server: Callable[[], None] | None = None,
    ) -> None:
        self.port = int(port)
        self.icon_path = Path(icon_path) if icon_path else None
        self.version = str(version or "").strip()
        self._on_open_app = on_open_app
        self._on_open_folder = on_open_folder
        self._on_stop_server = on_stop_server

        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._hwnd: int = 0
        self._hicon: int = 0
        self._running = False
        self._icon_added = False
        self._class_name = f"CVStudioTrayWindow_{os.getpid()}_{id(self)}"
        self._wndproc_ref = None
        self._nid = None
        self._taskbar_created_msg = 0
        self._atexit_registered = False

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._running

    def start(self, wait_timeout: float = 2.0) -> bool:
        """Inicia el hilo del icono de bandeja en Windows. Retorna True si arrancó."""
        if os.name != "nt":
            return False
        with self._lock:
            if self._running:
                return True
            self._ready.clear()
            self._running = True
            self._thread = threading.Thread(
                target=self._run_message_loop,
                name="CVStudioTrayThread",
                daemon=True,
            )
            self._thread.start()
            if not self._atexit_registered:
                atexit.register(self.stop)
                self._atexit_registered = True

        self._ready.wait(timeout=wait_timeout)
        return self.is_running and bool(self._hwnd)

    def stop(self) -> None:
        """Quita el icono de la bandeja de Windows y cierra su ventana de mensajes."""
        if os.name != "nt":
            return
        with self._lock:
            hwnd = self._hwnd
            was_running = self._running
            self._running = False
            thread = self._thread

        if not was_running and not hwnd:
            return

        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t]
            user32.PostMessageW.restype = wintypes.BOOL

            if hwnd:
                WM_CLOSE = 0x0010
                user32.PostMessageW(wintypes.HWND(hwnd), WM_CLOSE, 0, 0)
        except Exception:
            pass

        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=1.5)

        with self._lock:
            still_added = self._icon_added
            nid = self._nid
            self._icon_added = False
        if still_added and nid is not None:
            try:
                import ctypes

                shell32 = ctypes.WinDLL("shell32", use_last_error=True)
                shell32.Shell_NotifyIconW(2, ctypes.byref(nid))  # NIM_DELETE = 2
            except Exception:
                pass

    def _run_message_loop(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        LRESULT = ctypes.c_ssize_t
        WPARAM = ctypes.c_size_t
        LPARAM = ctypes.c_ssize_t
        WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, WPARAM, LPARAM)

        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        class NOTIFYICONDATAW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("hWnd", wintypes.HWND),
                ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT),
                ("hIcon", wintypes.HICON),
                ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD),
                ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT),
                ("szInfoTitle", wintypes.WCHAR * 64),
                ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", GUID),
                ("hBalloonIcon", wintypes.HICON),
            ]

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("style", wintypes.UINT),
                ("lpfnWndProc", WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HICON),
            ]

        user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
        user32.DefWindowProcW.restype = LRESULT
        kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
        kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
        user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
        user32.RegisterClassExW.restype = wintypes.ATOM
        user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
        user32.UnregisterClassW.restype = wintypes.BOOL
        user32.CreateWindowExW.argtypes = [
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
        ]
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.DestroyWindow.argtypes = [wintypes.HWND]
        user32.DestroyWindow.restype = wintypes.BOOL
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, WPARAM, LPARAM]
        user32.PostMessageW.restype = wintypes.BOOL
        user32.PostQuitMessage.argtypes = [ctypes.c_int]
        user32.PostQuitMessage.restype = None
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = ctypes.c_int
        user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.TranslateMessage.restype = wintypes.BOOL
        user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user32.DispatchMessageW.restype = LRESULT
        user32.LoadImageW.argtypes = [
            wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
            ctypes.c_int, ctypes.c_int, wintypes.UINT,
        ]
        user32.LoadImageW.restype = wintypes.HANDLE
        user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
        user32.LoadIconW.restype = wintypes.HICON
        user32.DestroyIcon.argtypes = [wintypes.HICON]
        user32.DestroyIcon.restype = wintypes.BOOL
        user32.CreatePopupMenu.argtypes = []
        user32.CreatePopupMenu.restype = wintypes.HMENU
        user32.AppendMenuW.argtypes = [wintypes.HMENU, wintypes.UINT, ctypes.c_size_t, wintypes.LPCWSTR]
        user32.AppendMenuW.restype = wintypes.BOOL
        user32.SetMenuDefaultItem.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
        user32.SetMenuDefaultItem.restype = wintypes.BOOL
        user32.TrackPopupMenuEx.argtypes = [
            wintypes.HMENU, wintypes.UINT, ctypes.c_int, ctypes.c_int,
            wintypes.HWND, wintypes.LPVOID,
        ]
        user32.TrackPopupMenuEx.restype = ctypes.c_int
        user32.DestroyMenu.argtypes = [wintypes.HMENU]
        user32.DestroyMenu.restype = wintypes.BOOL
        user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        user32.GetCursorPos.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL
        user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
        user32.RegisterWindowMessageW.restype = wintypes.UINT
        shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(NOTIFYICONDATAW)]
        shell32.Shell_NotifyIconW.restype = wintypes.BOOL

        WM_NULL = 0x0000
        WM_DESTROY = 0x0002
        WM_CLOSE = 0x0010
        WM_COMMAND = 0x0111
        WM_CONTEXTMENU = 0x007B
        WM_LBUTTONUP = 0x0202
        WM_RBUTTONUP = 0x0205
        WM_APP = 0x8000
        WM_TRAYICON = WM_APP + 20

        NIM_ADD = 0x00000000
        NIM_DELETE = 0x00000002
        NIF_MESSAGE = 0x00000001
        NIF_ICON = 0x00000002
        NIF_TIP = 0x00000004

        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        LR_DEFAULTSIZE = 0x0040
        IDI_APPLICATION = 32512

        MF_STRING = 0x00000000
        MF_GRAYED = 0x00000001
        MF_SEPARATOR = 0x00000800
        TPM_RIGHTBUTTON = 0x0002
        TPM_BOTTOMALIGN = 0x0020
        TPM_RETURNCMD = 0x0100

        hinstance = kernel32.GetModuleHandleW(None)
        self._taskbar_created_msg = user32.RegisterWindowMessageW("TaskbarCreated")

        hicon = 0
        owns_icon = False
        if self.icon_path and self.icon_path.is_file():
            hicon = int(user32.LoadImageW(
                None,
                str(self.icon_path),
                IMAGE_ICON,
                0,
                0,
                LR_LOADFROMFILE | LR_DEFAULTSIZE,
            ) or 0)
            owns_icon = bool(hicon)
        if not hicon:
            hicon = int(user32.LoadIconW(None, ctypes.c_void_p(IDI_APPLICATION)) or 0)
        self._hicon = hicon

        def _dispatch_action(cmd_id: int) -> None:
            if cmd_id == ID_OPEN_APP and self._on_open_app:
                threading.Thread(target=self._on_open_app, daemon=True).start()
            elif cmd_id == ID_OPEN_FOLDER and self._on_open_folder:
                threading.Thread(target=self._on_open_folder, daemon=True).start()
            elif cmd_id == ID_STOP_SERVER:
                if self._icon_added and self._nid is not None:
                    shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
                    self._icon_added = False
                if self._on_stop_server:
                    threading.Thread(target=self._on_stop_server, daemon=True).start()

        def _show_menu(hwnd: int) -> None:
            hmenu = user32.CreatePopupMenu()
            if not hmenu:
                return
            try:
                for item in build_tray_menu_items(self.port):
                    if item.separator_before:
                        user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
                    flags = MF_STRING if item.enabled else (MF_STRING | MF_GRAYED)
                    user32.AppendMenuW(hmenu, flags, item.item_id, item.label)
                    if item.is_default:
                        user32.SetMenuDefaultItem(hmenu, item.item_id, 0)

                pt = wintypes.POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                user32.SetForegroundWindow(hwnd)
                cmd_id = int(user32.TrackPopupMenuEx(
                    hmenu,
                    TPM_RETURNCMD | TPM_RIGHTBUTTON | TPM_BOTTOMALIGN,
                    pt.x,
                    pt.y,
                    hwnd,
                    None,
                ) or 0)
                user32.PostMessageW(hwnd, WM_NULL, 0, 0)
                if cmd_id:
                    _dispatch_action(cmd_id)
            finally:
                user32.DestroyMenu(hmenu)

        def _add_tray_icon(hwnd: int) -> bool:
            nid = NOTIFYICONDATAW()
            nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
            nid.hWnd = hwnd
            nid.uID = 1
            nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
            nid.uCallbackMessage = WM_TRAYICON
            nid.hIcon = self._hicon
            nid.szTip = build_tray_tooltip(self.port, self.version)
            self._nid = nid
            ok = bool(shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid)))
            self._icon_added = ok
            return ok

        def _wnd_proc(hwnd: int, msg: int, wparam: int, lparam: int) -> int:
            if msg == self._taskbar_created_msg and self._taskbar_created_msg != 0:
                _add_tray_icon(hwnd)
                return 0
            if msg == WM_TRAYICON:
                event = lparam & 0xFFFF
                if event in (WM_RBUTTONUP, WM_LBUTTONUP, WM_CONTEXTMENU):
                    _show_menu(hwnd)
                    return 0
            elif msg == WM_COMMAND:
                _dispatch_action(wparam & 0xFFFF)
                return 0
            elif msg == WM_CLOSE:
                if self._icon_added and self._nid is not None:
                    shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
                    self._icon_added = False
                user32.DestroyWindow(hwnd)
                return 0
            elif msg == WM_DESTROY:
                if self._icon_added and self._nid is not None:
                    shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
                    self._icon_added = False
                user32.PostQuitMessage(0)
                return 0
            return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

        wndproc = WNDPROC(_wnd_proc)
        self._wndproc_ref = wndproc

        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = wndproc
        wc.hInstance = hinstance
        wc.lpszClassName = self._class_name

        atom = user32.RegisterClassExW(ctypes.byref(wc))
        if not atom:
            with self._lock:
                self._running = False
            self._ready.set()
            return

        hwnd = 0
        try:
            hwnd = int(user32.CreateWindowExW(
                0,
                self._class_name,
                "CV Studio Tray",
                0,
                0,
                0,
                0,
                0,
                None,
                None,
                hinstance,
                None,
            ) or 0)
            if not hwnd:
                with self._lock:
                    self._running = False
                self._ready.set()
                return

            with self._lock:
                self._hwnd = hwnd

            _add_tray_icon(hwnd)
            self._ready.set()

            msg = wintypes.MSG()
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if self._icon_added and self._nid is not None:
                shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(self._nid))
                self._icon_added = False
            with self._lock:
                self._hwnd = 0
                self._running = False
            if owns_icon and hicon:
                user32.DestroyIcon(hicon)
            self._hicon = 0
            user32.UnregisterClassW(self._class_name, hinstance)
            self._ready.set()
