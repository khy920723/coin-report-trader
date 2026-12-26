"""메뉴 나누기 명세 6절 J3, J6, J7: 두 새 메뉴의 잠금과 흐림, 설정 화면에서 옮긴 묶음, 화면 이름
목록·단축키·알림의 가는 곳.

진짜 창과 진짜 자료 스레드(`DataWorker`)를 잇고 바깥은 가짜(업비트, 시세, 실행기, 보관소, 시계)로
둔다. 업비트, 진짜 `claude`, 진짜 `keyring`, 네트워크를 쓰지 않는다. 값은 모두 만든 값이다.
"""

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from acceptance.m5_f_support import LiveWindow, live_window_builder, tree_texts
from fakes.live_rig import AAA, BBB, LIVE
from fakes.stage3 import stage3_trade
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QPushButton,
    QScrollArea,
    QWidget,
)

from coin_report_trader.core import (
    SCREEN_TITLES,
    AlertCategory,
    AlertView,
    LiveSettings,
    Mode,
    ScreenId,
    SettingsView,
    TradeMethod,
)
from coin_report_trader.ui import current_screen

LOCK_TEXT = "실거래는 고른 코인이 모두 모의 회차 {}회를 채운 뒤에 켤 수 있습니다."
# 메뉴 줄의 차례(판 1.3.0 화면 개편 명세 2절 A). 사용 안내는 도움말 화면 맨 위로 옮겼다.
TITLES = ["현황", "모의매매", "매매(실거래)", "보고서", "기록", "계정", "설정", "도움말"]
TODAY = datetime(2026, 1, 5, tzinfo=UTC).date()


@pytest.fixture
def build(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., LiveWindow]]:
    yield from live_window_builder(tmp_path, qapp, screen=ScreenId.STATUS)


def ctrl(live: LiveWindow, number: int) -> None:
    """단축키 Ctrl+{number}를 누른 것과 같다(창의 `QShortcut`의 `activated`를 낸다)."""
    wanted = QKeySequence(f"Ctrl+{number}").toString()
    for shortcut in live.window.findChildren(QShortcut):
        if shortcut.key().toString() == wanted:
            shortcut.activated.emit()
            QApplication.processEvents()
            live.settle()
            return
    raise AssertionError(f"Ctrl+{number}이 없다")


def menu_titles(live: LiveWindow) -> list[str]:
    """메뉴 줄(`screenMenu`)의 메뉴 글. 판 1.3.0부터 사이드바 대신이다."""
    return [live.find(QPushButton, f"menu_{screen.value}").text() for screen in ScreenId]


def live_item_is_dim(live: LiveWindow) -> bool:
    """메뉴 줄의 "매매(실거래)"가 흐리다(동적 속성 `locked`, 글 색은 `theme.TEXT_DISABLED`)."""
    return bool(live.find(QPushButton, "menu_live").property("locked"))


def lock_lines(live: LiveWindow) -> list[str]:
    """매매(실거래) 화면의 잠금 글과 코인마다 센 수. 잠금이 보이지 않으면 빈 목록."""
    if not live.shown("liveLock"):
        return []
    text = live.label("liveLockText")
    counts = live.label("liveLockCounts")
    assert text is not None
    return [text, *(counts.splitlines() if counts else [])]


# --- J3: 흐림과 잠금 글 ----


@pytest.mark.scenario("J3")
def test_j3_a_short_coin_dims_the_item_but_it_can_be_chosen_and_shows_the_lock(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(rounds=29)
    assert live_item_is_dim(live)  # 흐리다
    ctrl(live, 3)  # 그래도 고를 수 있다
    assert current_screen(live.window) is ScreenId.LIVE
    assert lock_lines(live) == [LOCK_TEXT.format(30), "AAA 29/30회"]  # 잠금 글과 센 수/N
    assert not live.button("liveOn").isEnabled()


@pytest.mark.scenario("J3")
def test_j3_filled_coins_do_not_dim_the_item_and_have_no_lock_text(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(rounds=30)
    assert not live_item_is_dim(live)
    ctrl(live, 3)
    assert current_screen(live.window) is ScreenId.LIVE
    assert lock_lines(live) == []
    assert not live.shown("liveLock")


@pytest.mark.scenario("J3")
def test_j3_a_new_coin_after_filling_dims_the_item_again(build: Callable[..., LiveWindow]) -> None:
    live = build(rounds=30)
    assert not live_item_is_dim(live)
    live.rig.worker.refresh_markets()
    live.settle()
    # 새 코인의 투자 비율을 함께 넣는다(합 100%). 매매 방식은 그대로 둔다
    trade = stage3_trade((AAA, BBB), method=TradeMethod.TREND)
    live.rig.worker.save_settings((AAA, BBB), 30, first_setup=False, trade=trade)
    live.settle()
    assert live_item_is_dim(live)  # 새 코인은 0회라 다시 흐리다
    ctrl(live, 3)
    assert lock_lines(live) == [LOCK_TEXT.format(30), "AAA 30/30회", "BBB 0/30회"]


@pytest.mark.scenario("J3")
def test_j3_a_bigger_n_after_filling_dims_the_item_again(build: Callable[..., LiveWindow]) -> None:
    live = build(rounds=30)
    assert not live_item_is_dim(live)
    ctrl(live, 2)  # 모의매매 화면의 N 고르기
    combo = live.find(QComboBox, "paperRoundsN")
    combo.setCurrentIndex(combo.findData(100))
    combo.activated.emit(combo.currentIndex())
    live.settle()
    assert live_item_is_dim(live)  # N을 바꾸면 0부터 다시 세어 0/100이라 흐리다
    ctrl(live, 3)
    assert lock_lines(live) == [LOCK_TEXT.format(100), "AAA 0/100회"]


@pytest.mark.scenario("J3")
def test_j3_while_live_runs_the_item_is_not_dim_even_with_short_rounds(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(mode=Mode.LIVE, rounds=29)
    assert not live_item_is_dim(live)
    ctrl(live, 3)
    assert lock_lines(live) == []


# --- J6: 설정 화면에서 옮긴 묶음 ----


MOVED_PREFIXES = (
    "settingsMode",
    "settingsLive",
    "settingsUpbit",
    "settingsRounds",
    "liveMode",
    "liveUpbit",
    "liveSet",
    "paperRounds",
)
MOVED_TEXTS = ("업비트 키", "실거래 켜기", "실거래 설정", "전량 매도", "준비할 것")


def names_in(live: LiveWindow, screen: ScreenId) -> list[str]:
    widget = live.find(QWidget, f"screen_{screen.value}")
    return [child.objectName() for child in widget.findChildren(QWidget) if child.objectName()]


@pytest.mark.scenario("J6")
def test_j6_the_settings_screen_has_none_of_the_moved_groups(
    build: Callable[..., LiveWindow],
) -> None:
    live = build()
    live.select(ScreenId.SETTINGS)
    names = names_in(live, ScreenId.SETTINGS)
    assert [name for name in names if name.startswith(MOVED_PREFIXES)] == []
    texts = tree_texts(live.find(QWidget, "screen_settings"))
    for moved in MOVED_TEXTS:
        assert not [text for text in texts if moved in text], moved
    # 공통 값(알림 보관 기간, DB 백업, 시작 앱)만 있다. 매매 값은 모의매매 화면의 설정 묶음이다.
    for kept in ("settingsRetention30", "settingsBackupDays", "settingsSave"):
        assert kept in names, kept
    assert live.shown("settingsBackupDays")
    assert not [name for name in names if name.startswith("paperSet")]


@pytest.mark.scenario("J6")
def test_j6_the_paper_screen_has_the_n_choice_the_counts_and_the_sell_all_record(
    build: Callable[..., LiveWindow],
) -> None:
    live = build()
    live.select(ScreenId.PAPER)
    assert live.shown("paperRoundsN")
    assert live.label("paperRoundsCounts") == "AAA 30/30회"
    assert live.label("paperSellAll") == "모의매매에서 '멈추고 전량 매도': 했음"


@pytest.mark.scenario("J6")
def test_j6_the_live_screen_has_the_key_the_live_settings_the_mode_and_the_checklist(
    build: Callable[..., LiveWindow],
) -> None:
    live = build()
    live.select(ScreenId.LIVE)
    for name in ("liveUpbitKey", "liveSetCard", "liveMode", "liveOn", "liveSetSave"):
        assert live.shown(name), name
    info = live.find(QWidget, "liveUpbitKeyInfo")  # 'ⓘ': 실거래 전에 준비할 것
    assert "출금 권한" in info.toolTip()
    assert "허용 IP 등록" in info.toolTip()


def paper_rows(live: LiveWindow) -> dict[str, str]:
    """모의매매 쪽 설정(`live_` 키가 아닌 것)."""
    rows = dict(live.rig.query("SELECT key, value FROM settings"))
    return {
        key: value
        for key, value in rows.items()
        if not key.startswith(("live_", "fetched_at:"))
    }


@pytest.mark.scenario("J6")
def test_j6_saving_the_live_settings_leaves_the_paper_values_of_the_settings_screen(
    build: Callable[..., LiveWindow],
) -> None:
    live = build()
    before = paper_rows(live)
    live.select(ScreenId.LIVE)
    live.line("liveSetBudget").setText("150,000")
    live.line(f"liveSetCoinRatio_{AAA}").setText("100")
    live.line("liveSetDailyLoss").setText("4,000")
    live.click("liveSetSave")
    assert live.rig.sink.of(SettingsView)[-1].live == LiveSettings(
        budget=150_000, coin_ratios={AAA: 100}, daily_loss_limit=4000  # type: ignore[arg-type]
    )
    assert paper_rows(live) == before  # 설정 화면의 모의 값은 그대로다
    assert dict(live.rig.query("SELECT key, value FROM settings"))["live_budget"] == "150000"
    assert LIVE.budget != 150_000  # 틀의 처음 값과 달라졌다


# --- J7: 화면 이름 목록, 단축키, 숨었다 열기, 알림의 가는 곳 ----


@pytest.mark.scenario("J7")
def test_j7_the_screen_list_and_ctrl_1_to_8(build: Callable[..., LiveWindow]) -> None:
    live = build()
    assert menu_titles(live) == TITLES
    assert list(SCREEN_TITLES.values()) == TITLES
    for number, screen in enumerate(ScreenId, start=1):
        ctrl(live, number)
        assert current_screen(live.window) is screen, number
    ctrl(live, 2)
    assert current_screen(live.window) is ScreenId.PAPER  # Ctrl+2 모의매매
    ctrl(live, 3)
    assert current_screen(live.window) is ScreenId.LIVE  # Ctrl+3 매매(실거래)
    ctrl(live, 6)
    assert current_screen(live.window) is ScreenId.ACCOUNT  # Ctrl+6 계정


@pytest.mark.scenario("J7")
@pytest.mark.parametrize("screen", [ScreenId.PAPER, ScreenId.LIVE], ids=["paper", "live"])
def test_j7_hiding_to_the_tray_and_opening_shows_the_screen_seen_before(
    build: Callable[..., LiveWindow], screen: ScreenId
) -> None:
    live = build()
    live.select(screen)
    live.window.hide()  # 트레이로 숨는다
    QApplication.processEvents()
    live.settle()
    live.window.show()
    QApplication.processEvents()
    live.settle()
    assert current_screen(live.window) is screen  # 숨기 전에 보던 화면이다


def go(live: LiveWindow, alert: AlertView) -> None:
    live.window._go_alert(alert)
    QApplication.processEvents()
    live.settle()


def key_group_is_in_view(live: LiveWindow) -> bool:
    key = live.find(QWidget, "liveUpbitKey")
    scroll = live.find(QScrollArea, "screenScroll_live")
    top = key.mapTo(scroll.viewport(), key.rect().topLeft()).y()
    return bool(scroll.isAncestorOf(key) and 0 <= top < scroll.viewport().height())


@pytest.mark.scenario("J7")
def test_j7_a32_goes_to_the_key_group_of_the_live_screen(build: Callable[..., LiveWindow]) -> None:
    live = build(key_created=TODAY - timedelta(days=340))
    (a32,) = [alert for alert in live.rig.alerts() if alert.code == "A-32"]
    assert current_screen(live.window) is ScreenId.STATUS
    go(live, a32)
    assert current_screen(live.window) is ScreenId.LIVE
    assert key_group_is_in_view(live)


@pytest.mark.scenario("J7")
def test_j7_the_no_key_button_goes_to_the_key_group_of_the_live_screen(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(key=False)
    ctrl(live, 6)
    assert current_screen(live.window) is ScreenId.ACCOUNT
    live.click("accountGoKey")
    assert current_screen(live.window) is ScreenId.LIVE
    assert key_group_is_in_view(live)


@pytest.mark.scenario("J7")
def test_j7_an_a15_about_the_common_settings_goes_to_the_settings_screen(
    build: Callable[..., LiveWindow],
) -> None:
    live = build()
    a15 = AlertView(
        1,
        datetime(2026, 1, 5, 3, tzinfo=UTC),
        Mode.PAPER,
        AlertCategory.OTHER,
        "A-15",
        None,
        "글",
        seen=True,
    )
    go(live, a15)
    assert current_screen(live.window) is ScreenId.SETTINGS  # 설정 화면의 걸린 칸
