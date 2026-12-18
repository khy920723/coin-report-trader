"""모델·노력 값 칸, 처음 설정의 시작 조건·까닭, 설정의 안내 글·되돌리기·경고(M2 명세 3.12.2~3).

값은 모두 시험이 만든 값이다.
"""

import pytest
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QLabel,
    QPushButton,
    QRadioButton,
    QWidget,
)

from coin_report_trader.core import (
    AiChoice,
    AiSlot,
    CandleUnit,
    Effort,
    LoadState,
    Market,
    MarketsView,
    ScreenId,
    SettingsView,
    UiContext,
)
from coin_report_trader.ui import create_main_window, screen_widget, select_screen
from coin_report_trader.ui.info_icon import InfoIcon

MARKETS = tuple(Market(f"KRW-C{i}", f"가짜{i}", caution=False) for i in range(4))
USAGE = "앱의 AI 사용은 이 PC 사용자의 Claude 구독 사용 한도에서 빠집니다."
REASON = "꼭 넣는 칸을 모두 채우고 '꼭 읽을 글을 읽었습니다'를 고르면 누를 수 있습니다."
INTRO = '아래 값을 고른 뒤 "모의매매 시작"을 누르세요. 별표(*)가 붙은 칸은 꼭 골라야 합니다.'
SAVED = tuple(AiChoice(slot, "sonnet", Effort.HIGH) for slot in AiSlot)


class Actions:
    def __init__(self) -> None:
        self.saves: list[tuple[tuple, dict]] = []
        self.calls: list[str] = []

    def refresh_coin_quotes(self) -> None:
        pass

    def refresh_markets(self) -> None:
        self.calls.append("refresh_markets")

    def save_settings(self, coins, retention_days, **kwargs) -> None:
        self.saves.append(((coins, retention_days), kwargs))

    def load_reports(self, market) -> None:
        self.calls.append("load_reports")

    def load_report(self, report_id) -> None:
        self.calls.append("load_report")

    def retry_candles(self) -> None:
        self.calls.append("retry_candles")

    def mark_seen(self, alert_ids) -> None:
        self.calls.append("mark_seen")

    def delete_alert(self, alert_id) -> None:
        self.calls.append("delete_alert")

    def clear_alerts(self, category) -> None:
        self.calls.append("clear_alerts")

    def save_webhook(self, category, url) -> None:
        self.calls.append("save_webhook")

    def delete_webhook(self, category) -> None:
        self.calls.append("delete_webhook")

    def send_test(self, category) -> None:
        self.calls.append("send_test")


@pytest.fixture
def actions() -> Actions:
    return Actions()


@pytest.fixture
def window(qapp: QApplication, actions: Actions):
    made = create_main_window(UiContext("0.0.1", "X", actions))
    made.set_confirm_handler(lambda _title, _body: True)
    made.resize(1100, 1000)
    made.show()
    yield made
    made.close()
    made.deleteLater()


def _combo(screen: QWidget, prefix: str, kind: str, slot: AiSlot) -> QComboBox:
    combo = screen.findChild(QComboBox, f"{prefix}Ai{kind}_{slot.value}")
    assert combo is not None, (prefix, kind, slot)
    return combo


def _choose_all(screen: QWidget, prefix: str, model_index: int = 1, effort_index: int = 1) -> None:
    for slot in AiSlot:
        _combo(screen, prefix, "Model", slot).setCurrentIndex(model_index)
        _combo(screen, prefix, "Effort", slot).setCurrentIndex(effort_index)


def _first(window, *, ready: bool = True) -> QWidget:
    window.apply(SettingsView())
    window.apply(MarketsView(LoadState.READY, MARKETS))
    return screen_widget(window, ScreenId.PAPER).setup


def _settings(window, **changes) -> QWidget:
    values = {
        "coins": ("KRW-C1",),
        "retention_days": 30,
        "first_setup_done": True,
        "candle_unit": CandleUnit.MINUTE_60,
        "candle_count": 200,
        "ai_choices": SAVED,
    }
    values.update(changes)
    window.apply(SettingsView(**values))
    window.apply(MarketsView(LoadState.READY, MARKETS))
    select_screen(window, ScreenId.PAPER)
    QApplication.processEvents()
    return screen_widget(window, ScreenId.PAPER).form


def _button(screen: QWidget, name: str) -> QPushButton:
    found = screen.findChild(QPushButton, name)
    assert found is not None, name
    return found


def _label(screen: QWidget, name: str) -> QLabel:
    found = screen.findChild(QLabel, name)
    assert found is not None, name
    return found


def _ready_start(screen: QWidget) -> None:
    screen.findChild(QWidget, "firstSetupCoin_KRW-C1").click()
    screen.findChild(QRadioButton, "firstSetupRetention30").click()
    screen.findChild(QRadioButton, "firstSetupUnit_minute60").click()


# --- 칸 ---


# --- 처음 설정 ---


# --- 설정 ---


def test_the_intro_icon_is_next_to_the_settings_title(window):
    select_screen(window, ScreenId.SETTINGS)
    settings = screen_widget(window, ScreenId.SETTINGS)
    info = settings.findChild(InfoIcon, "settingsIntroInfo")
    assert info is not None
    assert info.toolTip() == "값을 고친 뒤 저장을 누르면 적용됩니다."
    assert info.accessibleName() == "설정 설명"


def test_revert_goes_back_to_the_latest_view_not_the_first_one(window):
    settings = _settings(window)
    window.apply(
        SettingsView(
            ("KRW-C1",),
            30,
            True,
            candle_unit=CandleUnit.MINUTE_60,
            candle_count=200,
            ai_choices=tuple(AiChoice(slot, "haiku", Effort.LOW) for slot in AiSlot),
        )
    )
    _combo(settings, "paperSet", "Model", AiSlot.FINAL).setCurrentIndex(1)
    _button(settings, "paperSetRevert").click()
    assert _combo(settings, "paperSet", "Model", AiSlot.FINAL).currentText() == "haiku"
