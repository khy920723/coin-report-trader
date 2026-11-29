"""M5 명세 6절 F5~F15, F24, F34: 실거래의 주문 내기, 응답이 없을 때, 체결, 오류 멈춤, 대조.

진짜 자료 스레드(`DataWorker`)에 가짜 업비트(`FakeUpbitTransport`), 가짜 시세, 가짜 실행기, 가짜
보관소, 가짜 시계를 잇는다. 업비트, 진짜 `claude`, 진짜 `keyring`, 네트워크를 쓰지 않는다. 값은
모두 만든 값이다. 실거래의 체결은 `SqlLiveFills`(진짜 저장 함수를 부름)로 쓴다.

실거래 회차는 사용자 멈춤을 풀고(`worker.resume_user()`) 가짜 실행기에 답을 정한 뒤 돈다. 가짜
업비트가 받은 요청은 `rig.upbit.requests`(`rig.upbit_calls`)로 세고, `auth`가 `None`이면 가짜가
서명과 `query_hash`를 검사해 통과시킨 것이다.

표와 다르게 맞춘 값은 없다. 표의 기본(예산 100,000원, 하루 손실 한도 3,000원, 수수료율 0.0005,
최소 주문 금액 5,000원)이 그대로 성립한다. 다만 아래는 표의 글을 시험이 쓰는 모양으로 옮긴 것이다.

- F8, F9, F10: 같은 코인의 둘째 회차에는 지난 회차의 결과 글(`result_text`)과 근거 줄(`PARTS`)을
  함께 답한다(앞 회차가 있으면 가짜 실행기의 답이 그것을 견주기 때문이다).
- F14: 걸린 프로그램 주문 둘은 코인 둘(`KRW-AAA`, `KRW-BBB`)에 하나씩이고, 예산은 두 코인이
  나눠 쓰도록 200,000원, 50%씩으로 했다(코인마다 매수 금액이 예산 하나로 막히지 않도록).
- F13: '회차의 두 주문'도 같은 코인 둘이고 같은 예산이다.
"""

import hashlib
import json
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from acceptance.m5_f_support import LiveWindow, live_window_builder
from fakes.ai import answered, good_answers
from fakes.live_rig import AAA, BBB, LiveRig, SqlLiveFills, live_rig_builder
from fakes.trade_rig import PARTS, SAFETY
from fakes.upbit import CANCEL_FAILS, NoResponse, Reply
from fakes.vault import FakeVault

from coin_report_trader.app.data_thread import DataWorker
from coin_report_trader.core import (
    ErrorPauseCause,
    LiveConfirmView,
    LiveSettings,
    Mode,
    TodayView,
)
from coin_report_trader.core.ports import TransportError, TransportResponse
from coin_report_trader.vault import UPBIT_ACCESS_KEY_NAME, UPBIT_SECRET_KEY_NAME

D = Decimal
ORDERS = ("POST", "/v1/orders")
ORDER = "/v1/order"
OPEN_LIST = ("GET", "/v1/orders/open")
ACCOUNTS = ("GET", "/v1/accounts")
TWO_COINS = LiveSettings(
    budget=D(200_000),
    coin_ratios={AAA: D(50), BBB: D(50)},
    daily_loss_limit=D(3000),
)
"""코인 둘이 예산을 나눠 쓰는 실거래 설정(모듈 설명의 F13, F14)."""


@pytest.fixture
def build(tmp_path: Path) -> Iterator[Callable[..., LiveRig]]:
    yield from live_rig_builder(tmp_path)


@pytest.fixture
def build_window(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., LiveWindow]]:
    yield from live_window_builder(tmp_path, qapp)


def running(build: Callable[..., LiveRig], **kwargs: Any) -> LiveRig:
    """실거래로 켜고 '멈춤 풀기'까지 한 틀(켜기와 확인은 F3이 본다)."""
    rig = build(mode=Mode.LIVE, **kwargs)
    rig.start()
    rig.worker.resume_user()
    rig.settle()
    return rig


def plan(rig: LiveRig, market: str, *, previous: bool = False, **kwargs: Any) -> None:
    """그 코인의 가짜 실행기 답(기본은 '오를 것', 예측 1,010, 매수 제안가 990). 같은 코인의 앞
    회차가 있으면(`previous`) 지난 결과와 근거 줄도 함께 답한다."""
    up = kwargs.get("direction", "오를 것") == "오를 것"
    kwargs.setdefault("predicted", "1010" if up else "990")
    kwargs.setdefault("buy_price", "990")
    if previous:
        kwargs.update(result_text="지난 결과", compared=PARTS)
    rig.runner.plan(market, lambda req: answered(good_answers(market, **kwargs)))


def order_bodies(rig: LiveRig) -> list[dict[str, str]]:
    return [json.loads(r.body or "{}") for r in rig.upbit_calls(*ORDERS)]


def stored_uid(rig: LiveRig) -> str:
    """가장 나중에 저장한 실거래 주문의 식별값."""
    (row,) = rig.query("SELECT uid FROM orders WHERE mode = 'live' ORDER BY id DESC LIMIT 1")
    return str(row[0])


def a23_texts(rig: LiveRig) -> list[str]:
    return [a.text for a in rig.alerts() if a.code == "A-23"]


# --- 주문 내기(3.6.2), F5 --------------------------------------------------------------------


@pytest.mark.scenario("F5")
def test_f5_a_live_round_sends_one_limit_buy_with_our_identifier(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build)
    assert rig.sink.of(LiveConfirmView) == []  # 이 틀은 확인 창을 한 번도 열지 않았다
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()

    (request,) = rig.upbit_calls(*ORDERS)  # 한 번만 간다
    (body,) = order_bodies(rig)
    uid = stored_uid(rig)
    assert UUID(uid).version == 4  # 저장한 식별값(`uuid4`의 글)
    assert body["identifier"] == uid
    assert body["smp_type"] == "cancel_maker"
    assert (body["market"], body["side"], body["ord_type"]) == (AAA, "bid", "limit")
    assert D(body["price"]) == D(990)
    assert D(body["volume"]) == D("20.20202020")
    assert "origin" not in request.header_names
    assert request.auth is None  # 가짜가 서명과 `query_hash`를 검사해 통과시켰다
    fields = json.loads(request.body or "{}", object_pairs_hook=list)
    sent_text = "&".join(f"{key}={value}" for key, value in fields)
    assert request.query_hash == hashlib.sha512(sent_text.encode("utf-8")).hexdigest()
    assert rig.query("SELECT mode, state, sent, price, qty FROM orders WHERE uid = ?", uid) == [
        ("live", "open", 1, "990", "20.20202020")
    ]
    assert rig.upbit.order_state(uid) == "wait"  # 거래소에 걸렸다
    # 주문 전에 사용자가 누른 것이 없다: 멈춤을 푼 것 말고는 회차 하나가 그대로 주문까지 갔다
    assert rig.sink.of(LiveConfirmView) == []
    assert rig.query("SELECT mode FROM rounds ORDER BY id DESC LIMIT 1") == [("live",)]


# --- 응답이 없을 때(3.6.3, 5.6절의 중복 없음), F6, F7, F34 -------------------------------------


@pytest.mark.scenario("F6")
def test_f6_an_order_received_without_a_reply_is_queried_by_its_identifier(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build)
    rig.upbit.script(NoResponse(sent=True), method="POST", path="/v1/orders")
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()
    uid = stored_uid(rig)
    assert len(rig.upbit_calls(*ORDERS)) == 1  # 다시 보내지 않았다
    queries = rig.upbit_calls("GET", ORDER)
    assert queries
    assert {q.query for q in queries} == {f"identifier={uid}"}  # 그 식별값으로 조회했다
    assert rig.upbit.order_state(uid) == "wait"  # 가짜는 받아 둔 주문이다
    assert rig.live_orders() == [(AAA, "buy", "limit", "open", 1)]


class _Lost:
    """주문 생성의 첫 요청을 가짜에 넘기지 않고 응답도 없이 끝내는 운반: 보냈는지는 모르지만
    가짜는 주문을 받지 않았다(조회도 "없음")."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.lost = 0

    def request(self, method: str, path: str, **kwargs: Any) -> TransportResponse:
        if (method, path) == ORDERS and not self.lost:
            self.lost += 1
            raise TransportError(timeout=True, sent=True)
        response: TransportResponse = self.inner.request(method, path, **kwargs)
        return response


@pytest.mark.scenario("F7")
def test_f7_an_order_never_received_is_unconfirmed_then_not_sent_after_600_seconds(
    build: Callable[..., LiveRig],
) -> None:
    rig = build(mode=Mode.LIVE)
    lost = _Lost(rig.upbit)
    rig.worker._transport = lost  # type: ignore[assignment]
    rig.start()
    rig.worker.resume_user()
    rig.settle()
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()
    assert lost.lost == 1
    uid = stored_uid(rig)
    assert rig.upbit.order_state(uid) is None  # 가짜는 주문을 받지 않았고 조회도 "없음"이다
    assert rig.live_orders() == [(AAA, "buy", "limit", "unconfirmed", 1)]
    for minute in range(1, 10):  # 600초가 지나기 전에는 그대로다
        rig.advance(60)
        assert rig.live_orders() == [(AAA, "buy", "limit", "unconfirmed", 1)], minute
    rig.advance(60)  # 10분째
    assert rig.live_orders() == [(AAA, "buy", "limit", "not_sent", 1)]
    # 그동안 그 코인의 새 매수도, 같은 주문의 다시 보내기도 없다(가짜 업비트에는 주문 요청이 없다)
    assert rig.upbit_calls(*ORDERS) == []
    assert rig.query("SELECT count(*) FROM orders WHERE mode = 'live'") == [(1,)]


class _ReplyReplaced:
    """주문 생성의 첫 응답만 바꿔 주는 운반: 가짜는 주문을 받아 걸어 둔 뒤 응답만 (1) 읽을 수 없는
    2xx, (2) 500으로 바뀐다."""

    def __init__(self, inner: Any, status: int) -> None:
        self.inner = inner
        self.status = status
        self.replaced = False

    def request(self, method: str, path: str, **kwargs: Any) -> TransportResponse:
        response: TransportResponse = self.inner.request(method, path, **kwargs)
        if (method, path) == ORDERS and not self.replaced:
            self.replaced = True
            return TransportResponse(status=self.status, headers=response.headers, text="{")
        return response


@pytest.mark.scenario("F34")
@pytest.mark.parametrize("status", [200, 500], ids=["unreadable-2xx", "server-error-500"])
def test_f34_an_unreadable_or_server_error_reply_is_queried_and_open_not_failed(
    build: Callable[..., LiveRig], status: int
) -> None:
    rig = build(mode=Mode.LIVE)
    replaced = _ReplyReplaced(rig.upbit, status)
    rig.worker._transport = replaced  # type: ignore[assignment]
    rig.start()
    rig.worker.resume_user()
    rig.settle()
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()
    uid = stored_uid(rig)
    assert replaced.replaced
    assert len(rig.upbit_calls(*ORDERS)) == 1  # 다시 보내지 않았다
    queries = rig.upbit_calls("GET", ORDER)
    assert queries
    assert {q.query for q in queries} == {f"identifier={uid}"}
    assert rig.upbit.order_state(uid) == "wait"  # 가짜는 주문을 받아 둔 채다
    assert rig.live_orders() == [(AAA, "buy", "limit", "open", 1)]  # FAILED가 아니다
    assert rig.query("SELECT error_name FROM orders WHERE uid = ?", uid) == [(None,)]


# --- 부분 체결과 체결 쓰기(3.6.4), F8 -------------------------------------------------------------


@pytest.mark.scenario("F8")
def test_f8_partial_fills_are_written_once_each_and_the_rest_stays_a_holding(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build, holdings={"AAA": (D(10), D(1000))})
    plan(rig, AAA, direction="내릴 것", sell_price="1010")
    rig.round()
    uid = stored_uid(rig)
    assert rig.live_orders() == [(AAA, "sell", "limit", "open", 1)]
    assert rig.query("SELECT qty, avg_price_at_send FROM orders WHERE uid = ?", uid) == [
        ("10", "1000")
    ]

    # 걸린 매도 10개를 가짜가 2개씩 두 번 체결한다. 1분 점검이 체결마다 한 줄씩 쓴다.
    rig.upbit.fill(uid, D(2), price=D(1010))
    rig.advance(60)
    assert len(rig.query("SELECT id FROM fills WHERE mode = 'live'")) == 1
    rig.upbit.fill(uid, D(2), price=D(1010))
    rig.advance(60)
    rig.advance(60)  # 다시 조회해도 같은 체결을 두 번 쓰지 않는다
    assert len(rig.query("SELECT id FROM fills WHERE mode = 'live'")) == 2

    # 다음 회차의 정리가 남은 6개를 취소해 주문이 끝난다
    plan(rig, AAA, previous=True, direction="오를 것", buy_price="990")
    rig.round()
    assert rig.upbit.order_state(uid) == "cancel"
    ((state, executed),) = rig.query("SELECT state, executed_qty FROM orders WHERE uid = ?", uid)
    assert (state, D(executed)) == ("canceled", D(4))
    fills = rig.query(
        "SELECT qty, fee, realized_pnl, trade_key FROM fills WHERE mode = 'live' ORDER BY id"
    )
    # 3.6.4의 식: 2 × 1,010 − 1.01 − 2 × 1,000 × (1 + 0.0005) = 17.99
    assert [(D(qty), D(fee), D(pnl)) for qty, fee, pnl, _ in fills] == [
        (D(2), D("1.01"), D("17.99")),
        (D(2), D("1.01"), D("17.99")),
    ]
    assert len({key for *_, key in fills}) == 2  # 체결마다 다른 키
    assert sum(D(qty) for qty, *_ in fills) == D(executed)
    # 남은 6개가 보유다(거래소의 계정에 그대로 있고 묶이지 않았다)
    assert rig.upbit.balances()["AAA"] == (D(6), D(0))


# --- 정리의 취소 실패(5.6절), F9 -----------------------------------------------------------------


@pytest.mark.scenario("F9")
def test_f9_a_cancel_refused_in_the_cleanup_keeps_the_coin_from_buying(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build)
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()
    first = stored_uid(rig)
    rig.upbit.script(*[CANCEL_FAILS] * 4, method="DELETE", path=ORDER)
    plan(rig, AAA, previous=True, direction="오를 것", buy_price="990")
    rig.round()
    assert len(rig.upbit_calls(*ORDERS)) == 1  # 새 매수를 내지 않았다
    assert rig.upbit.order_state(first) == "wait"  # 취소는 거절되었다
    assert rig.upbit_calls("DELETE", ORDER)  # 취소를 시도했다
    assert rig.query("SELECT state FROM orders WHERE uid = ?", first) == [("open",)]
    (row,) = rig.query("SELECT order_id, no_order_reason FROM reports ORDER BY id DESC LIMIT 1")
    assert row == (None, "확인 안 된 주문")  # "확인 안 됨"의 차례다


@pytest.mark.scenario("F9")
def test_f9_a_judged_sell_uses_the_freshly_read_available_quantity(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build)
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()
    first = stored_uid(rig)
    rig.upbit.fill(first, D(5), price=D(990))  # 걸린 매수가 일부 체결되어 가진 수량이 5개다
    rig.upbit.script(*[CANCEL_FAILS] * 4, method="DELETE", path=ORDER)
    plan(rig, AAA, previous=True, direction="내릴 것", sell_price="1010")
    rig.round()
    bodies = order_bodies(rig)
    assert len(bodies) == 2  # 매수는 다시 나가지 않았고, 매도 하나가 나갔다
    assert (bodies[1]["side"], bodies[1]["market"]) == ("ask", AAA)
    assert D(bodies[1]["volume"]) == D(5)  # 새로 읽은 주문 가능 수량(걸린 매수의 20.2개가 아니다)
    assert rig.query("SELECT state FROM orders WHERE uid = ?", first) == [("open",)]
    assert rig.upbit.order_state(first) == "wait"


# --- 주문 거절(3.5.5), F10 --------------------------------------------------------------------


@pytest.mark.scenario("F10")
def test_f10_a_rejected_order_is_failed_with_its_name_and_judged_again_next_round(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build)
    rig.upbit.script(Reply(400, "insufficient_funds_bid"), method="POST", path="/v1/orders")
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()
    assert rig.query("SELECT state, error_name, sent FROM orders WHERE mode = 'live'") == [
        ("failed", "잔고 부족", 1)
    ]
    status = rig.status()
    assert status.error_paused is False  # 오류 멈춤이 아니다
    assert "A-23" not in rig.codes()
    assert rig.upbit.order_state(stored_uid(rig)) is None  # 거절된 주문은 거래소에 없다
    # 다음 회차에 다시 판단한다
    plan(rig, AAA, previous=True, direction="오를 것", buy_price="990")
    rig.round()
    assert len(rig.upbit_calls(*ORDERS)) == 2
    assert [row[:2] for row in rig.query("SELECT state, error_name FROM orders ORDER BY id")] == [
        ("failed", "잔고 부족"),
        ("open", None),
    ]
    assert rig.status().error_paused is False


# --- 오류 멈춤(3.5.5), F11, F12 ------------------------------------------------------------------


@pytest.mark.scenario("F11")
def test_f11_a_418_in_the_minute_check_is_an_error_pause_with_the_block_time(
    build_window: Callable[..., LiveWindow],
) -> None:
    live = build_window(mode=Mode.LIVE)
    rig = live.rig
    rig.worker.resume_user()
    live.settle()
    assert not rig.status().error_paused
    rig.upbit.script(Reply(418, headers={"Retry-After": "120"}), method="GET", path="/v1/accounts")
    rig.advance(60)  # 1분 점검
    live.settle()

    status = rig.status()
    assert status.error_paused is True
    assert status.error_cause is ErrorPauseCause.EXCHANGE
    assert status.error_detail == "일시 차단"
    assert status.stop_loss_off is True
    assert status.blocked_until is not None
    assert (status.blocked_until - rig.clock.now()).total_seconds() == pytest.approx(120, abs=1)
    assert a23_texts(rig) == [
        "거래소 오류(일시 차단)로 오류 멈춤에 들어갔습니다. 지금 손절이 동작하지 않습니다."
    ]
    # 화면: "지금 손절이 동작하지 않음", 차단 시각 전에는 "오류 멈춤 풀기"가 흐리다
    assert live.label("tradeBandStopOff") == "지금 손절이 동작하지 않음"
    assert live.button("resumeErrorButton").isVisibleTo(live.window)
    assert not live.button("resumeErrorButton").isEnabled()
    rig.worker.resume_error()  # 차단 시각 전에는 풀리지 않는다
    live.settle()
    assert rig.status().error_paused is True
    assert not live.button("resumeErrorButton").isEnabled()


@pytest.mark.scenario("F12")
def test_f12_an_expired_key_is_an_error_pause_and_no_round_or_stop_loss_runs(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build)
    rig.upbit.script(Reply(401, "expired_access_key"), method="GET", path="/v1/accounts")
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()
    status = rig.status()
    assert (status.error_paused, status.error_cause, status.error_detail) == (
        True,
        ErrorPauseCause.EXCHANGE,
        "키 만료",
    )
    assert status.stop_loss_off is True
    assert a23_texts(rig) == [
        "거래소 오류(키 만료)로 오류 멈춤에 들어갔습니다. 지금 손절이 동작하지 않습니다."
    ]
    # 풀기 전에는 회차와 손절이 없다: 회차를 돌리려는 시각이 지나도, 1분 점검이 돌아도 요청이 없다
    requests = len(rig.upbit.requests)
    rounds = rig.query("SELECT count(*) FROM rounds WHERE mode = 'live'")
    rig.advance(60)
    rig.advance(3600)
    rig.advance(3600)
    assert len(rig.upbit.requests) == requests
    assert rig.upbit_calls(*ORDERS) == []
    assert rig.query("SELECT count(*) FROM rounds WHERE mode = 'live'") == rounds
    assert len(a23_texts(rig)) == 1  # 알림은 들어갈 때 한 번이다


# --- 요청 한도(3.5.3), F13 -------------------------------------------------------------------


@pytest.mark.scenario("F13")
def test_f13_sec_zero_holds_the_order_group_until_the_next_second(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build, coins=(AAA, BBB), live=TWO_COINS)
    rig.upbit.set_remaining("order", 0)  # 주문 그룹의 모든 응답이 `sec=0`
    plan(rig, AAA, direction="오를 것", buy_price="990")
    plan(rig, BBB, direction="오를 것", buy_price="990")
    rig.round()
    first, second = rig.upbit_calls(*ORDERS)  # 회차의 두 주문
    assert first.monotonic is not None
    assert second.monotonic is not None
    assert second.monotonic - first.monotonic >= 1.0  # 다음 초까지 내지 않았다
    assert {first.auth, second.auth} == {None}
    assert len(rig.live_orders()) == 2


@pytest.mark.scenario("F13")
def test_f13_a_429_on_an_order_goes_to_a_query_after_the_next_second_without_sending_again(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build, coins=(AAA, BBB), live=TWO_COINS)
    rig.upbit.script(Reply(429), method="POST", path="/v1/orders")
    plan(rig, AAA, direction="오를 것", buy_price="990")
    plan(rig, BBB, direction="오를 것", buy_price="990")
    rig.round()
    first, second = rig.upbit_calls(*ORDERS)  # 회차의 두 주문, 다시 보낸 것은 없다
    assert first.monotonic is not None
    assert second.monotonic is not None
    # 429를 받은 주문 그룹은 다음 초까지 비운다: 둘째 주문은 그 뒤에 나갔다
    assert second.monotonic - first.monotonic >= 1.0
    bodies = order_bodies(rig)
    assert bodies[0]["identifier"] != bodies[1]["identifier"]
    wanted = f"identifier={bodies[0]['identifier']}"
    queries = [q for q in rig.upbit_calls("GET", ORDER) if q.query == wanted]
    assert queries  # 429를 받은 주문은 다시 보내지 않고 그 식별값으로 조회했다
    assert rig.upbit.order_state(bodies[0]["identifier"]) is None  # 가짜는 429에 만들지 않았다
    assert rig.query("SELECT market, state FROM orders WHERE mode = 'live' ORDER BY id") == [
        (bodies[0]["market"], "unconfirmed"),
        (bodies[1]["market"], "open"),
    ]
    assert rig.status().error_paused is False


# --- 켤 때의 대조(3.6.5), F14 ------------------------------------------------------------------


class _ProbeVault(FakeVault):
    """키를 읽는 때 가짜 업비트가 받은 요청의 수를 적는 가짜 보관소."""

    def __init__(self, values: dict[str, str], rig: LiveRig) -> None:
        super().__init__(values)
        self._rig = rig
        self.reads: list[tuple[str, int]] = []

    def get(self, name: str) -> str | None:
        self.reads.append((name, len(self._rig.upbit.requests)))
        return super().get(name)


def restart(rig: LiveRig, request: pytest.FixtureRequest) -> tuple[LiveRig, _ProbeVault]:
    """앱을 끄고 켠다: 같은 DB, 가짜 업비트, 시계로 새 자료 스레드를 띄운다(보관소는 읽는 때를 적는
    것으로 바꾼다). 새 스레드는 시험이 끝나면 멈춘다(남으면 다른 시험의 스레드 셈을 흐린다)."""
    rig.worker.stop()
    rig.worker.join(SAFETY)
    rig.sink.items.clear()
    vault = _ProbeVault(rig.vault.values, rig)
    worker = DataWorker(
        database_file=rig.db,
        logs_dir=rig.db.parent / "logs",
        clock=rig.clock,
        quote=rig.quote,
        sink=rig.sink,
        ai=rig.runner,
        sessions_root=rig.db.parent / "ai-sessions",
        vault=vault,
        exchange_transport=rig.upbit,
    )
    worker._live_fill_store = SqlLiveFills()
    again = LiveRig(
        worker, rig.sink, rig.clock, rig.quote, rig.runner, rig.db, upbit=rig.upbit, vault=vault
    )
    request.addfinalizer(lambda: (worker.stop(), worker.join(SAFETY)))
    again.start()
    return again, vault


@pytest.mark.scenario("F14")
def test_f14_a_restart_reads_the_key_reconciles_and_keeps_the_direct_order(
    build: Callable[..., LiveRig], request: pytest.FixtureRequest
) -> None:
    rig = running(build, coins=(AAA, BBB), live=TWO_COINS, holdings={"AAA": (D(5), D(900))})
    plan(rig, AAA, direction="오를 것", buy_price="990")
    plan(rig, BBB, direction="오를 것", buy_price="990")
    rig.round()
    assert [row[3] for row in rig.live_orders()] == ["open", "open"]  # 걸린 프로그램 주문 둘
    uids = {str(row[0]) for row in rig.query("SELECT uid FROM orders WHERE mode = 'live'")}
    rig.upbit.add_direct_order(AAA, "ask", D(1100), D(2))  # 직접 건 주문 하나
    before = len(rig.upbit.requests)

    again, vault = restart(rig, request)  # 앱을 끄고 켠다

    calls = again.upbit.requests[before:]
    names = [(r.method, r.path) for r in calls]
    # 1. 키 읽기: 가짜 업비트에 첫 요청이 가기 전에 두 값을 읽었다
    assert {name for name, _ in vault.reads} >= {UPBIT_ACCESS_KEY_NAME, UPBIT_SECRET_KEY_NAME}
    assert min(count for _, count in vault.reads) == before
    # 2. 대조: 목록, 그 다음 저장한 식별값마다 조회
    lists = [i for i, name in enumerate(names) if name == OPEN_LIST]
    order_queries = [r.query for r in calls if (r.method, r.path) == ("GET", ORDER)]
    first_query = next(i for i, name in enumerate(names) if name == ("GET", ORDER))
    assert lists
    assert first_query > lists[0]
    assert {q.removeprefix("identifier=") for q in order_queries} >= uids  # 주문마다 조회
    # 3. 손절 점검: 대조의 조회가 끝난 뒤의 계정 읽기
    last_query = max(i for i, name in enumerate(names) if name == ("GET", ORDER))
    assert any(i > last_query for i, name in enumerate(names) if name == ACCOUNTS)
    # 직접 건 주문은 취소하지 않고, 프로그램 주문도 그대로 걸려 있다
    assert names.count(("DELETE", ORDER)) == 0
    assert [row[3] for row in again.live_orders()] == ["open", "open"]
    assert [again.upbit.order_state(uid) for uid in uids] == ["wait", "wait"]
    # A-6은 한 번이다(상태가 바뀔 때 한 번)
    assert again.codes().count("A-6") == 1
    (a6,) = [a for a in again.alerts() if a.code == "A-6"]
    assert (a6.coin, a6.text) == (AAA, "직접 걸어 둔 주문에 묶인 2.0은 팔 수 없습니다.")
    again.advance(60)
    assert again.codes().count("A-6") == 1
    assert again.upbit_calls("DELETE", ORDER) == []


@pytest.mark.scenario("F14")
@pytest.mark.parametrize("reconcile_fails", [True, False], ids=["reconcile-fails", "control"])
def test_f14_no_round_runs_before_the_reconcile_is_done(
    build: Callable[..., LiveRig], reconcile_fails: bool, request: pytest.FixtureRequest
) -> None:
    """대조가 계속 실패하면 회차의 때가 지나도 회차가 없다. 같은 틀에서 대조가 되면 회차가
    돈다(`control`: 이 틀에서 회차가 막히는 까닭이 다른 데 있지 않다는 것)."""
    rig = running(build, holdings={"AAA": (D(5), D(900))})
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()
    uid = stored_uid(rig)
    rounds = rig.query("SELECT count(*) FROM rounds WHERE mode = 'live'")
    rig.worker.stop()
    rig.worker.join(SAFETY)
    rig.clock.advance(3500)  # 앱이 꺼져 있다가, 다음 회차의 때(1시간 뒤) 2분 앞에서 켠다
    # 켤 때의 대조가 계속 실패한다(걸린 주문 조회가 서버 오류)
    if reconcile_fails:
        rig.upbit.script(*[Reply(500)] * 40, method="GET", path=ORDER)
    plan(rig, AAA, previous=True, direction="오를 것", buy_price="990")
    before = len(rig.upbit.requests)
    again, _ = restart(rig, request)
    due = again.status().next_round_utc
    assert due is not None
    assert again.clock.now() < due
    again.advance(60)
    again.advance(60)
    again.advance(60)  # 회차의 때가 지났다
    assert again.clock.now() > due
    calls = [(r.method, r.path) for r in again.upbit.requests[before:]]
    assert again.status().error_paused is False
    if not reconcile_fails:
        assert again.query("SELECT count(*) FROM rounds WHERE mode = 'live'") != rounds
        return
    assert ORDERS not in calls  # 대조가 끝나기 전에는 새 주문이 없다
    assert ("DELETE", ORDER) not in calls  # 회차의 정리도 없다
    assert again.query("SELECT count(*) FROM rounds WHERE mode = 'live'") == rounds
    assert calls.count(("GET", ORDER)) >= 3  # 다음 1분 점검마다 걸린 주문을 다시 조회한다
    assert again.upbit.order_state(uid) == "wait"


# --- 외부 변동(3.6.6), F15 -----------------------------------------------------------------------


@pytest.mark.scenario("F15")
def test_f15_an_outside_change_is_one_a22_and_a_row_after_the_program_share(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build, holdings={"AAA": (D(3), D(900))})  # 앞 계정: KRW-AAA 3개
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()
    uid = stored_uid(rig)
    rig.upbit.fill(uid, D(1), price=D(990))  # 그 사이 프로그램 체결 1개
    with rig.upbit._lock:
        rig.upbit._coins["AAA"][0] += D(2)  # 밖에서 2개: 지금 6개
    assert rig.upbit.balances()["AAA"][0] == D(6)
    rig.advance(60)  # 계정 읽기

    assert rig.codes().count("A-22") == 1
    assert rig.query("SELECT mode, market, qty_delta FROM external_changes") == [
        ("live", AAA, "2.00000000")
    ]
    (a22,) = [a for a in rig.alerts() if a.code == "A-22"]
    assert (a22.coin, a22.text) == (AAA, "프로그램이 내지 않은 잔고 변화가 있었습니다(외부 변동).")
    assert rig.query("SELECT market, balance FROM live_snapshots WHERE market = ?", AAA) == [
        (AAA, "6")
    ]
    rig.advance(60)  # 같은 값을 다시 읽어도 더 생기지 않는다
    assert rig.codes().count("A-22") == 1
    assert len(rig.query("SELECT id FROM external_changes")) == 1

    with rig.upbit._lock:
        rig.upbit._krw += D(5000)  # 원화가 바뀜
    rig.advance(60)
    krw = [a for a in rig.alerts() if a.code == "A-22" and a.coin is None]
    assert [a.text for a in krw] == [
        "원화: 프로그램이 내지 않은 잔고 변화가 있었습니다(외부 변동)."
    ]
    assert rig.query("SELECT market, qty_delta FROM external_changes ORDER BY id")[-1] == (
        "KRW",
        "5000",
    )
    assert rig.codes().count("A-22") == 2


# --- 원화 잔고와 직접 산 보유(3.6.1), F24 ------------------------------------------------------


@pytest.mark.scenario("F24")
def test_f24_too_little_krw_is_a11_and_no_order_even_a_smaller_one(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build, krw=D(15_000))
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()
    assert rig.upbit_calls(*ORDERS) == []  # 줄인 금액의 주문도 없다
    assert rig.live_orders() == []
    assert rig.query("SELECT no_order_reason FROM reports WHERE mode = 'live'") == [
        ("원화 잔고가 모자람",)
    ]
    (a11,) = [a for a in rig.alerts() if a.code == "A-11"]
    assert (a11.coin, a11.text) == (AAA, "원화 잔고가 모자라 이번 회차에 사지 않았습니다.")
    assert ("A-11", "live") in rig.query("SELECT code, mode FROM alerts")


@pytest.mark.scenario("F24")
def test_f24_enough_krw_buys_the_first_buy_amount(build: Callable[..., LiveRig]) -> None:
    rig = running(build, krw=D(30_000))
    plan(rig, AAA, direction="오를 것", buy_price="990")
    rig.round()
    (body,) = order_bodies(rig)
    assert body["side"] == "bid"
    assert abs(D(body["price"]) * D(body["volume"]) - D(20_000)) < 1  # 20,000원어치
    assert "A-11" not in rig.codes()


@pytest.mark.scenario("F24")
def test_f24_a_directly_bought_holding_below_the_stop_line_is_sold_at_market(
    build: Callable[..., LiveRig],
) -> None:
    rig = running(build, holdings={"AAA": (D(10), D(900))})  # 사용자가 직접 산 10개(평균 900)
    assert rig.upbit_calls(*ORDERS) == []  # 현재가 1,000이면 손절선 855 위다
    rig.quote.set_prices({AAA: D(850), BBB: D(1000)})
    rig.upbit.set_market_price(AAA, D(850))
    rig.advance(60)  # 1분 점검(현재가 850이 손절선 855 이하)
    (body,) = order_bodies(rig)
    assert (body["market"], body["side"], body["ord_type"]) == (AAA, "ask", "market")
    assert D(body["volume"]) == D(10)  # 직접 산 10개 모두
    assert "price" not in body
    assert rig.query("SELECT reason, state FROM orders WHERE mode = 'live'") == [
        ("stop_loss", "filled")
    ]
    # 10 × 850 − 4.25 − 10 × 900 × (1 + 0.0005) = −508.75(주문을 낼 때의 평균 매수가 900)
    ((pnl,),) = rig.query("SELECT realized_pnl FROM fills WHERE mode = 'live'")
    assert D(pnl) == D("-508.75")
    assert rig.sink.of(TodayView)[-1].realized_pnl == D("-508.75")
