"""최소 예산 셈을 `core/`로 옮긴 것(처음 설정 명세 3.5.2, 4절의 13번 앞 준비 번호)의 시험.

- `core.budget.min_budget`이 3.5.2의 예(만든 값)를 낸다.
- `trading/orders`의 같은 이름이 `core/`의 같은 함수다(셈을 두 곳에 두지 않는다).
- `UiUpdate`에 `CoinQuoteListView`가 든다.
"""

import importlib
from dataclasses import replace
from decimal import Decimal
from types import MappingProxyType

from coin_report_trader.core import budget as core_budget
from coin_report_trader.core.budget import first_buy_floor, min_budget
from coin_report_trader.core.trade import PauseStopLoss, TradeMethod, TradeSettings
from coin_report_trader.core.views import CoinQuoteListView, UiUpdate
from coin_report_trader.trading import orders
from coin_report_trader.trading.orders import settings_check

D = Decimal
A, B, C = "KRW-AAA", "KRW-BBB", "KRW-CCC"
MIN = D(5000)


def settings() -> TradeSettings:
    """첫 매수 25%, 추가 20%, 손절 5%(만든 값)."""
    return TradeSettings(
        budget=D(100_000),
        coin_ratios={A: D(50), B: D(50)},
        first_ratio=D(25),
        mr_first_ratio=D(30),
        add_ratio=D(20),
        tolerance=D(0),
        stop_ratio=D(5),
        daily_loss_limit=D(3000),
        order_interval_s=60,
        method=TradeMethod.TREND,
        pause_stop_loss=PauseStopLoss.KEEP,
        mr_sell_unknown_fee=False,
        mr_tolerable_loss=D(5),
        paper_funds=D(100_000),
        backup_days=7,
        coin_settings=MappingProxyType({}),
    )


def budget(ratios: dict[str, str]) -> Decimal:
    return min_budget(tuple(ratios), {m: D(r) for m, r in ratios.items()}, settings(), MIN)


def test_min_budget_examples_of_the_spec() -> None:
    assert budget({A: "33.34", B: "33.33", C: "33.33"}) == D(82_509)
    assert budget({A: "100"}) == D(27_500)
    assert budget({A: "50", B: "50"}) == D(55_000)
    assert budget({A: "80", B: "10", C: "10"}) == D(275_000)


def test_min_budget_is_zero_without_coins_and_reads_the_coin_values() -> None:
    assert min_budget((), {}, settings(), MIN) == D(0)
    stricter = replace(settings(), add_ratio=D(10))
    assert min_budget((A,), {A: D(100)}, stricter, MIN) == D(55_000)


def test_first_buy_floor_of_the_spec() -> None:
    assert first_buy_floor(MIN, D(5)).quantize(D("0.01")) == D("5789.47")
    assert first_buy_floor(MIN, D(50)) == D(11_000)


def test_the_trading_names_are_the_same_functions_as_core() -> None:
    assert orders.min_budget is core_budget.min_budget
    module = importlib.import_module("coin_report_trader.trading.orders.min_budget")
    assert module.min_budget is core_budget.min_budget
    assert orders.first_buy_floor is core_budget.first_buy_floor
    assert settings_check.first_buy_floor is core_budget.first_buy_floor
    # 셈은 core에만 있고 trading에서 다시 정의하지 않는다.
    assert core_budget.min_budget.__module__ == "coin_report_trader.core.budget"
    assert core_budget.first_buy_floor.__module__ == "coin_report_trader.core.budget"


def test_ui_update_holds_the_coin_quote_list_view() -> None:
    assert isinstance(CoinQuoteListView(), UiUpdate)
    assert isinstance(CoinQuoteListView(error_name="X"), UiUpdate)
