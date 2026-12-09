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


def _at_minimum(table: QTableWidget, width: int = 700) -> int:
    """표를 가장 작은 높이로 두었을 때 화면부(viewport)의 높이."""
    table.setFixedSize(width, table.minimumHeight())
    QApplication.processEvents()
    return table.viewport().height()


@pytest.mark.parametrize("prefix", ["firstSetup", "settings"])
def test_the_minimum_table_shows_eight_rows(qtbot: QtBot, prefix: str) -> None:
    _, table = _step(qtbot, prefix)
    assert _at_minimum(table) >= NEEDED


def test_a_taller_header_font_still_shows_eight_rows(qtbot: QtBot) -> None:
    step, table = _step(qtbot)
    header = table.horizontalHeader()
    font = header.font()
    font.setPointSize(font.pointSize() + 12)
    header.setFont(font)
    QApplication.processEvents()
    assert header.sizeHint().height() > theme.ROW_HEIGHT
    assert table.minimumHeight() >= header.sizeHint().height() + NEEDED
    assert _at_minimum(table) >= NEEDED
    assert step.isVisible()


def test_the_minimum_counts_the_frame_and_the_horizontal_scrollbar(qtbot: QtBot) -> None:
    _, table = _step(qtbot)
    table.setFrameShape(QTableWidget.Shape.Box)
    table.setLineWidth(3)
    QApplication.processEvents()
    table.horizontalScrollBar().setRange(0, 500)  # 칸이 넓어 막대가 생기는 모습
    assert _at_minimum(table, width=200) >= NEEDED
