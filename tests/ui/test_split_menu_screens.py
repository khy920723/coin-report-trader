"""모의매매 화면과 매매(실거래) 화면, 사이드바의 흐림, 가는 곳의 시험(메뉴 나누기 명세 3.4~3.6).

값은 모두 만든 값이다. 키는 만든 꼴의 가짜 글이고 실제 키가 아니다.
"""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fakes.tray import FakeTray
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton, QWidget

from coin_report_trader.core import (
    AlertCategory,
    AlertDetail,
    AlertsView,
    AlertView,
    CoinTradeView,
    LiveBlock,
    LiveSettings,
    LiveStatusView,
    LoadState,
    Mode,
    PaperHolding,
    SaveResult,
    ScreenId,
    SettingsView,
    TodayView,
    TradeStatusView,
    UiContext,
    UpbitKeyView,
)
from coin_report_trader.core.texts import CODE_KEY_EXPIRY
from coin_report_trader.ui import (
    create_main_window,
    current_screen,
    screen_widget,
    select_screen,
    theme,
)
from coin_report_trader.ui.dialogs import build_live_confirm_box
from coin_report_trader.ui.texts import LIVE_CONFIRM_BODY

COINS = ("KRW-AAA", "KRW-BBB")
NOW = datetime(2026, 1, 2, 1, 30, tzinfo=UTC)
LOCK_TEXT = "실거래는 고른 코인이 모두 모의 회차 30회를 채운 뒤에 켤 수 있습니다."
RUNNING_NOTE = "지금은 실거래가 돌고 있습니다. 아래는 모의매매의 마지막 기록입니다."


class Actions:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.saves: list[dict] = []

    def save_settings(self, coins, retention_days, **kwargs) -> None:
        self.saves.append({"coins": coins, "retention_days": retention_days, **kwargs})

    def save_live_rounds_n(self, n) -> None:
        self.calls.append(("save_live_rounds_n", n))

    def __getattr__(self, name: str) -> Any:
        def call(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, *args))

        return call


@pytest.fixture
def actions() -> Actions:
    return Actions()


@pytest.fixture
def window(qapp: QApplication, actions: Actions):
    made = create_main_window(UiContext("0.0.1", "X", actions, FakeTray()))
    made.resize(1280, 1400)
    made.show()
    yield made
    made._quitting = True
    made.close()
    made.deleteLater()


def _find(parent: QWidget, kind: type, name: str) -> Any:
    found = parent.findChild(kind, name)
    assert found is not None, name
    return found


def _paper(window) -> QWidget:
    return screen_widget(window, ScreenId.PAPER)


def _live(window) -> QWidget:
    return screen_widget(window, ScreenId.LIVE)


def _text(window, name: str) -> str:
    return _find(window, QLabel, name).text()


def _status(**changes: Any) -> TradeStatusView:
    values: dict[str, Any] = {
        "user_paused": False,
        "error_paused": False,
        "error_cause": None,
        "error_detail": None,
        "stop_loss_off": False,
        "starting_step": None,
        "next_round_utc": NOW + timedelta(hours=1),
        "as_of": NOW,
    }
    values.update(changes)
    return TradeStatusView(**values)


def _live_status(
    mode=Mode.PAPER, blocks=(), counts=(), locked=False, sell_all=False, editable=False
):
    return LiveStatusView(
        mode, True, tuple(blocks), tuple(counts), sell_all, NOW, locked,
        live_values_editable=editable, live_budget_editable=editable,
    )  # fmt: skip


def _today(**changes: Any) -> TodayView:
    values: dict[str, Any] = {
        "realized_pnl": Decimal(1500),
        "daily_loss_limit": Decimal(30000),
        "used": Decimal(0),
        "budget": Decimal(300000),
        "paper_krw": Decimal(900000),
        "limit_reached": False,
        "as_of": NOW,
    }
    values.update(changes)
    return TodayView(**values)


def _coin(market: str, qty: str | None, value: str | None, sell_all: str | None = None):
    holding = None if qty is None else PaperHolding(
        market, Decimal(qty), Decimal(0), Decimal(1000), Decimal(1000) * Decimal(qty), Decimal(qty)
    )
    return CoinTradeView(
        market,
        Decimal(1000),
        NOW,
        holding,
        Decimal(qty or 0),
        None if value is None else Decimal(value),
        None,
        False,
        None,
        None,
        (),
        (),
        False,
        sell_all,
        NOW,
    )


def _key(present=True, can_edit=True) -> UpbitKeyView:
    created = date(2026, 1, 2)
    return UpbitKeyView(present, created, created + timedelta(days=365), can_edit, None)


def _done(window, coins=COINS, live: LiveSettings | None = None) -> None:
    window.apply(SettingsView(coins, 30, True, live=live))


# --- 사이드바 ---


def test_the_sidebar_has_eight_screens_in_order(window):
    nav = _find(window, QWidget, "screenNav")
    assert [nav.item(i).text() for i in range(nav.count())] == [
        "사용 안내",
        "현황",
        "모의매매",
        "매매(실거래)",
        "계정",
        "보고서",
        "기록",
        "설정",
    ]
    assert [current_screen(window)] == [ScreenId.FIRST_SETUP]
    assert _paper(window).objectName() == "screen_paper"
    assert _live(window).objectName() == "screen_live"
    for index in (2, 3):
        assert not nav.item(index).icon().isNull()


def _live_item(window):
    nav = _find(window, QWidget, "screenNav")
    return nav.item(list(ScreenId).index(ScreenId.LIVE))


def test_the_live_item_is_dim_only_while_the_menu_is_locked_and_still_selectable(window):
    _done(window)
    item = _live_item(window)
    default = item.foreground().color().name()
    window.apply(
        _live_status(blocks=(LiveBlock.NOT_ENOUGH_ROUNDS.value,), counts=(("KRW-AAA", 3, 30),),
                     locked=True)
    )
    assert item.foreground().color() == QColor(theme.TEXT_DISABLED)  # 색 토큰이다
    assert item.flags() & Qt.ItemFlag.ItemIsSelectable
    assert item.flags() & Qt.ItemFlag.ItemIsEnabled
    nav = _find(window, QWidget, "screenNav")
    nav.setCurrentRow(list(ScreenId).index(ScreenId.LIVE))  # 흐려도 고를 수 있다
    assert current_screen(window) is ScreenId.LIVE
    window.apply(_live_status(counts=(("KRW-AAA", 30, 30),), locked=False))
    assert item.foreground().color().name() != QColor(theme.TEXT_DISABLED).name()
    assert item.foreground().color().name() == default
    # 다른 줄은 흐리지 않다.
    other = nav.item(list(ScreenId).index(ScreenId.PAPER))
    assert other.foreground().color().name() == default


def test_the_dim_item_stays_dim_after_other_values_arrive(window):
    _done(window)
    locked = _live_status(blocks=(LiveBlock.NO_COINS.value,), locked=True)
    window.apply(locked)
    window.apply(_status())
    window.apply(_today())
    assert _live_item(window).foreground().color() == QColor(theme.TEXT_DISABLED)


def test_the_remembered_screen_after_the_tray_includes_the_two_new_screens(window):
    for screen_id in (ScreenId.PAPER, ScreenId.LIVE):
        select_screen(window, screen_id)
        window.close()
        assert not window.isVisible()
        window.bring_to_front()
        assert window.isVisible()
        assert current_screen(window) is screen_id


def test_the_dim_color_is_a_token_not_a_literal(window):
    from pathlib import Path

    from coin_report_trader.ui import main_window

    source = Path(main_window.__file__).read_text(encoding="utf-8")
    assert "#" not in source.split("def _dim_live_menu")[1].split("def _first_setup_done")[0]


# --- 매매(실거래) 화면 ---


def test_before_the_first_setup_each_screen_says_so(window):
    window.apply(SettingsView((), 30, False))
    # 모의매매 화면의 몸통은 단계 화면이다(그 곁에 "모의매매로 가기"는 없다).
    assert _text(window, "liveMessage") == "처음 설정을 마치면 실거래를 켤 수 있습니다."
    assert _find(window, QWidget, "paperContent").isHidden()
    assert not _find(window, QWidget, "paperSetup").isHidden()
    assert _find(window, QWidget, "liveContent").isHidden()
    assert _find(window, QPushButton, "goPaper").text() == "모의매매로 가기"
    _done(window)
    assert _find(window, QWidget, "paperSetup").isHidden()
    assert _find(window, QLabel, "liveMessage").isHidden()
    assert not _find(window, QWidget, "paperContent").isHidden()
    assert not _find(window, QWidget, "liveContent").isHidden()


def test_a_locked_menu_shows_the_lock_text_and_the_counts(window):
    _done(window)
    select_screen(window, ScreenId.LIVE)
    lock = _find(window, QWidget, "liveLock")
    assert lock.isHidden()
    window.apply(
        _live_status(
            blocks=(LiveBlock.NOT_ENOUGH_ROUNDS.value,),
            counts=(("KRW-AAA", 29, 30), ("KRW-BBB", 30, 30)),
            locked=True,
        )
    )
    assert not lock.isHidden()
    assert _text(window, "liveLockText") == LOCK_TEXT
    assert _text(window, "liveLockCounts") == "AAA 29/30회\nBBB 30/30회"
    assert not _find(window, QPushButton, "liveOn").isEnabled()


def test_the_lock_text_uses_the_chosen_n(window):
    _done(window)
    window.apply(_live_status(counts=(("KRW-AAA", 3, 100),), locked=True))
    assert _text(window, "liveLockText") == (
        "실거래는 고른 코인이 모두 모의 회차 100회를 채운 뒤에 켤 수 있습니다."
    )


def test_a_locked_menu_without_coins_shows_the_no_coins_text(window):
    _done(window, coins=())
    window.apply(_live_status(blocks=(LiveBlock.NO_COINS.value,), counts=(), locked=True))
    assert _text(window, "liveLockCounts") == LiveBlock.NO_COINS.value


def test_an_unlocked_menu_has_no_lock_text(window):
    _done(window)
    window.apply(_live_status(counts=(("KRW-AAA", 30, 30),), locked=False))
    assert _find(window, QWidget, "liveLock").isHidden()
    assert _text(window, "liveLockText") == ""


def test_while_locked_the_key_and_the_live_settings_work_but_the_live_on_button_does_not(
    window, actions
):
    _done(window)
    select_screen(window, ScreenId.LIVE)
    window.apply(_status(user_paused=True))
    window.apply(_key(present=False))
    window.apply(_live_status(blocks=(LiveBlock.NO_KEY.value,), counts=(("KRW-AAA", 1, 30),),
                              locked=True, editable=True))
    assert not _find(window, QPushButton, "liveOn").isEnabled()
    assert _find(window, QPushButton, "liveUpbitKeySet").isEnabled()
    budget = _find(window, QWidget, "liveSetBudget")
    assert budget.isEnabled()
    budget.setText("100000")
    assert _find(window, QPushButton, "liveSetSave").isEnabled()


def test_after_turning_on_the_paused_note_says_the_rounds_follow_the_resume(window):
    _done(window)
    note = _find(window, QLabel, "liveResumeNote")
    assert note.isHidden()
    window.apply(_status(mode=Mode.LIVE, user_paused=True))
    window.apply(_live_status(Mode.LIVE))
    assert not note.isHidden()
    assert "멈춤 풀기" in note.text()
    assert "실거래 회차" in note.text()
    window.apply(_status(mode=Mode.LIVE, user_paused=False))
    assert note.isHidden()  # 멈춤을 풀면 글이 사라진다
    window.apply(_status(mode=Mode.PAPER, user_paused=True))
    window.apply(_live_status(Mode.PAPER))
    assert note.isHidden()  # 모의매매 중에는 보이지 않는다


def test_the_live_on_confirm_has_the_paper_stop_line_in_the_body(qapp):
    assert LIVE_CONFIRM_BODY.splitlines()[-1] == (
        "확인하면 모의매매가 멈춥니다. 걸린 모의 주문은 취소되고, 모의 보유는 팔지 않고 그대로 "
        "남습니다."
    )
    from coin_report_trader.core import LiveConfirmView

    view = LiveConfirmView(Decimal(1), (), Decimal(1), (), Decimal(1), NOW)
    box = build_live_confirm_box(None, view)
    try:
        body = _find(box, QLabel, "confirmBody")
        assert body.text() == LIVE_CONFIRM_BODY
        assert "모의매매가 멈춥니다" in body.text()
    finally:
        box.deleteLater()


# --- 모의매매 화면 ---


def test_the_paper_account_shows_the_virtual_values(window):
    _done(window)
    window.apply(_today())
    window.apply(_coin("KRW-AAA", "3", "3000"))
    window.apply(_coin("KRW-BBB", None, None))
    assert _text(window, "paperAccountKrw") == "가상 원화 900,000원"
    assert _text(window, "paperAccountHoldings") == "가상 보유 평가 합 3,000원"
    assert _text(window, "paperAccountTotal") == "가상 총자산 903,000원"
    assert _text(window, "paperAccountPnl") == "▲ +1,500원"
    assert _text(window, "paperAccountLimit") == "하루 손실 한도 30,000원"


def test_an_unknown_holding_value_leaves_the_sum_and_the_total_empty(window):
    _done(window)
    window.apply(_today())
    window.apply(_coin("KRW-AAA", "3", None))
    assert _text(window, "paperAccountHoldings") == "가상 보유 평가 합 -"
    assert _text(window, "paperAccountTotal") == "가상 총자산 -"


def test_the_paper_pause_card_shows_the_state_and_the_sell_all_results(window):
    _done(window)
    assert _text(window, "paperPauseState") == "멈춤 상태가 아닙니다."
    assert _text(window, "paperSellAllResults") == "전량 매도 결과가 없습니다."
    window.apply(_status(user_paused=True))
    assert _text(window, "paperPauseState") == "멈춤(사용자)"
    window.apply(_status(user_paused=True, error_paused=True))
    assert _text(window, "paperPauseState") == "멈춤(사용자) · 오류 멈춤"
    window.apply(_coin("KRW-AAA", "3", "3000", sell_all="전량 매도 주문을 냈습니다."))
    assert _text(window, "paperSellAllResults") == "AAA: 전량 매도 주문을 냈습니다."
    window.apply(_live_status(sell_all=True))
    assert _text(window, "paperSellAll") == "모의매매에서 '멈추고 전량 매도': 했음"


def test_the_paper_rounds_show_the_counts_and_the_n_choice_saves(window, actions):
    _done(window)
    window.apply(_live_status(counts=(("KRW-AAA", 3, 30), ("KRW-BBB", 30, 30))))
    assert _text(window, "paperRoundsCounts") == "AAA 3/30회\nBBB 30/30회"
    combo = _find(window, QComboBox, "paperRoundsN")
    assert combo.isEnabled()
    combo.setCurrentIndex(combo.findData(100))
    combo.activated.emit(combo.currentIndex())
    assert actions.calls[-1] == ("save_live_rounds_n", 100)


def test_the_paper_rounds_without_coins_say_there_are_none(window):
    _done(window, coins=())
    window.apply(_live_status(counts=()))
    assert _text(window, "paperRoundsCounts") == "고른 코인이 없습니다."


def test_while_live_runs_the_paper_screen_keeps_the_last_paper_values_dimmed(window):
    _done(window)
    window.apply(_today())
    window.apply(_coin("KRW-AAA", "3", "3000"))
    window.apply(_live_status(counts=(("KRW-AAA", 3, 30),)))
    note = _find(window, QLabel, "paperRunningNote")
    assert note.isHidden()
    combo = _find(window, QComboBox, "paperRoundsN")
    assert combo.isEnabled()
    # 실거래가 돈다: 이제 오는 값은 실거래 값이라 모의 화면은 마지막 모의 값을 그대로 둔다.
    window.apply(_status(mode=Mode.LIVE))
    window.apply(_live_status(Mode.LIVE, counts=(("KRW-AAA", 3, 30),)))
    window.apply(_today(paper_krw=Decimal(5000), realized_pnl=Decimal(-7)))
    window.apply(_coin("KRW-AAA", "9", "9000"))
    assert not note.isHidden()
    assert note.text() == RUNNING_NOTE
    assert _text(window, "paperAccountKrw") == "가상 원화 900,000원"
    assert _text(window, "paperAccountHoldings") == "가상 보유 평가 합 3,000원"
    assert not _find(window, QLabel, "paperAccountKrw").isEnabled()  # 흐리게
    assert not combo.isEnabled()  # N은 모의매매에서만 바꾼다
    window.apply(_status(mode=Mode.PAPER))
    window.apply(_live_status(Mode.PAPER, counts=(("KRW-AAA", 3, 30),)))
    assert note.isHidden()
    assert combo.isEnabled()


def test_the_paper_screen_has_no_emergency_buttons(window):
    _done(window)
    paper = _paper(window)
    texts = {button.text() for button in paper.findChildren(QPushButton)}
    assert "멈추고 전량 매도" not in texts  # 비상 단추는 현황 화면에 있다
    assert {"멈춤", "다시 돌리기"} <= texts  # 멈춤 묶음의 두 단추(설정 위치 명세 3.10)


def test_both_new_screens_say_it_is_not_investment_advice(window):
    _done(window)
    for name in ("paperAccountInfo", "liveModeInfo"):
        tip = _find(window, QWidget, name).toolTip()
        assert "투자 자문이 아닙니다" in tip
        assert "AI 판단은 틀릴 수 있습니다" in tip


# --- 설정 화면에서 빠진 것 ---


def test_the_settings_screen_has_none_of_the_moved_groups(window):
    _done(window)
    settings = screen_widget(window, ScreenId.SETTINGS)
    for name in (
        "liveUpbitKey",
        "liveSet",
        "liveMode",
        "liveOn",
        "liveOff",
        "paperRoundsN",
        "paperRoundsCounts",
        "paperSellAll",
    ):
        assert settings.findChild(QWidget, name) is None, name
    names = {w.objectName() for w in settings.findChildren(QWidget)}
    old = ("settingsUpbitKey", "settingsLive", "settingsMode")
    assert not any(name.startswith(old) for name in names)
    assert not any("liveSet" in name or "liveUpbitKey" in name for name in names)
    # 남는 것: 공통 값과 되돌리기·저장. 모의매매 값은 모의매매 화면으로 옮겼다.
    assert settings.findChild(QPushButton, "settingsSave") is not None
    assert settings.findChild(QPushButton, "settingsRevert") is not None
    assert settings.findChild(QWidget, "paperSetCoinTable") is None
    assert settings.findChild(QWidget, "paperSetBudget") is None


# --- 가는 곳 ---


def _alert(code: str, mode=Mode.PAPER, detail=None) -> AlertView:
    return AlertView(
        1, NOW, mode, AlertCategory.OTHER, code, None, "글", seen=True, detail=detail
    )


def _go(window, alert: AlertView) -> None:
    window.apply(AlertsView((alert,), {}, LoadState.READY))
    window._go_alert(alert)


def test_a_32_and_the_no_key_button_go_to_the_key_group_of_the_live_screen(window):
    _done(window)
    detail = AlertDetail("업비트 키", None, "만료", "만료일 2026-02-01", "그 뒤")
    _go(window, _alert(CODE_KEY_EXPIRY, detail=detail))
    assert current_screen(window) is ScreenId.LIVE
    select_screen(window, ScreenId.STATUS)
    window._go_account_key()
    assert current_screen(window) is ScreenId.LIVE


def test_a_15_goes_to_the_live_screen_when_it_is_about_the_live_settings(window, monkeypatch):
    _done(window)
    scrolls: list[Any] = []
    monkeypatch.setattr(
        type(window), "_scroll_page_to", staticmethod(lambda screen, widget: scrolls.append(screen))
    )
    _go(window, _alert("A-15", mode=Mode.LIVE))
    assert current_screen(window) is ScreenId.LIVE
    assert scrolls == [_live(window)]
    _go(window, _alert("A-15", mode=Mode.PAPER))
    assert current_screen(window) is ScreenId.SETTINGS  # 모의·공통 설정은 설정 화면
    assert scrolls[-1] is screen_widget(window, ScreenId.SETTINGS)


def test_the_live_save_result_and_field_errors_follow_the_screen_that_saved(window, actions):
    _done(window)
    # 설정 화면이 저장하면 글은 설정 화면에 보이고 실거래 화면에는 보이지 않는다.
    select_screen(window, ScreenId.SETTINGS)
    _find(window, QPushButton, "settingsSave").click()
    window.apply(SaveResult("settings", ok=True, message="저장했습니다."))
    assert _text(window, "settingsMessage") == "저장했습니다."
    assert _find(window, QLabel, "liveSetMessage").isHidden()
    assert "live" not in actions.saves[-1]
    QTest.qWait(0)
