"""처음 설정 S1 코인 표의 최소 높이: 머리줄 글꼴과 테두리, 가로 스크롤 막대가 어떻든 8줄이 다 보인다
(처음 설정 명세 3.3, 6절 G14)."""

from decimal import Decimal

import pytest
from PySide6.QtWidgets import QApplication, QTableWidget
from pytestqt.qtbot import QtBot

from coin_report_trader.core import CoinQuote, CoinQuoteListView, Market
from coin_report_trader.ui import theme
from coin_report_trader.ui.setup_coin_step import TABLE_MIN_ROWS, CoinStep
from coin_report_trader.ui.state import PickerKind, PickerMode

MARKETS = tuple(Market(f"KRW-C{n:02d}", f"가짜{n}", caution=False) for n in range(12))
NEEDED = theme.TABLE_ROW_HEIGHT * TABLE_MIN_ROWS


def _step(qtbot: QtBot, prefix: str = "firstSetup") -> tuple[CoinStep, QTableWidget]:
    step = CoinStep(prefix=prefix)
    qtbot.addWidget(step)
    step.set_markets(MARKETS)
    step.set_quotes(
        CoinQuoteListView(
            quotes=tuple(
                CoinQuote(m.market, Decimal(100), Decimal("0.01"), Decimal(10**9)) for m in MARKETS
            )
        )
    )
    step.show_mode(PickerMode(PickerKind.READY))
    step.show()
    table = step.findChild(QTableWidget, f"{step.area}CoinTable")
    assert table is not None
    return step, table


def _expected_minimum(table: QTableWidget) -> int:
    return (
        table.horizontalHeader().sizeHint().height()
        + NEEDED
        + table.frameWidth() * 2
        + table.horizontalScrollBar().sizeHint().height()
    )


def _at_minimum(table: QTableWidget, width: int = 700) -> int:
    """표를 가장 작은 높이로 두었을 때 화면부(viewport)의 높이."""
    table.setFixedSize(width, table.minimumHeight())
    QApplication.processEvents()
    return table.viewport().height()


@pytest.mark.parametrize("prefix", ["firstSetup", "settings"])
def test_the_minimum_table_shows_eight_rows(qtbot: QtBot, prefix: str) -> None:
    _, table = _step(qtbot, prefix)
    assert _at_minimum(table) >= NEEDED


def test_a_taller_header_still_shows_eight_rows(qtbot: QtBot) -> None:
    step, table = _step(qtbot)
    header = table.horizontalHeader()
    before = table.minimumHeight()
    header.setStyleSheet("QHeaderView::section { padding: 24px 0; }")  # 머리줄을 키운다
    QApplication.processEvents()
    assert header.sizeHint().height() > theme.ROW_HEIGHT + 10
    assert table.minimumHeight() > before
    assert table.minimumHeight() == _expected_minimum(table)  # 여유로 통과하지 못하게 정확히 비교
    assert _at_minimum(table) >= NEEDED
    assert step.isVisible()


def test_a_style_change_of_the_header_refits_the_minimum(qtbot: QtBot) -> None:
    _, table = _step(qtbot)
    before = table.minimumHeight()
    table.horizontalHeader().setStyleSheet("QHeaderView::section { min-height: 90px; }")
    QApplication.processEvents()
    assert table.horizontalHeader().sizeHint().height() >= 90
    assert table.minimumHeight() > before
    assert table.minimumHeight() == _expected_minimum(table)
    assert _at_minimum(table) >= NEEDED


def test_the_minimum_is_fitted_again_when_the_step_is_shown(qtbot: QtBot) -> None:
    step = CoinStep()
    qtbot.addWidget(step)
    table = step.findChild(QTableWidget, f"{step.area}CoinTable")
    assert table is not None
    table.setMinimumHeight(0)  # 보이기 전에 잰 값이 어긋났다고 본다
    step.show()
    assert table.minimumHeight() == _expected_minimum(table)


def test_the_minimum_counts_the_frame_and_the_horizontal_scrollbar(qtbot: QtBot) -> None:
    _, table = _step(qtbot)
    table.setFrameShape(QTableWidget.Shape.Box)
    table.setLineWidth(3)
    table.setStyleSheet("")
    QApplication.processEvents()
    table.horizontalScrollBar().setRange(0, 500)  # 칸이 넓어 막대가 생기는 모습
    assert _at_minimum(table, width=200) >= NEEDED


def test_the_minimum_is_exact_with_a_thick_frame(qtbot: QtBot) -> None:
    _, table = _step(qtbot)
    table.setFrameShape(QTableWidget.Shape.Box)
    table.setLineWidth(4)
    table.setStyleSheet("")  # `border: 0`을 걷어 테두리가 서게 한다
    QApplication.processEvents()
    assert table.frameWidth() >= 4
    assert table.minimumHeight() == _expected_minimum(table)
    assert _at_minimum(table) >= NEEDED
