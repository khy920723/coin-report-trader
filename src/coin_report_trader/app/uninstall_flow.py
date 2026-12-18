"""'프로그램 지우기'의 앱 쪽 조립(프로그램 지우기 명세 3.5, 3.6, 3.8). `DataWorker`의 일부다.

`uninstall_block`의 셈(모드, 걸린 실거래 주문, `uninstall.exe`가 앱 exe 옆에 있는지)과
`start_uninstall`(막힘을 다시 보고 지우기 파일을 떼어 띄운 뒤 앱을 끈다). 지우는 일은 하지 않는다.
지우기는 `uninstall.exe`가 한다. 지우기 파일과 앱 끄기는 `UninstallHooks`로 받는다(시험은 가짜).
"""

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Final

from coin_report_trader.core import (
    SAVE_TARGET_UNINSTALL,
    Mode,
    SaveResult,
    SettingsView,
    StorageError,
    UninstallBlock,
)
from coin_report_trader.core.texts import (
    UNINSTALL_BLOCK_LIVE_ON,
    UNINSTALL_BLOCK_LIVE_ORDERS,
    UNINSTALL_BLOCK_NO_UNINSTALLER,
    UNINSTALL_BLOCK_UNREADABLE,
    UNINSTALL_START_FAILED,
)
from coin_report_trader.trading.live import open_live_orders

log = logging.getLogger(__name__)

UNINSTALL_EXE_NAME: Final = "uninstall.exe"
BLOCK_TEXTS: Final = {
    UninstallBlock.LIVE_ON: UNINSTALL_BLOCK_LIVE_ON,
    UninstallBlock.LIVE_ORDERS_OPEN: UNINSTALL_BLOCK_LIVE_ORDERS,
    UninstallBlock.SETTINGS_UNREADABLE: UNINSTALL_BLOCK_UNREADABLE,
    UninstallBlock.NO_UNINSTALLER: UNINSTALL_BLOCK_NO_UNINSTALLER,
}


@dataclass(frozen=True)
class UninstallHooks:
    """지우기 파일을 찾고 띄우고 앱을 끄는 길. 진짜는 `application.py`가 만든다."""

    exe: Callable[[], Path | None]
    """앱 exe 옆의 `uninstall.exe`. exe로 돌지 않거나 파일이 없으면 `None`."""
    launch: Callable[[list[str]], None]
    """떼어 낸 프로세스로 띄운다. 못 띄우면 `OSError`."""
    quit_app: Callable[[], None]
    """앱을 끈다(트레이의 '끝내기'와 같은 길. 주문 취소와 매도는 하지 않는다)."""
    pid: Callable[[], int] = os.getpid


@dataclass(frozen=True)
class StartUninstallTask:
    delete_data: bool


class UninstallMixin:
    _conn: Any
    _mode: Any
    _settings: Any
    _settings_failed: bool
    _uninstall_hooks: UninstallHooks | None

    def start_uninstall(self, delete_data: bool) -> None:
        """'프로그램 지우기'의 확인 뒤. 큐에 넣고 바로 돌아온다."""
        self._put(StartUninstallTask(bool(delete_data)))  # type: ignore[attr-defined]

    def _uninstall_block(self) -> UninstallBlock | None:
        """막힘 한 가지(3.5의 표 차례). 없으면 `None`."""
        if self._settings is None or self._settings_failed or self._conn is None:
            return UninstallBlock.SETTINGS_UNREADABLE
        if self._mode is Mode.LIVE:
            return UninstallBlock.LIVE_ON
        try:
            if open_live_orders(self._conn) > 0:
                return UninstallBlock.LIVE_ORDERS_OPEN
        except StorageError:
            return UninstallBlock.SETTINGS_UNREADABLE
        hooks = self._uninstall_hooks
        if hooks is None or hooks.exe() is None:
            return UninstallBlock.NO_UNINSTALLER
        return None

    def _with_uninstall_block(self, view: SettingsView) -> SettingsView:
        if self._uninstall_hooks is None:  # 지우기 길이 없는 조립(시험)은 값을 채우지 않는다
            return view
        block = self._uninstall_block()
        self._uninstall_block_posted = block
        return replace(view, uninstall_block=block)

    def _uninstall_block_changed(self) -> bool:
        """마지막으로 보낸 `SettingsView` 뒤에 막힘이 바뀌었는지(모드가 바뀌었을 때 등)."""
        if self._settings is None or self._uninstall_hooks is None:
            return False
        return self._uninstall_block() != getattr(self, "_uninstall_block_posted", None)

    def _do_start_uninstall(self, task: StartUninstallTask) -> None:
        block = self._uninstall_block()
        if block is not None:  # 화면이 본 뒤 모드가 바뀌었을 수 있다
            self._post(  # type: ignore[attr-defined]
                SaveResult(SAVE_TARGET_UNINSTALL, False, BLOCK_TEXTS[block])
            )
            return
        hooks = self._uninstall_hooks
        assert hooks is not None
        exe = hooks.exe()
        if exe is None:
            self._post(  # type: ignore[attr-defined]
                SaveResult(SAVE_TARGET_UNINSTALL, False, BLOCK_TEXTS[UninstallBlock.NO_UNINSTALLER])
            )
            return
        command = [
            str(exe),
            "--run",
            "--wait-pid",
            str(hooks.pid()),
            "--data",
            "delete" if task.delete_data else "keep",
        ]
        try:
            hooks.launch(command)
        except OSError as exc:
            log.warning("지우기 파일을 시작하지 못했습니다: %s", type(exc).__name__)
            self._post(  # type: ignore[attr-defined]
                SaveResult(
                    SAVE_TARGET_UNINSTALL,
                    False,
                    UNINSTALL_START_FAILED.format(type(exc).__name__),
                )
            )
            return
        hooks.quit_app()
