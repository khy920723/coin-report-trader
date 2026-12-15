"""부모 없는 빈 창이 따로 뜨지 않는다.

보이는 채로 부모를 뗀 위젯이나 부모 없이 `show()`한 위젯은 제목이 앱 이름인 빈 창으로 잠깐
떴다 닫힌다. 알림 목록처럼 자주 다시 그리는 화면에서 수백 개가 번쩍였다. 만들어지는 때를
잡도록 앱 전체에 이벤트 필터를 걸어, 부모 없는 위젯이 보이면 실패시킨다.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QLabel,
    QMainWindow,
    QMenu,
        QPushButton,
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
    UiContext,
)
from coin_report_trader.ui import create_main_window, select_screen

CREATED = datetime(2026, 1, 2, 1, 30, tzinfo=UTC)


class _StrayFinder(QObject):
    """부모 없이 보이는 위젯 가운데 창으로 만든 것이 아닌 것을 모은다."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[str] = []

    def eventFilter(self, watched, event) -> bool:
        if (
            event.type() == QEvent.Type.Show
            and isinstance(watched, QWidget)
            and watched.parent() is None
            and not isinstance(watched, QMainWindow | QDialog | QMenu)
        ):
            self.found.append(f"{type(watched).__name__}:{watched.objectName()}")
        return False


@pytest.fixture
def finder(qapp: QApplication):
    found = _StrayFinder()
    qapp.installEventFilter(found)
    yield found
    qapp.removeEventFilter(found)


@pytest.fixture
def window(qapp: QApplication):
    """메인 창을 만들고, 시험이 끝나면 지워서 다른 시험의 창 세기를 어지럽히지 않는다."""
    made = create_main_window(UiContext("0.0.1", "X", None))
    made.show()
    yield made
    made.close()
    made.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.fixture
def already_open(qapp: QApplication) -> set[int]:
    """시험 앞서 다른 시험이 남긴 보이는 창은 세지 않는다."""
    return {id(w) for w in QApplication.topLevelWidgets() if w.isVisible()}


def _alert(alert_id: int, category: AlertCategory, **changes) -> AlertView:
    values = {
        "id": alert_id,
        "created_at": CREATED,
        "mode": Mode.PAPER,
        "category": category,
        "code": "A-1",
        "coin": None,
        "text": f"글 {alert_id}",
        "seen": False,
    }
    values.update(changes)
    return AlertView(**values)


def _view(count: int, category: AlertCategory = AlertCategory.ERROR) -> AlertsView:
    alerts = [
        _alert(
            i,
            category,
            detail=AlertDetail("봉 받기", "KRW-AAA", "끊김", "연결이 끊어졌다", "다시 받습니다."),
        )
        for i in range(1, count + 1)
    ]
    return AlertsView(alerts, {category: count}, LoadState.READY)


def _open_tab(window: QWidget, category: AlertCategory) -> None:
    tab = window.findChild(QPushButton, f"alertTab_{category.value}")
    assert tab is not None
    tab.click()


def _rows(window: QWidget) -> list[QWidget]:
    return [w for w in window.findChildren(QWidget) if w.objectName().startswith("alertRow_")]


def _new_visible_windows(window: QWidget, already_open: set[int]) -> list[str]:
    return [
        f"{type(w).__name__}:{w.objectName()}"
        for w in QApplication.topLevelWidgets()
        if w.isVisible() and w is not window and id(w) not in already_open
    ]


def test_refreshing_a_long_alert_list_opens_no_window(qapp, finder, window, already_open):
    window.apply(SettingsView(("KRW-AAA",), 30, True))
    qapp.processEvents()
    select_screen(window, ScreenId.STATUS)
    window.apply(_view(37))
    _open_tab(window, AlertCategory.ERROR)
    qapp.processEvents()
    assert len(_rows(window)) == 37  # 목록이 정말 보이는 채로 다시 그려진다.
    assert all(row.isVisible() for row in _rows(window))

    for _ in range(3):
        window.apply(_view(37))
        qapp.processEvents()
    for label in window.findChildren(QLabel):
        if label.objectName().startswith("alertLine_"):
            QTest.mouseClick(label, Qt.MouseButton.LeftButton)  # 펼치고
    qapp.processEvents()
    window.apply(_view(37))  # 펼친 채로 다시 그린다.
    qapp.processEvents()
    _open_tab(window, AlertCategory.TRADE)  # 다른 탭의 목록으로 바뀐다.
    window.apply(_view(5, AlertCategory.TRADE))
    qapp.processEvents()
    assert len(_rows(window)) == 5

    assert finder.found == []
    assert _new_visible_windows(window, already_open) == []


def test_switching_screens_after_updates_opens_no_window(qapp, finder, window, already_open):
    window.apply(SettingsView(("KRW-AAA", "KRW-BBB"), 30, True))
    window.apply(_view(12))
    _open_tab(window, AlertCategory.ERROR)
    for screen in ScreenId:
        select_screen(window, screen)
        qapp.processEvents()
    window.apply(SettingsView(("KRW-BBB",), 30, True))  # 코인이 줄어 카드가 사라진다.
    qapp.processEvents()

    assert finder.found == []
    assert _new_visible_windows(window, already_open) == []

