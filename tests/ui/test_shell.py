"""판 1.3.0 새 틀(화면 개편 명세 2절 A·F, 3.2 S1·S8, 3.3): 상태 머리, 메뉴 줄, 도움말, 단축키.

옛 사이드바·사용 안내 화면·도움말 창을 바꾼 시험은 그 화면의 시험 파일에 있다. 이 파일은 새 틀에만
있는 약속을 본다.
"""

from datetime import UTC, datetime, timedelta

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QApplication, QFrame, QLabel, QPushButton, QWidget

from coin_report_trader.core import ScreenId, SettingsView, TradeStatusView, UiContext
from coin_report_trader.ui import create_main_window, current_screen, screen_widget, select_screen
from coin_report_trader.ui.menu_bar import MenuBar, menu_item_name
from coin_report_trader.ui.texts import (
    HEAD_PAUSED,
    HEAD_RUNNING,
    MENU_GROUPS,
    head_next_round_text,
    status_line,
)

NOW = datetime(2026, 1, 2, 1, 30, tzinfo=UTC)  # 한국 시간 10:30
COINS = ("KRW-AAA",)


class Actions:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def __getattr__(self, name: str):
        def call(*_args, **_kwargs) -> None:
            self.calls.append(name)

        return call


@pytest.fixture
def actions() -> Actions:
    return Actions()


@pytest.fixture
def window(qapp: QApplication, actions: Actions):
    made = create_main_window(UiContext("0.0.1", "X", actions))
    made.resize(1200, 900)
    made.show()
    yield made
    made.close()
    made.deleteLater()


def _find(parent: QWidget, kind: type, name: str):
    found = parent.findChild(kind, name)
    assert found is not None, name
    return found


def _status(**changes) -> TradeStatusView:
    values = {
        "user_paused": False,
        "error_paused": False,
        "error_cause": None,
        "error_detail": None,
        "stop_loss_off": False,
        "starting_step": None,
        "next_round_utc": NOW + timedelta(minutes=23),
        "as_of": NOW,
    }
    values.update(changes)
    return TradeStatusView(**values)


class Clock:
    """손으로 흘리는 가짜 시계."""

    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def _set_clock(window, now: datetime = NOW) -> Clock:
    clock = Clock(now)
    _find(window, QFrame, "tradeBand").set_clock(clock)
    return clock


def _shortcuts(window) -> dict[str, QShortcut]:
    return {s.key().toString(): s for s in window.findChildren(QShortcut)}


# --- 글 ---


@pytest.mark.parametrize(
    ("when", "minutes", "expected"),
    [
        (None, None, "다음 회차 -"),
        (None, 5, "다음 회차 -"),
        ("18:00", None, "다음 회차 18:00"),
        ("18:00", 23, "다음 회차 18:00 · 23분 뒤"),
        ("18:00", 59, "다음 회차 18:00 · 59분 뒤"),
        ("18:00", 60, "다음 회차 18:00 · 1시간 뒤"),
        ("18:00", 65, "다음 회차 18:00 · 1시간 5분 뒤"),
        ("18:00", 0, "다음 회차 18:00 · 곧"),
        ("18:00", -3, "다음 회차 18:00 · 곧"),
    ],
)
def test_the_next_round_text_of_the_head(when, minutes, expected):
    assert head_next_round_text(when, minutes) == expected


def test_the_state_chip_texts_and_the_status_line():
    assert HEAD_RUNNING == "● 돌고 있어요"
    assert HEAD_PAUSED == "‖ 멈춰 있어요"
    assert status_line("1.3.0", "경로") == "판 v1.3.0 · 자료 폴더 경로"
    assert "다음 예정 시각" not in status_line("1.3.0", "경로")


def test_the_menu_groups_cover_every_screen_once_in_order():
    values = [value for _title, group in MENU_GROUPS for value in group]
    assert values == [screen.value for screen in ScreenId]
    assert [title for title, _group in MENU_GROUPS] == ["운영", "살펴보기", "관리"]


# --- 메뉴 줄 ---


def test_the_menu_bar_emits_only_for_a_user_click(qapp):
    menu = MenuBar()
    seen: list[ScreenId] = []
    menu.chosen.connect(seen.append)
    menu.set_current(ScreenId.REPORTS)  # 코드가 고른 것은 알리지 않는다
    assert seen == []
    assert menu.current() is ScreenId.REPORTS
    menu.button(ScreenId.ACCOUNT).click()
    assert seen == [ScreenId.ACCOUNT]
    assert menu.current() is ScreenId.ACCOUNT
    assert menu.button(ScreenId.ACCOUNT).objectName() == menu_item_name(ScreenId.ACCOUNT)
    menu.deleteLater()


def test_the_chosen_menu_follows_every_way_of_opening_a_screen(window):
    keys = _shortcuts(window)
    for number, screen in enumerate(ScreenId, start=1):
        elsewhere = ScreenId.STATUS if screen is ScreenId.SETTINGS else ScreenId.SETTINGS
        select_screen(window, elsewhere)
        keys[QKeySequence(f"Ctrl+{number}").toString()].activated.emit()
        assert current_screen(window) is screen
        assert _find(window, QPushButton, f"menu_{screen.value}").isChecked(), screen
    keys["F1"].activated.emit()
    assert current_screen(window) is ScreenId.HELP
    assert _find(window, QPushButton, "menu_help").isChecked()


def test_the_status_is_ctrl_1_and_help_is_ctrl_8_and_f1(window):
    keys = _shortcuts(window)
    keys[QKeySequence("Ctrl+1").toString()].activated.emit()
    assert current_screen(window) is ScreenId.STATUS
    keys[QKeySequence("Ctrl+8").toString()].activated.emit()
    assert current_screen(window) is ScreenId.HELP
    select_screen(window, ScreenId.STATUS)
    keys["F1"].activated.emit()
    assert current_screen(window) is ScreenId.HELP


def test_the_menu_fits_a_1024_wide_window(window):
    window.resize(1024, 768)
    QApplication.processEvents()
    menu = _find(window, QWidget, "screenMenu")
    band = _find(window, QWidget, "tradeBand")
    assert menu.minimumSizeHint().width() <= 1024
    assert band.minimumSizeHint().width() <= 1024
    assert window.width() == 1024


# --- 처음 켬과 사용 안내 ---


def test_before_the_first_setup_the_help_guide_shows_first(window):
    window.apply(SettingsView())
    assert current_screen(window) is ScreenId.HELP
    help_screen = screen_widget(window, ScreenId.HELP)
    card = _find(help_screen, QWidget, "guideCard")
    assert card.isVisibleTo(window)
    assert _find(card, QLabel, "guideProgress").text().startswith("1/9")
    assert _find(card, QPushButton, "guideSkip").text() == "건너뛰기"


def test_skip_and_start_go_to_the_paper_setup_and_close_goes_to_the_status(window):
    window.apply(SettingsView())
    card = _find(screen_widget(window, ScreenId.HELP), QWidget, "guideCard")
    _find(card, QPushButton, "guideSkip").click()
    assert current_screen(window) is ScreenId.PAPER
    select_screen(window, ScreenId.HELP)
    for _ in range(8):
        _find(card, QPushButton, "guideNext").click()
    start = _find(card, QPushButton, "guideStart")
    assert start.text() == "모의매매 설정 시작"
    start.click()
    assert current_screen(window) is ScreenId.PAPER
    window.apply(SettingsView(COINS, 30, True))
    select_screen(window, ScreenId.HELP)
    close = _find(card, QPushButton, "guideSkip")
    assert close.text() == "닫기"
    close.click()
    assert current_screen(window) is ScreenId.STATUS


def test_after_the_first_setup_the_window_opens_on_the_status(qapp, actions):
    made = create_main_window(UiContext("0.0.1", "X", actions))
    made.apply(SettingsView(COINS, 30, True))
    assert current_screen(made) is ScreenId.STATUS
    assert _find(made, QPushButton, "menu_status").isChecked()
    made.deleteLater()


# --- 상태 머리 ---


def test_pause_and_resume_swap_places_and_the_chip_follows(window, actions):
    _set_clock(window)
    window.apply(SettingsView(COINS, 30, True))
    window.apply(_status())
    pause = _find(window, QPushButton, "pauseButton")
    resume = _find(window, QPushButton, "resumeUserButton")
    chip = _find(window, QLabel, "tradeBandState")
    assert (pause.isHidden(), resume.isHidden()) == (False, True)
    assert chip.text() == "● 돌고 있어요"
    pause.click()
    assert actions.calls[-1] == "pause"
    window.apply(_status(user_paused=True))
    assert (pause.isHidden(), resume.isHidden()) == (True, False)
    assert chip.text() == "‖ 멈춰 있어요"
    assert _find(window, QLabel, "tradeBandNext").text() == "다음 회차 -"
    resume.click()
    assert actions.calls[-1] == "resume_user"
    window.apply(_status())
    assert (pause.isHidden(), resume.isHidden()) == (False, True)
    assert _find(window, QLabel, "tradeBandNext").text() == "다음 회차 10:53 · 23분 뒤"


def test_the_minutes_left_go_down_as_time_passes_without_a_new_value(window):
    clock = _set_clock(window)
    window.apply(SettingsView(COINS, 30, True))
    window.apply(_status())
    head_next = _find(window, QLabel, "tradeBandNext")
    assert head_next.text() == "다음 회차 10:53 · 23분 뒤"
    band = _find(window, QFrame, "tradeBand")
    timer = band.findChild(QTimer)
    assert timer.isActive()
    assert timer.interval() <= 60_000
    clock.now = NOW + timedelta(minutes=1)
    timer.timeout.emit()
    assert head_next.text() == "다음 회차 10:53 · 22분 뒤"
    clock.now = NOW + timedelta(minutes=23)
    timer.timeout.emit()
    assert head_next.text() == "다음 회차 10:53 · 곧"


def test_the_head_timer_stops_while_the_window_is_hidden(window):
    clock = _set_clock(window)
    window.apply(SettingsView(COINS, 30, True))
    window.apply(_status())
    timer = _find(window, QFrame, "tradeBand").findChild(QTimer)
    window.hide()
    assert not timer.isActive()
    clock.now = NOW + timedelta(minutes=5)
    window.show()
    assert timer.isActive()
    assert _find(window, QLabel, "tradeBandNext").text() == "다음 회차 10:53 · 18분 뒤"


def test_the_sell_all_button_still_calls_the_same_action(window, actions):
    window.apply(SettingsView(COINS, 30, True))
    window.set_confirm_handler(lambda _title, _body: True)
    sell = _find(window, QPushButton, "sellAllButton")
    assert sell.text() == "멈추고 전량 매도"
    sell.click()
    assert actions.calls[-1] == "pause_and_sell_all"
