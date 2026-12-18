"""모의매매 설정 명세 3.10의 1~5(거래 쪽)의 시험: `paper_reset`, 실거래 값 고치기의 N회 검사,
다시 시작에서의 모의 정지, 하루 실현 손익과 모의 성적이 마지막 `paper_reset` 뒤만 세는 것, 가상 자금
변경의 경계 검사, 실거래의 `TradeSettings`로 도는 받지 않는 값의 검사. 값은 모두 만든 숫자다.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import MappingProxyType

import pytest

from coin_report_trader.core.alerts import Mode
from coin_report_trader.core.exchange import LiveSettings, LiveTradeSettings
from coin_report_trader.core.trade import (
    CoinTradeSettings,
    FillRecord,
    OrderKind,
    OrderReason,
    OrderRecord,
    OrderSide,
    OrderState,
    PauseStopLoss,
    TradeMethod,
    TradeSettings,
)
from coin_report_trader.trading.live import (
    PAPER_RESET_KIND,
    RESET_KINDS,
    RoundReport,
    SettingEvent,
    count_paper_rounds,
    last_paper_reset,
    live_edit_blocks,
    live_trade_ok,
    paper_round_counts,
    pause_paper_for_live,
)
from coin_report_trader.trading.orders import check_trade_settings, min_budget
from coin_report_trader.trading.paper import (
    FundsError,
    FundsErrorKind,
    PaperFundsChange,
    compute_performance,
    funds_floor,
    new_account,
    paper_funds_change,
)
from coin_report_trader.trading.risk import PauseState, day_realized_pnl, fills_since_reset

A, B, C = "KRW-AAA", "KRW-BBB", "KRW-CCC"
D = Decimal
TREND = TradeMethod.TREND
MR = TradeMethod.MEAN_REVERSION
T0 = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)


def hours(n: float) -> datetime:
    return T0 + timedelta(hours=n)


def report(market: str, at: float, method: TradeMethod = TREND) -> RoundReport:
    return RoundReport(market, Mode.PAPER, True, method, hours(at))


# --- paper_reset과 센 모의 회차(3.10의 1) -----------------------------------------------------


def test_paper_reset_is_a_reset_kind() -> None:
    assert PAPER_RESET_KIND == "paper_reset"
    assert PAPER_RESET_KIND in RESET_KINDS


def test_a_paper_reset_restarts_the_count_of_every_coin_from_zero() -> None:
    reports = [report(A, 1), report(A, 2), report(B, 1), report(A, 5), report(B, 5)]
    events = [SettingEvent("paper_reset", None, hours(3))]
    assert count_paper_rounds(A, TREND, reports, events) == 1  # 3시 뒤의 것만
    assert count_paper_rounds(B, TREND, reports, events) == 1
    assert count_paper_rounds(A, TREND, reports, []) == 3


def test_a_paper_reset_on_an_earlier_day_does_not_hide_the_later_reports() -> None:
    reports = [report(A, 1), report(A, 10)]
    events = [SettingEvent("paper_reset", None, hours(5))]
    assert count_paper_rounds(A, TREND, reports, events) == 1


def test_setting_events_of_the_live_mode_never_restart_the_count() -> None:
    reports = [report(A, 1), report(A, 2)]
    live_changes = [
        SettingEvent(kind, None, hours(3), Mode.LIVE)
        for kind in ("paper_reset", "n_changed", "method_changed", "coin_added")
    ]
    assert count_paper_rounds(A, TREND, reports, live_changes) == 2
    # 같은 종류도 모의매매 줄이면 다시 센다
    paper = [SettingEvent("n_changed", None, hours(3), Mode.PAPER)]
    assert count_paper_rounds(A, TREND, reports, paper) == 0


def test_last_paper_reset_is_the_latest_paper_row_only() -> None:
    events = [
        SettingEvent("paper_reset", None, hours(2)),
        SettingEvent("n_changed", None, hours(9)),
        SettingEvent("paper_reset", None, hours(6)),
        SettingEvent("paper_reset", None, hours(20), Mode.LIVE),
    ]
    assert last_paper_reset(events) == hours(6)
    assert last_paper_reset([SettingEvent("n_changed", None, hours(1))]) is None
    assert last_paper_reset([]) is None


def test_counts_use_the_live_trade_settings_method_of_each_coin() -> None:
    live = trade(coins={A: coin(method=MR), B: coin(method=TREND)})
    reports = [report(A, 1, TREND), report(A, 2, MR), report(B, 1, TREND), report(B, 2, MR)]
    # 실거래의 매매 방식으로 센 모의 회차: A는 평균회귀 1회, B는 추세추종 1회
    assert paper_round_counts((A, B), live, reports, []) == {A: 1, B: 1}


# --- 실거래 값 고치기의 N회 검사(3.10의 1. 3.8) ---------------------------------------------


def coin(**changes: object) -> CoinTradeSettings:
    base = CoinTradeSettings(
        first_ratio=D(20), mr_first_ratio=D(30), add_ratio=D(15), tolerance=D(0),
        stop_ratio=D(5), order_interval_s=60, method=TREND, mr_sell_unknown_fee=False,
        mr_tolerable_loss=D(5), candle_count=200, ai=MappingProxyType({}),
    )  # fmt: skip
    return replace(base, **changes)


def trade(coins: dict[str, CoinTradeSettings] | None = None, **changes: object) -> TradeSettings:
    base = TradeSettings(
        budget=D(100_000), coin_ratios={A: D(50), B: D(50)}, first_ratio=D(20),
        mr_first_ratio=D(30), add_ratio=D(15), tolerance=D(0), stop_ratio=D(5),
        daily_loss_limit=D(3000), order_interval_s=60, method=TREND,
        pause_stop_loss=PauseStopLoss.KEEP, mr_sell_unknown_fee=False, mr_tolerable_loss=D(5),
        paper_funds=D(100_000), backup_days=7, coin_settings=MappingProxyType(dict(coins or {})),
    )  # fmt: skip
    return replace(base, **changes)


def live_settings(
    coins: tuple[str, ...] = (A, B), tr: TradeSettings | None = None
) -> LiveTradeSettings:
    tr = tr or trade()
    live = LiveSettings(
        budget=D(100_000), coin_ratios={m: D(100) / len(coins) for m in coins},
        daily_loss_limit=D(3000),
    )  # fmt: skip
    return LiveTradeSettings(coins, None, tr, live)


def test_edit_blocks_are_empty_unless_live_is_running() -> None:
    old = live_settings((A,))
    new = live_settings((A, B))
    assert live_edit_blocks(old, new, {}, 30, running=False) == ()


def test_a_new_coin_below_n_blocks_a_running_live_edit() -> None:
    old = live_settings((A,))
    new = live_settings((A, B))
    assert live_edit_blocks(old, new, {A: 30, B: 29}, 30, running=True) == (B,)
    assert live_edit_blocks(old, new, {A: 30, B: 30}, 30, running=True) == ()
    assert live_edit_blocks(old, new, {A: 0}, 30, running=True) == (B,)  # 센 수가 없으면 0


def test_a_coin_whose_method_changed_is_checked_but_unchanged_coins_are_not() -> None:
    old = live_settings((A, B), trade(coins={A: coin(method=TREND), B: coin(method=TREND)}))
    new = live_settings((A, B), trade(coins={A: coin(method=MR), B: coin(method=TREND)}))
    # A는 방식이 바뀌었으므로 센 수를 본다. B는 바뀌지 않았으니 센 수가 모자라도 보지 않는다
    assert live_edit_blocks(old, new, {A: 5, B: 0}, 30, running=True) == (A,)
    assert live_edit_blocks(old, new, {A: 30, B: 0}, 30, running=True) == ()


def test_removed_coins_and_value_only_edits_are_not_blocked() -> None:
    old = live_settings((A, B))
    assert live_edit_blocks(old, live_settings((A,)), {}, 30, running=True) == ()
    changed = live_settings((A, B), trade(stop_ratio=D(7)))
    assert live_edit_blocks(old, changed, {}, 30, running=True) == ()


def test_without_a_saved_live_setting_every_coin_is_new() -> None:
    new = live_settings((A, B))
    assert live_edit_blocks(None, new, {A: 30, B: 1}, 30, running=True) == (B,)


def test_n_must_be_positive_for_edit_blocks() -> None:
    with pytest.raises(ValueError, match="N"):
        live_edit_blocks(None, live_settings(), {}, 0, running=True)


# --- 실거래의 TradeSettings로도 도는 받지 않는 값의 검사(3.10의 5) ----------------------------


def test_the_checks_run_on_the_live_trade_settings_with_its_own_coin_values() -> None:
    good = live_settings((A, B))
    assert live_trade_ok(good, D(5000))
    # 실거래의 한 코인의 손절 비율이 범위 밖이면 걸린다(모의매매의 값과 따로다)
    bad = live_settings((A, B), trade(coins={A: coin(stop_ratio=D(100))}))
    assert not live_trade_ok(bad, D(5000))
    assert "stop_ratio" in check_trade_settings(bad.apply(), bad.coins, D(5000))
    # 비어 있는 설정은 통과하지 않는다
    assert not live_trade_ok(LiveTradeSettings((A,), None, trade(), LiveSettings()), D(5000))
    assert not live_trade_ok(LiveTradeSettings((A,), None, None, LiveSettings()), D(5000))


def test_min_budget_runs_on_the_live_trade_settings() -> None:
    live = live_settings((A,), trade(first_ratio=D(25), add_ratio=D(20)))
    assert min_budget((A,), {A: D(100)}, live.apply(), D(5000)) == D(27_500)
    stricter = live_settings((A,), trade(coins={A: coin(first_ratio=D(25), add_ratio=D(10))}))
    assert min_budget((A,), {A: D(100)}, stricter.apply(), D(5000)) == D(55_000)


# --- 다시 시작에서의 모의 정지(3.10의 2) --------------------------------------------------------


def order(order_id: int, state: OrderState = OrderState.OPEN, mode: Mode = Mode.PAPER):
    return OrderRecord(
        order_id=order_id, uid=f"u-{order_id}", mode=mode, round_id=1, market=A,
        side=OrderSide.BUY, kind=OrderKind.LIMIT, reason=OrderReason.JUDGMENT, price=D(990),
        qty=D(1), state=state, created_utc=T0, closed_utc=None, error_name=None,
    )  # fmt: skip


def test_a_restart_cancels_the_orders_left_open_even_if_already_user_paused() -> None:
    seen: list[int] = []

    def cancel(item: OrderRecord) -> bool:
        seen.append(item.order_id)
        return True

    paused = PauseState(user=True)
    kept_orders = (order(1), order(2, mode=Mode.LIVE), order(3, OrderState.FILLED))
    result = pause_paper_for_live(paused, kept_orders, cancel, cancel_when_paused=True)
    assert seen == [1]  # 취소를 확인하지 못해 남은 모의 주문만
    assert (result.pause, result.newly_paused, result.canceled, result.kept) == (
        paused, False, (1,), (),
    )  # fmt: skip
    assert result.uncanceled is False
    # 켜기 때의 기본은 이미 멈춘 상태를 건드리지 않는다
    seen.clear()
    result = pause_paper_for_live(paused, kept_orders, cancel)
    assert seen == []
    assert result.canceled == ()


def test_a_restart_reports_orders_that_could_not_be_confirmed_canceled() -> None:
    result = pause_paper_for_live(
        PauseState(), (order(1), order(2)), lambda item: item.order_id == 1
    )
    assert (result.canceled, result.kept) == ((1,), (2,))
    assert result.uncanceled is True  # 다시 시작하지 않고 취소하지 못했다는 글을 보인다
    assert result.pause == PauseState(user=True)
    nothing = pause_paper_for_live(PauseState(), (), lambda item: True)
    assert nothing.uncanceled is False


# --- 하루 실현 손익과 모의 성적은 마지막 paper_reset 뒤만(3.10의 3) ------------------------------


def fill(
    fill_id: int, pnl: str, at: datetime, *, mode: Mode = Mode.PAPER, market: str = A
) -> FillRecord:
    return FillRecord(
        fill_id, fill_id, mode, market, OrderSide.SELL, D(1000), D(1), D(0), D(pnl), at
    )


DAY_START, DAY_END = T0, T0 + timedelta(days=1)


def test_fills_since_reset_keeps_only_later_fills() -> None:
    fills = (fill(1, "-100", hours(1)), fill(2, "-100", hours(3)), fill(3, "-100", hours(5)))
    assert [f.fill_id for f in fills_since_reset(fills, hours(3))] == [3]
    assert [f.fill_id for f in fills_since_reset(fills, None)] == [1, 2, 3]


def test_day_realized_pnl_ignores_the_fills_before_the_reset_of_the_same_day() -> None:
    fills = (
        fill(1, "-2000", hours(1)),
        fill(2, "-500", hours(5)),
        fill(3, "-9000", hours(30)),  # 다음 날
        fill(4, "-777", hours(6), mode=Mode.LIVE),
        fill(5, "-1", DAY_END),  # 끝은 그날이 아니다(미만)
        fill(6, "-3", DAY_START),  # 처음은 그날이다(이상)
    )
    kwargs = {"start": DAY_START, "end": DAY_END}
    assert day_realized_pnl(fills, Mode.PAPER, **kwargs) == D(-2503)
    assert day_realized_pnl(fills, Mode.PAPER, reset_at=hours(3), **kwargs) == D(-500)
    # 실거래의 하루 손익은 모의 다시 시작의 영향을 받지 않는다
    assert day_realized_pnl(fills, Mode.LIVE, reset_at=hours(9), **kwargs) == D(-777)


def test_the_daily_loss_limit_is_not_reached_by_fills_before_the_reset() -> None:
    settings = trade(daily_loss_limit=D(3000))
    fills = (fill(1, "-3100", hours(1)),)
    before = day_realized_pnl(fills, Mode.PAPER, start=DAY_START, end=DAY_END)
    after = day_realized_pnl(fills, Mode.PAPER, start=DAY_START, end=DAY_END, reset_at=hours(2))
    assert before <= -settings.daily_loss_limit  # 다시 시작 전에는 한도에 닿았다
    assert after == 0  # 다시 시작 뒤에는 새 한도에 섞이지 않는다


def test_the_performance_counts_only_the_fills_after_the_reset() -> None:
    fills = [fill(1, "-2000", hours(1)), fill(2, "300", hours(5)), fill(3, "200", hours(6))]
    account = new_account(D(100_000))

    def rows(reset_at):
        return compute_performance(
            (A,), judgments={}, fills=fills, account=account, prices={A: D(1000)},
            funds=D(100_000), reset_at=reset_at,
        )  # fmt: skip

    whole = rows(None)
    cut = rows(hours(3))
    assert [(r.realized_pnl, r.sells, r.wins) for r in whole] == [
        (D(-1500), 3, 2),
        (D(-1500), 3, 2),
    ]
    assert [(r.realized_pnl, r.sells, r.wins) for r in cut] == [(D(500), 2, 2), (D(500), 2, 2)]


# --- 가상 자금 변경의 경계 검사(3.10의 4. 3.5) ---------------------------------------------------


def test_raising_the_funds_adds_the_difference_to_the_virtual_krw() -> None:
    result = paper_funds_change(D(1_000_000), D(1_500_000), D(700_000), D(0))
    assert result == PaperFundsChange(D(500_000), D(1_200_000))


def test_lowering_the_funds_is_allowed_while_the_available_krw_stays_non_negative() -> None:
    # 가상 원화 300,000에 묶인 100,000: 쓸 수 있는 원화 200,000. 200,000까지 줄일 수 있다
    old, krw, locked = D(1_000_000), D(300_000), D(100_000)
    assert funds_floor(old, krw, locked) == D(800_000)
    assert paper_funds_change(old, D(800_000), krw, locked) == PaperFundsChange(
        D(-200_000), D(100_000)
    )
    result = paper_funds_change(old, D(799_999), krw, locked)
    assert result == FundsError(FundsErrorKind.TOO_LOW, D(800_000))


def test_the_floor_is_never_below_the_range_and_rounds_up() -> None:
    assert funds_floor(D(150_000), D(1_000_000), D(0)) == D(100_000)  # 범위의 아래 끝
    assert funds_floor(D(1_000_000), D("300000.4"), D(0)) == D(700_000)  # 699,999.6을 올림


@pytest.mark.parametrize("new", [D(99_999), D(100_000_001), D("150000.5"), D(-1), D(0)])
def test_a_value_out_of_range_or_not_an_integer_is_a_range_error(new: Decimal) -> None:
    assert paper_funds_change(D(1_000_000), new, D(1_000_000), D(0)) == FundsError(
        FundsErrorKind.OUT_OF_RANGE
    )


def test_the_range_ends_are_accepted_and_the_range_error_comes_first() -> None:
    low = paper_funds_change(D(150_000), D(100_000), D(150_000), D(0))
    assert isinstance(low, PaperFundsChange)
    assert isinstance(
        paper_funds_change(D(50_000_000), D(100_000_000), D(0), D(0)), PaperFundsChange
    )
    # 경계에도 걸리고 범위 밖이면 범위 오류가 먼저다
    assert paper_funds_change(D(1_000_000), D(50_000), D(0), D(0)) == FundsError(
        FundsErrorKind.OUT_OF_RANGE
    )
    assert not isinstance(paper_funds_change(D(150_000), D(100_000), D(0), D(0)), PaperFundsChange)
