"""코인 표의 찾기 칸(M1 명세 3.14.3, 처음 설정 명세 3.3)의 시험. 이름과 기호는 시험이 만든 값이다.

코인 표의 차례와 줄 모양은 `test_setup_steps.py`(S1)가 본다."""

from datetime import UTC, datetime

import pytest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QStackedWidget, QWidget

from coin_report_trader.core import (
    LoadState,
    Market,
    MarketsView,
    ScreenId,
    SettingsView,
    UiActions,
    UiContext,
)
from coin_report_trader.ui import MainWindow, create_main_window, screen_widget, select_screen

MARKETS = (
    Market("KRW-bnb", "비엔비", caution=False),
    Market("KRW-ETH", "이더", caution=False),
    Market("KRW-2Z", "투지", caution=False),
    Market("KRW-ADA", "에이다", caution=True),
    Market("KRW-1AB", "원에이비", caution=False),
    Market("KRW-AaB", "에이에이비", caution=False),
    Market("KRW-AAB", "더블에이", caution=False),
)
ALL = {"1AB", "2Z", "AAB", "AaB", "ADA", "bnb", "ETH"}
BLOCKED_UNTIL = datetime(2026, 1, 1, 1, 30, tzinfo=UTC)


class FakeActions:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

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


@pytest.fixture
def make_window(qapp: QApplication):
    made: list[MainWindow] = []

    def factory(actions: UiActions | None = None) -> MainWindow:
        window = create_main_window(UiContext("0.0.1", "X", actions))
        made.append(window)
        return window

    yield factory
    for window in made:
        window.deleteLater()


@pytest.fixture(params=["firstSetup", "settings"])
def screen(request, make_window):
    """코인 목록(`MARKETS`)을 받은 처음 설정 화면이나 설정 화면과 그 앞 이름(`prefix`)."""
    window = make_window(FakeActions())
    prefix = request.param
    if prefix == "firstSetup":
        window.apply(SettingsView())
        found = screen_widget(window, ScreenId.FIRST_SETUP)
    else:
        window.apply(SettingsView(("KRW-ETH",), 30, True))
        select_screen(window, ScreenId.SETTINGS)
        found = screen_widget(window, ScreenId.SETTINGS)
    window.apply(MarketsView(LoadState.READY, MARKETS))
    return window, found, "setup" if prefix == "firstSetup" else prefix


def _find(parent: QWidget, kind: type, name: str):
    found = parent.findChild(kind, name)
    assert found is not None, name
    return found


def _coin_step(found: QWidget):
    return found.flow.coin_step if hasattr(found, "flow") else found.coin_step


def _shown(found: QWidget) -> set[str]:
    """표에 보이는 줄의 기호."""
    return {market.removeprefix("KRW-") for market in _coin_step(found).row_markets()}


def _search(found: QWidget, area: str) -> QLineEdit:
    return _find(found, QLineEdit, f"{area}CoinSearch")


def _no_match_shown(found: QWidget, area: str) -> str | None:
    label = _find(found, QLabel, f"{area}CoinsNoMatch")
    return None if label.isHidden() else label.text()


# --- 찾기 ---


def test_the_search_box_has_its_name_and_a_faint_hint(screen):
    _window, found, area = screen
    assert _search(found, area).placeholderText() == "코인 기호나 한글 이름"
    assert _search(found, area).text() == ""
    assert _search(found, area).isEnabled()
    assert _shown(found) == ALL


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ad", {"ADA"}),
        ("ADA", {"ADA"}),
        ("aab", {"AAB", "AaB"}),  # 대소문자를 가리지 않는다
        ("a", {"1AB", "AAB", "AaB", "ADA"}),  # 기호의 어디든 든다
        ("에이", {"1AB", "AAB", "AaB", "ADA"}),  # 한글 이름(더블에이, 원에이비, 에이에이비, 에이다)
        ("비엔", {"bnb"}),
        ("  ada  ", {"ADA"}),  # 앞뒤 빈칸은 지운다
        ("\t투", {"2Z"}),
        ("", ALL),
        ("   ", ALL),  # 빈칸뿐이면 빈 글이다
    ],
)
def test_only_the_lines_that_contain_the_text_are_shown(screen, text, expected):
    _window, found, area = screen
    _search(found, area).setText(text)
    assert _shown(found) == expected
    assert _no_match_shown(found, area) is None


def test_a_text_inside_the_text_still_needs_a_continuous_match(screen):
    _window, found, area = screen
    _search(found, area).setText("e d")  # 이름 둘에 걸친 글은 맞지 않는다
    assert _shown(found) == set()


def test_no_match_says_so_and_clearing_the_text_shows_every_line(screen):
    _window, found, area = screen
    _search(found, area).setText("없는코인")
    assert _shown(found) == set()
    assert _no_match_shown(found, area) == "찾는 코인이 없습니다."
    _search(found, area).setText("")
    assert _shown(found) == ALL
    assert _no_match_shown(found, area) is None


def test_an_empty_list_with_an_empty_search_does_not_say_nothing_was_found(screen):
    window, found, area = screen
    window.apply(MarketsView(LoadState.READY, ()))
    assert _shown(found) == set()
    assert _no_match_shown(found, area) is None
    _search(found, area).setText("a")
    assert _no_match_shown(found, area) is None  # 목록이 없는 것은 "찾는 코인이 없습니다."가 아니다


def test_the_chosen_state_stays_on_a_line_the_search_hides(screen):
    _window, found, area = screen
    step = _coin_step(found)
    step.toggle("KRW-ADA")
    _search(found, area).setText("투")
    assert _shown(found) == {"2Z"}
    assert "KRW-ADA" in step.picks()
    # 가려진 줄이어도 고른 코인은 고른 코인 줄의 빼기 단추로 다룰 수 있다.
    _find(found, QWidget, f"{area}PickRemove_KRW-ADA").click()
    assert "KRW-ADA" not in step.picks()
    _search(found, area).setText("")
    assert _shown(found) == ALL


def test_a_new_list_keeps_the_text_and_filters_again_with_it(screen):
    window, found, area = screen
    _search(found, area).setText("에이")
    assert _shown(found) == {"1AB", "AAB", "AaB", "ADA"}
    window.apply(
        MarketsView(
            LoadState.READY,
            (
                Market("KRW-QQ", "큐에이", False),
                Market("KRW-ZZ", "제트", False),
                Market("KRW-AA", "에이", False),
            ),
        )
    )
    assert _search(found, area).text() == "에이"
    assert _shown(found) == {"AA", "QQ"}  # 에이, 큐에이
    assert _no_match_shown(found, area) is None
    window.apply(MarketsView(LoadState.READY, (Market("KRW-ZZ", "제트", False),)))
    assert _shown(found) == set()
    assert _no_match_shown(found, area) == "찾는 코인이 없습니다."


@pytest.mark.parametrize(
    "view",
    [
        MarketsView(LoadState.LOADING),
        MarketsView(LoadState.FAILED, (), "네트워크 끊김"),
        MarketsView(LoadState.FAILED, (), "일시 차단", BLOCKED_UNTIL),
    ],
    ids=["loading", "failed", "blocked"],
)
def test_the_table_gives_way_to_one_message_while_there_is_no_list(screen, view):
    window, found, area = screen
    pages = _find(found, QStackedWidget, f"{area}CoinPages")
    assert pages.currentIndex() == 1
    window.apply(view)
    assert pages.currentIndex() == 0
    # 목록을 다시 받으면 표가 돌아온다.
    window.apply(MarketsView(LoadState.READY, MARKETS))
    assert pages.currentIndex() == 1


def test_the_search_text_survives_a_failed_list_and_applies_to_the_next_one(screen):
    window, found, area = screen
    _search(found, area).setText("ada")
    window.apply(MarketsView(LoadState.FAILED, (), "네트워크 끊김"))
    assert _search(found, area).text() == "ada"
    window.apply(MarketsView(LoadState.READY, MARKETS))
    assert _shown(found) == {"ADA"}
