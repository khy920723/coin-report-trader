"""M6 명세 6절 H4~H6: 실거래의 '멈춤', '멈추고 전량 매도', 실거래 하루 손실 한도.

진짜 자료 스레드(`DataWorker`)와 진짜 창(상태 띠, 확인 창 대신 정한 답을 주는 것)에 가짜 업비트
(`FakeUpbitTransport`), 가짜 시세, 가짜 실행기, 가짜 보관소, 가짜 시계를 잇는다
(`fakes/live_rig.py`, `acceptance/m5_f_support.py`). 거래소, 진짜 `claude`, 네트워크를 쓰지 않는다.
값은 모두 만든 값이다(코인 `KRW-AAA`, `KRW-BBB`, 가격 1,000 근처의 정수).

- 걸린 프로그램 주문은 실거래 회차 한 번으로 만들고(주문은 프로그램 식별값을 단다), 사용자가
  직접 건 주문은 `add_direct_order`로 만든다(식별값이 없다).
- H6의 실거래 체결(실현 손익 −1,900원과 −1,200원의 매도 두 건)은 회차 사이에 DB의 체결 표에
  바로 쓴다(`record_live_fill`. 시험이 만드는 값이라 앱이 만들기 어려운 손익을 고른다).
"""

import json
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.m5_f_support import LiveWindow, live_window_builder
from fakes.ai import answered, good_answers
from fakes.live_rig import AAA, BBB, LiveRig, SqlLiveFills
from fakes.quote import make_candles
from fakes.trade_rig import HOUR, PARTS, SAFETY

from coin_report_trader.core import (
    FillRecord,
    LiveSettings,
    Mode,
    OrderKind,
    OrderPlan,
    OrderReason,
    OrderSide,
    QuoteError,
    ScreenId,
)
from coin_report_trader.storage import trading as trade_store
from coin_report_trader.storage.database import open_database
from coin_report_trader.ui.texts import BAND_PAUSE_USER

D = Decimal
ORDERS = ("POST", "/v1/orders")
ORDER = "/v1/order"
TWO = LiveSettings(
    budget=D(200_000), coin_ratios={AAA: D(50), BBB: D(50)}, daily_loss_limit=D(3000)
)
"""코인 둘이 예산을 나눠 쓰는 실거래 설정."""
TODAY_AT = datetime(2026, 1, 5, 2, tzinfo=UTC)
"""심는 체결의 시각(가짜 시계의 처음 03:00 UTC보다 앞이고 한국 09:00 이후인 그날)."""


@pytest.fixture
def build(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., LiveWindow]]:
    yield from live_window_builder(tmp_path, qapp, screen=ScreenId.STATUS)


class Confirm:
    """확인 창을 대신하는 것: 정한 답을 주고 물은 것을 적는다."""

    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.asked: list[tuple[str, str]] = []

    def __call__(self, title: str, body: str) -> bool:
        self.asked.append((title, body))
        return self.answer


def plan(rig: LiveRig, market: str, *, previous: bool = False, **kwargs: Any) -> None:
    up = kwargs.get("direction", "오를 것") == "오를 것"
    kwargs.setdefault("predicted", "1010" if up else "990")
    kwargs.setdefault("buy_price", "990")
    if previous:
        kwargs.update(result_text="지난 결과", compared=PARTS)
    rig.runner.plan(market, lambda req: answered(good_answers(market, **kwargs)))


def bodies(rig: LiveRig) -> list[dict[str, str]]:
    return [json.loads(r.body or "{}") for r in rig.upbit_calls(*ORDERS)]


def release(rig: LiveRig) -> None:
    """멈춤을 풀고 회차를 돌릴 수 있게 한다."""
    rig.worker.resume_user()
    rig.settle()


def drain(rig: LiveRig) -> None:
    """세션이 모두 끝나 처리될 때까지 기다린다."""
    deadline = time.monotonic() + SAFETY
    while rig.worker._pending and time.monotonic() < deadline:
        time.sleep(0.005)
    assert not rig.worker._pending, "세션이 끝나지 않았다"
    rig.settle()


# --- H4: 실거래의 '멈춤' ----------------------------------------------------------------------


@pytest.mark.scenario("H4")
def test_h4_a_live_pause_cancels_only_the_program_orders_without_a_dialog(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(
        mode=Mode.LIVE, coins=(AAA, BBB), live=TWO, holdings={"AAA": (D(5), D(900))}
    )
    rig = live.rig
    release(rig)
    live.settle()
    plan(rig, AAA, direction="오를 것", buy_price="990")
    plan(rig, BBB, direction="오를 것", buy_price="990")
    rig.round()
    live.settle()
    program = {str(r[0]) for r in rig.query("SELECT uid FROM orders WHERE mode = 'live'")}
    assert len(program) == 2  # 걸린 프로그램 주문 둘
    assert {rig.upbit.order_state(uid) for uid in program} == {"wait"}
    direct = rig.upbit.add_direct_order(AAA, "ask", D(1100), D(2))  # 사용자가 직접 건 주문
    assert direct
    locked_before = rig.upbit.balances()["AAA"][1]
    assert locked_before == D(2)

    due = rig.status().next_round_utc  # 멈추기 전에 정해진 다음 회차의 때
    asked = Confirm(False)
    live.window.set_confirm_handler(asked)
    live.click("pauseButton")

    assert asked.asked == []  # 확인 창이 뜨지 않는다
    assert {rig.upbit.order_state(uid) for uid in program} == {"cancel"}  # 프로그램 주문 둘이 취소
    cancels = rig.upbit_calls("DELETE", ORDER)
    assert {r.query.removeprefix("identifier=") for r in cancels} == program
    assert rig.upbit.balances()["AAA"][1] == locked_before  # 직접 건 주문은 그대로 걸려 있다
    assert live.label("tradeBandPause") == BAND_PAUSE_USER  # 상태 띠 "멈춤(사용자)"
    status = rig.status()
    assert (status.user_paused, status.error_paused) == (True, False)
    requests = len(rig.runner.requests)
    posts = len(rig.upbit_calls(*ORDERS))
    rounds = rig.query("SELECT count(*) FROM rounds WHERE mode = 'live'")
    assert due is not None
    assert due <= rig.clock.now() + timedelta(seconds=3600)  # 다음 회차의 때가 이 두 시간 안이다
    rig.advance(3600)  # 다음 봉의 때
    rig.advance(3600)
    assert len(rig.runner.requests) == requests  # 회차와 세션이 없다
    assert len(rig.upbit_calls(*ORDERS)) == posts
    assert rig.query("SELECT count(*) FROM rounds WHERE mode = 'live'") == rounds


# --- H5: 실거래의 '멈추고 전량 매도' -----------------------------------------------------------


def _two_holdings(build: Callable[..., LiveWindow]) -> LiveWindow:
    live = build(
        mode=Mode.LIVE,
        coins=(AAA, BBB),
        live=TWO,
        holdings={"AAA": (D(10), D(900)), "BBB": (D(20), D(900))},
    )
    rig = live.rig
    release(rig)
    plan(rig, AAA, direction="내릴 것", sell_price="1100")  # 걸린 매도 주문
    plan(rig, BBB, direction="내릴 것", sell_price="1100")
    rig.round()
    live.settle()
    assert [row[3] for row in rig.live_orders()] == ["open", "open"]
    return live


@pytest.mark.scenario("H5")
def test_h5_cancel_does_nothing_and_confirm_pauses_cancels_and_sells_both_at_market(
    build: Callable[..., LiveWindow],
) -> None:
    live = _two_holdings(build)
    rig = live.rig
    program = [str(r[0]) for r in rig.query("SELECT uid FROM orders WHERE mode = 'live'")]
    before = len(rig.upbit.requests)
    db_before = rig.query("SELECT count(*) FROM pauses")

    cancel = Confirm(False)
    live.window.set_confirm_handler(cancel)
    live.click("sellAllButton")
    assert len(cancel.asked) == 1  # 확인 창이 한 번 뜨고
    assert len(rig.upbit.requests) == before  # "취소"면 아무 일도 없다
    assert rig.query("SELECT count(*) FROM pauses") == db_before
    assert rig.status().user_paused is False
    assert rig.upbit.order_state(program[0]) == "wait"

    confirm = Confirm(True)
    live.window.set_confirm_handler(confirm)
    live.click("sellAllButton")  # "확인"
    assert len(confirm.asked) == 1
    assert rig.status().user_paused is True  # 멈춤
    assert {rig.upbit.order_state(uid) for uid in program} == {"cancel"}  # 걸린 주문 취소
    sells = [b for b in bodies(rig) if b["ord_type"] == "market"]
    assert [(b["market"], b["side"], D(b["volume"])) for b in sells] == [
        (AAA, "ask", D(10)),
        (BBB, "ask", D(20)),
    ]  # 두 코인의 시장가 매도(팔 수 있는 수량)
    identifiers = [b["identifier"] for b in sells]
    assert len(set(identifiers)) == 2  # 식별값은 하나씩이다
    assert rig.query("SELECT sell_all FROM pauses ORDER BY id DESC LIMIT 1") == [(1,)]
    assert rig.query(
        "SELECT market, reason, state FROM orders WHERE reason = 'sell_all' ORDER BY id"
    ) == [(AAA, "sell_all", "filled"), (BBB, "sell_all", "filled")]
    assert rig.upbit.balances()["AAA"][0] == D(0)
    assert rig.upbit.balances()["BBB"][0] == D(0)


@pytest.mark.scenario("H5")
def test_h5_a_coin_whose_quote_cannot_be_read_is_retried_every_minute(
    build: Callable[..., LiveWindow],
) -> None:
    live = _two_holdings(build)
    rig = live.rig
    asked = len(rig.quote.price_requests(market=BBB))
    rig.advance(60)
    routine = len(rig.quote.price_requests(market=BBB)) - asked  # 1분 점검 혼자의 요청 수
    assert routine >= 1
    unreadable = QuoteError("네트워크 끊김")
    rig.quote.script(*[unreadable] * (1 + 2 * (routine + 1)), kind="price", market=BBB)
    live.window.set_confirm_handler(Confirm(True))
    live.click("sellAllButton")
    retrying = "전량 매도: 다시 시도하는 중"
    done = "전량 매도: 끝남"

    def bbb_sold() -> int:
        return len([b for b in bodies(rig) if b["ord_type"] == "market" and b["market"] == BBB])

    assert rig.coin_view(AAA).sell_all == done
    assert rig.coin_view(BBB).sell_all == retrying  # 호가를 읽지 못한 코인은 다시 시도하는 중
    assert [b["market"] for b in bodies(rig) if b["ord_type"] == "market"] == [AAA]
    # 1분마다 다시 읽고(점검의 요청 말고 다시 시도의 요청이 하나씩 더 는다),
    # 읽지 못하는 동안은 팔지 않는다
    for attempt in (1, 2):
        asked = len(rig.quote.price_requests(market=BBB))
        rig.advance(60)
        assert len(rig.quote.price_requests(market=BBB)) == asked + routine + 1, attempt
        assert rig.coin_view(BBB).sell_all == retrying, attempt
        assert bbb_sold() == 0, attempt
    asked = len(rig.quote.price_requests(market=BBB))
    rig.advance(60)  # 읽게 되면 끝난다
    assert len(rig.quote.price_requests(market=BBB)) == asked + routine + 1
    assert rig.coin_view(BBB).sell_all == done
    assert bbb_sold() == 1  # 다시 시도해 한 번만 팔았다
    assert len({b["identifier"] for b in bodies(rig) if b["ord_type"] == "market"}) == 2


# --- H6: 실거래 하루 손실 한도 ------------------------------------------------------------------


def plant_losses(rig: LiveRig) -> None:
    """그날의 실거래 매도 체결 둘(실현 손익 −1,900원과 −1,200원)을 DB에 쓴다."""
    conn = open_database(rig.db)
    try:
        for index, pnl in enumerate(("-1900", "-1200")):
            order_plan = OrderPlan(
                AAA, OrderSide.SELL, OrderKind.MARKET, OrderReason.JUDGMENT, None, D(1), D(1)
            )
            order = trade_store.insert_order(
                conn,
                order_plan,
                mode=Mode.LIVE,
                uid=f"seed-loss-{index}",
                round_id=None,
                created_at=TODAY_AT,
                judged_until=TODAY_AT,
            )
            fill = FillRecord(
                0, order.order_id, Mode.LIVE, AAA, OrderSide.SELL, D(1), D(1), D(0), D(pnl),
                TODAY_AT,
            )  # fmt: skip
            SqlLiveFills().write(conn, fill, f"seed-key-{index}")
    finally:
        conn.close()


@pytest.fixture
def build_rig(tmp_path: Path) -> Iterator[Callable[..., LiveRig]]:
    from fakes.live_rig import live_rig_builder

    yield from live_rig_builder(tmp_path)


def a12(rig: LiveRig) -> int:
    return rig.codes().count("A-12")


@pytest.mark.scenario("H6")
def test_h6_the_live_limit_cancels_the_buy_blocks_new_ones_and_frees_at_nine_in_korea(
    build_rig: Callable[..., LiveRig],
) -> None:
    rig = build_rig(mode=Mode.LIVE)
    rig.start()
    release(rig)
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()
    (buy,) = [str(r[0]) for r in rig.query("SELECT uid FROM orders WHERE mode = 'live'")]
    assert rig.upbit.order_state(buy) == "wait"  # 걸린 매수
    assert a12(rig) == 0

    plant_losses(rig)  # 그날 −3,100원: 한도 3,000원에 닿는다
    rig.advance(60)  # 1분 점검
    assert rig.upbit.order_state(buy) == "cancel"  # 걸린 매수는 취소된다
    assert a12(rig) == 1  # A-12가 그날 한 번 생긴다
    posts = len(rig.upbit_calls(*ORDERS))
    plan(rig, AAA, previous=True, direction="오를 것", buy_price="990")
    rig.round()
    assert len(rig.upbit_calls(*ORDERS)) == posts  # 새 매수는 걸리지 않는다
    assert rig.query("SELECT order_id, no_order_reason FROM reports ORDER BY id DESC LIMIT 1") == [
        (None, "하루 손실 한도")
    ]
    assert a12(rig) == 1  # 그날 한 번이다

    # 한국 09:00(00:00 UTC)이 지나면 다시 산다
    plan(rig, AAA, previous=True, direction="오를 것", buy_price="990")
    last = datetime(2026, 1, 5, 23, tzinfo=UTC)
    rig.quote.set_candles(AAA, HOUR, make_candles(AAA, HOUR, 200, last_start=last))
    rig.advance((datetime(2026, 1, 6, 0, 5, tzinfo=UTC) - rig.clock.now()).total_seconds())
    drain(rig)
    assert len(rig.upbit_calls(*ORDERS)) == posts + 1  # 다시 산다


@pytest.mark.scenario("H6")
def test_h6_a_stop_loss_and_a_sell_judgment_still_go_out_at_the_live_limit(
    build_rig: Callable[..., LiveRig],
) -> None:
    rig = build_rig(mode=Mode.LIVE, holdings={"AAA": (D(10), D(980))})
    rig.start()
    release(rig)
    plant_losses(rig)
    rig.advance(60)
    assert a12(rig) == 1
    plan(rig, AAA, direction="내릴 것", sell_price="1010")
    rig.round()  # 매도 판단은 나간다
    sells = [b for b in bodies(rig) if b["side"] == "ask"]
    assert [(b["ord_type"], D(b["volume"])) for b in sells] == [("limit", D(10))]
    rig.quote.set_prices({AAA: D(930)})  # 손절선(931) 아래
    rig.upbit.set_market_price(AAA, D(930))
    rig.advance(60)  # 손절은 나간다
    sells = [b for b in bodies(rig) if b["side"] == "ask"]
    assert [b["ord_type"] for b in sells] == ["limit", "market"]
    assert rig.query("SELECT reason FROM orders WHERE mode = 'live' AND reason = 'stop_loss'") == [
        ("stop_loss",)
    ]
    assert a12(rig) == 1
