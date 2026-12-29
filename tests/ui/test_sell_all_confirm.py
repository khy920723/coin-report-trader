"""전량 매도 확인 창 "모두 팔까요?"(판 1.3.0 S9, 화면 설계서 20.7).

제목 "모두 팔까요?", 본문에 코인마다 팔 수량과 지금 가격 기준 예상 금액, 단추 "모두 팔기"(위험
색)와 "취소"(기본 포커스). 모의매매와 실거래가 같은 창을 쓴다. "취소", Esc, 창 닫기는 아무것도
팔지 않는다. "멈춤"은 확인 창 없이 바로 실행한다. 시세·보유 값은 만든 숫자다.
"""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

from coin_report_trader.core import (
    CoinTradeView,
    Mode,
    PaperHolding,
    SettingsView,
    TradeStatusView,
    UiContext,
)
from coin_report_trader.ui import create_main_window, theme
from coin_report_trader.ui.dialogs import build_sell_all_box

NOW = datetime(2026, 1, 2, 1, 30, tzinfo=UTC)
COINS = ("KRW-AAA", "KRW-BBB")
INTRO = "멈춤 상태로 들어가고 프로그램이 건 주문을 취소한 뒤, 보유 코인을 그때 시세로 모두 팔아요."
NOTE = (
    "예상 금액은 지금 가격 기준이고 수수료를 빼기 전이에요. 실제로 팔리는 금액은 다를 수 있어요. "
    "직접 걸어 둔 주문에 묶인 수량은 팔지 못해요."
)


class Actions:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def __getattr__(self, name: str):
        def call(*_args, **_kwargs) -> None:
            self.calls.append(name)

        return call


class Confirm:
    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.asked: list[tuple[str, str]] = []

    def __call__(self, title: str, body: str) -> bool:
        self.asked.append((title, body))
        return self.answer


@pytest.fixture
def actions() -> Actions:
    return Actions()


@pytest.fixture
def window(qapp: QApplication, actions: Actions):
    made = create_main_window(UiContext("0.0.1", "X", actions))
    made.apply(SettingsView(COINS, 30, True))
    yield made
    made.close()
    made.deleteLater()


def _status(mode: Mode = Mode.PAPER, **changes) -> TradeStatusView:
    values = {
        "user_paused": False,
        "error_paused": False,
        "error_cause": None,
        "error_detail": None,
        "stop_loss_off": False,
        "starting_step": None,
        "next_round_utc": None,
        "as_of": NOW,
        "mode": mode,
    }
    values.update(changes)
    return TradeStatusView(**values)


def _coin(market: str, qty: str | None, price: str | None, *, dust: bool = False):
    holding = None
    if qty is not None:
        holding = PaperHolding(market, Decimal(qty), Decimal(0), Decimal(1), Decimal(1), Decimal(1))
    return CoinTradeView(
        market=market,
        price=Decimal(price) if price is not None else None,
        price_read_utc=NOW,
        holding=holding,
        sellable_qty=Decimal(qty or 0),
        value=None,
        stop_line=None,
        dust=dust,
        last_direction=None,
        last_round=None,
        open_orders=(),
        buy_blocked=(),
        caution=False,
        sell_all=None,
        as_of=NOW,
    )


def _sell(window) -> QPushButton:
    found = window.findChild(QPushButton, "sellAllButton")
    assert found is not None
    return found


class ExecBy:
    """`QMessageBox.exec`를 바꿔 창을 띄운 채 `act(box)`를 하고 끝낸다(모달에서 멈추지 않게)."""

    def __init__(self, act) -> None:
        self.act = act
        self.boxes: list[QMessageBox] = []

    def __call__(self, box: QMessageBox) -> int:
        self.boxes.append(box)
        box.show()
        QApplication.processEvents()
        self.act(box)
        QApplication.processEvents()
        return 0

    def install(self, monkeypatch) -> "ExecBy":
        monkeypatch.setattr(QMessageBox, "exec", lambda box: self(box))
        return self


# --- 창의 모습 ---


def test_the_box_has_the_title_the_two_buttons_and_cancel_is_the_default(qapp):
    box = build_sell_all_box(None, "모두 팔까요?", "본문")
    assert box.windowTitle() == "모두 팔까요?"
    ok = box.findChild(QPushButton, "sellAllOk")
    cancel = box.findChild(QPushButton, "confirmCancel")
    assert ok.text() == "모두 팔기"
    assert cancel.text() == "취소"
    assert box.defaultButton() is cancel
    assert box.escapeButton() is cancel
    assert box.findChild(QPushButton, "confirmOk") is None
    box.show()
    QApplication.processEvents()
    assert box.focusWidget() is cancel  # 기본 포커스
    assert theme.ERROR in ok.styleSheet()  # 위험 색
    assert theme.ERROR not in cancel.styleSheet()
    box.deleteLater()


# --- 본문 ---


def test_the_body_lists_each_coin_with_the_qty_and_the_amount_at_the_price_now(window):
    window.apply(_status())
    window.apply(_coin("KRW-AAA", "0.00417650", "98120000"))
    window.apply(_coin("KRW-BBB", "12", "1050.5"))
    confirm = Confirm(False)
    window.set_confirm_handler(confirm)
    _sell(window).click()
    assert confirm.asked == [
        (
            "모두 팔까요?",
            f"{INTRO}\n\n"
            "· AAA 0.0041765개 · 약 409,798원(지금 가격 98,120,000원 기준)\n"
            "· BBB 12개 · 약 12,606원(지금 가격 1,050.5원 기준)\n\n"
            f"{NOTE}",
        )
    ]


def test_the_body_when_values_are_missing(window):
    window.apply(_status())
    window.apply(_coin("KRW-AAA", "3", None, dust=True))
    confirm = Confirm(False)
    window.set_confirm_handler(confirm)
    _sell(window).click()
    body = confirm.asked[-1][1]
    assert (
        "· AAA 3개 · 지금 가격을 몰라 예상 금액을 셀 수 없어요"
        " · 최소 주문 금액보다 작아 팔지 못할 수 있어요"
    ) in body
    assert "· BBB 보유를 아직 읽지 못했어요" in body
    window.apply(_coin("KRW-AAA", "0", "100"))
    window.apply(_coin("KRW-BBB", None, "100"))
    _sell(window).click()
    assert confirm.asked[-1][1] == f"{INTRO}\n\n지금 팔 보유가 없어요.\n\n{NOTE}"


# --- 고를 때만 판다 ---


def test_cancel_esc_and_close_sell_nothing(window, actions, monkeypatch):
    window.apply(_status())
    window.apply(_coin("KRW-AAA", "1", "100"))
    for act in (
        lambda box: box.findChild(QPushButton, "confirmCancel").click(),
        lambda box: QTest.keyClick(box, Qt.Key.Key_Escape),
        lambda box: box.close(),
        lambda box: QTest.keyClick(box, Qt.Key.Key_Return),  # 기본 단추는 "취소"
    ):
        runner = ExecBy(act).install(monkeypatch)
        _sell(window).click()
        assert len(runner.boxes) == 1
        assert actions.calls == []


def test_only_sell_all_ok_calls_the_same_action(window, actions, monkeypatch):
    window.apply(_status())
    runner = ExecBy(lambda box: box.findChild(QPushButton, "sellAllOk").click())
    runner.install(monkeypatch)
    _sell(window).click()
    assert actions.calls == ["pause_and_sell_all"]
    assert runner.boxes[0].windowTitle() == "모두 팔까요?"


def test_paper_and_live_use_the_same_box(window, actions, monkeypatch):
    seen: list[tuple[str, str, str, str]] = []

    def record(box: QMessageBox) -> None:
        ok = box.findChild(QPushButton, "sellAllOk")
        seen.append((box.windowTitle(), ok.text(), box.defaultButton().text(), box.text()))
        box.findChild(QPushButton, "confirmCancel").click()

    ExecBy(record).install(monkeypatch)
    for mode in (Mode.PAPER, Mode.LIVE):
        window.apply(_status(mode))
        window.apply(_coin("KRW-AAA", "2", "500"))
        _sell(window).click()
    paper, live = seen
    assert paper == live
    assert paper[:3] == ("모두 팔까요?", "모두 팔기", "취소")
    assert "· AAA 2개 · 약 1,000원(지금 가격 500원 기준)" in paper[3]
    assert actions.calls == []


def test_pause_still_runs_at_once_without_a_box(window, actions, monkeypatch):
    window.apply(_status())
    runner = ExecBy(lambda box: None).install(monkeypatch)
    window.findChild(QPushButton, "pauseButton").click()
    assert actions.calls == ["pause"]
    assert runner.boxes == []
