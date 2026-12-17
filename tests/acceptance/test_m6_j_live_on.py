"""메뉴 나누기 명세 6절 J1, J2, J4, J5, J8: 실거래 켜기의 조건과 차례, 모의매매 멈춤, 끄기.

진짜 창과 진짜 자료 스레드(`DataWorker`)를 잇고 바깥은 가짜(업비트, 시세, 실행기, 보관소, 시계)로
둔다. 업비트, 진짜 `claude`, 진짜 `keyring`, 네트워크를 쓰지 않는다. 사람이 하는 일은 창의 칸과
단추로 하고, 확인 창은 `LiveConfirmProbe`나 `set_confirm_handler`가 대신한다. 값은 모두 만든 값이다.

처음 상태(J1): 모의매매, 멈춤 아님, 고른 코인이 모두 N회 이상, 키 있음, 실거래 설정을 다 넣음,
모의매매의 전량 매도 기록 없음, 가짜 업비트의 계정이 예산 이상(`paused=False, sold=False`).
"""

from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.m3_d_support import holding_seed, order_seed, seeds
from acceptance.m5_f_support import (
    ACCOUNTS,
    CONNECT,
    ORDERS,
    LiveConfirmProbe,
    LiveWindow,
    live_window_builder,
)
from fakes.ai import answered, good_answers
from fakes.live_rig import AAA
from fakes.upbit import Reply
from PySide6.QtWidgets import QWidget

from coin_report_trader.core import (
    HistoryTab,
    HistoryView,
    Mode,
    OrderKind,
    OrderSide,
    ScreenId,
    TradeStatusView,
)

D = Decimal
J1_STATE: dict[str, Any] = {"paused": False, "sold": False}
"""J1의 처음 상태: 멈춤 아님, 모의매매의 전량 매도 기록 없음."""
BLOCK_NO_KEY = "업비트 키가 없습니다"
BLOCK_NO_SETTINGS = "실거래 설정(예산, 코인별 투자 비율, 하루 손실 한도)을 넣어야 합니다"
CONFIRM_TITLE = "실거래를 켤까요?"
PAPER_STOP_LINE = (
    "확인하면 모의매매가 멈춥니다. 걸린 모의 주문은 취소되고, 모의 보유는 팔지 않고 그대로 "
    "남습니다."
)
OFF_TITLE = "모의매매로 바꿀까요?"
A20_TEXT = "실거래를 끝냈습니다. 남은 실제 보유에는 손절이 없습니다."


@pytest.fixture
def build(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., LiveWindow]]:
    yield from live_window_builder(tmp_path, qapp, screen=ScreenId.LIVE)


class Confirms:
    """확인 창(`set_confirm_handler`)을 대신하는 것: 정한 답을 주고 물은 것을 적는다."""

    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.asked: list[tuple[str, str]] = []

    def __call__(self, title: str, body: str) -> bool:
        self.asked.append((title, body))
        return self.answer


def blocks(live: LiveWindow) -> list[str]:
    """막힌 까닭(`liveBlocks`)이 보이는 줄. 보이지 않으면 빈 목록."""
    text = live.label("liveBlocks")
    return text.splitlines() if text else []


def pauses(live: LiveWindow) -> list[tuple[Any, ...]]:
    """풀리지 않은 멈춤(모드, 종류)."""
    return live.rig.query("SELECT mode, kind FROM pauses WHERE released_utc IS NULL ORDER BY id")


def paper_orders(live: LiveWindow) -> list[tuple[Any, ...]]:
    return live.rig.query("SELECT market, side, state FROM orders WHERE mode = 'paper' ORDER BY id")


def live_orders(live: LiveWindow) -> list[tuple[Any, ...]]:
    return live.rig.query("SELECT state FROM orders WHERE mode = 'live' ORDER BY id")


# --- J1: 멈춤도 전량 매도 기록도 켜는 조건이 아니다 ----


@pytest.mark.scenario("J1")
def test_j1_turns_on_without_a_pause_and_without_a_sell_all_record(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = LiveConfirmProbe(answer=True).install(monkeypatch)
    live = build(**J1_STATE)
    rig = live.rig
    assert pauses(live) == []  # 멈춤 상태가 아니다
    assert rig.query("SELECT id FROM pauses WHERE sell_all = 1") == []  # 전량 매도 기록이 없다
    assert live.label("liveModeState") == "지금 모드: 모의매매"
    assert blocks(live) == []  # 막힌 까닭이 비어 있다
    assert live.button("liveOn").isEnabled()  # 켜기 단추가 눌린다
    live.click("liveOn")
    assert len(probe.shown) == 1
    assert probe.shown[0].title == CONFIRM_TITLE
    assert rig.mode() == "live"  # 확인하면 모드가 실거래가 된다
    assert live.label("liveModeState") == "지금 모드: 실거래"
    assert rig.upbit.requests  # 가짜 업비트만 불렸다


# --- J2: 하나만 모자라면 그 까닭 하나만 보이고 켜기는 눌리지 않는다 ----


@pytest.mark.scenario("J2")
def test_j2_a_one_round_short_gives_only_that_reason(build: Callable[..., LiveWindow]) -> None:
    live = build(**J1_STATE, rounds=29)  # (가) N 하나 모자람
    assert blocks(live) == ["KRW-AAA의 모의 회차가 모자랍니다(29/30)"]
    assert not live.button("liveOn").isEnabled()
    assert live.rig.upbit.requests == []


@pytest.mark.scenario("J2")
def test_j2_no_key_gives_only_that_reason(build: Callable[..., LiveWindow]) -> None:
    live = build(**J1_STATE, key=False)  # (나) 키 없음
    assert blocks(live) == [BLOCK_NO_KEY]
    assert not live.button("liveOn").isEnabled()
    assert live.rig.upbit.requests == []


@pytest.mark.scenario("J2")
def test_j2_empty_live_settings_give_only_that_reason(build: Callable[..., LiveWindow]) -> None:
    live = build(**J1_STATE, live=None)  # (다) 실거래 설정 비어 있음
    assert blocks(live) == [BLOCK_NO_SETTINGS]
    assert not live.button("liveOn").isEnabled()
    assert live.rig.upbit.requests == []


# --- J4: 확인하면 모의매매가 멈추고 모의 주문이 취소된다 ----


def paper_state() -> Callable[[Any], None]:
    """모의 걸린 주문 둘(사는 것과 파는 것), 가상 보유 `KRW-AAA` 3개(평균 1,000원)."""
    return seeds(
        holding_seed(AAA, "3", "1000"),
        order_seed(AAA, OrderSide.BUY, OrderKind.LIMIT, D(990), "1"),
        order_seed(AAA, OrderSide.SELL, OrderKind.LIMIT, D(1100), "1"),
    )


def holding(live: LiveWindow) -> tuple[Decimal, Decimal]:
    """가상 보유 `KRW-AAA`의 (수량, 평균 매수가 = 매수 합 ÷ 매수 수량)."""
    ((qty, amount, buy_qty),) = live.rig.query(
        "SELECT qty, buy_amount_sum, buy_qty_sum FROM paper_holdings"
        " WHERE mode = 'paper' AND market = ?",
        AAA,
    )
    return D(qty), D(amount) / D(buy_qty)


def paper_record_counts(live: LiveWindow) -> tuple[int, int, int]:
    """모의 기록의 수: (보고서, 회차, 모의 주문)."""
    rig = live.rig
    return (
        len(rig.query("SELECT id FROM reports WHERE mode = 'paper'")),
        len(rig.query("SELECT id FROM rounds WHERE mode = 'paper'")),
        len(rig.query("SELECT id FROM orders WHERE mode = 'paper'")),
    )


@pytest.mark.scenario("J4")
def test_j4_confirming_stops_paper_cancels_its_two_orders_and_keeps_the_holding(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = LiveConfirmProbe(answer=True).install(monkeypatch)
    live = build(**J1_STATE, seed=paper_state())
    rig = live.rig
    assert paper_orders(live) == [(AAA, "buy", "open"), (AAA, "sell", "open")]
    assert holding(live) == (D(3), D(1000))
    before = paper_record_counts(live)
    assert pauses(live) == []
    live.click("liveOn")
    # 확인 창 본문에 모의매매가 멈춘다는 글이 있다
    ((title, body),) = [(shown.title, shown.body) for shown in probe.shown]
    assert title == CONFIRM_TITLE
    assert PAPER_STOP_LINE in body.splitlines()
    # 모의 주문 둘이 취소되고 가상 보유 3개와 평균 1,000원은 그대로다
    assert paper_orders(live) == [(AAA, "buy", "canceled"), (AAA, "sell", "canceled")]
    assert holding(live) == (D(3), D(1000))
    assert paper_record_counts(live) == before  # 보고서, 회차, 주문 기록이 남는다
    # 주문 탭에 취소로 남는다(모의매매 기록 고르기)
    rig.worker.load_history(HistoryTab.ORDERS, None, date(2026, 1, 5), Mode.PAPER)
    rig.settle()
    rows = rig.sink.of(HistoryView)[-1].rows
    assert [row.cells[-1] for row in rows] == ["취소", "취소"]
    # 모드는 실거래이고 사용자 멈춤이다
    assert rig.mode() == "live"
    assert pauses(live) == [("paper", "user")]
    status = rig.sink.of(TradeStatusView)[-1]
    assert (status.mode, status.user_paused, status.error_paused) == (Mode.LIVE, True, False)
    # 새 모의 주문은 더 나가지 않고, '멈춤 풀기' 전에는 실거래 주문도 없다
    for seconds in (60, 3600, 3600):
        rig.advance(seconds)
    live.settle()
    assert paper_orders(live) == [(AAA, "buy", "canceled"), (AAA, "sell", "canceled")]
    assert live_orders(live) == []
    assert rig.upbit_calls(*ORDERS) == []


@pytest.mark.scenario("J4")
def test_j4_the_paper_records_stay_on_the_paper_screen_and_the_history_screen(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    LiveConfirmProbe(answer=True).install(monkeypatch)
    live = build(**J1_STATE, seed=paper_state())
    live.click("liveOn")
    live.select(ScreenId.PAPER)  # 모의매매 화면: 마지막 모의 값이 남는다
    assert live.label("paperRoundsCounts") == "AAA 30/30회"
    assert live.shown("paperAccount")
    note = live.label("paperRunningNote")
    assert note == "지금은 실거래가 돌고 있습니다. 아래는 모의매매의 마지막 기록입니다."
    live.rig.worker.load_history(HistoryTab.ORDERS, None, date(2026, 1, 5), Mode.PAPER)
    live.settle()
    assert len(live.rig.sink.of(HistoryView)[-1].rows) == 2  # 기록 화면의 모의매매 기록


@pytest.mark.scenario("J4")
def test_j4_cancel_changes_nothing(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = LiveConfirmProbe(answer=False).install(monkeypatch)
    live = build(**J1_STATE, seed=paper_state())
    before = paper_record_counts(live)
    live.click("liveOn")
    assert len(probe.shown) == 1
    assert live.rig.mode() == "paper"
    assert live.label("liveModeState") == "지금 모드: 모의매매"
    assert paper_orders(live) == [(AAA, "buy", "open"), (AAA, "sell", "open")]
    assert holding(live) == (D(3), D(1000))
    assert paper_record_counts(live) == before
    assert pauses(live) == []  # 멈추지 않았다
    status = live.rig.sink.of(TradeStatusView)[-1]
    assert (status.mode, status.user_paused) == (Mode.PAPER, False)
    assert live.rig.upbit_calls(*ORDERS) == []


# --- J5: 키로 계정을 읽지 못하면 켜지지 않고 모의매매는 그대로다 ----


@pytest.mark.scenario("J5")
@pytest.mark.parametrize(
    ("reply", "error_name"),
    [
        (Reply(401, "no_authorization_ip"), "IP 미등록"),
        (Reply(401, "invalid_access_key"), "키가 맞지 않음"),
        (Reply(401, "out_of_scope"), "키 권한 부족"),
    ],
    ids=["ip-not-registered", "key-invalid", "scope"],
)
def test_j5_a_failed_account_read_does_not_turn_on_and_leaves_paper_as_it_was(
    build: Callable[..., LiveWindow],
    monkeypatch: pytest.MonkeyPatch,
    reply: Reply,
    error_name: str,
) -> None:
    probe = LiveConfirmProbe(answer=True).install(monkeypatch)
    live = build(**J1_STATE, seed=paper_state())
    rig = live.rig
    rig.upbit.script(reply, method=ACCOUNTS[0], path=ACCOUNTS[1])
    live.click("liveOn")
    assert probe.shown == []  # 확인 창이 뜨지 않는다
    # 매매(실거래) 화면의 모드 묶음에 연결하지 못했다는 글이 보인다
    assert live.label("liveModeMessage") == CONNECT.format(error_name)
    assert rig.mode() == "paper"
    assert live.label("liveModeState") == "지금 모드: 모의매매"
    # 모의 주문은 취소되지 않고 보유도 그대로다
    assert paper_orders(live) == [(AAA, "buy", "open"), (AAA, "sell", "open")]
    assert holding(live) == (D(3), D(1000))
    # 오류 멈춤에 들지 않는다
    status = rig.sink.of(TradeStatusView)[-1]
    assert (status.mode, status.error_paused) == (Mode.PAPER, False)
    assert pauses(live) == []
    assert rig.upbit_calls(*ORDERS) == []


# --- J8: 모의매매로 바꾸기는 멈춤 상태에서만 ----


def plan_buy(live: LiveWindow) -> None:
    """다음 회차에 가짜 실행기가 '오를 것', 매수 제안가 990, 예측 1,010으로 답한다."""
    live.rig.runner.plan(
        AAA,
        lambda req: answered(
            good_answers(AAA, buy_price="990", predicted="1010", result_text="지난 결과")
        ),
    )


@pytest.mark.scenario("J8")
def test_j8_without_a_pause_the_off_button_is_dim_and_the_reason_is_shown(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(mode=Mode.LIVE)
    live.click("resumeUserButton")  # 사용자 멈춤이 아니다
    assert live.shown("liveOff")
    assert not live.button("liveOff").isEnabled()
    assert live.rig.mode() == "live"
    info = live.find(QWidget, "liveModeInfo")  # 까닭은 모드 묶음의 'ⓘ'에 있다
    assert "멈춤 상태에서만" in info.toolTip()


@pytest.mark.scenario("J8")
def test_j8_with_a_pause_scr_06_10_cancels_the_program_orders_and_goes_back_to_paper(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(mode=Mode.LIVE)
    rig = live.rig
    live.click("resumeUserButton")
    plan_buy(live)
    rig.round()
    live.settle()
    ((uid, state),) = rig.query("SELECT uid, state FROM orders WHERE mode = 'live'")
    assert state == "open"
    assert rig.upbit.order_state(uid) == "wait"
    live.click("pauseButton")  # 사용자 멈춤
    paper_before = paper_record_counts(live)
    assert live.button("liveOff").isEnabled()
    confirm = Confirms(True)
    live.window.set_confirm_handler(confirm)
    live.click("liveOff")
    assert [title for title, _ in confirm.asked] == [OFF_TITLE]  # SCR-06-10
    assert rig.upbit.order_state(uid) == "cancel"  # 프로그램 주문이 취소되고
    assert live_orders(live) == [("canceled",)]
    assert rig.mode() == "paper"  # 모드가 모의매매가 되며
    (a20,) = [alert for alert in rig.alerts() if alert.code == "A-20"]  # A-20이 생긴다
    assert a20.text == A20_TEXT
    assert live.label("liveModeState") == "지금 모드: 모의매매"
    # 모의매매 화면의 기록이 이어진다
    assert paper_record_counts(live) == paper_before
    live.select(ScreenId.PAPER)
    assert live.label("paperRoundsCounts") == "AAA 30/30회"
    assert not live.shown("paperRunningNote")  # 모의매매가 다시 보인다
    status = rig.sink.of(TradeStatusView)[-1]
    assert (status.mode, status.user_paused) == (Mode.PAPER, True)  # 멈춤은 그대로


@pytest.mark.scenario("J8")
def test_j8_cancel_on_scr_06_10_keeps_live(build: Callable[..., LiveWindow]) -> None:
    live = build(mode=Mode.LIVE)  # 사용자 멈춤으로 시작한다
    confirm = Confirms(False)
    live.window.set_confirm_handler(confirm)
    live.click("liveOff")
    assert [title for title, _ in confirm.asked] == [OFF_TITLE]
    assert live.rig.mode() == "live"
    assert [alert for alert in live.rig.alerts() if alert.code == "A-20"] == []
