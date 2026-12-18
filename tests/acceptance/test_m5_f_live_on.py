"""M5 명세 6절 F1~F4, F16~F23, F25: 실거래 켜기와 끄기, 키, 실거래 설정.

진짜 창과 진짜 자료 스레드(`DataWorker`)를 잇고 바깥은 가짜(업비트, 시세, 실행기, 보관소, 시계)로
둔다. 업비트, 진짜 `claude`, 진짜 `keyring`, 네트워크를 쓰지 않는다. 사람이 하는 일은 창의 칸과
단추로 하고, 확인 창은 `set_confirm_handler`나 `LiveConfirmProbe`가 대신한다. 값은 모두 만든 값이다.
"""

import logging
from collections.abc import Callable, Iterator
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.m5_f_support import (
    ACCOUNTS,
    CHANCE,
    CONNECT,
    ORDERS,
    LiveConfirmProbe,
    LiveWindow,
    live_window_builder,
    where_found,
)
from fakes.ai import answered, good_answers
from fakes.live_rig import AAA, BBB, LIVE
from fakes.upbit import CANCEL_FAILS, TEST_ACCESS_KEY, TEST_SECRET_KEY, Reply
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QDialog, QLineEdit, QPushButton, QRadioButton, QWidget

from coin_report_trader.app import live_flow
from coin_report_trader.core import (
    LiveSettings,
    Mode,
    SaveResult,
    ScreenId,
    SettingsView,
    TradeMethod,
    TradeStatusView,
    UpbitKeyView,
)
from coin_report_trader.trading.live import switch
from coin_report_trader.ui import current_screen, theme
from coin_report_trader.vault import UPBIT_ACCESS_KEY_NAME, UPBIT_SECRET_KEY_NAME

D = Decimal
TODAY = date(2026, 1, 5)
"""가짜 시계의 처음(2026-01-05 03:00 UTC)의 한국 날짜."""
BLOCK_NO_KEY = "업비트 키가 없습니다"
BLOCK_NO_SETTINGS = "실거래 설정(예산, 코인별 투자 비율, 하루 손실 한도)을 넣어야 합니다"
BLOCK_NOT_PAUSED = "멈춤 상태가 아닙니다"
BLOCK_NOT_ALLOWED = "이 판에서는 실거래를 켤 수 없습니다"
BLOCK_SELL_ALL = "모의매매에서 '멈추고 전량 매도'를 한 번 해야 합니다"
LIVE_CONFIRM_TITLE = "실거래를 켤까요?"
LIVE_CONFIRM_BODY = (
    "업비트 계정으로 실제 주문을 냅니다. 멈춤을 풀면 다음 회차부터 판단대로 사람의 확인 없이 "
    "주문합니다. 손절과 한도는 그대로 걸립니다. 이 프로그램은 투자 자문이 아니고 AI 판단은 "
    "틀릴 수 있습니다.\n"
    "확인하면 모의매매가 멈춥니다. 걸린 모의 주문은 취소되고, 모의 보유는 팔지 않고 그대로 "
    "남습니다."  # 메뉴 나누기 명세 3.3의 2: 한 줄이 더해졌다
)
LIVE_OFF_TITLE = "모의매매로 바꿀까요?"
LIVE_OFF_BODY = "프로그램이 건 실거래 주문을 취소합니다. 남은 실제 보유에는 손절이 없어집니다."
KEY_DELETE_TITLE = "업비트 키를 지울까요?"
KEY_DELETE_BODY = "Windows 자격 증명 관리자에서 키를 지웁니다. 다시 쓰려면 키를 새로 넣어야 합니다."
A20_TEXT = "실거래를 끝냈습니다. 남은 실제 보유에는 손절이 없습니다."
NEW_COIN_NOTE = "실거래 중에는 새 코인을 고를 수 없습니다. 모의매매로 돌아가 모의 회차를 채우세요."
PAPER_ONLY_NOTE = "모의매매에서만 바꿀 수 있습니다."
KEY_LIVE_NOTE = "실거래 중에는 키를 고칠 수 없습니다. 먼저 실거래를 끄세요."
LIVE_LOCK_NOTE = "실거래가 돌고 있어 예산과 코인별 투자 비율은 멈춤 중에만 고칩니다."
SHAPE_ERROR = "키의 꼴이 맞지 않습니다."
DATE_ERROR = "만든 날이 오늘보다 뒤입니다."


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


def accounts(live: LiveWindow) -> int:
    return len(live.rig.upbit_calls(*ACCOUNTS))


def chances(live: LiveWindow) -> int:
    return len(live.rig.upbit_calls(*CHANCE))


def blocks(live: LiveWindow) -> list[str]:
    """막힌 까닭의 목록(`liveBlocks`)이 보이는 줄. 보이지 않으면 빈 목록."""
    text = live.label("liveBlocks")
    return text.splitlines() if text else []


def settings_rows(live: LiveWindow) -> dict[str, str]:
    """`settings` 표의 줄. `fetched_at:`(봉을 받은 때)은 켤 때의 네트워크 확인이 요청 간격으로
    시계를 움직여 달라질 수 있어 뺀다(M4 명세 3.4). 이 시험은 설정 값을 본다."""
    rows = dict(live.rig.query("SELECT key, value FROM settings"))
    return {k: v for k, v in rows.items() if not k.startswith("fetched_at:")}


def mode_message(live: LiveWindow) -> str | None:
    return live.label("liveModeMessage")


def band_in_live(live: LiveWindow) -> bool:
    """상태 띠가 실거래의 꼴(모드 글 "실거래"와 `error` 2px 테두리)인지."""
    band = live.find(QWidget, "tradeBand")
    border = f"border: {theme.DANGER_BORDER}px solid {theme.ERROR}"
    mode = live.label("tradeBandMode")
    assert mode in ("모의매매", "실거래")
    return mode == "실거래" and border in band.styleSheet()


def band_in_paper(live: LiveWindow) -> bool:
    band = live.find(QWidget, "tradeBand")
    return live.label("tradeBandMode") == "모의매매" and band.styleSheet() == ""


def plan_buy(live: LiveWindow, *, previous: bool = False) -> None:
    """다음 회차에 가짜 실행기가 '오를 것', 매수 제안가 990, 예측 1,010으로 답한다. 같은 모드의
    앞 회차가 있으면(`previous`) 지난 결과도 함께 답한다(심은 회차에는 근거 줄이 없다)."""
    extra: dict[str, Any] = {"result_text": "지난 결과"} if previous else {}
    live.rig.runner.plan(
        AAA,
        lambda req: answered(good_answers(AAA, buy_price="990", predicted="1010", **extra)),
    )


# --- F1, F2, F21: 막힌 까닭 ------------------------------------------------------------------


@pytest.mark.scenario("F1")
def test_f1_without_a_key_the_live_button_is_off_and_the_reason_is_shown(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(key=False)
    assert live.label("liveUpbitKeyState") == "넣지 않음"
    assert not live.button("liveOn").isEnabled()  # 흐리다
    assert blocks(live) == [BLOCK_NO_KEY]
    assert live.label("liveModeState") == "지금 모드: 모의매매"
    assert live.rig.upbit.requests == []  # 켜기를 누르지 않았고, 키가 없어 부르지도 않는다


@pytest.mark.scenario("F2")
def test_f2_each_missing_condition_is_its_own_reason(build: Callable[..., LiveWindow]) -> None:
    live = build(rounds=29, sold=False, paused=False)
    assert not live.button("liveOn").isEnabled()
    reasons = blocks(live)
    assert reasons == ["KRW-AAA의 모의 회차가 모자랍니다(29/30)"]
    assert live.shown("liveLock")
    assert live.label("liveLockCounts") == "AAA 29/30회"  # 잠금 글의 센 수(메뉴 나누기 명세 3.6)
    live.select(ScreenId.PAPER)  # 센 수와 전량 매도 기록은 모의매매 화면에 보인다
    assert live.label("paperRoundsCounts") == "AAA 29/30회"
    assert live.label("paperSellAll") == "모의매매에서 '멈추고 전량 매도': 하지 않음"
    assert live.rig.upbit.requests == []


@pytest.mark.scenario("F2")
@pytest.mark.parametrize(
    ("kwargs", "reason"),
    [
        ({"rounds": 29}, "KRW-AAA의 모의 회차가 모자랍니다(29/30)"),
    ],
    ids=["rounds"],
)
def test_f2_one_missing_condition_blocks_with_only_its_reason(
    build: Callable[..., LiveWindow], kwargs: dict[str, Any], reason: str
) -> None:
    live = build(**kwargs)
    assert not live.button("liveOn").isEnabled()
    assert blocks(live) == [reason]


@pytest.mark.scenario("F2")
def test_f2_the_thirtieth_round_and_the_pause_unblock_the_button(
    build: Callable[..., LiveWindow],
) -> None:
    live = build()
    assert blocks(live) == []
    assert live.button("liveOn").isEnabled()
    assert not live.shown("liveLock")  # 다 채우면 잠금 글이 사라진다
    live.select(ScreenId.PAPER)
    assert live.label("paperRoundsCounts") == "AAA 30/30회"
    assert live.label("paperSellAll") == "모의매매에서 '멈추고 전량 매도': 했음"
    live.select(ScreenId.LIVE)
    live.click("resumeUserButton")  # 멈춤은 켜는 조건이 아니다(메뉴 나누기 명세 3.2)
    assert blocks(live) == []
    assert live.button("liveOn").isEnabled()


@pytest.mark.scenario("F21")
@pytest.mark.parametrize(
    "settings", [None, LiveSettings(budget=D(100_000))], ids=["empty", "budget-only"]
)
def test_f21_missing_live_settings_block_and_paper_trading_goes_on(
    build: Callable[..., LiveWindow], settings: LiveSettings | None
) -> None:
    live = build(live=settings)
    assert not live.button("liveOn").isEnabled()
    assert blocks(live) == [BLOCK_NO_SETTINGS]
    # 모의매매는 그대로 돈다: 멈춤을 풀면 회차가 모의 주문을 낸다
    live.click("resumeUserButton")
    plan_buy(live, previous=True)
    live.rig.round()
    live.settle()
    assert live.rig.query("SELECT mode, state FROM orders ORDER BY id") == [("paper", "open")]
    assert live.rig.mode() == "paper"
    assert live.rig.upbit.requests == []
    assert live.label("liveModeState") == "지금 모드: 모의매매"


# --- F3, F4, F22, F23: 실거래 켜기 -----------------------------------------------------------


@pytest.mark.scenario("F3")
def test_f3_the_button_reads_the_account_once_and_scr_06_9_shows_the_values(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = LiveConfirmProbe(answer=False).install(monkeypatch)
    live = build()
    probe.now = live.rig.clock.now()
    assert (accounts(live), chances(live)) == (0, 0)
    live.click("liveOn")
    assert (accounts(live), chances(live)) == (1, 1)  # 계정과 주문 가능 정보 한 번씩
    (shown,) = probe.shown
    assert (shown.title, shown.body) == (LIVE_CONFIRM_TITLE, LIVE_CONFIRM_BODY)
    assert shown.view.budget == D(100_000)
    assert shown.view.krw_available == D(200_000)
    assert shown.view.total == D(200_000)
    assert shown.lines[0] == "실거래 예산 100,000원"
    assert shown.lines[1].endswith(": 100% · 100,000원")
    assert shown.lines[2] == "읽은 원화 잔고(주문 가능) 200,000원"
    assert shown.lines[3].endswith(" 보유: 보유 없음")
    assert shown.lines[4] == "원화 잔고와 보유 평가의 합 200,000원"
    assert len(shown.lines) == 5
    assert shown.read_at == "12:00에 읽은 값"
    assert (shown.ok_text, shown.cancel_text, shown.cancel_is_default) == (
        "실거래 켜기",
        "취소",
        True,
    )


@pytest.mark.scenario("F3")
def test_f3_cancel_keeps_paper_trading(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = LiveConfirmProbe(answer=False).install(monkeypatch)
    live = build()
    live.click("liveOn")
    assert len(probe.shown) == 1
    assert live.rig.mode() == "paper"
    assert live.label("liveModeState") == "지금 모드: 모의매매"
    assert (accounts(live), chances(live)) == (1, 1)  # 취소하면 더 읽지 않는다
    assert band_in_paper(live)
    assert live.rig.query("SELECT * FROM live_snapshots") == []
    assert live.rig.upbit_calls(*ORDERS) == []


@pytest.mark.scenario("F3")
def test_f3_confirm_reads_the_account_again_and_turns_on_keeping_the_pause(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = LiveConfirmProbe(answer=True).install(monkeypatch)
    live = build()
    live.click("liveOn")
    assert len(probe.shown) == 1
    assert accounts(live) >= 2  # 계정을 다시 읽었다
    assert live.rig.mode() == "live"
    assert live.rig.query("SELECT value FROM settings WHERE key = 'trade_mode'") == [("live",)]
    assert live.label("liveModeState") == "지금 모드: 실거래"
    assert band_in_live(live)
    status = live.rig.sink.of(TradeStatusView)[-1]
    assert (status.mode, status.user_paused, status.error_paused) == (Mode.LIVE, True, False)
    assert live.label("tradeBandPause") == "멈춤(사용자)"  # 멈춤은 그대로다
    assert live.rig.query("SELECT market FROM live_snapshots ORDER BY market") == [
        ("KRW",),
        (AAA,),
    ]
    assert live.rig.upbit_calls(*ORDERS) == []  # 멈춤을 풀기 전에는 주문이 없다
    assert mode_message(live) is None


@pytest.mark.scenario("F4")
def test_f4_a_key_error_on_the_confirm_does_not_turn_on_and_is_not_an_error_pause(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    live = build()

    def ip_not_registered() -> None:
        live.rig.upbit.script(Reply(401, "no_authorization_ip"), method="GET", path="/v1/accounts")

    probe = LiveConfirmProbe(answer=True, before_answer=ip_not_registered).install(monkeypatch)
    live.click("liveOn")
    assert len(probe.shown) == 1
    assert live.rig.mode() == "paper"
    message = mode_message(live)
    assert message == CONNECT.format("IP 미등록")
    assert message is not None
    assert message.startswith("업비트에 연결하지 못했습니다(IP 미등록). ")
    assert live.label("liveModeState") == "지금 모드: 모의매매"
    status = live.rig.sink.of(TradeStatusView)[-1]
    assert (status.mode, status.error_paused) == (Mode.PAPER, False)  # 오류 멈춤이 아니다
    assert live.label("tradeBandPause") == "멈춤(사용자)"
    assert "A-23" not in live.rig.codes()
    assert band_in_paper(live)


@pytest.mark.scenario("F4")
def test_f4_a_key_error_on_the_first_press_shows_no_confirm_window(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = LiveConfirmProbe(answer=True).install(monkeypatch)
    live = build()
    live.rig.upbit.script(Reply(401, "no_authorization_ip"), method="GET", path="/v1/accounts")
    live.click("liveOn")
    assert probe.shown == []
    assert mode_message(live) == CONNECT.format("IP 미등록")
    assert live.rig.mode() == "paper"
    assert live.rig.sink.of(TradeStatusView)[-1].error_paused is False
    assert "A-23" not in live.rig.codes()


@pytest.mark.scenario("F22")
def test_f22_a_budget_above_the_krw_and_the_holdings_does_not_turn_on_without_scr_06_9(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = LiveConfirmProbe(answer=True).install(monkeypatch)
    live = build(
        live=LiveSettings(budget=D(300_000), coin_ratios={AAA: D(100)}, daily_loss_limit=D(3000)),
        holdings={"AAA": (D(50), D(900))},
    )
    live.click("liveOn")
    assert probe.shown == []  # SCR-06-9 없이
    assert live.rig.mode() == "paper"
    assert blocks(live)[-1] == (
        "실거래 예산이 원화 잔고와 보유 평가 금액의 합보다 큽니다(예산 300,000원, 합 250,000원)"
    )
    assert live.label("liveModeState") == "지금 모드: 모의매매"
    assert not live.button("liveOn").isEnabled()


@pytest.mark.scenario("F22")
def test_f22_a_budget_equal_to_the_sum_shows_scr_06_9(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = LiveConfirmProbe(answer=False).install(monkeypatch)
    live = build(
        live=LiveSettings(budget=D(250_000), coin_ratios={AAA: D(100)}, daily_loss_limit=D(3000)),
        holdings={"AAA": (D(50), D(900))},
    )
    live.click("liveOn")
    (shown,) = probe.shown
    assert shown.lines[0] == "실거래 예산 250,000원"
    assert shown.lines[-1] == "원화 잔고와 보유 평가의 합 250,000원"
    assert blocks(live) == []


@pytest.mark.scenario("F23")
def test_f23_scr_06_9_shows_the_budget_each_coin_the_krw_and_the_holdings(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = LiveConfirmProbe(answer=False).install(monkeypatch)
    live = build(
        coins=(AAA, BBB),
        live=LiveSettings(
            budget=D(100_000),
            coin_ratios={AAA: D(60), BBB: D(40)},
            daily_loss_limit=D(3000),
        ),
        holdings={"BBB": (D(10), D(900))},
        # 코인 예산 40,000원의 추가 한 번(10%)은 최소 주문 금액의 1.1배(5,500원)에 못 미쳐 켜는
        # 조건 7에 걸린다. 15%로 올려 같은 값의 뜻(예산, 비율, 보유)만 본다.
        trade_changes={"add_ratio": D(15)},
    )
    probe.now = live.rig.clock.now()
    live.click("liveOn")
    (shown,) = probe.shown
    assert shown.lines == (
        "실거래 예산 100,000원",
        "AAA: 60% · 60,000원",
        "BBB: 40% · 40,000원",
        "읽은 원화 잔고(주문 가능) 200,000원",
        "AAA 보유: 보유 없음",
        "BBB 보유: 10 · 평가 10,000원",
        "원화 잔고와 보유 평가의 합 210,000원",
    )
    assert shown.read_at == "12:00에 읽은 값"


# --- F16: 실거래 끄기 ---------------------------------------------------------------------------


@pytest.mark.scenario("F16")
def test_f16_turning_off_cancels_the_program_orders_writes_paper_and_stops_account_reads(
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
    rig.upbit.script(CANCEL_FAILS, method="DELETE", path="/v1/order")
    live.click("pauseButton")  # 사용자 멈춤. 취소가 한 번 거절되어 걸린 매수가 남는다
    assert rig.upbit.order_state(uid) == "wait"
    assert rig.query("SELECT state FROM orders WHERE mode = 'live'") == [("open",)]
    confirm = Confirms(True)
    live.window.set_confirm_handler(confirm)
    assert live.label("liveModeState") == "지금 모드: 실거래"
    live.click("liveOff")
    assert confirm.asked == [(LIVE_OFF_TITLE, LIVE_OFF_BODY)]  # SCR-06-10
    assert rig.upbit.order_state(uid) == "cancel"  # 프로그램 주문이 취소되고
    assert rig.query("SELECT state FROM orders WHERE mode = 'live'") == [("canceled",)]
    assert rig.mode() == "paper"
    assert rig.query("SELECT value FROM settings WHERE key = 'trade_mode'") == [("paper",)]
    (a20,) = [alert for alert in rig.alerts() if alert.code == "A-20"]
    assert a20.text == A20_TEXT
    assert live.label("liveModeState") == "지금 모드: 모의매매"
    assert band_in_paper(live)
    assert current_screen(live.window) is ScreenId.LIVE  # 계정 화면이 보이지 않는다
    count = accounts(live)
    for seconds in (60, 60, 3600):
        rig.advance(seconds)
    live.settle()
    assert accounts(live) == count  # 그 뒤 매매 엔진의 계정 요청이 없다


@pytest.mark.scenario("F16")
def test_f16_cancel_on_scr_06_10_keeps_live_and_the_order(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(mode=Mode.LIVE)
    rig = live.rig
    live.click("resumeUserButton")
    plan_buy(live)
    rig.round()
    live.settle()
    rig.upbit.script(CANCEL_FAILS, method="DELETE", path="/v1/order")
    live.click("pauseButton")
    confirm = Confirms(False)
    live.window.set_confirm_handler(confirm)
    live.click("liveOff")
    assert confirm.asked == [(LIVE_OFF_TITLE, LIVE_OFF_BODY)]
    assert rig.mode() == "live"
    assert rig.query("SELECT state FROM orders WHERE mode = 'live'") == [("open",)]
    assert "A-20" not in rig.codes()
    assert band_in_live(live)


@pytest.mark.scenario("F16")
def test_f16_the_off_button_needs_a_pause(build: Callable[..., LiveWindow]) -> None:
    live = build(mode=Mode.LIVE)
    live.click("resumeUserButton")
    assert live.shown("liveOff")
    assert not live.button("liveOff").isEnabled()
    assert live.rig.mode() == "live"


# --- F17: 실거래 중에 막는 것 ---------------------------------------------------------------------


def save_messages(live: LiveWindow) -> list[str | None]:
    return [r.message for r in live.rig.sink.of(SaveResult) if r.target == "settings"]


@pytest.mark.scenario("F17")
def test_f17_in_live_a_new_coin_cannot_be_added(build: Callable[..., LiveWindow]) -> None:
    live = build(mode=Mode.LIVE)
    rig = live.rig
    rig.worker.refresh_markets()
    live.settle()
    before = settings_rows(live)
    live.select(ScreenId.PAPER)  # 코인 고르기는 모의매매 화면의 설정 묶음으로 옮겼다
    coin_step = live.find(QWidget, "screen_paper").form.coin_step
    coin_step.toggle(BBB)  # 새 코인은 고를 수 없다(누른 것과 같다)
    assert BBB not in coin_step.picks()
    assert live.label("paperSetCoinsLiveNote") == NEW_COIN_NOTE
    rig.worker.save_settings((AAA, BBB), 30, first_setup=False)  # 자료 스레드도 받지 않는다
    live.settle()
    assert save_messages(live)[-1] == NEW_COIN_NOTE
    assert rig.sink.of(SettingsView)[-1].coins == (AAA,)
    assert settings_rows(live) == before


@pytest.mark.scenario("F17")
def test_f17_in_live_the_method_and_the_candle_cannot_be_changed(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(mode=Mode.LIVE)
    rig = live.rig
    before = settings_rows(live)
    live.select(ScreenId.PAPER)  # 매매 방식과 봉 개수는 모의매매 화면의 설정 묶음으로 옮겼다
    for value in ("trend", "mean_reversion"):
        assert not live.find(QRadioButton, f"paperSetMethod_{value}").isEnabled()
    assert live.label("paperSetMethodLockNote") == PAPER_ONLY_NOTE
    assert live.label("paperSetCandleLockNote") == PAPER_ONLY_NOTE
    trade = rig.sink.of(SettingsView)[-1].trade
    assert trade is not None
    changed = type(trade)(**{**trade.__dict__, "method": TradeMethod.MEAN_REVERSION})
    rig.worker.save_settings((AAA,), 30, first_setup=False, trade=changed)
    live.settle()
    assert save_messages(live)[-1] == PAPER_ONLY_NOTE
    assert settings_rows(live) == before


@pytest.mark.scenario("F17")
def test_f17_in_live_the_key_cannot_be_put_in_or_deleted(build: Callable[..., LiveWindow]) -> None:
    live = build(mode=Mode.LIVE)
    rig = live.rig
    keys = dict(rig.vault.values)
    assert not live.button("liveUpbitKeySet").isEnabled()
    assert not live.button("liveUpbitKeyDelete").isEnabled()
    assert live.label("liveUpbitKeyLockNote") == KEY_LIVE_NOTE
    rig.worker.delete_upbit_key()
    rig.worker.save_upbit_key("A" * 30, "B" * 30, TODAY)
    live.settle()
    assert rig.vault.values == keys  # 지워지지도 바뀌지도 않았다
    assert rig.mode() == "live"


@pytest.mark.scenario("F17")
def test_f17_in_live_removing_a_coin_is_allowed_and_drops_its_live_ratio(
    build: Callable[..., LiveWindow],
) -> None:
    both = LiveSettings(
        budget=D(200_000), coin_ratios={AAA: D(50), BBB: D(50)}, daily_loss_limit=D(3000)
    )
    live = build(mode=Mode.LIVE, coins=(AAA, BBB), live=both)
    rig = live.rig
    rig.worker.refresh_markets()
    live.settle()
    live.select(ScreenId.PAPER)  # 코인과 모의매매 값은 모의매매 화면의 설정 묶음으로 옮겼다
    coin_step = live.find(QWidget, "screen_paper").form.coin_step
    assert BBB in coin_step.picks()
    coin_step.toggle(BBB)  # 이미 고른 코인을 빼는 것은 된다
    assert BBB not in coin_step.picks()
    live.line(f"paperSetCoinRatio_{AAA}").setText("100")
    save = live.button("paperSetSave")
    assert save.isEnabled()
    live.click("paperSetSave")
    assert rig.sink.of(SettingsView)[-1].coins == (AAA,)
    assert rig.query("SELECT value FROM settings WHERE key = 'coins'") == [(f'["{AAA}"]',)]
    assert rig.query("SELECT key, value FROM settings WHERE key LIKE 'live_coin_ratio:%'") == [
        (f"live_coin_ratio:{AAA}", "50")
    ]
    assert rig.mode() == "live"


# --- F18: 업비트 키 ---------------------------------------------------------------------------


def open_key_dialog(live: LiveWindow) -> QDialog:
    live.click("liveUpbitKeySet")
    dialog = live.window.findChild(QDialog, "upbitKeyDialog")
    assert dialog is not None
    assert dialog.isVisible()
    return dialog  # type: ignore[no-any-return]


def fill_key_dialog(dialog: QDialog, access: str, secret: str, created: date) -> None:
    dialog.findChild(QLineEdit, "upbitKeyAccess").setText(access)  # type: ignore[union-attr]
    dialog.findChild(QLineEdit, "upbitKeySecret").setText(secret)  # type: ignore[union-attr]
    edit = dialog.findChild(QWidget, "upbitKeyCreated")
    edit.setDate(QDate(created.year, created.month, created.day))  # type: ignore[attr-defined]


def error_under(dialog: QDialog, name: str) -> str | None:
    label = dialog.findChild(QWidget, f"{name}Error")
    assert label is not None
    return label.text() if label.isVisibleTo(dialog) else None  # type: ignore[attr-defined]


@pytest.mark.scenario("F18")
@pytest.mark.parametrize(
    ("access", "secret", "created", "errors"),
    [
        ("짧은 글", TEST_SECRET_KEY, TODAY, {"upbitKeyAccess": SHAPE_ERROR}),
        (TEST_ACCESS_KEY, "x" * 19, TODAY, {"upbitKeySecret": SHAPE_ERROR}),
        (TEST_ACCESS_KEY, "x" * 101, TODAY, {"upbitKeySecret": SHAPE_ERROR}),
        (TEST_ACCESS_KEY[:10] + " " + TEST_ACCESS_KEY[10:], TEST_SECRET_KEY, TODAY,
         {"upbitKeyAccess": SHAPE_ERROR}),
        ("키" * 30, TEST_SECRET_KEY, TODAY, {"upbitKeyAccess": SHAPE_ERROR}),
        ("", "", TODAY, {"upbitKeyAccess": SHAPE_ERROR, "upbitKeySecret": SHAPE_ERROR}),
        (TEST_ACCESS_KEY, TEST_SECRET_KEY, date(2099, 1, 1), {"upbitKeyCreated": DATE_ERROR}),
    ],
    ids=["short", "secret-short", "secret-long", "space", "not-ascii", "blank", "future-date"],
)  # fmt: skip
def test_f18_a_key_with_a_wrong_shape_shows_the_text_under_its_field_and_saves_nothing(
    build: Callable[..., LiveWindow],
    access: str,
    secret: str,
    created: date,
    errors: dict[str, str],
) -> None:
    live = build(key=False)
    dialog = open_key_dialog(live)
    fill_key_dialog(dialog, access, secret, created)
    dialog.findChild(QPushButton, "upbitKeySave").click()  # type: ignore[union-attr]
    live.settle()
    for name in ("upbitKeyAccess", "upbitKeySecret", "upbitKeyCreated"):
        assert error_under(dialog, name) == errors.get(name), name
    assert dialog.isVisible()  # 창은 그대로 있다
    assert live.rig.vault.values == {}
    assert live.rig.query("SELECT value FROM settings WHERE key = 'upbit_key_created'") == []
    assert live.label("liveUpbitKeyState") == "넣지 않음"


@pytest.mark.scenario("F18")
def test_f18_the_key_fields_hide_what_is_typed(build: Callable[..., LiveWindow]) -> None:
    live = build(key=False)
    dialog = open_key_dialog(live)
    for name in ("upbitKeyAccess", "upbitKeySecret"):
        edit = dialog.findChild(QLineEdit, name)
        assert edit is not None
        assert edit.echoMode() == QLineEdit.EchoMode.Password


@pytest.mark.scenario("F18")
def test_f18_a_good_key_is_saved_in_the_vault_and_appears_nowhere_else(
    build: Callable[..., LiveWindow], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    live = build(key=False)
    rig = live.rig
    dialog = open_key_dialog(live)
    fill_key_dialog(dialog, TEST_ACCESS_KEY, TEST_SECRET_KEY, date(2026, 1, 2))
    dialog.findChild(QPushButton, "upbitKeySave").click()  # type: ignore[union-attr]
    live.settle()
    assert rig.vault.values == {
        UPBIT_ACCESS_KEY_NAME: TEST_ACCESS_KEY,
        UPBIT_SECRET_KEY_NAME: TEST_SECRET_KEY,
    }
    assert rig.query("SELECT value FROM settings WHERE key = 'upbit_key_created'") == [
        ("2026-01-02",)
    ]
    assert live.label("liveUpbitKeyState") == "넣음"
    assert live.label("liveUpbitKeyCreated") == "만든 날: 2026-01-02"
    assert live.label("liveUpbitKeyExpires") == "만료일: 2027-01-02"
    needles = (TEST_ACCESS_KEY, TEST_SECRET_KEY, TEST_ACCESS_KEY[:12], TEST_SECRET_KEY[:12])
    assert where_found(live, needles, log_text=caplog.text) == []


@pytest.mark.scenario("F18")
def test_f18_deleting_the_key_asks_first_and_then_shows_no_key(
    build: Callable[..., LiveWindow], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    live = build()  # 키가 보관소에 있다
    rig = live.rig
    assert live.label("liveUpbitKeyState") == "넣음"
    no = Confirms(False)
    live.window.set_confirm_handler(no)
    live.click("liveUpbitKeyDelete")
    assert no.asked == [(KEY_DELETE_TITLE, KEY_DELETE_BODY)]  # SCR-06-11
    assert len(rig.vault.values) == 2  # 취소: 그대로
    assert live.label("liveUpbitKeyState") == "넣음"
    yes = Confirms(True)
    live.window.set_confirm_handler(yes)
    live.click("liveUpbitKeyDelete")
    assert yes.asked == [(KEY_DELETE_TITLE, KEY_DELETE_BODY)]
    assert rig.vault.values == {}
    assert rig.query("SELECT value FROM settings WHERE key = 'upbit_key_created'") == []
    assert live.label("liveUpbitKeyState") == "넣지 않음"
    needles = (TEST_ACCESS_KEY, TEST_SECRET_KEY)
    assert where_found(live, needles, log_text=caplog.text) == []
    assert not live.button("liveOn").isEnabled()
    assert BLOCK_NO_KEY in blocks(live)


# --- F19: 키의 만료 ------------------------------------------------------------------------------


@pytest.mark.scenario("F19")
@pytest.mark.parametrize(
    ("days", "text", "error_name", "expires"),
    [
        (340, "업비트 키가 2026-01-30에 만료됩니다. 새 키를 만들어 넣으세요.", "키 만료 임박",
         "2026-01-30"),
        (370, "업비트 키가 만료되었습니다. 새 키를 만들어 넣으세요.", "키 만료", "2025-12-31"),
    ],
)  # fmt: skip
def test_f19_a_key_near_its_end_or_past_it_raises_one_a32(
    build: Callable[..., LiveWindow], days: int, text: str, error_name: str, expires: str
) -> None:
    live = build(key_created=TODAY - timedelta(days=days))
    codes = [alert.code for alert in live.rig.alerts()]
    assert codes.count("A-32") == 1
    (a32,) = [alert for alert in live.rig.alerts() if alert.code == "A-32"]
    assert a32.text == text
    assert a32.detail is not None
    assert (a32.detail.stage, a32.detail.error_name) == ("업비트 키", error_name)
    assert a32.detail.content == f"만료일 {expires}"
    assert a32.detail.after == "실거래 켜기 전에 새 키를 넣으세요."
    assert live.label("liveUpbitKeyExpires") == f"만료일: {expires}"


@pytest.mark.scenario("F19")
def test_f19_a_key_made_340_days_ago_has_25_days_left(build: Callable[..., LiveWindow]) -> None:
    live = build(key_created=TODAY - timedelta(days=340))
    view = live.rig.sink.of(UpbitKeyView)[-1]
    assert view.created == TODAY - timedelta(days=340)
    assert view.expires is not None
    assert (view.expires - TODAY).days == 25


# --- F20: 실거래를 뺀 판 ------------------------------------------------------------------------


@pytest.mark.scenario("F20")
def test_f20_a_build_without_live_turns_a_saved_live_mode_back_to_paper(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    # 시험용 판: 켜는 쪽이 읽는 값만 거짓으로 바꾼다(진짜 `switch.py`의 값은 그대로다)
    monkeypatch.setattr(live_flow, "LIVE_TRADING_ALLOWED", False)
    live = build(mode=Mode.LIVE)
    assert switch.LIVE_TRADING_ALLOWED is True
    assert live.rig.mode() == "paper"  # 모드가 paper로 돈다
    assert live.rig.query("SELECT value FROM settings WHERE key = 'trade_mode'") == [("paper",)]
    (a20,) = [alert for alert in live.rig.alerts() if alert.code == "A-20"]
    assert a20.text == A20_TEXT
    assert live.label("liveModeState") == "지금 모드: 모의매매"
    assert live.label("tradeBandMode") == "모의매매"
    assert not live.button("liveOn").isEnabled()
    assert blocks(live)[0] == BLOCK_NOT_ALLOWED  # 이 판에서는 실거래를 켤 수 없습니다
    assert live.rig.upbit.requests == []  # 켜는 길에서 거래소를 부르지 않는다


# --- F25: 실거래 설정은 따로 저장한다 -----------------------------------------------------------


def paper_rows(live: LiveWindow) -> dict[str, str]:
    """모의매매 쪽 설정(`live_` 키가 아닌 것). 수는 값으로 맞춘다("100.00"과 "100"은 같다)."""

    def same(value: str) -> str:
        try:
            return format(D(value).normalize(), "f")
        except ArithmeticError:
            return value

    return {k: same(v) for k, v in settings_rows(live).items() if not k.startswith("live_")}


@pytest.mark.scenario("F25")
def test_f25_in_paper_only_the_live_keys_change_when_the_live_settings_are_saved(
    build: Callable[..., LiveWindow],
) -> None:
    live = build()
    before = paper_rows(live)
    assert {"budget", f"coin_ratio:{AAA}", "daily_loss_limit"} <= set(before)
    live.line("liveSetBudget").setText("150,000")
    live.line(f"liveSetCoinRatio_{AAA}").setText("100")
    live.line("liveSetDailyLoss").setText("4,000")
    live.click("liveSetSave")
    rows = settings_rows(live)
    assert (rows["live_budget"], rows[f"live_coin_ratio:{AAA}"], rows["live_daily_loss_limit"]) == (
        "150000",
        "100",
        "4000",
    )
    assert paper_rows(live) == before  # 모의매매의 값은 그대로다
    assert live.rig.sink.of(SettingsView)[-1].live == LiveSettings(
        budget=D(150_000), coin_ratios={AAA: D(100)}, daily_loss_limit=D(4000)
    )


@pytest.mark.scenario("F25")
def test_f25_in_live_the_live_fields_are_dim_and_the_data_thread_does_not_save_them(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(mode=Mode.LIVE)
    rig = live.rig
    live.click("liveResume")  # 켠 직후의 사용자 멈춤을 풀어 돌고 있게 한다
    live.settle()
    before = settings_rows(live)
    # 설정 위치 명세 3.8: 돌고 있을 때는 예산과 코인별 투자 비율만 흐리고 나머지는 고친다
    for name in ("liveSetBudget", f"liveSetCoinRatio_{AAA}"):
        assert not live.line(name).isEnabled(), name  # 칸이 흐리다
    assert live.line("liveSetDailyLoss").isEnabled()
    assert live.label("liveSetLockNote") == LIVE_LOCK_NOTE
    new = LiveSettings(budget=D(150_000), coin_ratios={AAA: D(100)}, daily_loss_limit=D(4000))
    rig.worker.save_settings((AAA,), 30, first_setup=False, live=new)
    live.settle()
    assert rig.sink.of(SettingsView)[-1].live == LIVE  # 자료 스레드도 live를 저장하지 않는다
    assert settings_rows(live) == before
    assert rig.query("SELECT value FROM settings WHERE key = 'live_budget'") == [("100000",)]
