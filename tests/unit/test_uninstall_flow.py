"""'프로그램 지우기'의 앱 쪽 조립: 막힘 셈과 `start_uninstall`(프로그램 지우기 명세 3.5, 3.6).

가짜 업비트, 가짜 지우기 파일 훅만 쓴다. 실제로 아무것도 지우지 않는다.
"""

from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from fakes.live_rig import AAA, LiveRig, live_rig_builder
from fakes.uninstall import FakeUninstallHooks

from coin_report_trader.core import (
    SAVE_TARGET_UNINSTALL,
    Mode,
    OrderKind,
    OrderPlan,
    OrderReason,
    OrderSide,
    OrderState,
    SaveResult,
    SettingsView,
    UninstallBlock,
)
from coin_report_trader.core.texts import UNINSTALL_START_FAILED
from coin_report_trader.storage import trading as trade_store


@pytest.fixture
def build(tmp_path: Path) -> Iterator[Callable[..., LiveRig]]:
    yield from live_rig_builder(tmp_path)


def block(rig: LiveRig) -> UninstallBlock | None:
    return rig.sink.of(SettingsView)[-1].uninstall_block


def seed_live_order(conn: object) -> None:
    from fakes.clock import DEFAULT_START

    plan = OrderPlan(
        AAA, OrderSide.BUY, OrderKind.LIMIT, OrderReason.JUDGMENT, Decimal(990), Decimal(1),
        Decimal(990),
    )  # fmt: skip
    order = trade_store.insert_order(
        conn,  # type: ignore[arg-type]
        plan,
        mode=Mode.LIVE,
        uid="seed-live",
        round_id=None,
        created_at=DEFAULT_START,
        judged_until=DEFAULT_START,
    )
    trade_store.update_order(conn, order.order_id, state=OrderState.OPEN, sent=True)  # type: ignore[arg-type]


def test_no_block_when_paper_and_the_uninstaller_exists(build: Callable[..., LiveRig]) -> None:
    fake = FakeUninstallHooks()
    rig = build(paused=False, uninstall=fake.hooks())
    rig.start()
    assert block(rig) is None


def test_no_uninstaller_blocks(build: Callable[..., LiveRig]) -> None:
    rig = build(paused=False, uninstall=FakeUninstallHooks(exe=None).hooks())
    rig.start()
    assert block(rig) is UninstallBlock.NO_UNINSTALLER


def test_without_hooks_the_block_is_left_empty(build: Callable[..., LiveRig]) -> None:
    rig = build(paused=False)
    rig.start()
    assert block(rig) is None


def test_live_mode_blocks(build: Callable[..., LiveRig]) -> None:
    rig = build(paused=False, mode=Mode.LIVE, uninstall=FakeUninstallHooks().hooks())
    rig.start()
    assert block(rig) is UninstallBlock.LIVE_ON


def test_an_open_live_order_in_paper_mode_blocks(build: Callable[..., LiveRig]) -> None:
    rig = build(paused=False, seed=seed_live_order, uninstall=FakeUninstallHooks().hooks())
    rig.start()
    assert block(rig) is UninstallBlock.LIVE_ORDERS_OPEN


def test_start_uninstall_launches_the_uninstaller_with_the_choice_and_quits(
    build: Callable[..., LiveRig],
) -> None:
    exe = Path("/x/uninstall.exe")
    fake = FakeUninstallHooks(exe=exe, pid=99)
    rig = build(paused=False, uninstall=fake.hooks())
    rig.start()
    rig.worker.start_uninstall(True)
    rig.settle()
    assert fake.launched == [[str(exe), "--run", "--wait-pid", "99", "--data", "delete"]]
    assert fake.quit_count == 1
    rig.worker.start_uninstall(False)
    rig.settle()
    assert fake.launched[-1][-1] == "keep"


def test_start_uninstall_rechecks_the_block_and_does_nothing(build: Callable[..., LiveRig]) -> None:
    fake = FakeUninstallHooks()
    rig = build(paused=False, mode=Mode.LIVE, uninstall=fake.hooks())
    rig.start()
    rig.worker.start_uninstall(False)
    rig.settle()
    assert fake.launched == []
    assert fake.quit_count == 0
    result = rig.sink.of(SaveResult)[-1]
    assert result.target == SAVE_TARGET_UNINSTALL
    assert result.ok is False


def test_a_launch_failure_keeps_the_app_open_and_says_why(build: Callable[..., LiveRig]) -> None:
    fake = FakeUninstallHooks(launch_error=PermissionError("no"))
    rig = build(paused=False, uninstall=fake.hooks())
    rig.start()
    rig.worker.start_uninstall(False)
    rig.settle()
    assert fake.quit_count == 0
    result = rig.sink.of(SaveResult)[-1]
    assert result.message == UNINSTALL_START_FAILED.format("PermissionError")
