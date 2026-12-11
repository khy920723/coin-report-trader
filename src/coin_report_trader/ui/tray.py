"""트레이 아이콘(SCR-07. M4 명세 3.2). `core.TrayPort`의 진짜.

`QSystemTrayIcon`을 감싼다. 메뉴는 "열기", 구분선, "끝내기"의 차례이고(객체 이름 `trayOpen`,
`trayQuit`), 아이콘을 두 번 누르면 "열기"와 같다. 숨을 때 풍선 알림을 띄우지 않는다(`showMessage`를
쓰지 않는다. REQ-ALERT-023). `QSystemTrayIcon.isSystemTrayAvailable()`이 참일 때만 쓴다.
"""

from collections.abc import Callable

from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from coin_report_trader.ui.icons import app_icon
from coin_report_trader.ui.texts import TRAY_OPEN_TEXT, TRAY_QUIT_TEXT

OPEN_NAME = "trayOpen"
QUIT_NAME = "trayQuit"


class TrayIcon:
    """`TrayPort`. `show_icon()` 전에는 아이콘이 보이지 않는다(시험은 `show()` 없이 만든다)."""

    def __init__(self) -> None:
        self._open: Callable[[], None] | None = None
        self._quit: Callable[[], None] | None = None
        self._icon = QSystemTrayIcon(app_icon())
        self._menu = QMenu()
        self._open_action = QAction(TRAY_OPEN_TEXT, self._menu)
        self._open_action.setObjectName(OPEN_NAME)
        self._quit_action = QAction(TRAY_QUIT_TEXT, self._menu)
        self._quit_action.setObjectName(QUIT_NAME)
        self._menu.addAction(self._open_action)
        self._menu.addSeparator()
        self._menu.addAction(self._quit_action)
        self._open_action.triggered.connect(self._on_open)
        self._quit_action.triggered.connect(self._on_quit)
        self._icon.setContextMenu(self._menu)
        self._icon.activated.connect(self._on_activated)

    def available(self) -> bool:
        return QSystemTrayIcon.isSystemTrayAvailable()

    def show_icon(self) -> None:
        self._icon.show()

    def hide_icon(self) -> None:
        self._icon.hide()

    def set_tooltip(self, text: str) -> None:
        self._icon.setToolTip(text)

    def on_open(self, callback: Callable[[], None]) -> None:
        self._open = callback

    def on_quit(self, callback: Callable[[], None]) -> None:
        self._quit = callback

    def menu(self) -> QMenu:
        """시험이 메뉴의 차례와 글을 본다."""
        return self._menu

    def tooltip(self) -> str:
        return self._icon.toolTip()

    def _on_open(self) -> None:
        if self._open is not None:
            self._open()

    def _on_quit(self) -> None:
        if self._quit is not None:
            self._quit()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason is QSystemTrayIcon.ActivationReason.DoubleClick:
            self._on_open()
