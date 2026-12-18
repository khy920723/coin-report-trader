"""지우기 파일(`uninstall.exe`)의 진입(프로그램 지우기 명세 3.1, 3.7).

인자: 없음(확인 창부터), `--run --wait-pid {번호} --data keep|delete`(앱이 보낸 것. 확인 창 없이),
`--dry-run`(아무것도 지우지 않고 목록만), `--self-test`. 앱의 큰 창, 트레이, 자료 스레드, DB를
만들지 않는다(DB는 읽기 전용으로 열어 모드와 걸린 실거래 주문만 읽는다). 자료 폴더 밖에는 쓰지
않는다. Windows 호출은 `uninstall_win`의 함수 안에서만 한다. `packaging/launcher.py`가 실행 파일
이름으로 이 `main()`을 고른다(품질·빌드의 일).
"""

import argparse
import logging
import os
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from coin_report_trader.config.paths import AppPaths, display_path, resolve_app_paths
from coin_report_trader.core import Mode
from coin_report_trader.core.texts import (
    UNINSTALL_ACTION,
    UNINSTALL_APP_RUNNING,
    UNINSTALL_BLOCKED_OK,
    UNINSTALL_CANCEL,
    UNINSTALL_DATA_CHECK,
    UNINSTALL_DATA_EXTRA,
    UNINSTALL_DATA_KEPT_WORD,
    UNINSTALL_DATA_TRASHED_WORD,
    UNINSTALL_DONE,
    UNINSTALL_LIVE_ACK,
    UNINSTALL_LIVE_ON_LINE,
    UNINSTALL_NOTICE,
    UNINSTALL_RESULT_CLOSE,
    UNINSTALL_RESULT_FOLDER_NOTE,
    UNINSTALL_RESULT_KEPT,
    UNINSTALL_RESULT_REMOVED,
    UNINSTALL_RESULT_TITLE,
    UNINSTALL_SETTINGS_UNREAD_LINE,
    UNINSTALL_TITLE,
    text_uninstall_kept_line,
    text_uninstall_removed_line,
)

from . import uninstall as core

PROG: Final = "uninstall"
LOG_FILE_NAME: Final = "uninstall.log"
DATA_KEEP: Final = "keep"
DATA_DELETE: Final = "delete"

log = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=PROG, add_help=False, allow_abbrev=False)
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--wait-pid", type=int, default=None)
    parser.add_argument("--data", choices=(DATA_KEEP, DATA_DELETE), default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """종료 코드를 돌려준다. 어떤 예외도 밖으로 내보내지 않는다."""
    try:
        args = build_parser().parse_args(argv)
        if args.self_test:
            from .self_test import run_self_test

            return int(run_self_test())
        paths = _paths()
        if args.dry_run:
            return _dry_run(paths)
        if args.run and args.wait_pid is not None and args.data is not None:
            return _run_confirmed(paths, args.wait_pid, args.data == DATA_DELETE)
        return _interactive(paths)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    except BaseException as exc:
        log.warning("지우기 파일이 실패했습니다: %s", type(exc).__name__)
        return 1


# --- 위치와 진짜 포트 ----------------------------------------------------------------------------


def _paths() -> core.UninstallPaths:
    return core.UninstallPaths(
        program_dir=Path(os.path.abspath(sys.executable)).parent,
        data_dir=resolve_app_paths().root,
    )


def _frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def protected_folders(env: dict[str, str] | None = None, home: Path | None = None) -> list[Path]:
    """프로그램 폴더 자체이면 안 되는 폴더들(3.4): 사용자 폴더, 바탕 화면·문서·다운로드,
    `%LOCALAPPDATA%`."""
    env = dict(os.environ) if env is None else env
    base = home if home is not None else Path(env.get("USERPROFILE") or Path.home())
    folders = [base, base / "Desktop", base / "Documents", base / "Downloads"]
    if env.get("LOCALAPPDATA"):
        folders.append(Path(env["LOCALAPPDATA"]))
    return folders


def _real_ports() -> dict[str, Any]:
    from coin_report_trader.vault import create_secret_store

    from . import uninstall_win
    from .autostart import WindowsAutostart

    return {
        "vault": create_secret_store(),
        "autostart": WindowsAutostart(),
        "trash": uninstall_win.WindowsTrash(),
        "cleaner": uninstall_win.CmdFolderCleaner(),
        "waiter": uninstall_win.WindowsProcessWaiter(),
        "probe": QtInstanceProbe(resolve_app_paths()),
    }


class QtInstanceProbe:
    """`InstanceProbe`의 진짜: 앱과 같은 `instance.lock`을 한 번 잡아 본다."""

    def __init__(self, paths: AppPaths) -> None:
        self._paths = paths

    def is_running(self) -> bool:
        from PySide6.QtCore import QLockFile

        from .single_instance import lock_path

        file = lock_path(self._paths.root)
        if not file.parent.exists():
            return False
        lock = QLockFile(str(file))
        if lock.tryLock(0):
            lock.unlock()
            return False
        return True


# --- --dry-run ----------------------------------------------------------------------------------


def _dry_run(paths: core.UninstallPaths) -> int:
    from .autostart import WindowsAutostart

    lines = core.plan(
        autostart=WindowsAutostart(),
        paths=paths,
        protected=protected_folders(),
        frozen=_frozen(),
    )
    sys.stdout.write("\n".join(lines) + "\n") if sys.stdout is not None else None
    return 0


# --- 읽기 전용 점검(3.5의 지우기 파일 칸) ---------------------------------------------------------


def read_only_warning(database_file: Path) -> str | None:
    """앱이 꺼진 채 실거래가 켜져 있었거나 걸린 실거래 주문이 있으면 그 줄. 읽지 못했으면 읽지
    못했다는 줄. 문제가 없으면 `None`(DB가 없을 때도 없다)."""
    if not database_file.exists():
        return None
    try:
        from coin_report_trader.storage.settings import read_trade_mode
        from coin_report_trader.trading.live import open_live_orders

        conn = sqlite3.connect(f"{database_file.as_uri()}?mode=ro", uri=True)
        try:
            live = read_trade_mode(conn) is Mode.LIVE
            orders = open_live_orders(conn)
        finally:
            conn.close()
    except Exception:
        return UNINSTALL_SETTINGS_UNREAD_LINE
    return UNINSTALL_LIVE_ON_LINE if live or orders > 0 else None


# --- 창 -----------------------------------------------------------------------------------------


def _qt_app() -> Any:
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication(sys.argv[:1])


def build_confirm_dialog(paths: core.UninstallPaths, warning: str | None) -> Any:
    """확인 창(3.2). 객체 이름: `uninstallDataCheck`, `uninstallLiveAck`, `uninstallConfirm`."""
    from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLabel, QVBoxLayout

    dialog = QDialog()
    dialog.setWindowTitle(UNINSTALL_TITLE)
    layout = QVBoxLayout(dialog)
    lines = [
        "지워지는 것: " + text_uninstall_removed_line(display_path(paths.program_dir)),
        "남는 것: " + text_uninstall_kept_line(display_path(paths.data_dir)),
        UNINSTALL_NOTICE,
    ]
    if warning is not None:
        lines.append(warning)
    for text in lines:
        label = QLabel(text)
        label.setWordWrap(True)
        layout.addWidget(label)
    data = QCheckBox(UNINSTALL_DATA_CHECK)
    data.setObjectName("uninstallDataCheck")
    extra = QLabel(UNINSTALL_DATA_EXTRA)
    extra.setWordWrap(True)
    extra.setVisible(False)
    data.toggled.connect(extra.setVisible)
    layout.addWidget(data)
    layout.addWidget(extra)
    buttons = QDialogButtonBox()
    confirm = buttons.addButton(UNINSTALL_ACTION, QDialogButtonBox.ButtonRole.AcceptRole)
    confirm.setObjectName("uninstallConfirm")
    cancel = buttons.addButton(UNINSTALL_CANCEL, QDialogButtonBox.ButtonRole.RejectRole)
    cancel.setDefault(True)
    ack = None
    if warning is not None:
        ack = QCheckBox(UNINSTALL_LIVE_ACK)
        ack.setObjectName("uninstallLiveAck")
        confirm.setEnabled(False)
        ack.toggled.connect(confirm.setEnabled)
        layout.addWidget(ack)
    layout.addWidget(buttons)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    return dialog


def _show_message(title: str, text: str, button: str) -> None:
    from PySide6.QtWidgets import QMessageBox

    box = QMessageBox()
    box.setWindowTitle(title)
    box.setText(text)
    box.addButton(button, QMessageBox.ButtonRole.AcceptRole)
    box.exec()


def result_text(result: core.UninstallResult, delete_data: bool) -> str:
    """결과 창의 글(3.3의 5, 3.10): 지운 것과 남은 것."""
    removed = [s.reason for s in result.steps if s.status == "removed"]
    kept = [s.reason for s in result.steps if s.status in ("failed", "kept", "skipped")]
    parts: list[str] = []
    if removed:
        parts.append(UNINSTALL_RESULT_REMOVED + ":\n- " + "\n- ".join(removed))
    if kept:
        parts.append(UNINSTALL_RESULT_KEPT + ":\n- " + "\n- ".join(kept))
    program = next((s for s in result.steps if s.item == core.ITEM_PROGRAM), None)
    if program is not None and program.status == "removed":
        word = UNINSTALL_DATA_TRASHED_WORD if _data_trashed(result) else UNINSTALL_DATA_KEPT_WORD
        parts.append(UNINSTALL_DONE.format(word))
    parts.append(UNINSTALL_RESULT_FOLDER_NOTE)
    return "\n\n".join(parts)


def _data_trashed(result: core.UninstallResult) -> bool:
    return any(s.item == core.ITEM_DATA and s.status == "removed" for s in result.steps)


# --- 흐름 ---------------------------------------------------------------------------------------


def _execute(
    paths: core.UninstallPaths, *, delete_data: bool, wait_pid: int | None, gui: bool = True
) -> int:
    ports = _real_ports()
    result = core.run(
        **ports,
        paths=paths,
        protected=protected_folders(),
        frozen=_frozen(),
        delete_data=delete_data,
        wait_pid=wait_pid,
    )
    _write_log(paths, result, delete_data)
    if gui:
        _show_message(
            UNINSTALL_RESULT_TITLE, result_text(result, delete_data), UNINSTALL_RESULT_CLOSE
        )
    return 0 if all(s.status != "failed" for s in result.steps) else 1


def _run_confirmed(paths: core.UninstallPaths, wait_pid: int, delete_data: bool) -> int:
    _qt_app()
    return _execute(paths, delete_data=delete_data, wait_pid=wait_pid)


def _interactive(paths: core.UninstallPaths) -> int:
    from PySide6.QtWidgets import QDialog

    _qt_app()
    probe = QtInstanceProbe(resolve_app_paths())
    if probe.is_running():
        _show_message(UNINSTALL_TITLE, UNINSTALL_APP_RUNNING, UNINSTALL_BLOCKED_OK)
        return 1
    warning = read_only_warning(resolve_app_paths().database_file)
    dialog = build_confirm_dialog(paths, warning)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return 0
    data = dialog.findChild(object, "uninstallDataCheck")
    return _execute(paths, delete_data=bool(data is not None and data.isChecked()), wait_pid=None)


def _write_log(paths: core.UninstallPaths, result: core.UninstallResult, delete_data: bool) -> None:
    """자료 폴더의 `logs\\uninstall.log`에 단계 이름과 성공·실패만 한 줄씩. 자료 폴더를 지웠으면
    남기지 않는다."""
    if delete_data and _data_trashed(result):
        return
    if not paths.data_dir.is_dir():  # 자료 폴더가 없으면 로그로 되살리지 않는다
        return
    try:
        folder = paths.data_dir / "logs"
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / LOG_FILE_NAME).open("a", encoding="utf-8") as handle:
            for step in result.steps:
                handle.write(f"{step.item} {step.status}\n")
    except OSError:
        return
