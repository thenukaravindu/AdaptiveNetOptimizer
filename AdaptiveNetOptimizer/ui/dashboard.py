"""Phase 4: PyWebView HTML/CSS/JS Desktop Dashboard & System Tray Handler."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any, Optional

import pystray
import webview
from PIL import Image, ImageDraw

from core.ai_agent import HybridAIAgent
from core.controller import NetworkController

logger = logging.getLogger(__name__)

WEB_INDEX_PATH = Path(__file__).resolve().parent / "web" / "index.html"


def _create_tray_image() -> Image.Image:
    """Generate a simple tray icon in memory."""
    img = Image.new("RGB", (64, 64), color=(15, 23, 42))
    draw = ImageDraw.Draw(img)
    draw.ellipse((12, 12, 52, 52), fill=(56, 189, 248))
    return img


class WebBridge:
    """Python API exposed to JavaScript via window.pywebview.api."""

    def __init__(self, dashboard: "OptimizerDashboard") -> None:
        self._dashboard = dashboard

    def get_state(self) -> dict[str, Any]:
        return self._dashboard.controller.get_snapshot_dict()

    def set_auto_optimize(self, enabled: bool) -> dict[str, Any]:
        self._dashboard.controller.set_auto_optimize(bool(enabled))
        return self._dashboard.controller.get_snapshot_dict()

    def set_priority_mode(self, enabled: bool) -> dict[str, Any]:
        self._dashboard.controller.set_priority_mode(bool(enabled))
        return self._dashboard.controller.get_snapshot_dict()

    def boost_now(self) -> dict[str, Any]:
        self._dashboard.controller.trigger_optimization()
        return self._dashboard.controller.get_snapshot_dict()

    def checkout_profile(self, name: str) -> dict[str, Any]:
        self._dashboard.controller.checkout_profile(name)
        return self._dashboard.controller.get_snapshot_dict()

    def ask_ai(self, message: str) -> dict[str, Any]:
        return self._dashboard.ai_agent.ask(message)

    def get_ai_status(self) -> dict[str, Any]:
        prov = self._dashboard.ai_agent.active_provider()
        return {"provider": prov, "configured": prov != "offline"}

    def minimize_to_tray(self) -> None:
        self._dashboard.minimize_to_tray()

    def quit_app(self) -> None:
        self._dashboard.quit_app()


class OptimizerDashboard:
    """Hosts the HTML/CSS/JS UI inside a native PyWebView window with tray support."""

    def __init__(self) -> None:
        self.controller = NetworkController()
        self.ai_agent = HybridAIAgent(self.controller)
        self._bridge = WebBridge(self)
        self._window: Optional[webview.Window] = None
        self._tray_icon: Optional[pystray.Icon] = None
        self._allow_close = False

    def _on_window_closing(self) -> bool:
        """Intercept the window close button to minimize to tray unless exiting."""
        if self._allow_close:
            return True
        self.minimize_to_tray()
        return False

    def minimize_to_tray(self) -> None:
        if self._window is not None:
            self._window.hide()
        if self._tray_icon is not None:
            return
        profile_items = [
            pystray.MenuItem(
                p["name"],
                self._make_profile_handler(p["name"]),
                checked=lambda _item, pname=p["name"]: (
                    self.controller.profile_manager.active.name == pname
                ),
                radio=True,
            )
            for p in self.controller.profile_manager.list_profiles()
        ]
        menu = pystray.Menu(
            pystray.MenuItem("Open Dashboard", self._restore_from_tray, default=True),
            pystray.MenuItem("Switch Profile", pystray.Menu(*profile_items)),
            pystray.MenuItem("Restore & Exit", self._quit_from_tray),
        )
        self._tray_icon = pystray.Icon(
            "AdaptiveNetOptimizer",
            _create_tray_image(),
            "AdaptiveNetOptimizer",
            menu,
        )
        threading.Thread(target=self._tray_icon.run, daemon=True).start()

    def _make_profile_handler(self, name: str):
        def _handler(_icon=None, _item=None) -> None:
            self.controller.checkout_profile(name)
        return _handler

    def _restore_from_tray(self, _icon=None, _item=None) -> None:
        if self._window is not None:
            self._window.show()

    def _quit_from_tray(self, _icon=None, _item=None) -> None:
        self.quit_app()

    def quit_app(self) -> None:
        self._allow_close = True
        if self._tray_icon is not None:
            self._tray_icon.stop()
            self._tray_icon = None
        self.controller.stop()
        if self._window is not None:
            self._window.destroy()

    def run(self) -> None:
        if not WEB_INDEX_PATH.exists():
            raise FileNotFoundError(f"Web UI entry not found: {WEB_INDEX_PATH}")

        self.controller.start()
        self._window = webview.create_window(
            "AdaptiveNetOptimizer",
            url=WEB_INDEX_PATH.as_uri(),
            js_api=self._bridge,
            width=1140,
            height=680,
            min_size=(880, 600),
            background_color="#060913",
        )
        self._window.events.closing += self._on_window_closing
        webview.start(debug=False)
