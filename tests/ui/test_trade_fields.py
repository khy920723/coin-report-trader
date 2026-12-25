"""처음 설정과 설정의 3단계 칸(M3 명세 3.11, 3.17.5)의 시험. 값은 모두 시험이 만든 값이다."""

from decimal import Decimal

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
    AiChoice,
    AiSlot,
    BelowStopView,
    CandleUnit,
    CoinTradeView,
    Effort,
    LoadState,
    Market,
    MarketsView,
    PaperHolding,
    PauseStopLoss,
    SaveResult,
    ScreenId,
    SettingsView,
    TradeMethod,
    TradeSettings,
    UiContext,
)
from coin_report_trader.ui import create_main_window, screen_widget, select_screen
from coin_report_trader.ui.widgets import set_dim

AAA = Market("KRW-AAA", "가짜에이", caution=False)
BBB = Market("KRW-BBB", "가짜비", caution=True)
CCC = Market("KRW-CCC", "가짜씨", caution=False)
MARKETS = (AAA, BBB, CCC)
AI = tuple(AiChoice(slot, "sonnet", Effort.HIGH) for slot in AiSlot)


def make_trade(**changes) -> TradeSettings:
    values = {
        "budget": Decimal("1000000"),
        "coin_ratios": {"KRW-AAA": Decimal("60"), "KRW-CCC": Decimal("40")},
        "first_ratio": Decimal("20"),
        "mr_first_ratio": Decimal("15.5"),
        "add_ratio": Decimal("10"),
        "tolerance": Decimal("1"),
        "stop_ratio": Decimal("5"),
        "daily_loss_limit": Decimal("3000"),
        "order_interval_s": 60,
        "method": TradeMethod.TREND,
        "pause_stop_loss": PauseStopLoss.KEEP,
        "mr_sell_unknown_fee": False,
        "mr_tolerable_loss": Decimal("5"),
        "paper_funds": Decimal("1000000"),
        "backup_days": 7,
    }
    values.update(changes)
    return TradeSettings(**values)


class Actions:
    def __init__(self) -> None:
        self.saves: list[tuple[tuple, dict]] = []

    def refresh_coin_quotes(self) -> None:
        pass

    def refresh_markets(self) -> None: ...

    def save_settings(self, coins, retention_days, **kwargs) -> None:
        self.saves.append(((coins, retention_days), kwargs))

    def load_reports(self, market, mode=None) -> None: ...

    def load_report(self, report_id) -> None: ...

    def retry_candles(self) -> None: ...

    def mark_seen(self, alert_ids) -> None: ...

    def delete_alert(self, alert_id) -> None: ...

    def clear_alerts(self, category) -> None: ...

    def save_webhook(self, category, url) -> None: ...

    def delete_webhook(self, category) -> None: ...

    def send_test(self, category) -> None: ...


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
    made.resize(1100, 900)
    made.show()
    yield made
    made.close()
    made.deleteLater()


def _find(parent: QWidget, kind: type, name: str):
    found = parent.findChild(kind, name)
    assert found is not None, name
    return found


def _first(window) -> QWidget:
    window.apply(SettingsView())
    window.apply(MarketsView(LoadState.READY, MARKETS))
    return screen_widget(window, ScreenId.PAPER).setup


def _settings(window, trade: TradeSettings | None = None, **changes) -> QWidget:
    values = {
        "coins": ("KRW-AAA", "KRW-CCC"),
        "retention_days": 30,
        "first_setup_done": True,
        "candle_unit": CandleUnit.MINUTE_60,
        "candle_count": 200,
        "ai_choices": AI,
        "trade": trade,
    }
    values.update(changes)
    window.apply(SettingsView(**values))
    window.apply(MarketsView(LoadState.READY, MARKETS))
    select_screen(window, ScreenId.PAPER)
    return screen_widget(window, ScreenId.PAPER).form


def _pick(screen: QWidget, prefix: str, *markets: str) -> None:
    for market in markets:
        _find(screen, QCheckBox, f"{prefix}Coin_{market}").click()


def _text(screen: QWidget, name: str) -> str:
    return _find(screen, QLabel, name).text()


def _line(screen: QWidget, name: str) -> QLineEdit:
    return _find(screen, QLineEdit, name)


def _ready_first(window) -> QWidget:
    """코인 하나, 보관 기간, 봉 단위, 여덟 칸까지 고른 처음 설정(3단계 칸과 확인란만 남는다)."""
    first = _first(window)
    _pick(first, "firstSetup", "KRW-AAA")
    _find(first, QRadioButton, "firstSetupRetention30").click()
    _find(first, QRadioButton, "firstSetupUnit_minute60").click()
    for slot in AiSlot:
        _find(first, QComboBox, f"firstSetupAiModel_{slot.value}").setCurrentIndex(1)
        _find(first, QComboBox, f"firstSetupAiEffort_{slot.value}").setCurrentIndex(1)
    return first


# --- 모양: 이름, 별표, 처음 값, 'ⓘ' ---


# --- 계산되어 보이는 글 ---


# --- 시작 조건과 보내는 값 ---


# --- 설정 ---


def test_the_paper_funds_are_dim_and_stay_dim_when_the_form_is_enabled_again(window):
    settings = _settings(window, make_trade())
    funds = _line(settings, "paperSetPaperFunds")
    assert not funds.isEnabled()
    form = _find(settings, QWidget, "paperSetBody")
    set_dim(form, True)
    set_dim(form, False)  # 다시 켜도
    assert not funds.isEnabled()
    assert _line(settings, "paperSetBudget").isEnabled()
    # 칸이 흐린 모습(처음 설정 전)에서 돌아와도 흐리다.
    window.apply(SettingsView(state=LoadState.READY))
    _settings(window, make_trade())
    assert not _line(settings, "paperSetPaperFunds").isEnabled()


def test_settings_save_needs_the_required_fields_only_when_a_trade_is_saved(window, actions):
    settings = _settings(window, make_trade())
    save = _find(settings, QPushButton, "paperSetSave")
    assert save.isEnabled()
    _line(settings, "paperSetBudget").setText("")
    assert not save.isEnabled()
    _line(settings, "paperSetBudget").setText("2,000,000")
    assert save.isEnabled()
    save.click()
    ((_args, kwargs),) = actions.saves
    assert kwargs["trade"].budget == Decimal("2000000")
    assert kwargs["first_setup"] is False


def test_settings_wrong_form_shows_the_text_and_saves_nothing(window, actions):
    settings = _settings(window, make_trade())
    _line(settings, "paperSetAddRatio").setText("1.234")
    _find(settings, QPushButton, "paperSetSave").click()
    assert _text(settings, "paperSetAddRatioError") == "소수 둘째 자리까지 넣으세요."
    assert actions.saves == []


def test_settings_revert_brings_the_saved_trade_values_back(window, actions):
    settings = _settings(window, make_trade())
    _line(settings, "paperSetBudget").setText("5")
    _find(settings, QRadioButton, "paperSetMethod_mean_reversion").click()
    _find(settings, QPushButton, "paperSetRevert").click()
    assert _line(settings, "paperSetBudget").text() == "1,000,000"
    assert _find(settings, QRadioButton, "paperSetMethod_trend").isChecked()
    assert actions.saves == []


# --- 예전 기록(3.11.3) ---


# --- 확인 창: 보유 코인 빼기(SCR-06-6), 손절선 아래인 보유(SCR-06-5) ---


def _holding(market: str, qty: str) -> CoinTradeView:
    holding = PaperHolding(
        market, Decimal(qty), Decimal(0), Decimal("1000") if Decimal(qty) else None,
        Decimal("1000"), Decimal(qty),
    )  # fmt: skip
    return CoinTradeView(
        market, Decimal("1000"), None, holding, Decimal(qty), Decimal("1000"), None, False,
        None, None, (), (), False, None,
    )  # fmt: skip


def test_below_stop_asks_scr_06_5_and_confirm_saves_again_with_the_coin(window, actions):
    settings = _settings(window, make_trade())
    _find(settings, QPushButton, "paperSetSave").click()
    ((first_args, first_kwargs),) = actions.saves
    confirm = Confirm(True)
    window.set_confirm_handler(confirm)
    window.apply(BelowStopView("KRW-BBB", Decimal("1000"), Decimal("900"), Decimal("950")))
    assert confirm.asked == [
        (
            "손절선 아래인 보유가 있습니다",
            "BBB의 보유가 손절선 아래에 있습니다(평균 매수가 1,000원, 현재가 900원, 손절선 950원). "
            "이 코인을 다루기 시작하면 바로 시장가로 팔립니다. 다루기 시작할까요?",
        )
    ]
    assert len(actions.saves) == 2
    args, kwargs = actions.saves[1]
    assert args == first_args
    assert kwargs["accept_below_stop"] == ("KRW-BBB",)
    assert kwargs["trade"] == first_kwargs["trade"]
    # 결과가 오면 그 저장이 끝난다(저장했습니다.).
    window.apply(SaveResult("settings", ok=True, message="저장했습니다."))
    assert _text(settings, "paperSetMessage") == "저장했습니다."


def test_below_stop_cancel_saves_nothing_and_keeps_the_values(window, actions):
    settings = _settings(window, make_trade())
    _find(settings, QPushButton, "paperSetSave").click()
    window.set_confirm_handler(Confirm(False))
    window.apply(BelowStopView("KRW-BBB", Decimal("1000"), Decimal("900"), Decimal("950")))
    assert len(actions.saves) == 1  # 다시 저장하지 않는다
    assert _line(settings, "paperSetBudget").text() == "1,000,000"
    # 다음 저장의 결과가 앞의 저장 것으로 잘못 짝지어지지 않는다.
    window.set_confirm_handler(Confirm(True))
    _find(settings, QPushButton, "paperSetSave").click()
    window.apply(SaveResult("settings", ok=True, message="저장했습니다."))
    assert _text(settings, "paperSetMessage") == "저장했습니다."


# --- 검토의 고칠 것: 칸마다 확인 ---

REQUIRED_LINES = (
    "Budget",
    "CoinRatio_KRW-AAA",
    "CoinRatio_KRW-CCC",
    "AddRatio",
    "Tolerance",
    "StopRatio",
    "DailyLoss",
    "OrderInterval",
    "MrLoss",
    "PaperFunds",
    "BackupDays",
)
REQUIRED_CHOICES = ("Method_trend", "PauseStop_keep", "MrSell_no")


def _ready_first_two(window) -> QWidget:
    first = _ready_first(window)
    _pick(first, "firstSetup", "KRW-CCC")
    fill_trade_fields(first)
    return first


def _uncheck(button: QRadioButton) -> None:
    """고른 둥근 단추를 코드로 푼다(묶음의 한 개 고르기를 잠깐 끈다)."""
    group = button.group()
    group.setExclusive(False)
    button.setChecked(False)
    group.setExclusive(True)


def test_settings_save_needs_the_first_ratio_of_the_saved_method_only(window):
    settings = _settings(window, make_trade())
    save = _find(settings, QPushButton, "paperSetSave")
    _line(settings, "paperSetMrFirstRatio").setText("")
    assert save.isEnabled()
    _find(settings, QRadioButton, "paperSetMethod_mean_reversion").click()
    assert not save.isEnabled()


# 처음 값과 다른 값(칸마다 서로 다르다). 읽지 않고 상수를 돌려주는 고장을 잡는다.
UNIQUE_TEXT = {
    "Budget": "2,345,678",
    "CoinRatio_KRW-AAA": "60.25",
    "CoinRatio_KRW-CCC": "39.75",
    "FirstRatio": "17.5",
    "MrFirstRatio": "12.25",
    "AddRatio": "8.75",
    "Tolerance": "1.25",
    "StopRatio": "7.5",
    "DailyLoss": "4,200",
    "OrderInterval": "90",
    "MrLoss": "3.5",
    "PaperFunds": "7,654,321",
    "BackupDays": "14",
}


def _unique_trade() -> TradeSettings:
    return TradeSettings(
        budget=Decimal("2345678"),
        coin_ratios={"KRW-AAA": Decimal("60.25"), "KRW-CCC": Decimal("39.75")},
        first_ratio=Decimal("17.5"),
        mr_first_ratio=Decimal("12.25"),
        add_ratio=Decimal("8.75"),
        tolerance=Decimal("1.25"),
        stop_ratio=Decimal("7.5"),
        daily_loss_limit=Decimal("4200"),
        order_interval_s=90,
        method=TradeMethod.MEAN_REVERSION,
        pause_stop_loss=PauseStopLoss.STOP,
        mr_sell_unknown_fee=True,
        mr_tolerable_loss=Decimal("3.5"),
        paper_funds=Decimal("7654321"),
        backup_days=14,
    )


def _type_unique(screen: QWidget, prefix: str) -> None:
    for name, text in UNIQUE_TEXT.items():
        _line(screen, f"{prefix}{name}").setText(text)
    _find(screen, QRadioButton, f"{prefix}Method_mean_reversion").click()
    _find(screen, QRadioButton, f"{prefix}PauseStop_stop").click()
    _find(screen, QRadioButton, f"{prefix}MrSell_yes").click()


FIELD_KEYS = {
    "budget": "Budget",
    "first_ratio": "FirstRatio",
    "mr_first_ratio": "MrFirstRatio",
    "add_ratio": "AddRatio",
    "tolerance": "Tolerance",
    "stop_ratio": "StopRatio",
    "daily_loss_limit": "DailyLoss",
    "order_interval_s": "OrderInterval",
    "mr_tolerable_loss": "MrLoss",
    "paper_funds": "PaperFunds",
    "backup_days": "BackupDays",
    "coin_ratio:KRW-AAA": "CoinRatio_KRW-AAA",
    "coin_ratio:KRW-CCC": "CoinRatio_KRW-CCC",
    "coin_ratios": "CoinRatioSum",
}


LONG = Decimal("1234567.891234567890123456")


def test_the_below_stop_confirm_shows_the_calculated_prices_rounded(window, actions):
    settings = _settings(window, make_trade())
    _find(settings, QPushButton, "paperSetSave").click()
    confirm = Confirm(True)
    window.set_confirm_handler(confirm)
    window.apply(BelowStopView("KRW-BBB", LONG, Decimal(900), LONG * Decimal("0.95")))
    body = confirm.asked[0][1]
    assert "평균 매수가 1,234,568원, 현재가 900원, 손절선 1,172,839원" in body
