"""실거래 켜기 때 모의매매를 멈추는 함수(메뉴 나누기 명세 3.3의 4, 3.7)의 시험.

가짜 시세(`tests/fakes/quote.py`), 가짜 시계, 이 파일의 메모리 `PaperStore`와 `PaperExchange`로
한다. 취소는 '멈춤'이 쓰는 같은 거래소 경계의 취소(`PaperExchange.cancel`)를 넘긴다.
값은 만든 숫자다.
"""

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

from fakes.clock import FakeClock
from fakes.quote import MINUTES, FakeQuoteSource

from coin_report_trader.core.alerts import Mode
from coin_report_trader.core.errors import QuoteError
from coin_report_trader.core.ports import MinuteCandle
from coin_report_trader.core.texts import ERROR_NETWORK
from coin_report_trader.core.trade import (
    ErrorPauseCause,
    FillRecord,
    OrderKind,
    OrderPlan,
    OrderReason,
    OrderRecord,
    OrderSide,
    OrderState,
    PaperAccount,
)
from coin_report_trader.trading.live import PaperPauseResult, pause_paper_for_live
from coin_report_trader.trading.paper import make_holding, new_account
from coin_report_trader.trading.paper.exchange import PaperExchange
from coin_report_trader.trading.quote import QuoteClient
from coin_report_trader.trading.risk import PauseState

A = "KRW-AAA"
D = Decimal
T0 = datetime(2026, 1, 5, 10, 3, 20, tzinfo=UTC)


class MemoryStore:
    """시험의 `PaperStore`. DB 대신 메모리에 둔다."""

    def __init__(self, account: PaperAccount) -> None:
        self.account = account
        self.orders: dict[int, OrderRecord] = {}
        self.fills: list[FillRecord] = []
        self.judged: dict[int, datetime] = {}

    def read_account(self, mode: Mode) -> PaperAccount | None:
        return self.account

    def write_account(self, mode: Mode, account: PaperAccount) -> None:
        self.account = account

    def insert_order(
        self, plan: OrderPlan, *, mode: Mode, uid: str, round_id: int | None, created_utc: datetime
    ) -> OrderRecord:
        order = OrderRecord(
            order_id=len(self.orders) + 1, uid=uid, mode=mode, round_id=round_id,
            market=plan.market, side=plan.side, kind=plan.kind, reason=plan.reason,
            price=plan.price, qty=plan.qty, state=OrderState.OPEN, created_utc=created_utc,
            closed_utc=None, error_name=None,
        )  # fmt: skip
        self.orders[order.order_id] = order
        return order

    def update_order(
        self,
        order_id: int,
        *,
        state: OrderState,
        closed_utc: datetime | None = None,
        error_name: str | None = None,
        sent: bool | None = None,
    ) -> None:
        self.orders[order_id] = replace(
            self.orders[order_id], state=state, closed_utc=closed_utc, error_name=error_name
        )

    def find_order(self, uid: str) -> OrderRecord | None:
        return next((o for o in self.orders.values() if o.uid == uid), None)

    def open_orders(self, mode: Mode, market: str | None = None) -> tuple[OrderRecord, ...]:
        return tuple(
            o
            for o in self.orders.values()
            if o.mode is mode and o.state is OrderState.OPEN and market in (None, o.market)
        )

    def apply_fill(self, fill: FillRecord, account: PaperAccount) -> FillRecord:
        written = replace(fill, fill_id=len(self.fills) + 1)
        self.fills.append(written)
        order = self.orders[fill.order_id]
        self.orders[fill.order_id] = replace(
            order, state=OrderState.FILLED, closed_utc=fill.filled_utc
        )
        self.account = account
        return written

    def fills_of(self, order_id: int) -> tuple[FillRecord, ...]:
        return tuple(f for f in self.fills if f.order_id == order_id)

    def read_judged_until(self, order_id: int) -> datetime | None:
        return self.judged.get(order_id)

    def set_judged_until(self, order_id: int, until: datetime) -> None:
        self.judged[order_id] = until


def rig():
    clock = FakeClock(T0)
    quotes = FakeQuoteSource(prices={A: D(1000)}, clock=clock)
    quotes.set_book(A, D(1001), D(999))
    account = replace(
        new_account(D(100_000)),
        holdings=(make_holding(A, D(10), D(0), D(10) * D(980), D(10)),),
    )
    store = MemoryStore(account)
    exchange = PaperExchange(store, QuoteClient(quotes, clock), clock)
    return exchange, store, quotes, clock


def place(exchange: PaperExchange, store: MemoryStore, clock: FakeClock, side, price, qty, uid):
    plan = OrderPlan(
        A, side, OrderKind.LIMIT, OrderReason.JUDGMENT, D(price), D(qty), D(price) * D(qty)
    )
    store.insert_order(plan, mode=Mode.PAPER, uid=uid, round_id=1, created_utc=clock.now())
    exchange.place(plan, uid)


def canceler(exchange: PaperExchange):
    """'멈춤'이 걸린 주문마다 쓰는 같은 취소: 거래소 경계의 취소가 `CANCELED`를 주면 참."""

    def cancel(order: OrderRecord) -> bool:
        snapshot = exchange.cancel(order.uid)
        return snapshot is not None and snapshot.state is OrderState.CANCELED

    return cancel


def pause(store: MemoryStore, state: PauseState, cancel) -> PaperPauseResult:
    return pause_paper_for_live(state, store.open_orders(Mode.PAPER), cancel)


def holdings_of(store: MemoryStore):
    return [(h.market, h.qty, h.locked_qty, h.avg_price) for h in store.account.holdings]


# --- 사용자 멈춤을 걸고 모의 주문을 취소한다 ---------------------------------------------


def test_it_sets_the_user_pause_and_cancels_the_open_paper_orders() -> None:
    exchange, store, _, clock = rig()
    place(exchange, store, clock, OrderSide.BUY, "990", "10", "u-buy")
    place(exchange, store, clock, OrderSide.SELL, "1100", "4", "u-sell")
    result = pause(store, PauseState(), canceler(exchange))
    assert result.pause == PauseState(user=True)
    assert result.newly_paused is True
    assert result.canceled == (1, 2)
    assert result.kept == ()
    assert [o.state for o in store.orders.values()] == [OrderState.CANCELED] * 2
    assert store.open_orders(Mode.PAPER) == ()
    # 묶었던 원화와 수량이 풀린다
    assert (store.account.krw, store.account.locked_krw) == (D(100_000), D(0))


def test_the_virtual_holdings_and_average_prices_stay_as_they_are() -> None:
    exchange, store, _, clock = rig()
    before = holdings_of(store)
    place(exchange, store, clock, OrderSide.SELL, "1100", "4", "u-sell")
    pause(store, PauseState(), canceler(exchange))
    assert holdings_of(store) == before  # 팔지 않고, 평균 매수가도 그대로
    assert store.fills == []  # 체결도 만들지 않는다
    assert store.account.holdings[0].avg_price == D(980)
    assert store.account.holdings[0].qty == D(10)


def test_with_no_open_orders_it_only_sets_the_user_pause() -> None:
    _, store, _, _ = rig()
    called: list[OrderRecord] = []
    result = pause(store, PauseState(), lambda order: called.append(order) or True)
    assert result == PaperPauseResult(PauseState(user=True), True, (), ())
    assert called == []


# --- 이미 멈춘 상태 ------------------------------------------------------------------------------


def test_an_already_user_paused_state_is_left_as_it_is_and_orders_are_not_touched() -> None:
    exchange, store, _, clock = rig()
    place(exchange, store, clock, OrderSide.BUY, "990", "10", "u-buy")
    called: list[OrderRecord] = []
    state = PauseState(user=True)
    result = pause(store, state, lambda order: called.append(order) or True)
    assert result == PaperPauseResult(state, False, (), ())
    assert called == []
    assert store.orders[1].state is OrderState.OPEN


def test_an_error_pause_stays_with_its_cause_and_the_user_pause_is_added() -> None:
    exchange, store, _, clock = rig()
    place(exchange, store, clock, OrderSide.BUY, "990", "10", "u-buy")
    state = PauseState(error=True, error_cause=ErrorPauseCause.EXCHANGE, error_detail="일시 차단")
    result = pause(store, state, canceler(exchange))
    assert result.pause == replace(state, user=True)
    assert result.pause.error is True
    assert result.pause.error_cause is ErrorPauseCause.EXCHANGE
    assert result.pause.error_detail == "일시 차단"
    assert result.canceled == (1,)


def test_user_and_error_pause_together_are_left_as_they_are() -> None:
    _, store, _, _ = rig()
    state = PauseState(user=True, error=True, error_cause=ErrorPauseCause.UNEXPECTED)
    assert pause(store, state, lambda order: True) == PaperPauseResult(state, False, (), ())


# --- 취소하지 않는 주문 --------------------------------------------------------------------------


def test_live_orders_and_closed_orders_are_not_canceled() -> None:
    exchange, store, _, clock = rig()
    place(exchange, store, clock, OrderSide.BUY, "990", "10", "u-paper")
    live = OrderPlan(A, OrderSide.BUY, OrderKind.LIMIT, OrderReason.JUDGMENT, D(990), D(1), D(990))
    live_order = store.insert_order(live, mode=Mode.LIVE, uid="u-live", round_id=1, created_utc=T0)
    closed = store.insert_order(live, mode=Mode.PAPER, uid="u-old", round_id=1, created_utc=T0)
    store.update_order(closed.order_id, state=OrderState.CANCELED, closed_utc=T0)
    seen: list[str] = []

    def cancel(order: OrderRecord) -> bool:
        seen.append(order.uid)
        return True

    result = pause_paper_for_live(PauseState(), tuple(store.orders.values()), cancel)
    assert seen == ["u-paper"]  # 실거래 주문과 이미 닫힌 주문은 건드리지 않는다
    assert result.canceled == (1,)
    assert store.orders[live_order.order_id].state is OrderState.OPEN


def test_an_order_judged_filled_is_not_canceled_and_is_reported_as_kept() -> None:
    exchange, store, quotes, clock = rig()
    place(exchange, store, clock, OrderSide.BUY, "990", "10", "u-buy")
    quotes.put_minutes(
        MinuteCandle(
            market=A, start=datetime(2026, 1, 5, 10, 4, tzinfo=UTC), high=D(995), low=D(980),
            close=D(980),
        )
    )  # fmt: skip
    clock.set_now(datetime(2026, 1, 5, 10, 5, 40, tzinfo=UTC))
    result = pause(store, PauseState(), canceler(exchange))
    assert result.pause == PauseState(user=True)  # 멈춤은 걸린다
    assert (result.canceled, result.kept) == ((), (1,))
    assert store.orders[1].state is OrderState.FILLED  # 체결로 쓴다(멈춤과 같은 취소의 판정)


def test_an_order_that_could_not_be_judged_stays_open_and_is_reported_as_kept() -> None:
    exchange, store, quotes, clock = rig()
    place(exchange, store, clock, OrderSide.BUY, "990", "10", "u-buy")
    clock.set_now(datetime(2026, 1, 5, 10, 6, tzinfo=UTC))
    quotes.script(QuoteError(ERROR_NETWORK), kind=MINUTES, market=A)
    result = pause(store, PauseState(), canceler(exchange))
    assert result.pause == PauseState(user=True)
    assert (result.canceled, result.kept) == ((), (1,))
    assert store.orders[1].state is OrderState.OPEN  # 취소를 확인하지 못한 주문
