"""실거래 설정 저장, 편집 가능 셈, 모의매매 처음부터 다시 시작(설정 위치 명세 3.5~3.8, 3.11).

가짜 업비트, 가짜 시계, 만든 값만 쓴다.
"""

from collections.abc import Callable, Iterator
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes.live_rig import AAA, BBB, LiveRig, live_rig_builder

from coin_report_trader.core import (
    LiveStatusView,
    LiveTradeSettings,
    LiveTradeView,
    Mode,
    OrderKind,
    OrderPlan,
    OrderReason,
    OrderSide,
    OrderState,
    SaveResult,
    SettingsView,
)
from coin_report_trader.core.exchange import LiveSettings
from coin_report_trader.storage import trading as trade_store


@pytest.fixture
def build(tmp_path: Path) -> Iterator[Callable[..., LiveRig]]:
    yield from live_rig_builder(tmp_path)


PAPER_KEYS = "SELECT key, value FROM settings WHERE key NOT LIKE 'live%' ORDER BY key"


TWO = LiveSettings(Decimal(200_000), {AAA: Decimal(50), BBB: Decimal(50)}, Decimal(3000))


def started(rig: LiveRig) -> LiveRig:
    rig.start()
    return rig


def status(rig: LiveRig) -> LiveStatusView:
    return rig.sink.of(LiveStatusView)[-1]


def settings_with(rig: LiveRig, **changes: Any) -> LiveTradeSettings:
    current = rig.sink.of(SettingsView)[-1]
    live = replace(current.live, **changes) if current.live is not None else LiveSettings(**changes)
    return LiveTradeSettings(current.coins, current.candle_unit, current.trade, live)


def last_result(rig: LiveRig) -> SaveResult:
    return rig.sink.of(SaveResult)[-1]


def test_paper_mode_values_and_budget_are_editable(build: Callable[..., LiveRig]) -> None:
    rig = started(build(paused=False))
    view = status(rig)
    assert view.live_values_editable is True
    assert view.live_budget_editable is True
    assert view.live_settings_saved is False


def test_running_live_locks_only_the_budget(build: Callable[..., LiveRig]) -> None:
    rig = started(build(paused=False, mode=Mode.LIVE))
    view = status(rig)
    assert view.live_values_editable is True
    assert view.live_budget_editable is False


def test_paused_live_unlocks_the_budget(build: Callable[..., LiveRig]) -> None:
    rig = started(build(paused=True, mode=Mode.LIVE))
    assert status(rig).live_budget_editable is True


def test_funds_are_editable_only_while_paper_is_paused(build: Callable[..., LiveRig]) -> None:
    running = started(build(paused=False))
    view = running.sink.of(SettingsView)[-1]
    assert view.funds_editable is False
    assert view.funds_floor is None
    paused = started(build(paused=True))
    view = paused.sink.of(SettingsView)[-1]
    assert view.funds_editable is True
    assert view.funds_floor is not None


def test_saving_live_settings_writes_live_keys_and_keeps_paper(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(paused=False))
    paper_before = rig.query(PAPER_KEYS)
    new = settings_with(rig, budget=Decimal(150_000))
    rig.worker.save_live_settings(new)
    rig.settle()
    assert last_result(rig).ok is True
    assert rig.sink.of(SettingsView)[-1].live.budget == Decimal(150_000)  # type: ignore[union-attr]
    trade = rig.sink.of(LiveTradeView)[-1]
    assert trade.saved is True
    assert trade.settings.live.budget == Decimal(150_000)
    assert status(rig).live_settings_saved is True
    assert rig.query("SELECT value FROM settings WHERE key = 'live_budget'") == [("150000",)]
    paper_after = rig.query(PAPER_KEYS)
    assert paper_after == paper_before


def test_a_bad_live_value_is_reported_on_its_field(build: Callable[..., LiveRig]) -> None:
    rig = started(build(paused=False))
    rig.worker.save_live_settings(settings_with(rig, budget=Decimal(-1)))
    rig.settle()
    result = last_result(rig)
    assert result.ok is False
    assert "live_budget" in result.field_errors
    assert rig.query("SELECT value FROM settings WHERE key = 'live_trade_saved'") == []


def test_running_live_refuses_a_budget_change_but_takes_other_values(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(paused=False, mode=Mode.LIVE))
    rig.worker.save_live_settings(settings_with(rig, budget=Decimal(150_000)))
    rig.settle()
    result = last_result(rig)
    assert result.ok is False
    assert "live_budget" in result.field_errors
    rig.worker.save_live_settings(settings_with(rig, daily_loss_limit=Decimal(4000)))
    rig.settle()
    assert last_result(rig).ok is True


def test_running_live_refuses_a_ratio_change(build: Callable[..., LiveRig]) -> None:
    rig = started(build(paused=False, mode=Mode.LIVE, coins=(AAA, BBB), live=TWO))
    ratios = {AAA: Decimal(60), BBB: Decimal(40)}
    rig.worker.save_live_settings(settings_with(rig, coin_ratios=ratios))
    rig.settle()
    result = last_result(rig)
    assert result.ok is False
    assert f"live_coin_ratio:{AAA}" in result.field_errors


def test_raising_the_budget_over_the_account_total_is_refused_while_paused(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(paused=True, mode=Mode.LIVE, krw=Decimal(200_000)))
    rig.worker.save_live_settings(settings_with(rig, budget=Decimal(900_000)))
    rig.settle()
    result = last_result(rig)
    assert result.ok is False
    assert "live_budget" in result.field_errors
    assert rig.query("SELECT value FROM settings WHERE key = 'live_budget'") != [("900000",)]


def test_raising_within_the_account_total_is_saved_while_paused(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(paused=True, mode=Mode.LIVE, krw=Decimal(200_000)))
    rig.worker.save_live_settings(settings_with(rig, budget=Decimal(150_000)))
    rig.settle()
    assert last_result(rig).ok is True


def test_lowering_the_budget_does_not_read_the_account(build: Callable[..., LiveRig]) -> None:
    start = LiveSettings(Decimal(200_000), {AAA: Decimal(100)}, Decimal(3000))
    rig = started(build(paused=True, mode=Mode.LIVE, live=start))
    before = len(rig.upbit_calls())
    rig.worker.save_live_settings(settings_with(rig, budget=Decimal(150_000)))
    rig.settle()
    assert last_result(rig).ok is True
    assert len(rig.upbit_calls()) == before


def test_lowering_funds_below_the_floor_is_refused_on_the_funds_field(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(paused=True))
    view = rig.sink.of(SettingsView)[-1]
    assert view.trade is not None
    assert view.funds_floor is not None
    low = replace(view.trade, paper_funds=view.funds_floor - 1)
    rig.worker.save_settings(view.coins, view.retention_days, first_setup=False, trade=low)
    rig.settle()
    result = last_result(rig)
    assert result.ok is False
    assert "paper_funds" in result.field_errors


def test_changing_funds_moves_the_paper_krw_by_the_difference(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(paused=True))
    view = rig.sink.of(SettingsView)[-1]
    assert view.trade is not None
    before = rig.query("SELECT krw FROM paper_accounts WHERE mode = 'paper'")
    more = replace(view.trade, paper_funds=view.trade.paper_funds + 100_000)
    rig.worker.save_settings(view.coins, view.retention_days, first_setup=False, trade=more)
    rig.settle()
    assert last_result(rig).ok is True
    after = rig.query("SELECT krw FROM paper_accounts WHERE mode = 'paper'")
    assert Decimal(after[0][0]) - Decimal(before[0][0]) == Decimal(100_000)


def test_restart_clears_the_paper_account_and_the_setup_mark(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(paused=False))
    rig.worker.restart_paper_setup()
    rig.settle()
    assert rig.query("SELECT COUNT(*) FROM paper_accounts") == [(0,)]
    assert rig.query("SELECT value FROM settings WHERE key = 'first_setup_level'") == []
    assert rig.sink.of(SettingsView)[-1].first_setup_done is False
    assert rig.query("SELECT kind FROM setting_events WHERE kind = 'paper_reset'") == [
        ("paper_reset",)
    ]
    assert rig.query("SELECT mode, kind FROM pauses WHERE released_utc IS NULL") == [
        ("paper", "user")
    ]


def seed_open_order(conn: Any) -> None:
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


def test_restart_stops_when_an_open_paper_order_remains(build: Callable[..., LiveRig]) -> None:
    rig = build(paused=False, seed=seed_open_order)
    rig.start()
    rig.worker._cancel_order = lambda order: None  # type: ignore[method-assign]
    rig.worker.restart_paper_setup()
    rig.settle()
    result = last_result(rig)
    assert result.target == "paper_restart"
    assert result.ok is False
    assert rig.query("SELECT COUNT(*) FROM paper_accounts") == [(1,)]
    assert rig.sink.of(SettingsView)[-1].first_setup_done is True


def test_restart_is_ignored_in_live_mode(build: Callable[..., LiveRig]) -> None:
    rig = started(build(paused=False, mode=Mode.LIVE))
    rig.worker.restart_paper_setup()
    rig.settle()
    assert rig.query("SELECT COUNT(*) FROM paper_accounts") == [(1,)]
