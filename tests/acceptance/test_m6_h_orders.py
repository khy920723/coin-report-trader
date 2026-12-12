"""M6 명세 6절 H1~H3: 실거래의 손절, 다시 켠 뒤의 중복 주문 0건, AI가 실패한 회차의 주문 0건.

진짜 자료 스레드(`DataWorker`)에 가짜 업비트(`FakeUpbitTransport`), 가짜 시세, 가짜 실행기, 가짜
보관소, 가짜 시계를 잇는다(`fakes/live_rig.py`). 거래소, 진짜 `claude`, 네트워크를 쓰지 않는다.
값은 모두 만든 값이다(코인 `KRW-AAA`, 가격 1,000 근처의 정수).

- H1의 보유 10개(평균 980)는 가짜 업비트의 계정에 심고(F8과 같은 준비), 걸린 프로그램 매도 주문은
  실거래 회차 한 번으로 만든다(주문은 프로그램 식별값을 단다).
- H2의 "앱을 끄고 켬"은 같은 DB, 가짜 업비트, 시계로 새 자료 스레드를 띄우는 것이다.
- H3의 모의 쪽은 모의매매 틀(`fakes/trade_rig.py`)이다. 실패(`FAILED`)와 쉼(검색 판별 실패)
  둘 다 본다.
"""

import json
from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.m3_d_support import Rig as PaperRig
from acceptance.m3_d_support import d_rig, holding_seed, order_seed, seeds
from fakes.ai import answered, failed, good_answers, timeout, wrong_header_answers
from fakes.live_rig import AAA, LiveRig, SqlLiveFills, live_rig_builder
from fakes.trade_rig import PARTS, SAFETY
from fakes.upbit import NoResponse
from fakes.vault import FakeVault

from coin_report_trader.app.data_thread import DataWorker
from coin_report_trader.core import HistoryTab, HistoryView, Mode, OrderKind, OrderSide
from coin_report_trader.core.texts import STOP_ONLY_LEFT

D = Decimal
ORDERS = ("POST", "/v1/orders")
ORDER = "/v1/order"


@pytest.fixture
def build(tmp_path: Path) -> Iterator[Callable[..., LiveRig]]:
    yield from live_rig_builder(tmp_path)


@pytest.fixture
def build_paper(tmp_path: Path) -> Iterator[Callable[..., PaperRig]]:
    rigs: list[PaperRig] = []

    def factory(**kwargs: Any) -> PaperRig:
        rig = d_rig(tmp_path / f"p{len(rigs)}", **kwargs)
        rigs.append(rig)
        return rig

    yield factory
    for rig in rigs:
        rig.stop()


def running(build: Callable[..., LiveRig], **kwargs: Any) -> LiveRig:
    """실거래로 켜고 '멈춤 풀기'까지 한 틀."""
    rig = build(mode=Mode.LIVE, **kwargs)
    rig.start()
    rig.worker.resume_user()
    rig.settle()
    return rig


def plan(rig: LiveRig, *, previous: bool = False, **kwargs: Any) -> None:
    """가짜 실행기의 답(기본은 '오를 것', 예측 1,010, 매수 제안가 990). 앞 회차가 있으면
    (`previous`) 지난 결과와 근거 줄도 함께 답한다."""
    up = kwargs.get("direction", "오를 것") == "오를 것"
    kwargs.setdefault("predicted", "1010" if up else "990")
    kwargs.setdefault("buy_price", "990")
    if previous:
        kwargs.update(result_text="지난 결과", compared=PARTS)
    rig.runner.plan(AAA, lambda req: answered(good_answers(AAA, **kwargs)))


def bodies(rig: LiveRig) -> list[dict[str, str]]:
    return [json.loads(r.body or "{}") for r in rig.upbit_calls(*ORDERS)]


def stored_uids(rig: LiveRig) -> list[str]:
    return [str(r[0]) for r in rig.query("SELECT uid FROM orders WHERE mode = 'live' ORDER BY id")]


def set_price(rig: LiveRig, price: int) -> None:
    rig.quote.set_prices({AAA: D(price)})
    rig.upbit.set_market_price(AAA, D(price))


# --- H1: 실거래의 손절 ------------------------------------------------------------------------


@pytest.mark.scenario("H1")
def test_h1_the_live_stop_loss_cancels_the_program_order_and_sells_all_at_market_once(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build, holdings={"AAA": (D(10), D(980))})  # 손절선 980 × 0.95 = 931
    plan(rig, direction="내릴 것", sell_price="1100")
    rig.round()
    (sell_uid,) = stored_uids(rig)  # 걸린 프로그램 매도 주문 하나
    assert rig.live_orders() == [(AAA, "sell", "limit", "open", 1)]
    assert rig.upbit.order_state(sell_uid) == "wait"
    assert len(rig.upbit_calls(*ORDERS)) == 1

    set_price(rig, 932)
    rig.advance(60)  # 932는 손절선 위다
    assert len(rig.upbit_calls(*ORDERS)) == 1
    assert rig.upbit_calls("DELETE", ORDER) == []
    assert rig.live_orders() == [(AAA, "sell", "limit", "open", 1)]

    set_price(rig, 931)
    rig.advance(60)  # 931은 손절선이다
    names = [(r.method, r.path) for r in rig.upbit.requests]
    cancel = max(i for i, name in enumerate(names) if name == ("DELETE", ORDER))
    sell = max(i for i, name in enumerate(names) if name == ORDERS)
    assert cancel < sell  # 프로그램 주문을 가짜 업비트에서 취소한 뒤에 판다
    assert rig.upbit.order_state(sell_uid) == "cancel"
    assert len(rig.upbit_calls("DELETE", ORDER)) == 1
    sent = bodies(rig)
    assert len(sent) == 2  # 손절 시장가 매도 하나가 더해졌다
    stop = sent[1]
    assert (stop["market"], stop["side"], stop["ord_type"]) == (AAA, "ask", "market")
    assert D(stop["volume"]) == D(10)  # 팔 수 있는 수량 전부
    assert "price" not in stop
    uids = stored_uids(rig)
    assert len(uids) == len(set(uids)) == 2
    assert stop["identifier"] == uids[1]  # 식별값은 하나다
    assert rig.query("SELECT reason, state FROM orders WHERE mode = 'live' ORDER BY id") == [
        ("judgment", "canceled"),
        ("stop_loss", "filled"),
    ]
    assert rig.upbit.balances()["AAA"] == (D(0), D(0))

    rig.advance(60)  # 더 나가는 주문이 없다
    rig.advance(60)
    assert len(rig.upbit_calls(*ORDERS)) == 2

    rig.worker.load_history(HistoryTab.ORDERS, None, date(2026, 1, 5))
    rig.settle()
    reasons = [row.cells[6:] for row in rig.sink.of(HistoryView)[-1].rows]
    assert ("손절", "체결") in reasons  # 기록의 주문 탭에 손절로 남는다
    rig.worker.load_history(HistoryTab.FILLS, None, date(2026, 1, 5))
    rig.settle()
    fills_view = rig.sink.of(HistoryView)[-1]
    # 체결 탭에는 손절 사유 칸이 없다(M3 명세 3.15.1의 머리글: 시각, 코인, 매수·매도, 체결 가격,
    # 체결 수량, 수수료, 실현 손익). 손절 사유는 위의 주문 탭 '까닭' 칸이 보인다.
    assert "까닭" not in fills_view.columns
    (fill,) = fills_view.rows  # 체결 탭에 한 줄뿐이다
    assert fill.cells[1:3] == ("AAA", "매도")
    assert len(rig.query("SELECT id FROM fills WHERE mode = 'live'")) == 1


# --- H2: 응답이 없던 주문은 다시 켠 뒤에도 하나다 ----------------------


@pytest.mark.scenario("H2")
def test_h2_after_a_restart_the_order_without_a_reply_is_still_one_and_open(
    build: Callable[..., LiveRig], request: pytest.FixtureRequest
) -> None:
    rig = running(build)
    rig.upbit.script(NoResponse(sent=True), method="POST", path="/v1/orders")
    plan(rig, direction="오를 것", buy_price="990")
    rig.round()
    (uid,) = stored_uids(rig)
    assert len(rig.upbit_calls(*ORDERS)) == 1  # 다시 보내지 않았다
    assert rig.upbit.order_state(uid) == "wait"  # 가짜 업비트가 받아 둔 주문

    rig.worker.stop()
    rig.worker.join(SAFETY)
    rig.sink.items.clear()
    worker = DataWorker(
        database_file=rig.db,
        logs_dir=rig.db.parent / "logs",
        clock=rig.clock,
        quote=rig.quote,
        sink=rig.sink,
        ai=rig.runner,
        sessions_root=rig.db.parent / "ai-sessions",
        vault=FakeVault(rig.vault.values),
        exchange_transport=rig.upbit,
    )
    worker._live_fill_store = SqlLiveFills()
    again = LiveRig(
        worker, rig.sink, rig.clock, rig.quote, rig.runner, rig.db, upbit=rig.upbit, vault=rig.vault
    )
    request.addfinalizer(lambda: (worker.stop(), worker.join(SAFETY)))
    again.start()  # 앱을 켠다(대조가 먼저 돈다)

    assert len(again.upbit_calls(*ORDERS)) == 1  # 켠 뒤에도 그 식별값의 주문은 하나다
    assert again.upbit.order_state(uid) == "wait"
    assert again.live_orders() == [(AAA, "buy", "limit", "open", 1)]  # 조회로 `OPEN`이다
    assert uid in {r.query.removeprefix("identifier=") for r in again.upbit_calls("GET", ORDER)}

    again.worker.resume_user()
    again.settle()
    plan(again, previous=True, direction="오를 것", buy_price="990")
    again.round()  # 다시 회차: 걸려 있던 주문은 정리(취소)로 끝나고 새 식별값의 주문이 나간다
    sent = bodies(again)
    assert [body["identifier"] for body in sent].count(uid) == 1  # 그 식별값은 한 번만 보냈다
    assert again.upbit.order_state(uid) == "cancel"
    assert len({body["identifier"] for body in sent}) == len(sent)


# --- H3: AI가 실패하거나 쉰 회차에는 새 주문이 없다 --------------------


@pytest.mark.scenario("H3")
@pytest.mark.parametrize("outcome", ["failed", "timeout", "search"])
def test_h3_paper_a_failed_or_skipped_round_makes_no_new_order_and_only_cleans_up(
    build_paper: Callable[..., PaperRig], outcome: str
) -> None:
    sell = order_seed(AAA, OrderSide.SELL, OrderKind.LIMIT, D(1100), "4")
    rig = build_paper(seed=seeds(holding_seed(AAA, "10", "900"), sell))
    result = {
        "failed": failed(),
        "timeout": timeout(),
        "search": answered(wrong_header_answers(AAA)),
    }[outcome]
    rig.runner.plan(AAA, result)
    rig.start()
    before = rig.rows("SELECT id FROM orders")
    rig.round()
    rows = rig.rows("SELECT side, state FROM orders ORDER BY id")
    assert len(rows) == len(before)  # 새 주문이 없다
    assert [state for _side, state in rows] == ["canceled"]  # 걸린 주문의 정리(취소)만 있다
    texts = [a.text for a in rig.alerts() if a.code == "A-17"]
    assert len(texts) == 1  # 쉰 까닭의 알림이 하나다
    assert texts[0].endswith(STOP_ONLY_LEFT)  # 매도 주문을 취소했으니 손절만 남았다


@pytest.mark.scenario("H3")
@pytest.mark.parametrize("outcome", ["failed", "timeout", "search"])
def test_h3_live_a_failed_or_skipped_round_sends_no_new_order_and_only_cancels(
    build: Callable[..., LiveRig], outcome: str
) -> None:
    rig = running(build)
    plan(rig, direction="오를 것", buy_price="990")
    rig.round()
    (first,) = stored_uids(rig)
    assert len(rig.upbit_calls(*ORDERS)) == 1
    result = {
        "failed": failed(),
        "timeout": timeout(),
        "search": answered(wrong_header_answers(AAA)),
    }[outcome]
    rig.runner.plan(AAA, result)
    rig.round()
    assert len(rig.upbit_calls(*ORDERS)) == 1  # 새 주문이 없다
    assert rig.upbit.order_state(first) == "cancel"  # 걸린 주문의 정리(취소)만 있다
    assert [row[3] for row in rig.live_orders()] == ["canceled"]
    assert [a.code for a in rig.alerts()].count("A-17") == 1  # 쉰 까닭의 알림이 하나다
