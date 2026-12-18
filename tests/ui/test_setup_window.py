"""새 처음 설정을 창에 이은 모습과 설정 화면의 코인마다 값(처음 설정 명세 3.2~3.4, 3.6, 3.9, 3.10).

창을 띄우지 않고(최소 크기는 `minimumSize`로 본다) 가짜 동작이 받은 인자를 본다. 값은 모두
만든 값이다. 거래소와 `claude`는 부르지 않는다.
"""

import datetime as dt
import json
import os
import subprocess
import sys
from decimal import Decimal
from types import MappingProxyType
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
    PROFILES,
    AiChoice,
    AiSlot,
    CandleUnit,
    CoinTradeSettings,
    CoinTradeView,
    Effort,
    LoadState,
    Market,
    MarketsView,
    ModelProfile,
    PaperHolding,
    PauseStopLoss,
    SaveResult,
    ScreenId,
    SettingsView,
    TradeMethod,
    UiContext,
)
from coin_report_trader.core.trade import TradeSettings
from coin_report_trader.ui import (
    MainWindow,
    create_main_window,
    current_screen,
    screen_widget,
    select_screen,
    theme,
)
from coin_report_trader.ui.texts import HOLDING_REMOVE_TITLE, METHOD_TIPS, holding_remove_body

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
    select_screen(window, ScreenId.PAPER)
    settle()
    return screen_widget(window, ScreenId.PAPER).setup


def settings(window: MainWindow, coins=(A, B)) -> Any:
    window.apply(SettingsView(coins, 30, True))
    window.apply(MarketsView(LoadState.READY, MARKETS))
    select_screen(window, ScreenId.PAPER)
    settle()
    return screen_widget(window, ScreenId.PAPER).form


def common(window: MainWindow, view: SettingsView | None = None) -> Any:
    """설정 화면(공통 값만 있다)."""
    window.apply(view or SettingsView((A, B), 30, True))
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
    assert current_screen(window) is ScreenId.PAPER
    assert screen.flow.isVisibleTo(window)
    assert find(screen, QLabel, "setupTitle").text() == "모의매매"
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
    find(screen, QPushButton, "paperSetSave").click()
    ((coins, days), kwargs) = actions.saves[-1]
    assert (coins, days, kwargs["first_setup"]) == ((A, B), 30, False)
    assert kwargs.get("candle_count") is None
    assert kwargs.get("ai_choices") is None
    assert set(kwargs["trade"].coin_settings) == {A, B}


def test_settings_per_coin_values_differ_per_coin_and_are_saved(window, actions: Actions) -> None:
    screen = settings(window)
    find(screen, QCheckBox, "paperSetPerCoin3").click()
    find(screen, QLineEdit, f"paperSetAddRatio_{A}").setText("22")
    find(screen, QLineEdit, f"paperSetAddRatio_{B}").setText("21")
    find(screen, QPushButton, "paperSetSave").click()
    trade = actions.saves[-1][1]["trade"]
    assert (trade.coin(A).add_ratio, trade.coin(B).add_ratio) == (22, 21)


def test_settings_turning_per_coin_off_with_different_values_asks(
    window, actions: Actions
) -> None:
    asked: list[tuple] = []
    window.set_confirm_handler(lambda title, body: asked.append((title, body)) or True)
    screen = settings(window)
    box = find(screen, QCheckBox, "paperSetPerCoin3")
    box.click()
    find(screen, QLineEdit, f"paperSetAddRatio_{A}").setText("22")
    find(screen, QLineEdit, f"paperSetAddRatio_{B}").setText("21")
    box.click()
    assert len(asked) == 1
    assert asked[0] == ("모든 코인에 같게 할까요?", "맨 위 코인의 값이 모든 코인에 쓰입니다.")
    find(screen, QPushButton, "paperSetSave").click()
    trade = actions.saves[-1][1]["trade"]
    assert (trade.coin(A).add_ratio, trade.coin(B).add_ratio) == (22, 22)


def test_settings_model_profile_fills_the_four_slots_and_is_saved(window, actions: Actions) -> None:
    screen = settings(window, coins=(A,))
    find(screen, QRadioButton, "paperSetAiProfile_saver").click()
    find(screen, QPushButton, "paperSetSave").click()
    saved = actions.saves[-1][1]["trade"].coin(A).ai
    assert set(saved) == set(AiSlot)
    for slot, choice in saved.items():
        model = find(screen, QComboBox, f"paperSetAiModel_{slot.value}").currentText()
        effort = find(screen, QComboBox, f"paperSetAiEffort_{slot.value}").currentText()
        assert (choice.model, choice.effort.value) == (model, effort)
    # 한 칸을 고치면 "사용자 지정"이 되고 그 값이 저장된다.
    combo = find(screen, QComboBox, f"paperSetAiEffort_{AiSlot.FINAL.value}")
    combo.setCurrentIndex((combo.currentIndex() + 1) % combo.count())
    assert find(screen, QRadioButton, "paperSetAiProfile_custom").isChecked()
    find(screen, QPushButton, "paperSetSave").click()
    again = actions.saves[-1][1]["trade"].coin(A).ai[AiSlot.FINAL]
    assert again.effort.value == combo.currentText()


def test_settings_backup_combo_is_saved(window, actions: Actions) -> None:
    view = SettingsView((A, B), 30, True, candle_unit=CandleUnit.MINUTE_240, trade=_saved_trade())
    screen = common(window, view)
    combo = find(screen, QComboBox, "settingsBackupDays")
    last = combo.count() - 1
    combo.setCurrentIndex(last)
    find(screen, QPushButton, "settingsSave").click()
    assert actions.saves[-1][1]["trade"].backup_days == int(combo.itemData(last))


def test_settings_coin_table_adds_a_coin_with_the_top_coins_values(
    window, actions: Actions
) -> None:
    screen = settings(window, coins=(A,))
    find(screen, QLineEdit, "paperSetStopRatio").setText("7")
    screen.coin_step.toggle(C)
    assert screen.coin_step.picks() == (A, C)
    find(screen, QPushButton, "paperSetSave").click()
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
screen = screen_widget(w, ScreenId.PAPER).setup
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


# --- 보완(검토의 고칠 것 1~7) ---

BLOCKED_UNTIL = dt.datetime(2026, 1, 1, 1, 30, tzinfo=dt.UTC)


def _text(screen: Any, name: str) -> str:
    return find(screen, QLineEdit, name).text()


def _set(screen: Any, name: str, text: str) -> None:
    find(screen, QLineEdit, name).setText(text)


def _radio(screen: Any, name: str) -> None:
    find(screen, QRadioButton, name).click()


def _visible_error_names(screen: Any) -> set[str]:
    """칸 아래 글(`…Error`)과 합의 글, 백업 글 가운데 보이는 것의 이름."""
    names = set()
    for label in screen.findChildren(QLabel):
        name = label.objectName()
        if label.isHidden() or not label.text():
            continue
        if name.endswith("Error") or name.endswith("ErrorSum") or "SumError" in name:
            names.add(name)
    return names


# 1. 저장 뒤 검사에 걸린 글은 걸린 칸 아래에 보인다(M3 명세 3.11.2, A-15)

_ERROR_FIELDS = [
    # (field_errors의 키, 처음 설정의 단계, 칸 아래 글의 이름(앞머리 자리 {p}))
    ("budget", 2, "{p}BudgetError"),
    ("paper_funds", 2, "{p}PaperFundsError"),
    (f"coin_ratio:{A}", 2, f"{{p}}CoinRatio_{A}Error"),
    ("coin_ratios", 2, "{p}CoinRatioSumError"),
    ("first_ratio", 3, "{p}FirstRatioError"),
    ("add_ratio", 3, "{p}AddRatioError"),
    ("tolerance", 3, "{p}ToleranceError"),
    ("stop_ratio", 4, "{p}StopRatioError"),
    ("order_interval_s", 4, "{p}OrderIntervalError"),
    ("daily_loss_limit", 4, "{p}DailyLossError"),
    ("mr_tolerable_loss", 7, "{p}MrLossError"),
    ("backup_days", 7, "{p}BackupError"),
]


@pytest.mark.parametrize(("key", "step", "label"), _ERROR_FIELDS, ids=[e[0] for e in _ERROR_FIELDS])
def test_settings_save_error_shows_under_its_own_field_only(window, key, step, label) -> None:
    p = "settings" if key == "backup_days" else "paperSet"  # 백업은 설정 화면의 공통 값이다
    screen = common(window) if key == "backup_days" else settings(window)
    if key == "backup_days":  # 설정 화면에서 저장한 결과로 와야 그 화면에 보인다
        combo = find(screen, QComboBox, "settingsBackupDays")
        combo.setCurrentIndex((combo.currentIndex() + 1) % combo.count())
        find(screen, QPushButton, "settingsSave").click()
    window.apply(SaveResult("settings", ok=False, field_errors={key: "걸린 글"}))
    assert _visible_error_names(screen) == {label.format(p=p)}
    assert find(screen, QLabel, label.format(p=p)).text() == "걸린 글"
    assert find(screen, QLabel, f"{p}SaveErrors").isHidden()  # 칸으로 나뉘는 글은 모으지 않는다


@pytest.mark.parametrize(("key", "step", "label"), _ERROR_FIELDS, ids=[e[0] for e in _ERROR_FIELDS])
def test_first_setup_save_error_shows_under_its_own_field_and_goes_to_its_step(
    window, actions: Actions, key, step, label
) -> None:
    screen = first(window)
    screen.flow.coin_step.toggle(A)
    screen.flow.coin_step.toggle(B)
    fill_trade_fields(screen)
    screen.flow.next.click()
    window.apply(SaveResult("settings", ok=False, field_errors={key: "걸린 글"}))
    assert screen.flow.current_number() == step  # 걸린 칸이 있는 맨 앞 단계로 간다
    name = label.format(p="firstSetup")
    assert _visible_error_names(screen) == {name}
    assert find(screen, QLabel, name).text() == "걸린 글"
    assert find(screen, QLabel, "firstSetupSaveErrors").isHidden()


def test_a_save_error_goes_away_with_the_next_edit_and_with_the_next_result(window) -> None:
    screen = settings(window)
    window.apply(SaveResult("settings", ok=False, field_errors={"stop_ratio": "걸린 글"}))
    assert _visible_error_names(screen) == {"paperSetStopRatioError"}
    _set(screen, "paperSetStopRatio", "6")  # 고치면 걷는다
    assert _visible_error_names(screen) == set()
    window.apply(SaveResult("settings", ok=False, field_errors={"tolerance": "또 걸린 글"}))
    assert _visible_error_names(screen) == {"paperSetToleranceError"}
    window.apply(SaveResult("settings", ok=True))  # 다음 결과에 글이 없으면 걷는다
    assert _visible_error_names(screen) == set()


def test_a_first_buy_error_with_several_coins_shows_each_coins_line_under_its_own_field(
    window,
) -> None:
    screen = settings(window)
    find(screen, QCheckBox, "paperSetPerCoin3").click()
    text = f"{A[4:]}: 첫 매수 금액이 모자랍니다.\n{B[4:]}: 첫 매수 금액이 더 모자랍니다."
    window.apply(SaveResult("settings", ok=False, field_errors={"first_ratio": text}))
    assert find(screen, QLabel, f"paperSetFirstRatio_{A}Error").text() == (
        f"{A[4:]}: 첫 매수 금액이 모자랍니다."
    )
    assert find(screen, QLabel, f"paperSetFirstRatio_{B}Error").text() == (
        f"{B[4:]}: 첫 매수 금액이 더 모자랍니다."
    )


def test_an_error_key_without_a_field_stays_in_the_one_line(window) -> None:
    screen = settings(window)
    window.apply(SaveResult("settings", ok=False, field_errors={"coin_ratio:KRW-ZZZ": "밖의 코인"}))
    assert _visible_error_names(screen) == set()
    assert find(screen, QLabel, "paperSetSaveErrors").text() == "밖의 코인"


# 2. 설정 화면은 저장된 값을 보이고 연다(처음 설정 명세 3.2.2, 3.4.3, 3.6, 3.10)


def _saved_trade() -> Any:
    """코인마다 다른 값이 든 저장된 설정(만든 값)."""
    common = {
        "mr_first_ratio": Decimal("12.5"),
        "tolerance": Decimal("1.5"),
        "candle_count": 500,
    }
    saver = dict(PROFILES[ModelProfile.SAVER])
    custom = dict(PROFILES[ModelProfile.PRECISE])
    custom[AiSlot.FINAL] = AiChoice(AiSlot.FINAL, "haiku", Effort.LOW)  # 어느 구성과도 다르다
    coin_a = CoinTradeSettings(
        first_ratio=Decimal("18"), add_ratio=Decimal("11"), stop_ratio=Decimal("6"),
        order_interval_s=90, method=TradeMethod.TREND, mr_sell_unknown_fee=False,
        mr_tolerable_loss=Decimal("7"), ai=MappingProxyType(saver), **common,
    )  # fmt: skip
    coin_b = CoinTradeSettings(
        first_ratio=Decimal("22"), add_ratio=Decimal("9"), stop_ratio=Decimal("8"),
        order_interval_s=120, method=TradeMethod.MEAN_REVERSION, mr_sell_unknown_fee=True,
        mr_tolerable_loss=Decimal("3"), ai=MappingProxyType(custom), **common,
    )  # fmt: skip
    return TradeSettings(
        budget=Decimal(2500000),
        coin_ratios={A: Decimal("60"), B: Decimal("40")},
        first_ratio=Decimal("18"), mr_first_ratio=Decimal("12.5"), add_ratio=Decimal("11"),
        tolerance=Decimal("1.5"), stop_ratio=Decimal("6"), daily_loss_limit=Decimal(4500),
        order_interval_s=90, method=TradeMethod.TREND, pause_stop_loss=PauseStopLoss.STOP,
        mr_sell_unknown_fee=False, mr_tolerable_loss=Decimal("7"), paper_funds=Decimal(1500000),
        backup_days=90, coin_settings=MappingProxyType({A: coin_a, B: coin_b}),
    )  # fmt: skip


def test_the_settings_screen_opens_with_the_saved_values_per_coin(window) -> None:
    window.apply(
        SettingsView((A, B), 90, True, candle_unit=CandleUnit.MINUTE_240, trade=_saved_trade())
    )
    window.apply(MarketsView(LoadState.READY, MARKETS))
    select_screen(window, ScreenId.PAPER)
    settle()
    screen = screen_widget(window, ScreenId.PAPER).form
    assert (_text(screen, "paperSetBudget"), _text(screen, "paperSetPaperFunds")) == (
        "2,500,000",
        "1,500,000",
    )
    assert (_text(screen, f"paperSetCoinRatio_{A}"), _text(screen, f"paperSetCoinRatio_{B}")) == (
        "60",
        "40",
    )
    assert _text(screen, "paperSetDailyLoss") == "4,500"
    assert find(screen, QRadioButton, "paperSetPauseStop_stop").isChecked()
    backup = common(
        window,
        SettingsView((A, B), 90, True, candle_unit=CandleUnit.MINUTE_240, trade=_saved_trade()),
    )
    assert find(backup, QComboBox, "settingsBackupDays").currentData() == 90
    assert find(screen, QRadioButton, "paperSetUnit_minute240").isChecked()
    assert find(screen, QRadioButton, "paperSetCount_500").isChecked()  # 두 코인이 같다
    # 코인마다 다르면 "코인마다 따로"가 켜진 채 열린다. 같은 단계는 꺼져 있다.
    assert find(screen, QCheckBox, "paperSetPerCoin3").isChecked()
    assert find(screen, QCheckBox, "paperSetPerCoin4").isChecked()
    assert find(screen, QCheckBox, "paperSetPerCoin7").isChecked()
    assert find(screen, QCheckBox, "paperSetPerCoin6").isChecked()
    assert not find(screen, QCheckBox, "paperSetPerCoin5").isChecked()
    for market, first_ratio, add, stop, interval, loss in (
        (A, "18", "11", "6", "90", "7"),
        (B, "22", "9", "8", "120", "3"),
    ):
        assert _text(screen, f"paperSetFirstRatio_{market}") == first_ratio
        assert _text(screen, f"paperSetAddRatio_{market}") == add
        assert _text(screen, f"paperSetMrFirstRatio_{market}") == "12.5"
        assert _text(screen, f"paperSetTolerance_{market}") == "1.5"
        assert _text(screen, f"paperSetStopRatio_{market}") == stop
        assert _text(screen, f"paperSetOrderInterval_{market}") == interval
        assert _text(screen, f"paperSetMrLoss_{market}") == loss
    assert find(screen, QRadioButton, f"paperSetMethod_{A}_trend").isChecked()
    assert find(screen, QRadioButton, f"paperSetMethod_{B}_mean_reversion").isChecked()
    assert find(screen, QRadioButton, f"paperSetMrSell_{A}_no").isChecked()
    assert find(screen, QRadioButton, f"paperSetMrSell_{B}_yes").isChecked()
    # 네 칸이 구성 하나와 같으면 그 구성, 아니면 사용자 지정.
    assert find(screen, QRadioButton, f"paperSetAiProfile_{A}_saver").isChecked()
    assert find(screen, QRadioButton, f"paperSetAiProfile_{B}_custom").isChecked()


def test_the_settings_screen_without_a_saved_trade_shows_the_first_values(window) -> None:
    screen = settings(window)  # 매매 칸이 저장되지 않은 기록
    assert not find(screen, QCheckBox, "paperSetPerCoin3").isChecked()
    assert find(screen, QRadioButton, "paperSetAiProfile_balanced").isChecked()


# 3. 보유 코인을 빼면 SCR-06-6(제품 규칙 196줄, M3 명세 3.11.4)


class _Ask:
    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.asked: list[tuple[str, str]] = []

    def __call__(self, title: str, body: str) -> bool:
        self.asked.append((title, body))
        return self.answer


def _held(market: str, qty: str) -> CoinTradeView:
    holding = PaperHolding(
        market, Decimal(qty), Decimal(0), Decimal(1000) if Decimal(qty) else None,
        Decimal(1000), Decimal(qty),
    )  # fmt: skip
    return CoinTradeView(
        market, Decimal(1000), None, holding, Decimal(qty), Decimal(1000), None, False,
        None, None, (), (), False, None,
    )  # fmt: skip


def _remove_first_coin(screen: Any) -> None:
    screen.coin_step.toggle(A)
    _set(screen, f"paperSetCoinRatio_{B}", "100")


def test_removing_a_coin_with_a_holding_asks_scr_06_6_and_cancel_saves_nothing(
    window, actions: Actions
) -> None:
    screen = settings(window)
    window.apply(_held(A, "2.5"))
    ask = _Ask(False)
    window.set_confirm_handler(ask)
    _remove_first_coin(screen)
    find(screen, QPushButton, "paperSetSave").click()
    assert ask.asked == [(HOLDING_REMOVE_TITLE, holding_remove_body("AAA"))]
    assert ask.asked[0][0] == "보유 중인 코인을 뺄까요?"
    assert actions.saves == []
    assert _text(screen, f"paperSetCoinRatio_{B}") == "100"  # 고친 값은 칸에 남는다


def test_removing_a_coin_with_a_holding_saves_the_coins_when_confirmed(
    window, actions: Actions
) -> None:
    screen = settings(window)
    window.apply(_held(A, "2.5"))
    ask = _Ask(True)
    window.set_confirm_handler(ask)
    _remove_first_coin(screen)
    find(screen, QPushButton, "paperSetSave").click()
    assert len(ask.asked) == 1
    assert [coins for (coins, _days), _kwargs in actions.saves] == [(B,)]


def test_removing_a_coin_without_a_holding_asks_nothing(window, actions: Actions) -> None:
    screen = settings(window)
    window.apply(_held(A, "0"))
    ask = _Ask(False)
    window.set_confirm_handler(ask)
    _remove_first_coin(screen)
    find(screen, QPushButton, "paperSetSave").click()
    assert ask.asked == []
    assert len(actions.saves) == 1


# 4. 모든 칸의 값이 저장 인자로 그대로 간다(처음 설정 명세 3.4.2, 3.8, 3.11)

_BACKUP_LAST = -1


def _edit_all_values(screen: Any, p: str, area: str, step: Any) -> None:
    """칸마다 처음 값이 아닌 값을 넣는다(코인마다 다른 값 포함). `step(n)`은 그 단계를 보인다."""
    step(2)
    _set(screen, f"{p}Budget", "2,000,000")
    _set(screen, f"{p}PaperFunds", "3,000,000")
    _set(screen, f"{p}CoinRatio_{A}", "70")
    _set(screen, f"{p}CoinRatio_{B}", "30")
    step(3)
    find(screen, QCheckBox, f"{area}PerCoin3").click()
    _radio(screen, f"{p}Method_{A}_mean_reversion")
    _radio(screen, f"{p}Method_{B}_trend")
    _set(screen, f"{p}MrFirstRatio_{A}", "12.5")
    _set(screen, f"{p}FirstRatio_{B}", "18")
    _set(screen, f"{p}AddRatio_{A}", "11")
    _set(screen, f"{p}AddRatio_{B}", "9")
    _set(screen, f"{p}Tolerance_{A}", "1.5")
    _set(screen, f"{p}Tolerance_{B}", "0.7")
    step(4)
    find(screen, QCheckBox, f"{area}PerCoin4").click()
    _set(screen, f"{p}StopRatio_{A}", "6")
    _set(screen, f"{p}StopRatio_{B}", "8")
    _set(screen, f"{p}OrderInterval_{A}", "90")
    _set(screen, f"{p}OrderInterval_{B}", "120")
    _set(screen, f"{p}DailyLoss", "4,000")
    _radio(screen, f"{p}PauseStop_stop")
    step(5)
    _radio(screen, f"{p}Unit_day")
    _radio(screen, f"{p}Count_500")
    step(7)
    find(screen, QCheckBox, f"{area}PerCoin7").click()
    _radio(screen, f"{p}MrSell_{A}_yes")
    _set(screen, f"{p}MrLoss_{A}", "7")
    _set(screen, f"{p}MrLoss_{B}", "3")
    combo = screen.findChild(QComboBox, f"{p}BackupDays")
    if combo is not None:  # 모의매매 칸에는 없다(백업은 설정 화면의 공통 값)
        combo.setCurrentIndex(combo.count() + _BACKUP_LAST)


def _assert_all_values(saved: tuple[tuple, dict[str, Any]], backup: int | None) -> None:
    (coins, _days), kwargs = saved
    assert coins == (A, B)
    assert kwargs["candle_unit"] is CandleUnit.DAY
    trade = kwargs["trade"]
    assert (trade.budget, trade.paper_funds, trade.daily_loss_limit) == (2000000, 3000000, 4000)
    assert dict(trade.coin_ratios) == {A: 70, B: 30}
    assert trade.pause_stop_loss is PauseStopLoss.STOP
    if backup is not None:
        assert trade.backup_days == backup
    a, b = trade.coin(A), trade.coin(B)
    assert (a.method, b.method) == (TradeMethod.MEAN_REVERSION, TradeMethod.TREND)
    assert (a.mr_first_ratio, b.first_ratio) == (Decimal("12.5"), 18)
    assert (a.add_ratio, b.add_ratio) == (11, 9)
    assert (a.tolerance, b.tolerance) == (Decimal("1.5"), Decimal("0.7"))
    assert (a.stop_ratio, b.stop_ratio) == (6, 8)
    assert (a.order_interval_s, b.order_interval_s) == (90, 120)
    assert (a.mr_sell_unknown_fee, b.mr_sell_unknown_fee) == (True, False)
    assert (a.mr_tolerable_loss, b.mr_tolerable_loss) == (7, 3)
    assert (a.candle_count, b.candle_count) == (500, 500)


def test_every_field_of_the_first_setup_reaches_the_save_arguments(
    window, actions: Actions
) -> None:
    screen = first(window)
    screen.flow.coin_step.toggle(A)
    screen.flow.coin_step.toggle(B)
    _edit_all_values(screen, "firstSetup", "setup", lambda n: go(screen, n))
    backup = find(screen, QComboBox, "firstSetupBackupDays")
    fill_trade_fields(screen)
    screen.flow.next.click()
    assert len(actions.saves) == 1
    _assert_all_values(actions.saves[0], int(backup.currentData()))


def test_every_field_of_the_settings_reaches_the_save_arguments(window, actions: Actions) -> None:
    screen = settings(window)
    _edit_all_values(screen, "paperSet", "paperSet", lambda _n: None)
    find(screen, QPushButton, "paperSetSave").click()
    assert len(actions.saves) == 1
    _assert_all_values(actions.saves[0], None)


# 5. 매매 방식 둘의 툴팁과 접근성 설명(REQ-USE-002, M3 명세 3.17.5)

_TIPS = {
    "mean_reversion": (
        "싸게 사서 비싸게 팔기. 보유 중에 '내릴 것'이면 손실 중이어도 예산 안에서 더 삽니다."
    ),
    "trend": (
        "오를 때 사고 내릴 때 팔기. 보유 중에는 '오를 것'이고 현재가가 평균 매수가보다 "
        "높을 때만 더 삽니다."
    ),
}


def test_the_two_method_values_have_the_decided_tooltips_in_both_screens(window) -> None:
    assert METHOD_TIPS == _TIPS
    screen = first(window)
    screen.flow.coin_step.toggle(A)
    go(screen, 3)
    settings_screen = settings(window)
    for owner, prefix in ((screen, "firstSetup"), (settings_screen, "paperSet")):
        for value, tip in _TIPS.items():
            button = find(owner, QRadioButton, f"{prefix}Method_{value}")
            assert button.toolTip() == tip
            assert button.accessibleDescription() == tip
        assert find(owner, QRadioButton, f"{prefix}Method_trend").text() == "추세추종"
        assert find(owner, QRadioButton, f"{prefix}Method_mean_reversion").text() == "평균회귀"


# 6. 보내지 못한 시작은 단추를 다시 연다


def test_a_start_that_could_not_be_sent_opens_the_button_again(
    window, actions: Actions, monkeypatch
) -> None:
    screen = first(window)
    screen.flow.coin_step.toggle(A)
    fill_trade_fields(screen)
    monkeypatch.setattr(MainWindow, "_submit", lambda self, *args, **kwargs: False)
    start = screen.flow.next
    start.click()
    assert actions.saves == []
    assert start.isEnabled()  # 보내지 못했으면 영영 흐리지 않는다


# 7. 코인 목록이 없는 동안 코인 찾기 칸은 흐리다(M1 명세 3.14.3)

_NO_LIST = [
    MarketsView(LoadState.LOADING),
    MarketsView(LoadState.FAILED, (), "네트워크 끊김"),
    MarketsView(LoadState.FAILED, (), "일시 차단", BLOCKED_UNTIL),
]


def _search_box(window: MainWindow, which: str) -> QLineEdit:
    if which == "first":
        return find(screen_widget(window, ScreenId.PAPER).setup, QLineEdit, "setupCoinSearch")
    return find(screen_widget(window, ScreenId.PAPER).form, QLineEdit, "paperSetCoinSearch")


def _read(which: str) -> SettingsView:
    """그 화면의 칸을 고칠 수 있게 하는 설정(처음 설정은 아직 마치지 않았고 설정은 마쳤다)."""
    return SettingsView() if which == "first" else SettingsView((A,), 30, True)


@pytest.mark.parametrize("which", ["first", "settings"])
@pytest.mark.parametrize("view", _NO_LIST, ids=["loading", "failed", "blocked"])
def test_the_search_box_is_dim_while_there_is_no_list_and_opens_with_the_list(
    window, which, view
) -> None:
    window.apply(_read(which))
    window.apply(view)
    box = _search_box(window, which)
    assert not box.isEnabled()
    window.apply(MarketsView(LoadState.READY, MARKETS))
    assert box.isEnabled()  # 목록이 들어오면 다시 켜진다
    window.apply(view)
    assert not box.isEnabled()  # 다시 못 받으면 다시 흐리다


@pytest.mark.parametrize("which", ["first", "settings"])
def test_the_search_box_is_dim_before_any_list_was_asked_for(window, which) -> None:
    window.apply(_read(which))
    assert not _search_box(window, which).isEnabled()


def test_the_search_box_stays_dim_with_a_list_while_the_whole_form_is_dim(window) -> None:
    window.apply(SettingsView(state=LoadState.FAILED))  # 설정을 읽지 못하면 칸 전체가 흐리다
    window.apply(MarketsView(LoadState.READY, MARKETS))
    box = _search_box(window, "first")
    assert not box.isEnabled()
    window.apply(SettingsView())
    window.apply(MarketsView(LoadState.READY, MARKETS))
    assert box.isEnabled()


def test_an_error_on_the_unchosen_methods_first_ratio_shows_under_that_field(window) -> None:
    screen = settings(window)  # 방식은 추세추종이고 평균회귀 첫 매수 비율에 값이 있다
    window.apply(SaveResult("settings", ok=False, field_errors={"mr_first_ratio": "걸린 글"}))
    assert _visible_error_names(screen) == {"paperSetMrFirstRatioError"}
