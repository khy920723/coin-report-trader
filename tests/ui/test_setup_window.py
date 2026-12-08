"""새 처음 설정을 창에 이은 모습과 설정 화면의 코인마다 값(처음 설정 명세 3.2~3.4, 3.6, 3.9, 3.10).

창을 띄우지 않고(최소 크기는 `minimumSize`로 본다) 가짜 동작이 받은 인자를 본다. 값은 모두
만든 값이다. 거래소와 `claude`는 부르지 않는다.
"""

import json
import os
import subprocess
import sys
from typing import Any

import pytest
from acceptance.m3_support import fill_trade_fields
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QWidget,
)

from coin_report_trader.core import (
    AiSlot,
    LoadState,
    Market,
    MarketsView,
    SaveResult,
    ScreenId,
    SettingsView,
    UiContext,
)
from coin_report_trader.core.trade import TradeSettings
from coin_report_trader.ui import (
    MainWindow,
    create_main_window,
    current_screen,
    screen_widget,
    select_screen,
    setup_steps,
    theme,
)

A, B, C = "KRW-AAA", "KRW-BBB", "KRW-CCC"
MARKETS = tuple(Market(code, f"가짜{code[-1]}", caution=False) for code in (A, B, C))
SECRET = "secret-value-for-the-test-0000"
ACCESS = "access-value-for-the-test-0000"


class Actions:
    """부른 동작을 적는다. 시험이 쓰지 않는 동작은 아무것도 하지 않는다."""

    def __init__(self) -> None:
        self.saves: list[tuple[tuple, dict[str, Any]]] = []
        self.keys: list[tuple] = []
        self.markets = 0

    def refresh_markets(self) -> None:
        self.markets += 1

    def refresh_coin_quotes(self) -> None:
        pass

    def save_settings(self, coins, retention_days, **kwargs) -> None:
        self.saves.append(((coins, retention_days), kwargs))

    def save_upbit_key(self, access, secret, created) -> None:
        self.keys.append((access, secret, created))

    def __getattr__(self, name: str):
        if name.startswith("_"):
            raise AttributeError(name)
        return lambda *args, **kwargs: None


@pytest.fixture
def actions() -> Actions:
    return Actions()


@pytest.fixture
def window(qapp: QApplication, actions: Actions):
    made = create_main_window(UiContext("0.0.1", "X", actions))
    made.set_confirm_handler(lambda _title, _body: True)
    made.resize(1100, 900)
    made.show()
    yield made
    made.close()
    made.deleteLater()


def settle() -> None:
    for _ in range(3):
        QApplication.processEvents()


def find[T](parent: QWidget, kind: type[T], name: str) -> T:
    found = parent.findChild(kind, name)
    assert found is not None, name
    return found


def first(window: MainWindow) -> Any:
    window.apply(SettingsView())
    window.apply(MarketsView(LoadState.READY, MARKETS))
    return screen_widget(window, ScreenId.FIRST_SETUP)


def settings(window: MainWindow, coins=(A, B)) -> Any:
    window.apply(SettingsView(coins, 30, True))
    window.apply(MarketsView(LoadState.READY, MARKETS))
    select_screen(window, ScreenId.SETTINGS)
    settle()
    return screen_widget(window, ScreenId.SETTINGS)


def go(screen: Any, number: int) -> None:
    flow = screen.flow
    while flow.current_number() < number:
        assert flow.next.isEnabled(), flow.reason_label.text()
        flow.next.click()
    while flow.current_number() > number:
        flow.back.click()


# --- 처음 설정 단계 화면이 창에 서 있다 ---


def test_the_window_shows_the_step_screen_before_the_first_setup(window) -> None:
    screen = first(window)
    assert current_screen(window) is ScreenId.FIRST_SETUP
    assert screen.flow.isVisibleTo(window)
    assert find(screen, QLabel, "setupTitle").text() == "처음 설정"
    assert screen.flow.current_number() == 1
    assert find(screen, QWidget, "firstSetupDonePanel").isHidden()
    window.apply(SettingsView((A,), 30, True))  # 마친 뒤에는 단계 화면이 숨는다
    select_screen(window, ScreenId.FIRST_SETUP)
    assert screen.flow.isHidden()
    assert not find(screen, QWidget, "firstSetupDonePanel").isHidden()


# --- 시작은 한 번 ---


def test_start_calls_the_first_setup_save_once_and_dims_until_the_result(
    window, actions: Actions
) -> None:
    screen = first(window)
    screen.flow.coin_step.toggle(A)
    fill_trade_fields(screen)
    start = screen.flow.next
    assert start.text() == "모의매매 시작"
    start.click()
    assert len(actions.saves) == 1
    (coins, days), kwargs = actions.saves[0]
    assert (coins, days, kwargs["first_setup"]) == ((A,), 30, True)
    assert kwargs.get("candle_count") is None
    assert kwargs.get("ai_choices") is None
    assert isinstance(kwargs["trade"], TradeSettings)
    assert set(kwargs["trade"].coin_settings) == {A}
    assert not start.isEnabled()  # 결과가 오기 전에는 흐리다
    start.click()
    screen.flow.go_next()
    assert len(actions.saves) == 1  # 다시 눌러도 부르지 않는다
    window.apply(SaveResult("settings", ok=False, message="저장하지 못했습니다."))
    assert start.isEnabled()  # 오류면 다시 켠다
    start.click()
    assert len(actions.saves) == 2


# --- 키는 키 동작으로만 ---


def test_the_key_goes_only_through_the_key_action(window, actions: Actions) -> None:
    screen = first(window)
    screen.flow.coin_step.toggle(A)
    go(screen, 8)
    find(screen, QLineEdit, "firstSetupKeyAccess").setText(ACCESS)
    find(screen, QLineEdit, "firstSetupKeySecret").setText(SECRET)
    find(screen, QPushButton, "firstSetupKeySet").click()
    assert [(a, s) for a, s, _created in actions.keys] == [(ACCESS, SECRET)]
    assert actions.saves == []  # 키는 설정 저장으로 가지 않는다
    # 키 값은 화면에 남지 않는다.
    texts = [e.text() for e in screen.findChildren(QLineEdit)]
    texts += [label.text() for label in screen.findChildren(QLabel)]
    assert not any(SECRET in text or ACCESS in text for text in texts)
    fill_trade_fields(screen)
    screen.flow.next.click()
    assert SECRET not in json.dumps(actions.saves, default=repr)
    assert ACCESS not in json.dumps(actions.saves, default=repr)


# --- 설정 화면: 코인마다 값 ---


def test_settings_save_sends_only_the_per_coin_values(window, actions: Actions) -> None:
    screen = settings(window)
    find(screen, QPushButton, "settingsSave").click()
    ((coins, days), kwargs) = actions.saves[-1]
    assert (coins, days, kwargs["first_setup"]) == ((A, B), 30, False)
    assert kwargs.get("candle_count") is None
    assert kwargs.get("ai_choices") is None
    assert set(kwargs["trade"].coin_settings) == {A, B}


def test_settings_per_coin_values_differ_per_coin_and_are_saved(window, actions: Actions) -> None:
    screen = settings(window)
    find(screen, QCheckBox, "settingsPerCoin3").click()
    find(screen, QLineEdit, f"settingsAddRatio_{A}").setText("22")
    find(screen, QLineEdit, f"settingsAddRatio_{B}").setText("21")
    find(screen, QPushButton, "settingsSave").click()
    trade = actions.saves[-1][1]["trade"]
    assert (trade.coin(A).add_ratio, trade.coin(B).add_ratio) == (22, 21)


def test_settings_turning_per_coin_off_with_different_values_asks(
    window, actions: Actions, monkeypatch
) -> None:
    asked: list[tuple] = []
    monkeypatch.setattr(setup_steps, "ask_confirm", lambda *a: asked.append(a) or True)
    screen = settings(window)
    box = find(screen, QCheckBox, "settingsPerCoin3")
    box.click()
    find(screen, QLineEdit, f"settingsAddRatio_{A}").setText("22")
    find(screen, QLineEdit, f"settingsAddRatio_{B}").setText("21")
    box.click()
    assert len(asked) == 1
    assert asked[0][1:3] == ("모든 코인에 같게 할까요?", "맨 위 코인의 값이 모든 코인에 쓰입니다.")
    find(screen, QPushButton, "settingsSave").click()
    trade = actions.saves[-1][1]["trade"]
    assert (trade.coin(A).add_ratio, trade.coin(B).add_ratio) == (22, 22)


def test_settings_model_profile_fills_the_four_slots_and_is_saved(window, actions: Actions) -> None:
    screen = settings(window, coins=(A,))
    find(screen, QRadioButton, "settingsAiProfile_saver").click()
    find(screen, QPushButton, "settingsSave").click()
    saved = actions.saves[-1][1]["trade"].coin(A).ai
    assert set(saved) == set(AiSlot)
    for slot, choice in saved.items():
        model = find(screen, QComboBox, f"settingsAiModel_{slot.value}").currentText()
        effort = find(screen, QComboBox, f"settingsAiEffort_{slot.value}").currentText()
        assert (choice.model, choice.effort.value) == (model, effort)
    # 한 칸을 고치면 "사용자 지정"이 되고 그 값이 저장된다.
    combo = find(screen, QComboBox, f"settingsAiEffort_{AiSlot.FINAL.value}")
    combo.setCurrentIndex((combo.currentIndex() + 1) % combo.count())
    assert find(screen, QRadioButton, "settingsAiProfile_custom").isChecked()
    find(screen, QPushButton, "settingsSave").click()
    again = actions.saves[-1][1]["trade"].coin(A).ai[AiSlot.FINAL]
    assert again.effort.value == combo.currentText()


def test_settings_backup_combo_is_saved(window, actions: Actions) -> None:
    screen = settings(window)
    combo = find(screen, QComboBox, "settingsBackupDays")
    last = combo.count() - 1
    combo.setCurrentIndex(last)
    find(screen, QPushButton, "settingsSave").click()
    assert actions.saves[-1][1]["trade"].backup_days == int(combo.itemData(last))


def test_settings_coin_table_adds_a_coin_with_the_top_coins_values(
    window, actions: Actions
) -> None:
    screen = settings(window, coins=(A,))
    find(screen, QLineEdit, "settingsStopRatio").setText("7")
    screen.coin_step.toggle(C)
    assert screen.coin_step.picks() == (A, C)
    find(screen, QPushButton, "settingsSave").click()
    ((coins, _days), kwargs) = actions.saves[-1]
    assert coins == (A, C)
    trade = kwargs["trade"]
    assert trade.coin(C).stop_ratio == trade.coin(A).stop_ratio == 7


# --- 최소 창 크기와 칸의 높이(3.9) ---


def test_the_window_does_not_shrink_below_1024_by_720(window) -> None:
    assert (theme.MIN_WINDOW) == (1024, 720)
    size = window.minimumSize()
    assert (size.width(), size.height()) == (1024, 720)
    window.resize(300, 300)
    settle()
    assert window.width() >= 1024
    assert window.height() >= 720


_SCALE_SCRIPT = r"""
import sys
from PySide6.QtWidgets import QApplication, QLineEdit, QComboBox, QPushButton
app = QApplication([])
from coin_report_trader.core import *
from coin_report_trader.ui import create_main_window, screen_widget, select_screen, theme
w = create_main_window(UiContext("0.0.1", "X"))
w.resize(1100, 900); w.show()
w.apply(SettingsView())
w.apply(MarketsView(LoadState.READY, (Market("KRW-AAA", "가", False),
                                      Market("KRW-BBB", "나", False))))
screen = screen_widget(w, ScreenId.FIRST_SETUP)
for m in ("KRW-AAA", "KRW-BBB"):
    screen.flow.coin_step.toggle(m)
low = []
while True:
    for _ in range(3):
        app.processEvents()
    for kind in (QLineEdit, QComboBox):
        for e in screen.flow.findChildren(kind):
            if e.isVisibleTo(screen.flow) and e.objectName().startswith("firstSetup") \
                    and e.height() < theme.FIELD_MIN_HEIGHT:
                low.append((screen.flow.current_number(), e.objectName(), e.height()))
    if screen.flow.current_number() >= 9 or not screen.flow.next.isEnabled():
        break
    screen.flow.next.click()
print("LOW", low)
sys.exit(1 if low else 0)
"""


@pytest.mark.parametrize("scale", ["1.25", "1.5"])
def test_the_fields_keep_their_minimum_height_at_125_and_150_percent(scale: str) -> None:
    env = dict(os.environ, QT_SCALE_FACTOR=scale, QT_QPA_PLATFORM="offscreen")
    done = subprocess.run(
        [sys.executable, "-I", "-c", _SCALE_SCRIPT],
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr


def test_a_field_error_under_a_field_never_overlaps_the_next_field(window) -> None:
    screen = first(window)
    screen.flow.coin_step.toggle(A)
    go(screen, 2)
    find(screen, QLineEdit, "firstSetupBudget").setText("1")
    settle()
    budget = find(screen, QLineEdit, "firstSetupBudget")
    funds = find(screen, QLineEdit, "firstSetupPaperFunds")
    assert budget.height() >= theme.FIELD_MIN_HEIGHT
    top = funds.mapTo(screen, funds.rect().topLeft()).y()
    assert top >= budget.mapTo(screen, budget.rect().bottomLeft()).y()
