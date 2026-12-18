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
from coin_report_trader.core.trade import TradeMethod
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


def test_after_a_restart_the_final_setup_save_releases_the_pause_and_makes_a_new_account(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(paused=False))
    view = rig.sink.of(SettingsView)[-1]
    rig.worker.restart_paper_setup()
    rig.settle()
    assert rig.query("SELECT COUNT(*) FROM paper_accounts") == [(0,)]
    assert view.trade is not None
    rig.worker.save_settings(
        view.coins,
        view.retention_days,
        first_setup=True,
        candle_unit=view.candle_unit,
        candle_count=view.candle_count,
        ai_choices=view.ai_choices,
        trade=view.trade,
    )
    rig.settle()
    assert last_result(rig).ok is True
    assert rig.sink.of(SettingsView)[-1].first_setup_done is True
    assert rig.query("SELECT COUNT(*) FROM paper_accounts") == [(1,)]
    assert rig.query("SELECT COUNT(*) FROM pauses WHERE released_utc IS NULL") == [(0,)]


def test_the_pause_and_resume_actions_work_in_live_mode_like_the_status_strip(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(paused=False, mode=Mode.LIVE))
    rig.worker.pause()
    rig.settle()
    assert rig.query("SELECT mode, kind FROM pauses WHERE released_utc IS NULL") != []
    assert status(rig).live_budget_editable is True
    rig.worker.resume_user()
    rig.settle()
    assert rig.query("SELECT COUNT(*) FROM pauses WHERE released_utc IS NULL") == [(0,)]
    assert status(rig).live_budget_editable is False


def with_method(rig: LiveRig, method: TradeMethod) -> LiveTradeSettings:
    base = settings_with(rig)
    assert base.trade is not None
    coin = replace(base.trade.coin(AAA), method=method)
    trade = replace(base.trade, coin_settings={**base.trade.coin_settings, AAA: coin})
    return replace(base, trade=trade)


def test_running_live_refuses_a_method_change_without_enough_paper_rounds(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(paused=False, mode=Mode.LIVE))
    rig.worker.save_live_settings(with_method(rig, TradeMethod.MEAN_REVERSION))
    rig.settle()
    result = last_result(rig)
    assert result.ok is False
    assert f"live_coin_ratio:{AAA}" in result.field_errors
    assert "모의 회차" in result.field_errors[f"live_coin_ratio:{AAA}"]


def test_a_method_change_is_saved_when_live_is_paused(build: Callable[..., LiveRig]) -> None:
    rig = started(build(paused=True, mode=Mode.LIVE))
    rig.worker.save_live_settings(with_method(rig, TradeMethod.MEAN_REVERSION))
    rig.settle()
    assert last_result(rig).ok is True


def test_the_running_live_engine_reads_the_saved_live_values(build: Callable[..., LiveRig]) -> None:
    rig = started(build(paused=True, mode=Mode.LIVE))
    saved = with_method(rig, TradeMethod.MEAN_REVERSION)
    assert saved.trade is not None
    stop = saved.trade.coin(AAA).stop_ratio + 1
    coin = replace(saved.trade.coin(AAA), stop_ratio=stop)
    trade = replace(saved.trade, coin_settings={**saved.trade.coin_settings, AAA: coin})
    rig.worker.save_live_settings(replace(saved, trade=trade))
    rig.settle()
    assert last_result(rig).ok is True
    run = rig.worker._trade()
    assert run is not None
    assert run.coin(AAA).stop_ratio == stop
    assert run.coin(AAA).method is TradeMethod.MEAN_REVERSION
    paper = rig.sink.of(SettingsView)[-1].trade
    assert paper is not None
    assert paper.coin(AAA).stop_ratio != stop


def test_paper_mode_keeps_reading_the_paper_values(build: Callable[..., LiveRig]) -> None:
    rig = started(build(paused=False))
    saved = with_method(rig, TradeMethod.MEAN_REVERSION)
    rig.worker.save_live_settings(saved)
    rig.settle()
    run = rig.worker._trade()
    paper = rig.sink.of(SettingsView)[-1].trade
    assert run is not None
    assert paper is not None
    assert run.coin(AAA).method is paper.coin(AAA).method


def test_the_day_pnl_window_starts_after_the_last_paper_reset(
    build: Callable[..., LiveRig], monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, datetime

    from coin_report_trader.app import trade_round

    rig = started(build(paused=False))
    seen: list[datetime] = []

    def fake_pnl(conn: object, mode: Mode, *, start: datetime, end: datetime) -> Decimal:
        seen.append(start)
        return Decimal(0)

    monkeypatch.setattr(trade_round.trade_store, "realized_pnl_between", fake_pnl)
    day_start = datetime(2026, 1, 5, tzinfo=UTC)
    day_end = datetime(2026, 1, 6, tzinfo=UTC)
    reset = datetime(2026, 1, 5, 6, tzinfo=UTC)
    monkeypatch.setattr(rig.worker, "_last_paper_reset", lambda: reset)
    rig.worker._day_pnl(Mode.PAPER, day_start, day_end)
    rig.worker._day_pnl(Mode.LIVE, day_start, day_end)
    assert seen[0] > reset
    assert seen[1] == day_start  # 실거래는 모의 다시 시작의 영향이 없다
    monkeypatch.setattr(rig.worker, "_last_paper_reset", lambda: datetime(2026, 1, 4, tzinfo=UTC))
    rig.worker._day_pnl(Mode.PAPER, day_start, day_end)
    assert seen[2] == day_start  # 앞날의 다시 시작은 오늘 창을 줄이지 않는다
