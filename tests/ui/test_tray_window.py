"""4단계 7번: 트레이와 켜는 중 화면(M4 명세 3.2, 3.9). 값은 만든 값이다. 진짜 `TrayIcon`은 `show()`
없이 만들어 메뉴와 `activated`를 보고, 창은 가짜 트레이(`FakeTray`)로 숨기와 열기를 본다."""

import subprocess
import sys
from datetime import UTC, datetime
from typing import Any

import pytest
from fakes.tray import FakeTray
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QCloseEvent, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QSystemTrayIcon,
    QWidget,
)

from coin_report_trader.core import (
    AlertCategory,
    AlertDetail,
    AlertsView,
    AlertView,
    LoadState,
    Mode,
    ScreenId,
    SettingsView,
    StartupStep,
    TradeStatusView,
    TrayPort,
    UiContext,
)
from coin_report_trader.core.texts import CODE_KEY_EXPIRY, CODE_STARTUP_FAILED, STAGE_DUE_SAVE
from coin_report_trader.ui import (
    create_main_window,
    current_screen,
    screen_widget,
    select_screen,
)
from coin_report_trader.ui import main_window as main_window_module
from coin_report_trader.ui.icons import app_icon
from coin_report_trader.ui.tray import TrayIcon

NOW = datetime(2026, 1, 2, 1, 30, tzinfo=UTC)
COINS = ("KRW-AAA", "KRW-BBB")
QUIT_TITLE = "프로그램을 끝낼까요?"
QUIT_BODY = (
    "끝내도 보유와 걸어 둔 주문은 그대로 남습니다. "
    "꺼져 있는 동안에는 손절이 없고, 걸어 둔 주문이 체결될 수 있습니다."
)


class Actions:
    """부르면 안 되는 동작은 없다. 이 시험이 쓰는 것만 받는다."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def __getattr__(self, name: str) -> Any:
        def call(*args: Any, **kwargs: Any) -> None:
            self.calls.append(name)

        return call


class Confirm:
    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.asked: list[tuple[str, str]] = []

    def __call__(self, title: str, body: str) -> bool:
        self.asked.append((title, body))
        return self.answer


def _find(parent: QWidget, kind: type, name: str) -> Any:
    found = parent.findChild(kind, name)
    assert found is not None, name
    return found


def _status(**changes: Any) -> TradeStatusView:
    values: dict[str, Any] = {
        "user_paused": False,
        "error_paused": False,
        "error_cause": None,
        "error_detail": None,
        "stop_loss_off": False,
        "starting_step": None,
        "next_round_utc": None,
        "as_of": NOW,
    }
    values.update(changes)
    return TradeStatusView(**values)


def _make(qapp: QApplication, tray: TrayPort | None, actions: Any = None) -> Any:
    window = create_main_window(UiContext("0.0.1", "X", actions or Actions(), tray))
    window.resize(1200, 900)
    window.show()
    return window


@pytest.fixture
def tray() -> FakeTray:
    return FakeTray()


@pytest.fixture
def window(qapp: QApplication, tray: FakeTray):
    made = _make(qapp, tray)
    yield made
    made._quitting = True  # 닫기가 숨기로 막히지 않게 한 뒤 치운다
    made.close()
    made.deleteLater()


# --- 진짜 TrayIcon(show() 없이) ---


def test_the_real_tray_icon_is_a_tray_port_and_is_not_shown_by_itself(qapp):
    icon = TrayIcon()
    assert isinstance(icon, TrayPort)
    assert not icon._icon.isVisible()  # `show_icon()` 전에는 보이지 않는다
    assert icon.available() is QSystemTrayIcon.isSystemTrayAvailable()


def test_the_menu_has_open_a_separator_and_quit_in_this_order(qapp):
    menu = TrayIcon().menu()
    actions = menu.actions()
    assert [a.isSeparator() for a in actions] == [False, True, False]
    assert [a.text() for a in actions if not a.isSeparator()] == ["열기", "끝내기"]
    assert actions[0].objectName() == "trayOpen"
    assert actions[2].objectName() == "trayQuit"


def test_the_menu_items_call_the_given_functions(qapp):
    icon = TrayIcon()
    calls: list[str] = []
    icon.on_open(lambda: calls.append("open"))
    icon.on_quit(lambda: calls.append("quit"))
    actions: list[QAction] = [a for a in icon.menu().actions() if not a.isSeparator()]
    actions[0].trigger()
    actions[1].trigger()
    assert calls == ["open", "quit"]


def test_a_double_click_opens_and_other_clicks_do_not(qapp):
    icon = TrayIcon()
    calls: list[str] = []
    icon.on_open(lambda: calls.append("open"))
    reason = QSystemTrayIcon.ActivationReason
    for other in (reason.Trigger, reason.Context, reason.MiddleClick):
        icon._icon.activated.emit(other)
    assert calls == []
    icon._icon.activated.emit(reason.DoubleClick)
    assert calls == ["open"]


def test_the_tooltip_is_set_and_hiding_shows_no_balloon(qapp, monkeypatch):
    balloons: list[tuple] = []
    monkeypatch.setattr(QSystemTrayIcon, "showMessage", lambda self, *a: balloons.append(a))
    monkeypatch.setattr(QSystemTrayIcon, "show", lambda self: None)
    monkeypatch.setattr(TrayIcon, "available", lambda self: True)  # 진짜 트레이가 있는 PC처럼
    icon = TrayIcon()
    window = _make(qapp, icon)
    window.set_confirm_handler(Confirm(False))
    icon.set_tooltip("Coin Report Trader · 모의매매")
    assert icon.tooltip() == "Coin Report Trader · 모의매매"
    window.close()  # 트레이로 숨는다
    assert not window.isVisible()
    assert balloons == []  # REQ-ALERT-023
    window._quitting = True
    window.close()
    window.deleteLater()


def test_the_icons_are_drawn_when_called_and_not_when_imported():
    code = (
        "import coin_report_trader.ui.icons as i, coin_report_trader.ui.tray, "
        "coin_report_trader.ui.main_window\n"
        "from PySide6.QtGui import QGuiApplication\n"
        "assert QGuiApplication.instance() is None\n"
        "assert callable(i.app_icon)\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr


def test_the_app_icon_has_several_sizes_and_the_window_uses_it(qapp, window):
    icon = app_icon()
    assert not icon.isNull()
    assert len(icon.availableSizes()) >= 3
    assert not window.windowIcon().isNull()


# --- 숨기와 다시 열기 ---


def test_the_window_registers_with_the_tray_and_the_icon_shows_when_it_opens(window, tray):
    assert tray.shown == 1
    tray.open()
    tray.open()
    assert tray.shown == 1  # 한 번만 보인다


def test_closing_hides_the_window_and_the_program_goes_on(qapp, window, tray):
    select_screen(window, ScreenId.SETTINGS)
    window.close()
    assert not window.isVisible()
    assert not QApplication.quitOnLastWindowClosed()
    tray.open()
    assert window.isVisible()
    assert current_screen(window) is ScreenId.SETTINGS  # 숨기 전에 보던 화면이다


def test_the_close_event_is_refused_with_a_tray_and_accepted_when_quitting(qapp, window):
    event = QCloseEvent()
    window.closeEvent(event)
    assert not event.isAccepted()  # 닫기는 숨기이므로 창은 닫히지 않는다(앱도 끝나지 않는다)
    assert not window.isVisible()
    window.show()
    window._quitting = True
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()


def test_the_close_event_is_accepted_without_a_tray(qapp):
    window = _make(qapp, FakeTray(available=False))
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()
    window.deleteLater()


def test_the_open_menu_item_shows_the_hidden_window_and_raises_it(qapp, window, tray, monkeypatch):
    raised: list[str] = []
    monkeypatch.setattr(type(window), "raise_", lambda self: raised.append("raise"))
    monkeypatch.setattr(type(window), "activateWindow", lambda self: raised.append("activate"))
    window.close()
    tray.open()
    assert window.isVisible()
    assert raised == ["raise", "activate"]


def test_bring_to_front_shows_a_minimized_window(qapp, window):
    window.showMinimized()
    QApplication.processEvents()
    assert window.isMinimized() or not window.isVisible()
    window.bring_to_front()
    assert window.isVisible()
    assert not window.isMinimized()


def test_bring_to_front_on_a_visible_window_only_raises_it(qapp, window, monkeypatch):
    shown: list[str] = []
    monkeypatch.setattr(type(window), "showNormal", lambda self: shown.append("normal"))
    window.bring_to_front()
    assert shown == []


def test_no_tray_means_closing_ends_the_window_as_before(qapp):
    no_tray = FakeTray(available=False)
    window = _make(qapp, no_tray)
    assert QApplication.quitOnLastWindowClosed()
    window.close()
    assert not window.isVisible()
    assert no_tray.shown == 0
    window.deleteLater()


def test_without_a_tray_object_the_window_follows_the_system(qapp):
    window = _make(qapp, None)
    expected = QSystemTrayIcon.isSystemTrayAvailable()
    assert (window._tray is not None) is expected
    assert QApplication.quitOnLastWindowClosed() is (not expected)
    window._quitting = True
    window.close()
    window.deleteLater()


COMMIT_DATA = "2commitDataRequest(QSessionManager&)"


def test_a_window_with_a_tray_connects_to_the_session_end_signal(qapp):
    app = QGuiApplication.instance()
    before = app.receivers(COMMIT_DATA)
    window = _make(qapp, FakeTray())
    assert app.receivers(COMMIT_DATA) == before + 1  # `commitDataRequest`에 처리를 이었다
    window._quitting = True
    window.close()
    window.deleteLater()


def test_a_window_without_a_tray_does_not_connect_to_the_session_end_signal(qapp):
    app = QGuiApplication.instance()
    before = app.receivers(COMMIT_DATA)
    window = _make(qapp, FakeTray(available=False))
    assert app.receivers(COMMIT_DATA) == before
    window.close()
    window.deleteLater()


def test_a_window_session_end_is_not_blocked_by_hiding(qapp, window):
    window._on_session_end()  # `commitDataRequest`가 이 처리를 부른다(Windows가 끝난다)
    window.close()
    assert not window.isVisible()


# --- 끝내기(SCR-06-8) ---


def test_quit_asks_even_when_the_window_is_hidden_and_cancel_does_nothing(
    qapp, window, tray, monkeypatch
):
    confirm = Confirm(False)
    window.set_confirm_handler(confirm)
    quits: list[str] = []
    monkeypatch.setattr(QApplication, "quit", staticmethod(lambda: quits.append("quit")))
    window.close()
    assert not window.isVisible()
    tray.quit()
    assert confirm.asked == [(QUIT_TITLE, QUIT_BODY)]
    assert quits == []
    assert not window.isVisible()  # 아무 일도 없다
    window.close()  # 다시 닫아도 숨기만 한다
    assert not window.isVisible()


def test_quit_with_ok_ends_the_event_loop(qapp, window, tray, monkeypatch):
    confirm = Confirm(True)
    window.set_confirm_handler(confirm)
    quits: list[str] = []
    monkeypatch.setattr(QApplication, "quit", staticmethod(lambda: quits.append("quit")))
    tray.quit()
    assert confirm.asked == [(QUIT_TITLE, QUIT_BODY)]
    assert quits == ["quit"]
    window.close()  # 끝내는 중이면 닫기가 막히지 않는다
    assert not window.isVisible()


def test_the_quit_box_is_the_real_confirm_box_with_the_window_as_parent(
    qapp, window, tray, monkeypatch
):
    seen: list[tuple] = []

    def fake(parent, title, body, *rest):
        seen.append((parent, title, body))
        return False

    monkeypatch.setattr(main_window_module, "ask_confirm", fake)
    window.close()
    tray.quit()
    assert seen == [(window, QUIT_TITLE, QUIT_BODY)]  # 숨어 있어도 창이 부모다


def test_the_quit_box_texts_and_buttons_are_the_designed_ones(qapp, window):
    from coin_report_trader.ui.dialogs import build_confirm_box

    box = build_confirm_box(window, QUIT_TITLE, QUIT_BODY, "확인")
    try:
        assert box.windowTitle() == QUIT_TITLE
        assert QUIT_BODY in " ".join(label.text() for label in box.findChildren(QLabel))
        ok = _find(box, QPushButton, "confirmOk")
        cancel = _find(box, QPushButton, "confirmCancel")
        assert (ok.text(), cancel.text()) == ("확인", "취소")
        assert cancel.isDefault()
    finally:
        box.deleteLater()


# --- 툴팁 ---


@pytest.mark.parametrize(
    ("changes", "text"),
    [
        ({}, "Coin Report Trader · 모의매매"),
        ({"user_paused": True}, "Coin Report Trader · 모의매매 · 멈춤(사용자)"),
        ({"error_paused": True}, "Coin Report Trader · 모의매매 · 오류 멈춤"),
        (
            {"user_paused": True, "error_paused": True},
            "Coin Report Trader · 모의매매 · 멈춤(사용자) · 오류 멈춤",
        ),
        ({"mode": Mode.LIVE}, "Coin Report Trader · 실거래"),
        ({"mode": Mode.LIVE, "user_paused": True}, "Coin Report Trader · 실거래 · 멈춤(사용자)"),
    ],
)
def test_the_tooltip_follows_the_trade_status(window, tray, changes, text):
    assert tray.tooltips[0] == "Coin Report Trader · 모의매매"  # 값이 오기 전
    window.apply(_status(**changes))
    assert tray.tooltip == text
    window.apply(_status())
    assert tray.tooltip == "Coin Report Trader · 모의매매"


# --- 상태 띠의 켜는 중 ---


def _starting(window: Any) -> QLabel:
    return _find(window, QLabel, "tradeBandStarting")


@pytest.mark.parametrize(
    ("step", "text"),
    [
        (StartupStep.NETWORK, "켜는 중: 네트워크 확인"),
        (StartupStep.RECONCILE, "켜는 중: 거래소와 맞춰 보는 중"),
        (StartupStep.STOP_CHECK, "켜는 중: 손절 점검"),
        (StartupStep.MISSED, "켜는 중: 놓친 회차"),
        ("켜는 중: 거래소와 맞춰 보는 중", "켜는 중: 거래소와 맞춰 보는 중"),  # 3단계의 글
        ("켜는 중: 손절 점검", "켜는 중: 손절 점검"),
    ],
)
def test_the_starting_tag_draws_both_forms(window, step, text):
    window.apply(SettingsView(COINS, 30, True))
    window.apply(_status(starting_step=step))
    assert not _starting(window).isHidden()
    assert _starting(window).text() == text
    window.apply(_status())
    assert _starting(window).isHidden()


def test_the_starting_tag_is_error_colored_only_while_retrying(window):
    window.apply(SettingsView(COINS, 30, True))
    window.apply(_status(starting_step=StartupStep.NETWORK))
    assert "color: #FF9548" not in _starting(window).styleSheet()
    assert "color: #EEF5F1" in _starting(window).styleSheet()
    window.apply(_status(starting_step=StartupStep.NETWORK, starting_retry=True))
    assert "color: #FF9548" in _starting(window).styleSheet()  # `error`
    assert "color: #EEF5F1" not in _starting(window).styleSheet()
    window.apply(_status(starting_step="켜는 중: 손절 점검", starting_retry=True))
    assert "color: #FF9548" in _starting(window).styleSheet()
    window.apply(_status(starting_step=StartupStep.MISSED))
    assert "color: #EEF5F1" in _starting(window).styleSheet()
    assert _starting(window).property("tone") is None  # 이 칸은 `tone`을 쓰지 않는다


def test_the_starting_tag_sits_after_stop_off_and_before_the_alerts(window):
    order = [
        child.objectName()
        for child in _find(window, QWidget, "tradeBand").findChildren(QWidget)
        if child.objectName() in ("tradeBandStopOff", "tradeBandStarting", "tradeBandAlerts")
    ]
    assert order == ["tradeBandStopOff", "tradeBandStarting", "tradeBandAlerts"]


# --- 알림의 가는 곳 ---


def _alert(code: str, category: AlertCategory, **changes: Any) -> AlertView:
    values: dict[str, Any] = {"seen": True, "detail": None}
    values.update(changes)
    return AlertView(1, NOW, Mode.PAPER, category, code, None, "글", **values)


def _go(window: Any, alert: AlertView) -> None:
    window.apply(AlertsView((alert,), {}, LoadState.READY))
    status = screen_widget(window, ScreenId.STATUS)
    select_screen(window, ScreenId.STATUS)
    _find(status, QPushButton, f"alertTab_{alert.category.value}").click()
    QApplication.processEvents()
    line = _find(status, QLabel, "alertLine_1")
    QTest.mouseClick(line, Qt.MouseButton.LeftButton)
    select_screen(window, ScreenId.REPORTS)
    _find(status, QPushButton, "alertGo_1").click()


def _record(window: Any, monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, Any]]:
    scrolls: list[tuple[Any, Any]] = []
    real = type(window)._scroll_page_to

    def scroll(screen: QWidget, widget: QWidget | None) -> None:
        scrolls.append((screen, widget))
        real(screen, widget)

    monkeypatch.setattr(type(window), "_scroll_page_to", staticmethod(scroll))
    return scrolls


def test_a_32_goes_to_the_upbit_key_group_of_the_settings(window, monkeypatch):
    window.apply(SettingsView(COINS, 30, True))
    scrolls = _record(window, monkeypatch)
    detail = AlertDetail("업비트 키", None, "만료", "만료일 2026-02-01", "그 뒤")
    _go(window, _alert(CODE_KEY_EXPIRY, AlertCategory.OTHER, detail=detail))
    settings = screen_widget(window, ScreenId.SETTINGS)
    assert current_screen(window) is ScreenId.SETTINGS
    assert scrolls == [(settings, _find(settings, QWidget, "settingsUpbitKey"))]
    assert _find(settings, QWidget, "settingsUpbitKey").isVisibleTo(settings)


def test_a_21_goes_to_the_top_of_the_status_screen(window, monkeypatch):
    window.apply(SettingsView(COINS, 30, True))
    scrolls = _record(window, monkeypatch)
    detail = AlertDetail("켜기", None, "오류", "내용", "그 뒤")
    _go(window, _alert(CODE_STARTUP_FAILED, AlertCategory.ERROR, detail=detail))
    assert current_screen(window) is ScreenId.STATUS
    assert scrolls == [(screen_widget(window, ScreenId.STATUS), None)]


def test_a_29_due_save_goes_to_the_top_of_the_status_screen(window, monkeypatch):
    window.apply(SettingsView(COINS, 30, True))
    scrolls = _record(window, monkeypatch)
    detail = AlertDetail(STAGE_DUE_SAVE, None, "오류", "내용", "그 뒤")
    _go(window, _alert("A-29", AlertCategory.ERROR, detail=detail))
    assert current_screen(window) is ScreenId.STATUS
    assert scrolls == [(screen_widget(window, ScreenId.STATUS), None)]


# --- "모든 코인에 같게" 확인 창이 창의 확인 처리를 거친다 ---

A, B = COINS


def _per_coin_screen(window: Any) -> QWidget:
    window.apply(SettingsView(COINS, 30, True))
    select_screen(window, ScreenId.SETTINGS)
    return screen_widget(window, ScreenId.SETTINGS)


def _differ(screen: QWidget) -> QCheckBox:
    box = _find(screen, QCheckBox, "settingsPerCoin3")
    box.click()
    _find(screen, QLineEdit, f"settingsAddRatio_{A}").setText("22")
    _find(screen, QLineEdit, f"settingsAddRatio_{B}").setText("21")
    return box


def test_same_for_all_asks_through_the_window_handler_and_cancel_keeps(window):
    confirm = Confirm(False)
    window.set_confirm_handler(confirm)
    screen = _per_coin_screen(window)
    box = _differ(screen)
    box.click()
    assert confirm.asked == [
        ("모든 코인에 같게 할까요?", "맨 위 코인의 값이 모든 코인에 쓰입니다.")
    ]
    assert box.isChecked()
    assert _find(screen, QLineEdit, f"settingsAddRatio_{B}").text() == "21"


def test_same_for_all_with_ok_copies_the_top_coin(window):
    confirm = Confirm(True)
    window.set_confirm_handler(confirm)
    screen = _per_coin_screen(window)
    box = _differ(screen)
    box.click()
    assert len(confirm.asked) == 1
    assert not box.isChecked()
    assert _find(screen, QLineEdit, "settingsAddRatio").text() == "22"


def test_same_for_all_without_a_handler_calls_ask_confirm(window, monkeypatch):
    from coin_report_trader.ui import setup_steps

    asked: list[tuple] = []
    monkeypatch.setattr(setup_steps, "ask_confirm", lambda *a: asked.append(a) or True)
    window.set_confirm_handler(None)
    screen = _per_coin_screen(window)
    box = _differ(screen)
    box.click()
    assert len(asked) == 1
    assert asked[0][1:3] == ("모든 코인에 같게 할까요?", "맨 위 코인의 값이 모든 코인에 쓰입니다.")


def test_the_first_setup_steps_also_follow_the_window_handler(window):
    confirm = Confirm(True)
    window.set_confirm_handler(confirm)
    steps = screen_widget(window, ScreenId.FIRST_SETUP).flow.steps
    assert all(step.confirm_handler is not None for step in steps)
    window.set_confirm_handler(None)
    assert all(step.confirm_handler is None for step in steps)
