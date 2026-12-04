"""코인마다 값을 쓰는 매매 코드와 최소 예산(처음 설정 명세 3.4.1, 3.5.2, 3.5.3, 4절의 9번)의 시험.

- `min_budget`: 3.5.2의 예(코인 셋 82,509원, 하나 27,500원, 둘 55,000원)와 코인마다 값.
- `decide`, `check_buy`, 손절, `check_trade_settings`가 `settings.coin(market)`의 값을 읽는다.
- 위험 관리 규칙(손절, 하루 손실 한도, 주문 간격, 최소 주문 금액, 예산)이 코인마다 값에서도
  전과 같이 걸린다. 코인마다 값이 없으면 전체 하나의 값과 같은 동작이다(읽기 폴백).
값은 모두 만든 숫자다.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import MappingProxyType

from coin_report_trader.core.ai import Direction, ReportState
from coin_report_trader.core.alerts import Mode
from coin_report_trader.core.exchange import ExchangeAccount, LiveSettings
from coin_report_trader.core.trade import (
    CoinTradeSettings,
    NoOrderReason,
    OrderKind,
    OrderPlan,
    OrderReason,
    OrderRules,
    OrderSide,
    PaperAccount,
    PauseStopLoss,
    TradeMethod,
    TradeSettings,
)
from coin_report_trader.core.views import ReportView
from coin_report_trader.trading.live import (
    RoundReport,
    paper_round_counts,
    with_default_live_budget,
)
from coin_report_trader.trading.orders import (
    BuyContext,
    buy_qty,
    check_buy,
    check_trade_settings,
    decide,
    min_budget,
)
from coin_report_trader.trading.paper import make_holding
from coin_report_trader.trading.risk import StopCheck, stop_loss_check, stop_loss_plan

A = "KRW-AAA"
B = "KRW-BBB"
C = "KRW-CCC"
D = Decimal
TREND = TradeMethod.TREND
MR = TradeMethod.MEAN_REVERSION
MIN = D(5000)
NOW = datetime(2026, 1, 5, 3, 20, tzinfo=UTC)
RULES = OrderRules(tick_size=D(1), min_order=MIN)


def coin(**changes: object) -> CoinTradeSettings:
    base = CoinTradeSettings(
        first_ratio=D(20),
        mr_first_ratio=D(30),
        add_ratio=D(15),
        tolerance=D(0),
        stop_ratio=D(5),
        order_interval_s=60,
        method=TREND,
        mr_sell_unknown_fee=False,
        mr_tolerable_loss=D(5),
        candle_count=200,
        ai=MappingProxyType({}),
    )
    return replace(base, **changes)


def trade(coins: dict[str, CoinTradeSettings] | None = None, **changes: object) -> TradeSettings:
    """전체 하나의 값은 `coin()`의 기본값과 같다(읽기 폴백이 같은 값을 주도록)."""
    base = TradeSettings(
        budget=D(100_000),
        coin_ratios={A: D(50), B: D(50)},
        first_ratio=D(20),
        mr_first_ratio=D(30),
        add_ratio=D(15),
        tolerance=D(0),
        stop_ratio=D(5),
        daily_loss_limit=D(3000),
        order_interval_s=60,
        method=TREND,
        pause_stop_loss=PauseStopLoss.KEEP,
        mr_sell_unknown_fee=False,
        mr_tolerable_loss=D(5),
        paper_funds=D(100_000),
        backup_days=7,
        coin_settings=MappingProxyType(dict(coins or {})),
    )
    return replace(base, **changes)


def report(market: str, *, buy="990", sell="1010", predicted="1005") -> ReportView:
    return ReportView(
        report_id=1,
        market=market,
        round_number=4,
        close_utc=datetime(2026, 1, 5, 3, 0, tzinfo=UTC),
        state=ReportState.OK,
        failure=None,
        base_price=D(1000),
        search_judgment=None,
        candle_judgment=None,
        direction=Direction.UP,
        predicted_price=D(predicted),
        predicted_reason=None,
        buy_price=D(buy),
        sell_price=D(sell),
        result_text=None,
        last_result=None,
        compared=(),
        checklist=(),
        evidence=(),
        sources=(),
        tokens=None,
        elapsed_report_seconds=None,
    )


def held(market: str, qty: str = "20", avg: str = "1000"):
    return make_holding(market, D(qty), D(0), D(qty) * D(avg), D(qty))


def run(settings: TradeSettings, market: str, direction: Direction, holding=None, **kw):
    method = settings.coin(market).method
    return decide(
        method,
        direction,
        holding,
        D(kw.pop("price", "1000")),
        kw.pop("rep", report(market)),
        settings,
        kw.pop("fee", D("0.0005")),
        RULES,
    )


# --- min_budget(3.5.2) -------------------------------------------------------------------------


def budget_for(ratios: dict[str, str], settings: TradeSettings | None = None) -> Decimal:
    settings = settings or trade(first_ratio=D(25), add_ratio=D(20))
    return min_budget(tuple(ratios), {m: D(r) for m, r in ratios.items()}, settings, MIN)


def test_min_budget_example_with_three_coins() -> None:
    # 투자 비율 33.34·33.33·33.33, 첫 매수 25%, 추가 20%, 손절 5%, 최소 주문 금액 5,000원이면
    # 하한은 약 5,789.47원이고 33.33% 코인의 첫 매수 항은 약 69,481원, 추가 항은 약 82,509원이다.
    assert budget_for({A: "33.34", B: "33.33", C: "33.33"}) == D(82_509)


def test_min_budget_example_with_one_and_two_coins() -> None:
    assert budget_for({A: "100"}) == D(27_500)
    assert budget_for({A: "50", B: "50"}) == D(55_000)


def test_min_budget_is_the_budget_that_passes_the_check_and_one_won_less_fails() -> None:
    ratios = {A: D("33.34"), B: D("33.33"), C: D("33.33")}
    base = trade(coin_ratios=ratios, first_ratio=D(25), add_ratio=D(20))
    need = min_budget(tuple(ratios), ratios, base, MIN)
    assert check_trade_settings(replace(base, budget=need), tuple(ratios), MIN) == {}
    assert check_trade_settings(replace(base, budget=need - 1), tuple(ratios), MIN) != {}


def test_min_budget_rounds_up_to_a_whole_won() -> None:
    # 추가 항: 5,500 ÷ (0.3333 × 0.2) = 82,508.25…
    assert budget_for({A: "33.33"}) == D(82_509)


def test_min_budget_uses_the_values_of_each_coin() -> None:
    # B만 추가 비율이 10%다: B의 추가 항 5,500 ÷ (0.5 × 0.1) = 110,000이 A의 55,000보다 크다.
    settings = trade(
        {A: coin(first_ratio=D(25), add_ratio=D(20)), B: coin(first_ratio=D(25), add_ratio=D(10))}
    )
    assert budget_for({A: "50", B: "50"}, settings) == D(110_000)
    # 손절 비율이 큰 코인의 하한이 크다: 첫 매수 항 = 5,000 ÷ 0.5 × 1.1 ÷ (0.5 × 0.25) = 88,000.
    settings = trade(
        {A: coin(first_ratio=D(25), add_ratio=D(20)), B: coin(stop_ratio=D(50), first_ratio=D(25))}
    )
    assert budget_for({A: "50", B: "50"}, settings) == D(88_000)


def test_min_budget_uses_the_first_ratio_of_the_coins_method() -> None:
    # 평균회귀 코인은 mr_first_ratio(10%)로 셈한다: 첫 매수 항 = 5,789.47 ÷ (0.5 × 0.1) = 115,790.
    settings = trade(
        {
            A: coin(method=TREND, first_ratio=D(25), add_ratio=D(20)),
            B: coin(method=MR, first_ratio=D(25), mr_first_ratio=D(10), add_ratio=D(20)),
        }
    )
    assert budget_for({A: "50", B: "50"}, settings) == D(115_790)


def test_min_budget_edges() -> None:
    assert min_budget((), {}, trade(), MIN) == D(0)
    # 투자 비율이 없는 코인과 0인 코인은 건너뛴다.
    assert budget_for({A: "100"}) == budget_for({A: "100"})
    assert min_budget((A, B), {A: D(100)}, trade(add_ratio=D(20), first_ratio=D(25)), MIN) == D(
        27_500
    )
    assert min_budget((A,), {A: D(0)}, trade(), MIN) == D(0)
    # 쓸 수 없는 손절 비율의 첫 매수 항은 건너뛰고 추가 항만 본다.
    bad_stop = trade({A: coin(stop_ratio=D(100), first_ratio=D(25), add_ratio=D(20))})
    assert min_budget((A,), {A: D(100)}, bad_stop, MIN) == D(27_500)


def test_min_budget_scales_with_the_min_order() -> None:
    assert min_budget((A,), {A: D(100)}, trade(first_ratio=D(25), add_ratio=D(20)), D(10_000)) == D(
        55_000
    )


# --- decide: 코인마다 첫 매수 비율, 추가 비율, 허용 범위 ------------------------------------------


def two_coins() -> TradeSettings:
    return trade(
        {
            A: coin(first_ratio=D(20), add_ratio=D(15), tolerance=D(0)),
            B: coin(first_ratio=D(30), add_ratio=D(12), tolerance=D(1)),
        }
    )


def test_first_buy_uses_the_ratio_and_tolerance_of_that_coin() -> None:
    settings = two_coins()
    plan_a = run(settings, A, Direction.UP).plan
    plan_b = run(settings, B, Direction.UP).plan
    assert plan_a is not None
    assert plan_b is not None
    # 코인 예산 50,000. A는 20%(10,000)를 990에, B는 30%(15,000)를 허용 범위 1%로 넓힌 999에 건다.
    assert (plan_a.price, plan_a.qty) == (D(990), buy_qty(D(10_000), D(990)))
    assert (plan_b.price, plan_b.qty) == (D(999), buy_qty(D(15_000), D(999)))


def test_add_buy_uses_the_add_ratio_of_that_coin() -> None:
    settings = two_coins()
    # 평균 매수가 900, 현재가 1,000이라 추가 매수 조건을 지난다.
    plan_a = run(settings, A, Direction.UP, held(A, "20", "900")).plan
    plan_b = run(settings, B, Direction.UP, held(B, "20", "900")).plan
    assert plan_a is not None
    assert plan_b is not None
    assert plan_a.qty == buy_qty(D(7_500), plan_a.price)  # 50,000 × 15%
    assert plan_b.qty == buy_qty(D(6_000), plan_b.price)  # 50,000 × 12%


def test_mean_reversion_add_buy_uses_the_add_ratio_of_that_coin() -> None:
    # 평균회귀: 보유 중 '내릴 것'이면 예측 가격에 추가 매수(손실 중이어도). 코인 예산 50,000.
    settings = trade({A: coin(method=MR, add_ratio=D(15)), B: coin(method=MR, add_ratio=D(12))})
    plan_a = run(settings, A, Direction.DOWN, held(A, "20", "1100")).plan
    plan_b = run(settings, B, Direction.DOWN, held(B, "20", "1100")).plan
    assert plan_a is not None
    assert plan_b is not None
    assert plan_a.qty == buy_qty(D(7_500), D(1005))
    assert plan_b.qty == buy_qty(D(6_000), D(1005))


def test_a_coin_uses_the_first_ratio_of_its_own_method() -> None:
    settings = trade(
        {
            A: coin(method=TREND, first_ratio=D(20), mr_first_ratio=D(40)),
            B: coin(method=MR, first_ratio=D(20), mr_first_ratio=D(40)),
        }
    )
    plan_a = run(settings, A, Direction.UP).plan  # 추세추종: 오를 것이면 buy_price에 첫 매수
    plan_b = run(settings, B, Direction.DOWN).plan  # 평균회귀: 내릴 것이면 예측 가격에 첫 매수
    assert plan_a is not None
    assert plan_b is not None
    assert plan_a.qty == buy_qty(D(10_000), D(990))
    assert plan_b.qty == buy_qty(D(20_000), D(1005))


def test_mean_reversion_sell_uses_the_sell_values_of_that_coin() -> None:
    # 수수료를 모를 때: '팔지'를 고른 코인만 판다(감내할 손해 안이면).
    settings = trade(
        {
            A: coin(method=MR, mr_sell_unknown_fee=False),
            B: coin(method=MR, mr_sell_unknown_fee=True, mr_tolerable_loss=D(5)),
        }
    )
    rep_a = report(A, predicted="990")
    rep_b = report(B, predicted="990")
    a = run(settings, A, Direction.UP, held(A), rep=rep_a, fee=None)
    b = run(settings, B, Direction.UP, held(B), rep=rep_b, fee=None)
    assert a.reason is NoOrderReason.FEE_UNKNOWN
    assert b.plan is not None
    assert b.plan.side is OrderSide.SELL
    # 감내할 손해가 0.5%면 평균 매수가 1,000의 99.5%(995)보다 낮은 990에는 팔지 않는다.
    strict = trade({B: coin(method=MR, mr_sell_unknown_fee=True, mr_tolerable_loss=D("0.5"))})
    again = run(strict, B, Direction.UP, held(B), rep=rep_b, fee=None)
    assert again.reason is NoOrderReason.NOT_OVER_AVG_AND_FEE


def test_sell_widening_uses_the_tolerance_of_that_coin() -> None:
    settings = trade({A: coin(tolerance=D(0)), B: coin(tolerance=D(2))})
    plan_a = run(settings, A, Direction.DOWN, held(A)).plan
    plan_b = run(settings, B, Direction.DOWN, held(B)).plan
    assert plan_a is not None
    assert plan_b is not None
    # 매도는 P × (1 − t ÷ 100)을 호가 단위로 올린다: A는 1,010, B는 1,010 × 0.98 = 989.8 → 990.
    assert plan_a.price == D(1010)
    assert plan_b.price == D(990)


def test_without_coin_values_the_whole_values_apply_the_same_as_before() -> None:
    plain = trade()
    same = trade({A: coin(), B: coin()})
    for market in (A, B):
        assert run(plain, market, Direction.UP) == run(same, market, Direction.UP)
        assert run(plain, market, Direction.UP, held(market, "20", "900")) == run(
            same, market, Direction.UP, held(market, "20", "900")
        )
        assert run(plain, market, Direction.DOWN, held(market)) == run(
            same, market, Direction.DOWN, held(market)
        )


# --- 위험 관리 규칙이 코인마다 값에서도 그대로 걸린다 ------------------------------------------


def test_min_order_still_blocks_a_small_first_buy_of_a_coin() -> None:
    # B의 첫 매수 비율 5%: 50,000 × 5% = 2,500원 < 최소 주문 금액 5,000원. A는 지난다.
    settings = trade({A: coin(first_ratio=D(20)), B: coin(first_ratio=D(5))})
    assert run(settings, A, Direction.UP).plan is not None
    assert run(settings, B, Direction.UP).reason is NoOrderReason.BELOW_MIN_ORDER


def test_price_guard_still_applies_with_a_wide_tolerance_of_a_coin() -> None:
    settings = trade({A: coin(tolerance=D(2))})
    far = report(A, buy="1100")
    assert run(settings, A, Direction.UP, rep=far).reason is NoOrderReason.PRICE_GUARD


def plan_for(market: str, amount: str = "10000") -> OrderPlan:
    qty = D(amount) / D(1000)
    return OrderPlan(
        market, OrderSide.BUY, OrderKind.LIMIT, OrderReason.JUDGMENT, D(1000), qty, D(amount)
    )


def ctx(**changes: object) -> BuyContext:
    base = BuyContext(
        account=PaperAccount(krw=D(100_000), locked_krw=D(0), holdings=()),
        open_orders=(),
        day_realized_pnl=D(0),
        caution=False,
        settings_check_failed=False,
        last_order_utc=None,
        unconfirmed=False,
    )
    return replace(base, **changes)


def test_order_interval_is_that_of_the_coin() -> None:
    settings = trade({A: coin(order_interval_s=60), B: coin(order_interval_s=600)})
    last = NOW - timedelta(seconds=120)
    assert check_buy(plan_for(A), ctx(last_order_utc=last), settings, RULES, NOW) is None
    assert (
        check_buy(plan_for(B), ctx(last_order_utc=last), settings, RULES, NOW)
        is NoOrderReason.ORDER_INTERVAL
    )
    # 간격이 지나면 걸리지 않는다.
    later = NOW - timedelta(seconds=601)
    assert check_buy(plan_for(B), ctx(last_order_utc=later), settings, RULES, NOW) is None


def test_daily_loss_limit_is_one_for_all_coins_and_still_applies() -> None:
    settings = trade({A: coin(order_interval_s=1), B: coin(order_interval_s=3600)})
    hit = ctx(day_realized_pnl=D(-3000))
    for market in (A, B):
        assert (
            check_buy(plan_for(market), hit, settings, RULES, NOW) is NoOrderReason.DAILY_LOSS_LIMIT
        )
    assert check_buy(plan_for(A), ctx(day_realized_pnl=D(-2999)), settings, RULES, NOW) is None


def test_budget_rules_still_apply_with_coin_values() -> None:
    settings = trade({A: coin(), B: coin()})
    # 코인 예산 50,000을 넘는다.
    assert check_buy(plan_for(A, "50001"), ctx(), settings, RULES, NOW) is NoOrderReason.COIN_BUDGET
    # 한 번에 사는 금액이 예산 안이어도 가상 원화가 모자라면 막힌다.
    poor = ctx(account=PaperAccount(krw=D(1000), locked_krw=D(0), holdings=()))
    assert check_buy(plan_for(A), poor, settings, RULES, NOW) is NoOrderReason.NO_KRW
    assert check_buy(plan_for(A), ctx(settings_check_failed=True), settings, RULES, NOW) is (
        NoOrderReason.SETTINGS_CHECK
    )


def test_stop_loss_uses_the_stop_ratio_of_that_coin() -> None:
    settings = trade({A: coin(stop_ratio=D(5)), B: coin(stop_ratio=D(10))})
    # 평균 매수가 1,000: A의 손절선은 950, B는 900이다.
    assert stop_loss_check(held(A), D(940), settings) is StopCheck.REACHED
    assert stop_loss_check(held(B), D(940), settings) is StopCheck.ABOVE
    assert stop_loss_check(held(B), D(900), settings) is StopCheck.REACHED
    assert stop_loss_check(held(A), D(951), settings) is StopCheck.ABOVE
    assert stop_loss_check(None, D(1), settings) is StopCheck.NO_HOLDING


def test_stop_loss_without_coin_values_uses_the_whole_value() -> None:
    settings = trade(stop_ratio=D(10))
    assert stop_loss_check(held(A), D(901), settings) is StopCheck.ABOVE
    assert stop_loss_check(held(A), D(900), settings) is StopCheck.REACHED


def test_stop_loss_sale_still_follows_the_min_order_rule() -> None:
    settings = trade({A: coin()})
    tiny = held(A, "1", "1000")  # 평가 금액 940원 < 5,000원
    plan = stop_loss_plan(tiny, D(940), settings, RULES)
    assert plan.plan is None
    assert plan.alert == "A-3"
    sale = stop_loss_plan(held(A), D(940), settings, RULES)
    assert sale.plan is not None
    assert sale.plan.kind is OrderKind.MARKET


# --- check_trade_settings: 코인마다 값 ---------------------------------------------------------


def errors(settings: TradeSettings, coins: tuple[str, ...] = (A, B)) -> dict[str, str]:
    return dict(check_trade_settings(settings, coins, MIN))


def test_good_coin_values_pass_and_equal_values_match_the_whole_values() -> None:
    assert errors(trade({A: coin(), B: coin()})) == {}
    assert errors(trade()) == {}


def test_a_bad_value_of_one_coin_is_found() -> None:
    assert errors(trade({A: coin(), B: coin(stop_ratio=D(100))})) == {
        "stop_ratio": "손절 비율은 0보다 크고 100%보다 작아야 합니다."
    }
    assert errors(trade({A: coin(tolerance=D("2.5")), B: coin()})) == {
        "tolerance": "0%에서 2% 사이로 넣으세요."
    }
    assert errors(trade({A: coin(), B: coin(order_interval_s=0)})) == {
        "order_interval_s": "1초에서 3,600초 사이로 넣으세요."
    }
    assert errors(trade({A: coin(), B: coin(mr_tolerable_loss=D(100))})) == {
        "mr_tolerable_loss": "0% 이상 100% 미만으로 넣으세요."
    }
    assert errors(trade({A: coin(), B: coin(add_ratio=D(0))})) == {
        "add_ratio": "0보다 큰 값을 넣으세요."
    }


def test_the_same_text_from_two_coins_is_written_once() -> None:
    both = trade({A: coin(tolerance=D(3)), B: coin(tolerance=D(4))})
    assert errors(both) == {"tolerance": "0%에서 2% 사이로 넣으세요."}


def test_the_floors_use_the_stop_ratio_and_first_ratio_of_each_coin() -> None:
    # 코인 예산 50,000. A는 첫 매수 20%(10,000원)로 지난다. B는 5%(2,500원)라 하한에 걸린다.
    bad = errors(trade({A: coin(), B: coin(first_ratio=D(5))}))
    assert list(bad) == ["first_ratio"]
    assert bad["first_ratio"].startswith("BBB: 첫 매수 금액(2,500원)이 하한(")
    # 손절 비율이 큰 B의 하한은 5,000 ÷ 0.5 × 1.1 = 11,000원이라 10,000원 첫 매수가 걸린다.
    big_stop = errors(trade({A: coin(), B: coin(stop_ratio=D(50))}))
    assert big_stop["first_ratio"] == "BBB: 첫 매수 금액(10,000원)이 하한(11,000원)보다 작습니다."


def test_the_unchosen_first_ratio_is_checked_per_coin_only_when_filled() -> None:
    assert errors(trade({A: coin(mr_first_ratio=None), B: coin(mr_first_ratio=None)})) == {}
    bad = errors(trade({A: coin(), B: coin(mr_first_ratio=D(0))}))
    assert bad == {"mr_first_ratio": "0보다 큰 값을 넣으세요."}
    # 평균회귀를 고른 코인의 평균회귀 첫 매수 비율은 늘 본다.
    missing = errors(trade({A: coin(), B: coin(method=MR, mr_first_ratio=None)}))
    assert missing == {"mr_first_ratio": "이 값을 넣어야 합니다."}


def test_first_plus_add_over_the_coin_budget_is_found_per_coin() -> None:
    bad = errors(trade({A: coin(), B: coin(first_ratio=D(90), add_ratio=D(20))}))
    assert bad == {
        "coin_ratio:KRW-BBB": "첫 매수와 추가 한 번을 합친 금액이 BBB의 예산보다 큽니다."
    }


def test_whole_values_without_coins_are_still_checked() -> None:
    assert errors(trade(stop_ratio=D(0)), coins=()) == {
        "stop_ratio": "손절 비율은 0보다 크고 100%보다 작아야 합니다."
    }


def test_the_backup_days_text_follows_the_new_range() -> None:
    assert errors(trade(backup_days=731))["backup_days"] == "1일에서 730일 사이로 넣으세요."
    assert errors(trade(backup_days=730)) == {}


def test_daily_loss_limit_and_paper_funds_are_still_checked_once() -> None:
    both = errors(trade({A: coin(), B: coin()}, daily_loss_limit=D(0), paper_funds=D(0)))
    assert both == {
        "daily_loss_limit": "0보다 큰 값을 넣으세요.",
        "paper_funds": "0보다 큰 값을 넣으세요.",
    }


# --- 모의 회차의 센 수와 실거래 예산 기본값 ------------------------------------------------------


def hours(n: int) -> datetime:
    return datetime(2026, 1, 5, tzinfo=UTC) + timedelta(hours=n)


def round_report(market: str, hour: int, method: TradeMethod) -> RoundReport:
    return RoundReport(market=market, mode=Mode.PAPER, ok=True, method=method, utc=hours(hour))


def test_paper_rounds_are_counted_by_the_method_of_each_coin() -> None:
    settings = trade({A: coin(method=TREND), B: coin(method=MR)})
    reports = [
        round_report(A, 1, TREND),
        round_report(A, 2, TREND),
        round_report(A, 3, MR),  # A의 방식이 아니다
        round_report(B, 1, MR),
        round_report(B, 2, TREND),  # B의 방식이 아니다
        round_report(B, 3, MR),
        round_report(C, 1, TREND),  # 고르지 않은 코인
    ]
    assert paper_round_counts((A, B), settings, reports, []) == {A: 2, B: 2}


def test_paper_rounds_without_coin_values_use_the_whole_method() -> None:
    settings = trade(method=MR)
    reports = [round_report(A, 1, MR), round_report(A, 2, TREND)]
    assert paper_round_counts((A,), settings, reports, []) == {A: 1}
    assert paper_round_counts((), settings, reports, []) == {}


def account(krw: str) -> ExchangeAccount:
    return ExchangeAccount(krw=D(krw), krw_locked=D(0), holdings=(), read_utc=NOW)


def test_the_live_budget_defaults_to_the_read_krw_only_when_empty() -> None:
    empty = LiveSettings()
    filled = with_default_live_budget(empty, account("250000"))
    assert filled.budget == D(250_000)
    assert (filled.coin_ratios, filled.daily_loss_limit) == (empty.coin_ratios, None)
    # 사용자가 줄인 값은 덮지 않는다.
    kept = LiveSettings(budget=D(100_000))
    assert with_default_live_budget(kept, account("250000")) is kept
