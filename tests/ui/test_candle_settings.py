"""봉 단위와 봉 개수 칸, 봉 개수의 툴팁, 예전 기록의 처음 설정(M1 명세 3.14.1~3.14.4)의 시험.

값은 모두 시험이 만든 것이다. 가짜 `UiActions`는 부른 동작과 인자를 기록한다. 창을 띄우지 않으므로
보이는지는 `isHidden()`으로, 흐린지는 `isEnabled()`로 본다.
"""

import pytest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QLabel,
    QRadioButton,
    QWidget,
)

from coin_report_trader.core import (
    CANDLE_COUNTS,
    AiSlot,
    LoadState,
    Market,
    MarketsView,
    ScreenId,
    SettingsView,
    UiActions,
    UiContext,
)
from coin_report_trader.core.market import CandleUnit
from coin_report_trader.ui import (
    MainWindow,
    create_main_window,
    screen_widget,
    select_screen,
)
from coin_report_trader.ui.info_icon import InfoIcon
from coin_report_trader.ui.texts import candle_count_tooltip

AAA = Market("KRW-AAA", "가짜에이", caution=False)
BBB = Market("KRW-BBB", "가짜비", caution=False)
ALL = (AAA, BBB)

NOTE = "봉 통계를 셈할 봉의 단위와 개수입니다."
LEGACY_NOTICE = (
    '모의매매에 필요한 칸이 새로 생겼습니다. 빈 칸을 넣고 "꼭 읽을 글을 읽었습니다"를 고른 뒤 '
    '"모의매매 시작"을 누르세요. 그 전에는 회차를 돌리지 않습니다.'
)
UNITS = (
    CandleUnit.MINUTE_30,
    CandleUnit.MINUTE_60,
    CandleUnit.MINUTE_240,
    CandleUnit.DAY,
)


class FakeActions:
    """부른 동작을 `calls`에, `save_settings`의 봉 단위와 개수를 `candles`에 적는다."""

    def __init__(self) -> None:
        self.calls: list[tuple] = []
        self.candles: list[tuple] = []

    def count(self, name: str) -> int:
        return sum(1 for call in self.calls if call[0] == name)

    def refresh_coin_quotes(self) -> None:
        pass

    def refresh_markets(self) -> None:
        self.calls.append(("refresh_markets",))

    def save_settings(
        self,
        coins,
        retention_days,
        *,
        first_setup,
        candle_unit=None,
        candle_count=None,
        ai_choices=None,
        trade=None,
        accept_below_stop=(),
    ) -> None:
        self.calls.append(("save_settings", coins, retention_days, first_setup))
        self.candles.append((candle_unit, candle_count))

    def load_reports(self, market) -> None:
        pass  # 2단계의 동작. 화면이 부르기 전까지 아무것도 하지 않는다

    def load_report(self, report_id) -> None:
        pass

    def retry_candles(self) -> None:
        self.calls.append(("retry_candles",))

    def mark_seen(self, alert_ids) -> None:
        self.calls.append(("mark_seen", alert_ids))

    def delete_alert(self, alert_id) -> None:
        self.calls.append(("delete_alert", alert_id))

    def clear_alerts(self, category) -> None:
        self.calls.append(("clear_alerts", category))

    def save_webhook(self, category, url) -> None:
        self.calls.append(("save_webhook", category))

    def delete_webhook(self, category) -> None:
        self.calls.append(("delete_webhook", category))

    def send_test(self, category) -> None:
        self.calls.append(("send_test", category))


def _unexpected_confirm(title: str, body: str) -> bool:
    raise AssertionError(f"예상하지 못한 확인 창: {title}")


@pytest.fixture
def make_window(qapp: QApplication):
    made: list[MainWindow] = []

    def factory(actions: UiActions | None = None) -> MainWindow:
        window = create_main_window(UiContext("0.0.1", "X", actions))
        window.set_confirm_handler(_unexpected_confirm)
        made.append(window)
        return window

    yield factory
    for window in made:
        window.deleteLater()


@pytest.fixture
def actions() -> FakeActions:
    return FakeActions()


def _find(parent: QWidget, kind: type, name: str):
    found = parent.findChild(kind, name)
    assert found is not None, name
    return found


def _tip(screen: QWidget, name: str) -> str | None:
    """'ⓘ'가 보이면 그 툴팁 글, 숨겨져 있으면 `None`. 읽는 설명도 같아야 한다."""
    icon = _find(screen, InfoIcon, name)
    assert icon.accessibleDescription() == icon.toolTip()
    return None if icon.isHidden() else icon.toolTip()


def _flat(layout) -> list[str]:
    """레이아웃 안 위젯의 `objectName`을 놓인 차례대로(카드와 안쪽 레이아웃까지)."""
    names: list[str] = []
    for index in range(layout.count()):
        item = layout.itemAt(index)
        widget = item.widget()
        if widget is not None:
            names.append(widget.objectName())
            if widget.layout() is not None:
                names.extend(_flat(widget.layout()))
        elif item.layout() is not None:
            names.extend(_flat(item.layout()))
    return names


def _choose_ai(screen: QWidget, prefix: str = "firstSetup") -> None:
    """여덟 칸(네 칸의 모델과 노력 값)을 모두 고른다(M2 명세 3.12.2)."""
    for slot in AiSlot:
        _find(screen, QComboBox, f"{prefix}AiModel_{slot.value}").setCurrentIndex(1)
        _find(screen, QComboBox, f"{prefix}AiEffort_{slot.value}").setCurrentIndex(1)


def _radio(screen: QWidget, name: str) -> QRadioButton:
    return _find(screen, QRadioButton, name)


def _unit_of(screen: QWidget, prefix: str) -> CandleUnit | None:
    checked = [u for u in UNITS if _radio(screen, f"{prefix}Unit_{u.value}").isChecked()]
    assert len(checked) <= 1
    return checked[0] if checked else None


def _count_of(screen: QWidget, prefix: str) -> int | None:
    checked = [n for n in CANDLE_COUNTS if _radio(screen, f"{prefix}Count_{n}").isChecked()]
    assert len(checked) <= 1
    return checked[0] if checked else None


def _first(window: MainWindow) -> QWidget:
    return screen_widget(window, ScreenId.FIRST_SETUP)


def _settings(window: MainWindow) -> QWidget:
    return screen_widget(window, ScreenId.SETTINGS)


def _text(screen: QWidget, name: str) -> str | None:
    label = _find(screen, QLabel, name)
    return None if label.isHidden() else label.text()


def _pick(screen: QWidget, prefix: str, *markets: str) -> None:
    for market in markets:
        _find(screen, QCheckBox, f"{prefix}Coin_{market}").click()


def _ready_first_setup(window: MainWindow) -> QWidget:
    window.apply(SettingsView())
    window.apply(MarketsView(LoadState.READY, ALL))
    return _first(window)


def _ready_settings(window: MainWindow, view: SettingsView) -> QWidget:
    window.apply(view)
    window.apply(MarketsView(LoadState.READY, ALL))
    select_screen(window, ScreenId.SETTINGS)
    return _settings(window)


# --- 봉 개수의 툴팁(3.14.2) ---

HIT_RATES = {
    None: "50~56%",
    CandleUnit.MINUTE_30: "50~56%",
    CandleUnit.MINUTE_60: "50~55%",
    CandleUnit.MINUTE_240: "50~56%",
    CandleUnit.DAY: "48~53%",
}
MEANINGS = {
    100: "근거가 받쳐 주는 가장 적은 개수입니다.",
    200: "거래소에서 한 번에 받는 가장 많은 개수입니다.",
    500: "더 긴 기간을 보지만 요청이 3번 들고 오래된 구간이 섞입니다.",
}
PERIODS = {
    None: dict.fromkeys(CANDLE_COUNTS, "봉 단위를 고르면 보입니다."),
    CandleUnit.MINUTE_30: {100: "약 2.1일", 200: "약 4.2일", 500: "약 10.4일"},
    CandleUnit.MINUTE_60: {100: "약 4.2일", 200: "약 8.3일", 500: "약 20.8일"},
    CandleUnit.MINUTE_240: {100: "약 16.7일", 200: "약 33일", 500: "약 83일"},
    CandleUnit.DAY: {100: "100일", 200: "약 6.6개월", 500: "약 1.4년"},
}


@pytest.mark.parametrize("unit", [None, *UNITS])
@pytest.mark.parametrize("count", CANDLE_COUNTS)
def test_the_tooltip_has_three_lines_from_the_spec_tables(unit, count):
    lines = candle_count_tooltip(unit, count).split("\n")
    assert lines == [
        f"예상 적중률(참고값): {HIT_RATES[unit]}. 공개 연구에서 오르내림을 맞힌 비율이고, "
        "이 앱이 잰 값이 아닙니다. 수익을 뜻하지 않습니다.",
        f"뜻: {MEANINGS[count]}",
        f"덮는 기간: {PERIODS[unit][count]}",
    ]


def test_the_tooltip_example_of_the_spec():
    assert candle_count_tooltip(CandleUnit.MINUTE_60, 200).split("\n") == [
        "예상 적중률(참고값): 50~55%. 공개 연구에서 오르내림을 맞힌 비율이고, "
        "이 앱이 잰 값이 아닙니다. 수익을 뜻하지 않습니다.",
        "뜻: 거래소에서 한 번에 받는 가장 많은 개수입니다.",
        "덮는 기간: 약 8.3일",
    ]


@pytest.mark.parametrize("count", [0, 99, 150, 1000, -200])
def test_the_tooltip_refuses_a_count_that_cannot_be_chosen(count):
    with pytest.raises(ValueError, match="봉 개수"):
        candle_count_tooltip(CandleUnit.DAY, count)


# --- 처음 설정 화면의 두 칸(3.14.1) ---


# --- 툴팁이 칸에 붙는 모습(3.14.2) ---


# --- 설정 화면의 두 칸(3.14.1) ---


def test_a_new_settings_view_replaces_the_unit_and_count(make_window, actions):
    window = make_window(actions)
    settings = _ready_settings(
        window,
        SettingsView(("KRW-AAA",), 30, True, candle_unit=CandleUnit.MINUTE_30, candle_count=100),
    )
    _radio(settings, "settingsUnit_day").click()  # 고치던 값은 새 값이 오면 버려진다
    window.apply(
        SettingsView(("KRW-AAA",), 30, True, candle_unit=CandleUnit.MINUTE_240, candle_count=500)
    )
    assert _unit_of(settings, "settings") is CandleUnit.MINUTE_240
    assert _count_of(settings, "settings") == 500


# --- 예전 기록일 때의 처음 설정(3.14.4) ---


def _legacy_window(make_window, actions) -> tuple[MainWindow, QWidget]:
    window = make_window(actions)
    window.apply(SettingsView(("KRW-BBB", "KRW-AAA"), 90, False))
    window.apply(MarketsView(LoadState.READY, ALL))
    return window, _first(window)
