"""Windows system tray integration for Ankit Roy Print Agent."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path

import pystray
from PIL import Image, ImageDraw

from agent import AGENT_PRODUCT_NAME

logger = logging.getLogger(__name__)


def _load_tray_image(logo_path: Path) -> Image.Image:
    if logo_path.is_file():
        try:
            return Image.open(logo_path)
        except Exception:
            pass
    img = Image.new("RGBA", (64, 64), (28, 43, 74, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle((14, 18, 50, 46), fill=(255, 255, 255, 255))
    draw.rectangle((20, 10, 44, 22), fill=(175, 51, 39, 255))
    return img


class AgentTrayController:
    """Manages background tray icon, show/hide window, pause/resume, and quit."""

    def __init__(
        self,
        *,
        logo_path: Path,
        on_show: Callable[[], None],
        on_sync: Callable[[], None],
        on_toggle_pause: Callable[[], bool],
        on_quit: Callable[[], None],
    ) -> None:
        self._logo_path = logo_path
        self._on_show = on_show
        self._on_sync = on_sync
        self._on_toggle_pause = on_toggle_pause
        self._on_quit = on_quit
        self._paused = False
        self._icon: pystray.Icon | None = None

    def start(self) -> None:
        image = _load_tray_image(self._logo_path)
        menu = pystray.Menu(
            pystray.MenuItem("Open Ankit Roy Print Agent", lambda _i, _m: self._on_show(), default=True),
            pystray.MenuItem("Sync Now", lambda _i, _m: self._on_sync()),
            pystray.MenuItem(
                lambda _item: "Resume Printing" if self._paused else "Pause Printing",
                self._handle_toggle_pause,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", self._handle_quit),
        )
        self._icon = pystray.Icon("ankit_roy_print_agent", image, AGENT_PRODUCT_NAME, menu)
        threading.Thread(target=self._icon.run, daemon=True, name="AgentTrayThread").start()

    def _handle_toggle_pause(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self._paused = self._on_toggle_pause()

    def _handle_quit(self, _icon: pystray.Icon, _item: pystray.MenuItem) -> None:
        self.stop()
        self._on_quit()

    def stop(self) -> None:
        if self._icon is not None:
            try:
                self._icon.stop()
            except Exception:
                pass
            self._icon = None
