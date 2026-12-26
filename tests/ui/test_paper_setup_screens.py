"""사용 안내, 모의매매 화면의 설정·멈춤·다시 시작, 매매(실거래) 화면의 설정 묶음(판 1.2.0 명세).

가짜 동작이 받은 인자만 본다. 거래 코드는 부르지 않고 거래소와 `claude`도 부르지 않는다. 값은
모두 만든 값이다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from acceptance.m3_support import fill_trade_fields
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QPushButton, QWidget

from coin_report_trader.core import (
    AlertCategory,
    AlertsView,
    AlertView,
    LiveSettings,
    LiveStatusView,
    LiveTradeSettings,
    LiveTradeView,
    LoadState,
    Market,
    MarketsView,
    Mode,
    SaveResult,
    ScreenId,
    SettingsView,
    TradeStatusView,
    UiContext,
)
from coin_report_trader.core.trade import TradeSettings
from coin_report_trader.ui import create_main_window, current_screen, screen_widget, select_screen
from coin_report_trader.ui.texts import (
    GUIDE_STEP_COUNT,
    GUIDE_STEP_NAMES,
    PAPER_RESTART_FAILED,
    RESTART_CONFIRM_TITLE,
)

NOW = datetime(2026, 12, 18, 3, 0, tzinfo=UTC)
A, B = "KRW-AAA", "KRW-BBB"
MARKETS = tuple(Market(code, code[4:], False) for code in (A, B))


class Actions:
    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.saves: list[dict[str, Any]] = []
        self.live_saves: list[tuple] = []

    def __getattr__(self, name: str) -> Any:
        def call(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, *args))

        return call

    def save_settings(self, coins, retention_days, **kwargs) -> None:
        self.saves.append({"coins": coins, "retention_days": retention_days, **kwargs})

    def save_live_settings(self, settings, *, accept_below_stop=()) -> None:
        self.live_saves.append((settings, accept_below_stop))

    def names(self) -> list[str]:
        return [call[0] for call in self.calls]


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
    made.resize(1280, 1400)
    made.show()
    yield made
    made.close()
    made.deleteLater()


def _find(parent: QWidget, kind: type, name: str):
    found = parent.findChild(kind, name)
    assert found is not None, name
    return found


def _text(window, name: str) -> str:
    return _find(window, QLabel, name).text()


def _done(window, **changes: Any) -> None:
    window.apply(SettingsView((A, B), 30, True, **changes))
    window.apply(MarketsView(LoadState.READY, MARKETS))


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


def _live_status(mode: Mode = Mode.PAPER, **changes: Any) -> LiveStatusView:
    return LiveStatusView(mode, True, (), (), True, NOW, **changes)


# --- 사용 안내(3.14). 판 1.3.0부터 도움말 화면 맨 위의 카드다(화면 개편 명세 2절 A, S8) ---


def _guide(window) -> QWidget:
    """도움말 화면(`screen_help`) 맨 위의 사용 안내 카드(`guideCard`)."""
    card = screen_widget(window, ScreenId.HELP).findChild(QWidget, "guideCard")
    assert card is not None
    return card


def test_the_guide_walks_through_nine_steps_with_back_and_next(window):
    guide = _guide(window)
    assert current_screen(window) is ScreenId.HELP
    assert _text(guide, "guideProgress") == f"1/{GUIDE_STEP_COUNT} · {GUIDE_STEP_NAMES[0]}"
    back = guide.findChild(QPushButton, "guideBack")
    assert back is None or not back.isVisible()
    assert _find(guide, QPushButton, "guideNext").isVisible()
    _find(guide, QPushButton, "guideNext").click()
    assert _text(guide, "guideProgress").startswith("2/9")
    assert _find(guide, QPushButton, "guideBack").isVisible()
    _find(guide, QPushButton, "guideBack").click()
    assert guide.current_number() == 1
    for _ in range(GUIDE_STEP_COUNT - 1):
        _find(guide, QPushButton, "guideNext").click()
    assert guide.current_number() == GUIDE_STEP_COUNT
    assert _find(guide, QPushButton, "guideStart").text() == "모의매매 설정 시작"
    assert not _find(guide, QPushButton, "guideNext").isVisible()


def test_the_guide_start_and_skip_go_to_the_paper_screen_before_the_first_setup(window):
    window.apply(SettingsView())
    guide = _guide(window)
    assert _find(guide, QPushButton, "guideSkip").text() == "건너뛰기"
    _find(guide, QPushButton, "guideSkip").click()
    assert current_screen(window) is ScreenId.PAPER
    select_screen(window, ScreenId.HELP)
    for _ in range(GUIDE_STEP_COUNT - 1):
        _find(guide, QPushButton, "guideNext").click()
    _find(guide, QPushButton, "guideStart").click()
    assert current_screen(window) is ScreenId.PAPER


def test_after_the_first_setup_the_guide_skip_reads_close_and_goes_to_the_status(window):
    _done(window)
    select_screen(window, ScreenId.HELP)
    guide = _guide(window)
    assert _find(guide, QPushButton, "guideSkip").text() == "닫기"
    _find(guide, QPushButton, "guideSkip").click()
    assert current_screen(window) is ScreenId.STATUS


def test_leaving_the_guide_and_coming_back_starts_at_step_one(window):
    guide = _guide(window)
    _find(guide, QPushButton, "guideNext").click()
    _find(guide, QPushButton, "guideNext").click()
    assert guide.current_number() == 3
    select_screen(window, ScreenId.STATUS)
    select_screen(window, ScreenId.HELP)
    assert guide.current_number() == 1


def test_the_guide_has_no_input_fields_and_calls_nothing(window, actions):
    guide = _guide(window)
    assert guide.findChildren(QLineEdit) == []
    for _ in range(GUIDE_STEP_COUNT - 1):
        _find(guide, QPushButton, "guideNext").click()
    assert actions.calls == []


def test_the_guide_go_buttons_open_their_menus(window):
    guide = _guide(window)
    targets = {
        "guideGoPaper": ScreenId.PAPER,
        "guideGoLive": ScreenId.LIVE,
        "guideGoStatus": ScreenId.STATUS,
        "guideGoSettings": ScreenId.SETTINGS,
    }
    for name, screen in targets.items():
        select_screen(window, ScreenId.HELP)
        for _ in range(GUIDE_STEP_COUNT - 1):  # 그 단추가 있는 단계를 찾는다
            button = guide.findChild(QPushButton, name)
            if button is not None and button.isVisible():
                break
            _find(guide, QPushButton, "guideNext").click()
        _find(guide, QPushButton, name).click()
        assert current_screen(window) is screen


# --- 처음 설정 전: 모의매매로 가기 ---


def test_go_paper_shows_before_the_first_setup_and_opens_the_paper_screen(window):
    window.apply(SettingsView())
    select_screen(window, ScreenId.STATUS)
    button = _find(screen_widget(window, ScreenId.STATUS), QPushButton, "goPaper")
    assert button.text() == "모의매매로 가기"
    assert button.isVisible()
    button.click()
    assert current_screen(window) is ScreenId.PAPER
    _done(window)
    select_screen(window, ScreenId.STATUS)
    assert not _find(screen_widget(window, ScreenId.STATUS), QPushButton, "goPaper").isVisible()


# --- 모의매매 화면 ---


def test_the_paper_screen_body_is_the_step_screen_until_the_first_setup_is_done(window):
    window.apply(SettingsView())
    select_screen(window, ScreenId.PAPER)
    assert _find(window, QWidget, "paperSetup").isVisible()
    assert not _find(window, QWidget, "paperContent").isVisible()
    _done(window)
    assert not _find(window, QWidget, "paperSetup").isVisible()
    assert _find(window, QWidget, "paperContent").isVisible()
    assert _find(window, QWidget, "paperSetForm").isVisible()


def test_the_paper_save_keeps_the_common_values_as_they_were(window, actions):
    _done(window)
    select_screen(window, ScreenId.PAPER)
    _find(window, QLineEdit, "paperSetBudget").setText("2,000,000")
    _find(window, QPushButton, "paperSetSave").click()
    assert len(actions.saves) == 1
    saved = actions.saves[0]
    assert saved["coins"] == (A, B)
    assert saved["retention_days"] == 30  # 공통 값은 마지막으로 받은 값 그대로
    assert "live" not in saved
    assert isinstance(saved["trade"], TradeSettings)


def test_the_paper_funds_are_dim_until_the_backend_opens_them(window):
    _done(window)
    select_screen(window, ScreenId.PAPER)
    funds = _find(window, QLineEdit, "paperSetPaperFunds")
    assert not funds.isEnabled()
    window.apply(SettingsView((A, B), 30, True, funds_editable=True, funds_floor=Decimal(500000)))
    assert funds.isEnabled()
    assert _text(window, "paperSetFundsFloor") == "줄일 수 있는 가장 작은 값 500,000원"
    window.apply(SettingsView((A, B), 30, True, funds_editable=False))
    assert not funds.isEnabled()


def test_the_pause_buttons_call_pause_and_resume_in_the_paper_mode(window, actions):
    _done(window)
    window.apply(_live_status(Mode.PAPER))
    window.apply(_status(user_paused=False))
    select_screen(window, ScreenId.PAPER)
    pause = _find(window, QPushButton, "paperPause")
    resume = _find(window, QPushButton, "paperResume")
    assert (pause.text(), resume.text()) == ("멈춤", "다시 돌리기")
    assert pause.isEnabled()
    assert not resume.isEnabled()
    pause.click()
    window.apply(_status(user_paused=True))
    assert resume.isEnabled()
    assert not pause.isEnabled()
    resume.click()
    assert actions.names().count("pause") == 1
    assert actions.names().count("resume_user") == 1


def test_the_paper_pause_buttons_are_dim_while_live_runs(window):
    _done(window)
    window.apply(_status(mode=Mode.LIVE))
    window.apply(_live_status(Mode.LIVE))
    select_screen(window, ScreenId.PAPER)
    assert not _find(window, QPushButton, "paperPause").isEnabled()
    assert not _find(window, QPushButton, "paperResume").isEnabled()
    assert not _find(window, QPushButton, "paperRestart").isEnabled()
    assert not _find(window, QLabel, "paperPauseLiveNote").isHidden()


def test_the_live_pause_buttons_work_only_in_the_live_mode(window, actions):
    _done(window)
    window.apply(_status(user_paused=False))
    window.apply(_live_status(Mode.PAPER))
    select_screen(window, ScreenId.LIVE)
    assert not _find(window, QPushButton, "livePause").isEnabled()
    window.apply(_status(mode=Mode.LIVE, user_paused=False))
    window.apply(_live_status(Mode.LIVE))
    _find(window, QPushButton, "livePause").click()
    window.apply(_status(mode=Mode.LIVE, user_paused=True))
    _find(window, QPushButton, "liveResume").click()
    assert actions.names().count("pause") == 1
    assert actions.names().count("resume_user") == 1


# --- 처음부터 다시 시작(3.6, SCR-06-13) ---


def test_the_restart_asks_first_and_cancel_calls_nothing(window, actions):
    _done(window)
    window.apply(_live_status(Mode.PAPER))
    select_screen(window, ScreenId.PAPER)
    cancel = Confirm(False)
    window.set_confirm_handler(cancel)
    button = _find(window, QPushButton, "paperRestart")
    assert button.text() == "처음부터 다시 시작"
    button.click()
    assert [title for title, _body in cancel.asked] == [RESTART_CONFIRM_TITLE]
    assert RESTART_CONFIRM_TITLE == "처음부터 다시 시작할까요?"
    assert "restart_paper_setup" not in actions.names()
    ok = Confirm(True)
    window.set_confirm_handler(ok)
    button.click()
    assert actions.names().count("restart_paper_setup") == 1


def test_a_failed_restart_shows_its_text_under_the_button(window):
    _done(window)
    window.apply(_live_status(Mode.PAPER))
    select_screen(window, ScreenId.PAPER)
    window.set_confirm_handler(Confirm(True))
    _find(window, QPushButton, "paperRestart").click()
    window.apply(SaveResult("paper_restart", ok=False))
    assert _text(window, "paperRestartMessage") == PAPER_RESTART_FAILED
    reason = "취소하지 못한 모의 주문이 있습니다."
    window.apply(SaveResult("paper_restart", ok=False, message=reason))
    assert _text(window, "paperRestartMessage") == reason


def test_after_a_restart_the_step_screen_hides_the_common_cards_and_the_key(window):
    _done(window)
    window.apply(_live_status(Mode.PAPER))
    select_screen(window, ScreenId.PAPER)
    window.set_confirm_handler(Confirm(True))
    _find(window, QPushButton, "paperRestart").click()
    window.apply(SettingsView())  # 다시 시작이 끝나 처음 설정 전의 값이 온다
    setup = screen_widget(window, ScreenId.PAPER).setup
    assert _find(window, QWidget, "paperSetup").isVisible()
    flow = setup.flow
    flow.coin_step.toggle(A)
    fill_trade_fields(setup)
    flow.back.click()  # 9에서 한 단계 뒤로: 8단계(키)는 건너뛰고 7로 간다
    assert flow.current_number() == 7
    assert not _find(setup, QWidget, "firstSetupRetention30").isVisible()  # 공통 카드는 가려진다
    assert not _find(setup, QWidget, "firstSetupBackupDays").isVisible()
    flow.next.click()
    assert flow.current_number() == 9


# --- 매매(실거래) 화면의 설정 묶음(3.7, 3.8) ---


def _live_settings(**changes: Any) -> LiveTradeSettings:
    live = LiveSettings(Decimal(100000), {A: Decimal(100)}, Decimal(3000))
    return LiveTradeSettings((A,), None, None, changes.get("live", live))


def test_the_live_form_is_dim_before_the_first_setup_and_open_after(window):
    window.apply(SettingsView())
    select_screen(window, ScreenId.LIVE)
    assert not _find(window, QLineEdit, "liveSetBudget").isEnabled()
    _done(window)
    assert _find(window, QLineEdit, "liveSetBudget").isEnabled()


def test_the_backend_flags_decide_which_live_fields_are_dim(window):
    _done(window)
    select_screen(window, ScreenId.LIVE)
    window.apply(_live_status(Mode.LIVE, live_values_editable=True, live_budget_editable=False))
    assert not _find(window, QLineEdit, "liveSetBudget").isEnabled()
    assert _find(window, QLineEdit, "liveSetDailyLoss").isEnabled()
    window.apply(_live_status(Mode.PAPER, live_values_editable=True, live_budget_editable=True))
    assert _find(window, QLineEdit, "liveSetBudget").isEnabled()


def test_the_saved_live_settings_fill_the_form_and_save_calls_the_live_action(window, actions):
    _done(window)
    window.apply(LiveTradeView(_live_settings(), True, NOW))
    select_screen(window, ScreenId.LIVE)
    assert _find(window, QLineEdit, "liveSetBudget").text() == "100,000"
    assert _find(window, QLabel, "liveSetCopiedNote").isHidden()
    _find(window, QLineEdit, "liveSetBudget").setText("200,000")
    _find(window, QPushButton, "liveSetSave").click()
    assert actions.saves == []  # 모의매매 저장과 섞이지 않는다
    assert len(actions.live_saves) == 1
    assert actions.live_saves[0][0].live.budget == Decimal(200000)


def test_a_live_form_that_is_copied_from_the_paper_values_says_so(window):
    _done(window)
    window.apply(LiveTradeView(_live_settings(), False, NOW))
    select_screen(window, ScreenId.LIVE)
    assert not _find(window, QLabel, "liveSetCopiedNote").isHidden()


# --- 설정 화면은 공통 값만 ---


def test_the_settings_screen_has_only_the_common_values(window, actions):
    _done(window)
    select_screen(window, ScreenId.SETTINGS)
    settings = screen_widget(window, ScreenId.SETTINGS)
    names = {w.objectName() for w in settings.findChildren(QWidget)}
    assert not any(name.startswith("paperSet") for name in names)
    assert settings.findChild(QWidget, "settingsRetention30") is not None
    assert settings.findChild(QWidget, "settingsBackupDays") is not None


# --- 알림이 가는 곳(13.3) ---


def _alert(code: str, mode: Mode = Mode.PAPER, detail=None) -> AlertView:
    return AlertView(1, NOW, mode, AlertCategory.OTHER, code, None, "글", seen=True, detail=detail)


def _go(window, alert: AlertView) -> None:
    window.apply(AlertsView((alert,), {}, LoadState.READY))
    window._go_alert(alert)


def test_the_alerts_go_to_the_paper_live_or_settings_screen_by_what_they_concern(window):
    _done(window)
    select_screen(window, ScreenId.STATUS)
    _go(window, _alert("A-16"))
    assert current_screen(window) is ScreenId.PAPER
    select_screen(window, ScreenId.STATUS)
    _go(window, _alert("A-31"))
    assert current_screen(window) is ScreenId.PAPER
    select_screen(window, ScreenId.STATUS)
    _go(window, _alert("A-15", mode=Mode.LIVE))
    assert current_screen(window) is ScreenId.LIVE
    select_screen(window, ScreenId.STATUS)
    _go(window, _alert("A-15"))  # 걸린 칸이 없으면 공통 값의 설정 화면
    assert current_screen(window) is ScreenId.SETTINGS
