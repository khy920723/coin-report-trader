"""프로그램 지우기 명세 6절 L1~L12: 설정 화면의 "프로그램 지우기"에서 지우기 파일의 결과까지.

진짜 창(`LiveWindow`)과 진짜 자료 스레드(`DataWorker`)를 잇고, 지우기 파일은 `uninstall_main.main`을
부르되 바깥 포트(보관소, 시작 앱 등록, 휴지통, 폴더 지우개, 프로세스 기다리기, 앱 잠금)는 모두
가짜다. 실제 보관소, 레지스트리, 휴지통, 프로세스, 네트워크를 부르지 않는다. 폴더는 `tmp_path`
아래의 만든 트리다. 값은 모두 만든 값이다.

실제 exe 폴더를 보는 L12의 나머지(`uninstall.exe`의 `--self-test`와 `--dry-run`을 만든 exe로 돌림)는
`windows` 검사(빌드 설정 `packaging/coin-report-trader.spec`의 빌드 뒤 점검)가 맡는다.
"""

import os
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.m5_f_support import LiveWindow, live_window_builder
from fakes.autostart import FakeAutostart
from fakes.live_rig import AAA
from fakes.uninstall import (
    FakeFolderCleaner,
    FakeInstanceProbe,
    FakeProcessWaiter,
    FakeTrash,
    FakeUninstallHooks,
)
from fakes.vault import FakeVault
from PySide6.QtWidgets import QCheckBox, QLabel, QPushButton, QWidget

from coin_report_trader.app import uninstall as core
from coin_report_trader.app import uninstall_main as main_mod
from coin_report_trader.config.paths import resolve_app_paths
from coin_report_trader.core import (
    SAVE_TARGET_UNINSTALL,
    AlertCategory,
    Mode,
    OrderKind,
    OrderPlan,
    OrderReason,
    OrderSide,
    OrderState,
    SaveResult,
    ScreenId,
    SettingsView,
    UninstallBlock,
)
from coin_report_trader.core import texts as T
from coin_report_trader.storage import trading as trade_store
from coin_report_trader.storage.database import migrate, open_database
from coin_report_trader.storage.settings import write_trade_mode
from coin_report_trader.ui import dialogs as ui_dialogs
from coin_report_trader.ui import main_window as ui_main_window
from coin_report_trader.vault import (
    UPBIT_ACCESS_KEY_NAME,
    UPBIT_SECRET_KEY_NAME,
    all_secret_names,
    webhook_secret_name,
)
from coin_report_trader.vault import store as vault_store

NOW = datetime(2026, 1, 5, tzinfo=UTC)
NAMES = all_secret_names()
BUTTON = "settingsUninstallButton"


# --- 지우기 파일 쪽의 틀 ---


@dataclass
class Shown:
    """지우기 파일이 띄운 창과 결과 창의 글."""

    messages: list[tuple[str, str, str]] = field(default_factory=list)
    dialogs: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Uninstaller:
    """`uninstall_main.main`을 가짜 포트로 돌리는 틀."""

    program: Path
    data: Path
    home: Path
    vault: FakeVault
    autostart: FakeAutostart
    trash: FakeTrash
    cleaner: FakeFolderCleaner
    waiter: FakeProcessWaiter
    probe: FakeInstanceProbe
    shown: Shown

    def run(self, *args: str) -> int:
        return main_mod.main(list(args))

    def last_text(self) -> str:
        assert self.shown.messages, "결과 창이 뜨지 않았다"
        return self.shown.messages[-1][1]


def _mark(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / core.APP_EXE_NAME).write_text("x")
    (folder / core.UNINSTALL_EXE_NAME).write_text("x")


@pytest.fixture
def un(tmp_path: Path, qapp: Any, monkeypatch: pytest.MonkeyPatch) -> Uninstaller:
    program = tmp_path / "apps" / "coin-report-trader"
    _mark(program)
    data = resolve_app_paths().root
    data.mkdir(parents=True, exist_ok=True)
    (data / "app.db.keep").write_text("x")
    home = tmp_path / "home"
    home.mkdir()
    shown = Shown()
    made = Uninstaller(
        program=program,
        data=data,
        home=home,
        vault=FakeVault(dict.fromkeys(NAMES, "v")),
        autostart=FakeAutostart(registered=f'"{program / core.APP_EXE_NAME}"'),
        trash=FakeTrash(),
        cleaner=FakeFolderCleaner(),
        waiter=FakeProcessWaiter(),
        probe=FakeInstanceProbe(),
        shown=shown,
    )

    def ports() -> dict[str, Any]:
        return {
            "vault": made.vault,
            "autostart": made.autostart,
            "trash": made.trash,
            "cleaner": made.cleaner,
            "waiter": made.waiter,
            "probe": made.probe,
        }

    monkeypatch.setattr(main_mod, "_real_ports", ports)
    monkeypatch.setattr(main_mod, "_paths", lambda: core.UninstallPaths(made.program, made.data))
    monkeypatch.setattr(main_mod, "_frozen", lambda: True)
    monkeypatch.setattr(main_mod, "protected_folders", lambda *a, **k: [made.home])
    monkeypatch.setattr(main_mod, "QtInstanceProbe", lambda _paths: made.probe)
    monkeypatch.setattr(
        main_mod,
        "_show_message",
        lambda title, text, button: shown.messages.append((title, text, button)),
    )
    return made


def _vault_deleted(un: Uninstaller) -> set[str]:
    return {call.name for call in un.vault.calls if call.kind == "delete" and not call.failed}


def _confirm_dialog_probe(
    un: Uninstaller, monkeypatch: pytest.MonkeyPatch, *, accept: bool
) -> None:
    """지우기 파일의 확인 창(`build_confirm_dialog`)을 모달로 띄우지 않고 보인 모습을 적는다."""
    real = main_mod.build_confirm_dialog

    def build(paths: core.UninstallPaths, warning: str | None) -> Any:
        dialog = real(paths, warning)
        confirm = dialog.findChild(QPushButton, "uninstallConfirm")
        ack = dialog.findChild(QCheckBox, "uninstallLiveAck")
        record: dict[str, Any] = {
            "texts": [label.text() for label in dialog.findChildren(QLabel)],
            "confirm_enabled_at_first": confirm.isEnabled(),
            "has_ack": ack is not None,
        }
        if ack is not None:
            ack.setChecked(True)
            record["confirm_enabled_after_ack"] = confirm.isEnabled()
            ack.setChecked(False)
        un.shown.dialogs.append(record)
        dialog.exec = lambda: 1 if accept else 0  # type: ignore[method-assign]
        return dialog

    monkeypatch.setattr(main_mod, "build_confirm_dialog", build)


def _write_db(mode: Mode | None = None, *, broken: bool = False) -> None:
    db = resolve_app_paths().database_file
    db.parent.mkdir(parents=True, exist_ok=True)
    if broken:
        db.write_text("not a database")
        return
    conn = open_database(db)
    try:
        migrate(conn)
        if mode is not None:
            write_trade_mode(conn, mode)
    finally:
        conn.close()


# --- 앱 쪽의 틀(진짜 창 + 자료 스레드) ---


@pytest.fixture
def build(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., LiveWindow]]:
    yield from live_window_builder(tmp_path, qapp, screen=ScreenId.SETTINGS)


class Asked:
    """앱의 확인 창(SCR-06-14)과 막힘 창을 모달로 띄우지 않고 진짜 창을 만들어 보인 글을 적는다."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, *, delete_data: bool) -> None:
        self.delete_data = delete_data
        self.confirms: list[dict[str, Any]] = []
        self.blocked: list[str] = []
        monkeypatch.setattr(ui_main_window, "ask_uninstall", self._confirm)
        monkeypatch.setattr(ui_main_window, "ask_uninstall_blocked", self._blocked)

    def _confirm(self, parent: QWidget | None, program_dir: str, data_dir: str) -> bool | None:
        box = ui_dialogs.build_uninstall_box(parent, program_dir, data_dir)
        data = box.findChild(QCheckBox, "uninstallDataCheck")
        extra = box.findChild(QLabel, "uninstallDataExtra")
        assert data is not None
        assert extra is not None
        record: dict[str, Any] = {
            "removed": box.findChild(QLabel, "uninstallRemoved").text(),  # type: ignore[union-attr]
            "kept": box.findChild(QLabel, "uninstallKept").text(),  # type: ignore[union-attr]
            "notice": box.findChild(QLabel, "uninstallNotice").text(),  # type: ignore[union-attr]
            "data_checked_at_first": data.isChecked(),
            "extra_visible_at_first": extra.isVisibleTo(box),
            "cancel_default": box.findChild(QPushButton, "uninstallCancel").isDefault(),  # type: ignore[union-attr]
        }
        if self.delete_data:
            data.setChecked(True)
        record["extra_visible_after"] = extra.isVisibleTo(box)
        self.confirms.append(record)
        box.deleteLater()
        return self.delete_data

    def _blocked(self, _parent: object, reason: str) -> None:
        self.blocked.append(reason)


def _view(live: LiveWindow) -> SettingsView:
    return live.rig.sink.of(SettingsView)[-1]


def _open_order_seed(mode: Mode) -> Callable[[sqlite3.Connection], None]:
    def seed(conn: sqlite3.Connection) -> None:
        plan = OrderPlan(
            AAA, OrderSide.BUY, OrderKind.LIMIT, OrderReason.JUDGMENT, Decimal(990), Decimal(1),
            Decimal(990),
        )  # fmt: skip
        order = trade_store.insert_order(
            conn,
            plan,
            mode=mode,
            uid=f"seed-{mode.value}",
            round_id=None,
            created_at=NOW,
            judged_until=NOW,
        )
        trade_store.update_order(conn, order.order_id, state=OrderState.OPEN, sent=True)

    return seed


# --- L1~L3: 앱의 단추에서 지우기 파일의 결과까지 ---


@pytest.mark.scenario("L1")
def test_l1_the_confirm_window_then_the_uninstaller_is_started_with_keep_and_the_app_quits(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch, un: Uninstaller
) -> None:
    hooks = FakeUninstallHooks(exe=un.program / core.UNINSTALL_EXE_NAME, pid=4242)
    live = build(paused=False, uninstall=hooks.hooks())
    asked = Asked(monkeypatch, delete_data=False)
    live.click(BUTTON)
    (confirm,) = asked.confirms
    assert "지워지는 것: " in confirm["removed"]
    assert "Windows 자격 증명 관리자" in confirm["removed"]
    assert "시작 앱 등록" in confirm["removed"]
    assert "남는 것: " in confirm["kept"]
    assert "업비트 계정의 실제 잔고, 보유, 걸린 주문" in confirm["kept"]
    assert "지우거나 팔거나 취소하지 않습니다" in confirm["kept"]
    assert confirm["notice"] == T.UNINSTALL_NOTICE
    assert "손절이 동작하지 않습니다" in confirm["notice"]
    assert confirm["data_checked_at_first"] is False
    assert confirm["extra_visible_at_first"] is False
    assert confirm["cancel_default"] is True
    assert hooks.launched == [
        [str(un.program / core.UNINSTALL_EXE_NAME), "--run", "--wait-pid", "4242", "--data", "keep"]
    ]
    assert hooks.quit_count == 1
    assert un.trash.trashed == []  # 가짜 휴지통 호출은 0번이다
    assert live.rig.mode() == "paper"
    assert not [r for r in live.rig.upbit.requests if r.method == "POST"]  # 거래소에 쓰지 않는다


@pytest.mark.scenario("L1")
def test_l1_cancelling_the_confirm_window_starts_nothing(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    hooks = FakeUninstallHooks()
    live = build(paused=False, uninstall=hooks.hooks())
    monkeypatch.setattr(ui_main_window, "ask_uninstall", lambda *_a: None)
    live.click(BUTTON)
    assert hooks.launched == []
    assert hooks.quit_count == 0


@pytest.mark.scenario("L2")
def test_l2_the_uninstaller_removes_eight_names_the_autostart_and_schedules_the_folder(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch, un: Uninstaller
) -> None:
    hooks = FakeUninstallHooks(exe=un.program / core.UNINSTALL_EXE_NAME, pid=4242)
    live = build(paused=False, uninstall=hooks.hooks())
    Asked(monkeypatch, delete_data=False)
    live.click(BUTTON)
    command = hooks.launched[0]
    assert un.run(*command[1:]) == 0  # 앱이 보낸 인자를 그대로 쓴다
    assert un.waiter.waited == [(4242, core.WAIT_SECONDS)]
    assert len(NAMES) == 8
    assert _vault_deleted(un) == set(NAMES)  # 없던 항목도 포함해 여덟 이름 모두
    assert un.vault.values == {}
    assert un.autostart.registered is None
    assert un.data.is_dir()  # 자료 폴더는 그대로다
    assert un.trash.trashed == []
    assert un.cleaner.scheduled == [un.program]
    text = un.last_text()
    assert T.UNINSTALL_RESULT_REMOVED in text
    assert "자료 폴더는 남았습니다" in text
    assert un.shown.messages[-1][0] == T.UNINSTALL_RESULT_TITLE
    assert (un.data / "logs" / "uninstall.log").is_file()  # 단계 이름과 성공·실패만


@pytest.mark.scenario("L2")
def test_l2_a_missing_vault_item_is_a_success(un: Uninstaller) -> None:
    un.vault = FakeVault({UPBIT_ACCESS_KEY_NAME: "v"})
    assert un.run("--run", "--wait-pid", "77", "--data", "keep") == 0
    assert _vault_deleted(un) == set(NAMES)


@pytest.mark.scenario("L3")
def test_l3_data_goes_to_the_trash_once_and_the_result_says_so(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch, un: Uninstaller
) -> None:
    hooks = FakeUninstallHooks(exe=un.program / core.UNINSTALL_EXE_NAME, pid=4242)
    live = build(paused=False, uninstall=hooks.hooks())
    asked = Asked(monkeypatch, delete_data=True)
    live.click(BUTTON)
    assert asked.confirms[0]["extra_visible_at_first"] is False
    assert asked.confirms[0]["extra_visible_after"] is True  # 칸을 켜면 줄이 하나 더 보인다
    assert hooks.launched[0][-2:] == ["--data", "delete"]
    assert un.run(*hooks.launched[0][1:]) == 0
    assert un.trash.trashed == [un.data]  # 한 번, 휴지통으로(영구 삭제가 아니다)
    assert "휴지통으로 보냈습니다" in un.last_text()
    assert un.cleaner.scheduled == [un.program]
    assert not (un.data / "logs" / "uninstall.log").exists()  # 자료 폴더를 지웠으면 남기지 않는다


# --- L4, L5: 막힘 ---


@pytest.mark.scenario("L4")
def test_l4_live_mode_blocks_the_button_the_window_and_a_direct_call(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    hooks = FakeUninstallHooks()
    live = build(paused=False, mode=Mode.LIVE, uninstall=hooks.hooks())
    asked = Asked(monkeypatch, delete_data=False)
    assert _view(live).uninstall_block is UninstallBlock.LIVE_ON
    assert live.label("settingsUninstallReason") == T.UNINSTALL_BLOCK_LIVE_ON
    assert "실거래가 켜져 있습니다" in (live.label("settingsUninstallReason") or "")
    live.click(BUTTON)
    assert asked.blocked == [T.UNINSTALL_BLOCK_LIVE_ON]  # "지금은 지울 수 없습니다" 창
    assert asked.confirms == []
    live.rig.worker.start_uninstall(False)  # 직접 불러도 막힌다
    live.settle()
    assert hooks.launched == []
    assert hooks.quit_count == 0
    result = live.rig.sink.of(SaveResult)[-1]
    assert result.target == SAVE_TARGET_UNINSTALL
    assert result.ok is False


@pytest.mark.scenario("L5")
def test_l5_an_open_live_order_blocks_in_paper_mode(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(
        paused=False, seed=_open_order_seed(Mode.LIVE), uninstall=FakeUninstallHooks().hooks()
    )
    assert live.rig.mode() == "paper"
    assert _view(live).uninstall_block is UninstallBlock.LIVE_ORDERS_OPEN
    assert live.label("settingsUninstallReason") == T.UNINSTALL_BLOCK_LIVE_ORDERS


@pytest.mark.scenario("L5")
def test_l5_no_open_live_order_does_not_block(build: Callable[..., LiveWindow]) -> None:
    live = build(paused=False, uninstall=FakeUninstallHooks().hooks())
    assert _view(live).uninstall_block is None
    assert live.label("settingsUninstallReason") is None
    assert live.button(BUTTON).isEnabled()


@pytest.mark.scenario("L5")
def test_l5_an_open_paper_order_does_not_block(build: Callable[..., LiveWindow]) -> None:
    live = build(
        paused=False, seed=_open_order_seed(Mode.PAPER), uninstall=FakeUninstallHooks().hooks()
    )
    assert _view(live).uninstall_block is None
    assert live.button(BUTTON).isEnabled()


# --- L6, L7: 지우기 파일을 직접 켬 ---


@pytest.mark.scenario("L6")
def test_l6_a_stored_live_mode_adds_the_line_and_the_ack_box(
    un: Uninstaller, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_db(Mode.LIVE)
    _confirm_dialog_probe(un, monkeypatch, accept=False)
    assert un.run() == 0
    (dialog,) = un.shown.dialogs
    assert T.UNINSTALL_LIVE_ON_LINE in dialog["texts"]
    assert dialog["has_ack"] is True
    assert dialog["confirm_enabled_at_first"] is False  # 칸을 켜기 전에는 "지우기"가 눌리지 않는다
    assert dialog["confirm_enabled_after_ack"] is True
    assert un.vault.values != {}  # 취소했으니 아무것도 지우지 않았다
    assert un.cleaner.scheduled == []


@pytest.mark.scenario("L6")
def test_l6_unreadable_settings_add_the_unread_line_and_the_same_box(
    un: Uninstaller, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_db(broken=True)
    _confirm_dialog_probe(un, monkeypatch, accept=False)
    assert un.run() == 0
    (dialog,) = un.shown.dialogs
    assert T.UNINSTALL_SETTINGS_UNREAD_LINE in dialog["texts"]
    assert dialog["has_ack"] is True
    assert dialog["confirm_enabled_at_first"] is False


@pytest.mark.scenario("L6")
def test_l6_paper_settings_have_no_extra_line_and_no_ack_box(
    un: Uninstaller, monkeypatch: pytest.MonkeyPatch
) -> None:
    _write_db(Mode.PAPER)
    _confirm_dialog_probe(un, monkeypatch, accept=False)
    assert un.run() == 0
    (dialog,) = un.shown.dialogs
    assert T.UNINSTALL_LIVE_ON_LINE not in dialog["texts"]
    assert dialog["has_ack"] is False
    assert dialog["confirm_enabled_at_first"] is True


@pytest.mark.scenario("L7")
def test_l7_a_running_app_stops_a_direct_start_and_nothing_is_removed(
    un: Uninstaller, monkeypatch: pytest.MonkeyPatch
) -> None:
    un.probe = FakeInstanceProbe((True,))
    _confirm_dialog_probe(un, monkeypatch, accept=True)
    assert un.run() == 1
    assert un.shown.messages[-1][1] == T.UNINSTALL_APP_RUNNING
    assert un.shown.dialogs == []  # 확인 창도 뜨지 않는다
    assert un.vault.calls == []
    assert un.cleaner.scheduled == []
    assert un.trash.trashed == []


@pytest.mark.scenario("L7")
def test_l7_a_wait_that_never_ends_shows_only_the_timeout_text_and_removes_nothing(
    un: Uninstaller,
) -> None:
    un.waiter = FakeProcessWaiter(exits=False)  # 30초 넘게 안 끝난다
    assert un.run("--run", "--wait-pid", "77", "--data", "delete") == 1
    assert un.waiter.waited == [(77, core.WAIT_SECONDS)]
    assert core.WAIT_SECONDS >= 30
    assert T.UNINSTALL_WAIT_TIMEOUT in un.last_text()
    assert T.UNINSTALL_RESULT_REMOVED not in un.last_text()
    assert un.vault.calls == []
    assert un.autostart.deletes == 0
    assert un.trash.trashed == []
    assert un.cleaner.scheduled == []


# --- L8, L9: 실패와 다른 폴더의 등록 ---


@pytest.mark.scenario("L8")
def test_l8_a_failed_vault_item_is_listed_and_the_other_steps_still_run(un: Uninstaller) -> None:
    un.vault.fail_delete(times=1)  # 한 항목에서만 실패한다
    assert un.run("--run", "--wait-pid", "77", "--data", "keep") == 1
    text = un.last_text()
    assert T.UNINSTALL_RESULT_KEPT in text
    assert T.UNINSTALL_VAULT_FAILED in text
    assert text.index(T.UNINSTALL_RESULT_KEPT) < text.index(T.UNINSTALL_VAULT_FAILED)
    assert un.autostart.registered is None  # 나머지 단계는 한다
    assert un.cleaner.scheduled == [un.program]
    assert len(un.vault.values) == 1  # 실패한 한 항목만 남았다
    for secret in un.vault.values.values():
        assert secret not in text
    # 다시 돌리면 남은 것만 한다
    assert un.run("--run", "--wait-pid", "77", "--data", "keep") == 0
    assert un.vault.values == {}


@pytest.mark.scenario("L8")
def test_l8_a_failed_trash_keeps_the_data_and_the_rest_goes_on(un: Uninstaller) -> None:
    un.trash.error = OSError("busy")
    assert un.run("--run", "--wait-pid", "77", "--data", "delete") == 1
    text = un.last_text()
    assert T.UNINSTALL_DATA_FAILED in text
    assert un.data.is_dir()
    assert un.vault.values == {}
    assert un.cleaner.scheduled == [un.program]  # 안전 검사를 통과하면 프로그램 폴더는 한다


@pytest.mark.scenario("L8")
def test_l8_a_failed_autostart_write_is_listed_and_the_rest_goes_on(un: Uninstaller) -> None:
    un.autostart.delete_error = OSError("denied")
    assert un.run("--run", "--wait-pid", "77", "--data", "keep") == 1
    assert T.UNINSTALL_AUTOSTART_FAILED in un.last_text()
    assert un.vault.values == {}
    assert un.cleaner.scheduled == [un.program]


@pytest.mark.scenario("L9")
def test_l9_an_autostart_that_points_elsewhere_is_kept_and_counted_as_kept(
    un: Uninstaller, tmp_path: Path
) -> None:
    other = f'"{tmp_path / "other" / core.APP_EXE_NAME}"'
    un.autostart.registered = other
    assert un.run("--run", "--wait-pid", "77", "--data", "keep") == 0
    assert un.autostart.deletes == 0
    assert un.autostart.registered == other
    assert T.UNINSTALL_AUTOSTART_OTHER_FOLDER in un.last_text()
    assert T.UNINSTALL_AUTOSTART_FAILED not in un.last_text()


@pytest.mark.scenario("L9")
def test_l9_no_autostart_value_is_a_success(un: Uninstaller) -> None:
    un.autostart.registered = None
    assert un.run("--run", "--wait-pid", "77", "--data", "keep") == 0
    assert un.autostart.deletes == 0
    assert T.UNINSTALL_AUTOSTART_NONE in un.last_text()


# --- L10: 프로그램 폴더의 모양 ---


def _drive_root(un: Uninstaller) -> None:
    un.program = Path(un.program.anchor)


def _user_folder(un: Uninstaller) -> None:
    _mark(un.home)
    un.program = un.home


def _no_exes(un: Uninstaller) -> None:
    (un.program / core.APP_EXE_NAME).unlink()
    (un.program / core.UNINSTALL_EXE_NAME).unlink()


def _one_exe_missing(un: Uninstaller) -> None:
    (un.program / core.UNINSTALL_EXE_NAME).unlink()


def _data_below(un: Uninstaller) -> None:
    un.data = un.program / "data"
    un.data.mkdir()


def _git_inside(un: Uninstaller) -> None:
    (un.program / ".git").mkdir()


@pytest.mark.scenario("L10")
@pytest.mark.parametrize(
    "shape",
    [_drive_root, _user_folder, _no_exes, _one_exe_missing, _data_below, _git_inside],
    ids=["drive-root", "user-folder", "no-exe", "one-exe", "data-below", "dot-git"],
)
def test_l10_a_strange_program_folder_is_not_removed_and_the_reason_is_listed(
    un: Uninstaller, shape: Callable[[Uninstaller], None]
) -> None:
    shape(un)
    assert un.run("--run", "--wait-pid", "77", "--data", "keep") == 1
    assert un.cleaner.scheduled == []
    text = un.last_text()
    assert T.UNINSTALL_RESULT_KEPT in text
    assert "프로그램 폴더를 지우지 않았습니다(" in text
    assert un.vault.values == {}  # 다른 단계는 한다
    assert un.program.exists()


@pytest.mark.scenario("L10")
def test_l10_a_normal_folder_is_scheduled(un: Uninstaller) -> None:
    assert un.run("--run", "--wait-pid", "77", "--data", "keep") == 0
    assert un.cleaner.scheduled == [un.program]
    assert "프로그램 폴더를 지우지 않았습니다" not in un.last_text()


# --- L11, L12: 이름 목록과 만든 exe의 점검 ---


@pytest.mark.scenario("L11")
def test_l11_every_secret_name_constant_is_in_the_uninstall_list() -> None:
    names = set(all_secret_names())
    assert {UPBIT_ACCESS_KEY_NAME, UPBIT_SECRET_KEY_NAME} <= names
    assert {webhook_secret_name(category) for category in AlertCategory} <= names
    constants = {
        key: value
        for key, value in vars(vault_store).items()
        if key.endswith(("_NAME", "_NAME_PREFIX"))
        and isinstance(value, str)
        and key != "SERVICE_NAME"  # 자격 증명 관리자의 서비스 이름이다(항목 이름이 아니다)
    }
    assert constants, "vault/store.py에서 이름 상수를 찾지 못했다"
    for key, value in constants.items():
        if key.endswith("_NAME_PREFIX"):
            assert any(name.startswith(value) for name in names), key
        else:
            assert value in names, f"{key}={value!r}가 all_secret_names()에 없다"


@pytest.mark.scenario("L11")
def test_l11_the_dry_run_lists_the_same_names(
    un: Uninstaller, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("coin_report_trader.app.autostart.WindowsAutostart", lambda: un.autostart)
    before = sorted(str(p) for p in un.program.rglob("*"))
    assert un.run("--dry-run") == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.removeprefix("vault: ") for line in lines if line.startswith("vault: ")] == list(
        all_secret_names()
    )
    assert "program: ok" in lines
    assert un.vault.calls == []  # 이름 목록만 쓴다. 값도, 있는지도 보지 않는다
    assert un.autostart.deletes == 0
    assert sorted(str(p) for p in un.program.rglob("*")) == before


@pytest.mark.scenario("L12")
def test_l12_the_uninstaller_entry_runs_self_test_and_dry_run_and_deletes_nothing(
    un: Uninstaller, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """만든 exe가 아니라 같은 진입(`uninstall_main.main`)을 본다. exe 폴더에서 `uninstall.exe`를
    돌리는 부분은 windows 검사가 한다(`packaging/coin-report-trader.spec`의 빌드 뒤 점검)."""
    from coin_report_trader.app import self_test

    monkeypatch.setattr(self_test, "run_self_test", lambda *a, **k: 0)
    monkeypatch.setattr("coin_report_trader.app.autostart.WindowsAutostart", lambda: un.autostart)
    assert un.run("--self-test") == 0
    assert un.run("--dry-run") == 0
    capsys.readouterr()
    assert un.vault.calls == []
    assert un.trash.trashed == []
    assert un.cleaner.scheduled == []
    assert un.autostart.deletes == 0
    assert un.shown.messages == []  # 창을 띄우지 않는다
    assert os.path.exists(un.program / core.APP_EXE_NAME)


@pytest.mark.scenario("L12")
def test_l12_the_build_puts_both_exes_in_one_folder_and_checks_them_after_the_build() -> None:
    root = Path(__file__).resolve().parents[2]
    text = (root / "packaging" / "coin-report-trader.spec").read_text(encoding="utf-8")
    assert text.count("COLLECT(") == 1
    assert 'name="coin-report-trader"' in text
    assert 'name="uninstall"' in text
    assert "--self-test" in text
    assert "--dry-run" in text
    assert "uninstall.exe" in text
