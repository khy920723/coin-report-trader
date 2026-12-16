"""실거래 켜기 때 모의매매 멈춤과 `LiveStatusView.menu_locked`(메뉴 나누기 명세 3.2, 3.3).

가짜 업비트, 가짜 시계, 만든 값만 쓴다.
"""

from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes.live_rig import AAA, LiveRig, live_rig_builder

from coin_report_trader.app import live_flow
from coin_report_trader.core import (
    ErrorPauseCause,
    LiveStatusView,
    Mode,
    OrderKind,
    OrderPlan,
    OrderReason,
    OrderSide,
    OrderState,
    PauseKind,
    StorageError,
    TradeStatusView,
)
from coin_report_trader.storage import trading as trade_store


@pytest.fixture
def build(tmp_path: Path) -> Iterator[Callable[..., LiveRig]]:
    yield from live_rig_builder(tmp_path)


def seed_paper_order(conn: Any) -> None:
    from fakes.clock import DEFAULT_START

    plan = OrderPlan(
        AAA, OrderSide.BUY, OrderKind.LIMIT, OrderReason.JUDGMENT, Decimal(990), Decimal(1),
        Decimal(990),
    )  # fmt: skip
    order = trade_store.insert_order(
        conn,
        plan,
        mode=Mode.PAPER,
        uid="seed-paper",
        round_id=None,
        created_at=DEFAULT_START,
        judged_until=DEFAULT_START,
    )
    trade_store.update_order(conn, order.order_id, state=OrderState.OPEN, sent=True)


def seed_error_pause(conn: Any) -> None:
    from fakes.clock import DEFAULT_START

    trade_store.insert_pause(
        conn,
        mode=Mode.PAPER,
        kind=PauseKind.ERROR,
        cause=ErrorPauseCause.SAVE,
        detail=None,
        sell_all=False,
        started_at=DEFAULT_START,
    )


def turn_on(rig: LiveRig) -> None:
    rig.worker.prepare_live_on()
    rig.settle()
    rig.worker.turn_live_on()
    rig.settle()


def open_pauses(rig: LiveRig) -> list[tuple[Any, ...]]:
    return rig.query("SELECT mode, kind FROM pauses WHERE released_utc IS NULL ORDER BY id")


def paper_order_states(rig: LiveRig) -> list[tuple[Any, ...]]:
    return rig.query("SELECT state FROM orders WHERE mode = 'paper' ORDER BY id")


def test_turning_on_while_running_pauses_paper_and_cancels_its_orders(
    build: Callable[..., LiveRig],
) -> None:
    rig = build(paused=False, seed=seed_paper_order)
    rig.start()
    assert open_pauses(rig) == []
    turn_on(rig)
    assert rig.mode() == "live"
    assert open_pauses(rig) == [("paper", "user")]
    assert paper_order_states(rig) == [("canceled",)]
    assert rig.sink.of(TradeStatusView)[-1].user_paused is True


def test_prepare_does_not_pause_or_cancel(build: Callable[..., LiveRig]) -> None:
    rig = build(paused=False, seed=seed_paper_order)
    rig.start()
    rig.worker.prepare_live_on()
    rig.settle()
    assert rig.mode() == "paper"
    assert open_pauses(rig) == []
    assert paper_order_states(rig) == [("open",)]


def test_an_existing_user_pause_is_kept_and_not_doubled(build: Callable[..., LiveRig]) -> None:
    rig = build(paused=True)
    rig.start()
    before = open_pauses(rig)
    assert before == [("paper", "user")]
    turn_on(rig)
    assert rig.mode() == "live"
    assert open_pauses(rig) == before


def test_an_error_pause_does_not_stop_turning_on_and_stays(build: Callable[..., LiveRig]) -> None:
    rig = build(paused=False, seed=seed_error_pause)
    rig.start()
    turn_on(rig)
    assert rig.mode() == "live"
    kinds = [kind for _mode, kind in open_pauses(rig)]
    assert sorted(kinds) == ["error", "user"]
    status = rig.sink.of(TradeStatusView)[-1]
    assert status.user_paused is True
    assert status.error_paused is True


def test_a_pause_that_cannot_be_written_keeps_paper_and_raises_a29(
    build: Callable[..., LiveRig], monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = build(paused=False, seed=seed_paper_order)
    rig.start()

    def broken(*args: object, **kwargs: object) -> int:
        raise StorageError("만든 쓰기 실패")

    monkeypatch.setattr(live_flow.trade_store, "insert_pause", broken)
    turn_on(rig)
    assert rig.mode() == "paper"
    assert rig.worker._mode is Mode.PAPER
    stages = [a.detail.stage for a in rig.alerts() if a.code == "A-29"]
    assert stages.count("실거래 켜기") == 1
    assert paper_order_states(rig) == [("canceled",)]  # 취소는 되돌리지 않는다


def test_a_mode_that_cannot_be_written_keeps_paper_after_the_pause(
    build: Callable[..., LiveRig], monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = build(paused=False)
    rig.start()

    def broken(conn: object, mode: Mode) -> None:
        raise StorageError("만든 쓰기 실패")

    monkeypatch.setattr(live_flow, "write_trade_mode", broken)
    turn_on(rig)
    assert rig.mode() == "paper"
    (a29,) = [a for a in rig.alerts() if a.code == "A-29"]
    assert a29.detail.stage == "실거래 켜기"


def last_status(rig: LiveRig) -> LiveStatusView:
    return rig.sink.of(LiveStatusView)[-1]


def test_menu_locked_follows_the_blocks_in_paper(build: Callable[..., LiveRig]) -> None:
    short = build(rounds=29)
    short.start()
    assert last_status(short).menu_locked is True
    enough = build(rounds=30)
    enough.start()
    assert last_status(enough).menu_locked is False


def test_menu_locked_is_off_in_live_even_with_few_rounds(build: Callable[..., LiveRig]) -> None:
    rig = build(rounds=29, mode=Mode.LIVE)
    rig.start()
    assert last_status(rig).mode is Mode.LIVE
    assert last_status(rig).menu_locked is False


def test_other_blocks_do_not_lock_the_menu(build: Callable[..., LiveRig]) -> None:
    rig = build(key=False)
    rig.start()
    assert last_status(rig).blocks == ("업비트 키가 없습니다",)
    assert last_status(rig).menu_locked is False
