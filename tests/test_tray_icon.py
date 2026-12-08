"""Pruebas del icono de bandeja del sistema (Windows) y cierre limpio del servidor."""

from __future__ import annotations

import os
from pathlib import Path
import time

import pytest

import app as app_mod
from services import browser_opener, tray_icon


def test_tray_tooltip_and_menu_items():
    tip = tray_icon.build_tray_tooltip(5050, "v2.4.0")
    assert "CV Studio v2.4.0" in tip
    assert "5050" in tip
    assert len(tip) <= 127

    long_tip = tray_icon.build_tray_tooltip(5050, "1." * 100)
    assert len(long_tip) == 127

    items = tray_icon.build_tray_menu_items(5051)
    assert len(items) == 4
    assert items[0].enabled is False
    assert "5051" in items[0].label
    assert items[1].item_id == tray_icon.ID_OPEN_APP
    assert items[1].is_default is True
    assert items[2].item_id == tray_icon.ID_OPEN_FOLDER
    assert items[3].item_id == tray_icon.ID_STOP_SERVER
    assert "detener servidor" in items[3].label.lower()


def test_windows_tray_icon_lifecycle():
    if os.name != "nt":
        t = tray_icon.WindowsTrayIcon(port=5055)
        assert t.start() is False
        return

    ico = Path(__file__).resolve().parent.parent / "sistema" / "cv_studio.ico"
    t = tray_icon.WindowsTrayIcon(port=5055, icon_path=ico, version="2.4.0")
    started = t.start(wait_timeout=2.0)
    assert started is True
    assert t.is_running is True
    assert t._hwnd != 0

    time.sleep(0.1)
    t.stop()
    assert t.is_running is False
    assert t._hwnd == 0
    # Segunda llamada debe ser idempotente
    t.stop()


def test_shutdown_server_stops_tray_and_optionally_closes_app_windows(monkeypatch: pytest.MonkeyPatch):
    events: list[str] = []

    class FakeTray:
        def stop(self) -> None:
            events.append("tray_stop")

    monkeypatch.setattr(app_mod, "_TRAY_ICON", FakeTray())
    monkeypatch.setattr(
        browser_opener,
        "close_cv_studio_app_windows",
        lambda timeout_sec=1.0: events.append("close_windows") or 1,
    )
    monkeypatch.setattr(
        app_mod.os,
        "_exit",
        lambda code: events.append(f"exit:{code}"),
    )

    app_mod.shutdown_server(close_app_windows=True)
    assert events == ["tray_stop", "close_windows", "exit:0"]
    assert app_mod._TRAY_ICON is None

    events.clear()
    monkeypatch.setattr(app_mod, "_TRAY_ICON", FakeTray())
    app_mod.shutdown_server(close_app_windows=False)
    assert events == ["tray_stop", "exit:0"]
    assert app_mod._TRAY_ICON is None


def test_focus_or_open_app_window_prefers_existing_window(monkeypatch: pytest.MonkeyPatch):
    calls: list[tuple[str, bool]] = []

    monkeypatch.setattr(browser_opener, "focus_cv_studio_window", lambda: True)
    app_mod._focus_or_open_app_window(
        "http://127.0.0.1:5050",
        lambda u, close=False: calls.append((u, close)),
        on_close_exit=True,
        browser_tab=False,
    )
    assert calls == []

    monkeypatch.setattr(browser_opener, "focus_cv_studio_window", lambda: False)
    app_mod._focus_or_open_app_window(
        "http://127.0.0.1:5050",
        lambda u, close=False: calls.append((u, close)),
        on_close_exit=True,
        browser_tab=False,
    )
    assert calls == [("http://127.0.0.1:5050", True)]
