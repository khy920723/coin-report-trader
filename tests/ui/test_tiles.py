"""판 1.3.0의 타일과 타일 격자(화면 개편 명세 3.2 S2, 화면 설계서 20.2).

값은 모두 시험이 만든 값이다. 격자를 실제로 띄워(`show`) 크기가 정해진 뒤의 위젯을 잰다.
"""

import itertools
import re
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from coin_report_trader.ui import theme, tiles
from coin_report_trader.ui.tiles import DefinitionList, Tile, TileGrid, columns_for, place

MIN_W, MIN_H = theme.MIN_WINDOW
SCREEN_PAD = theme.SCREEN_PADDING
TILE_GAP = tiles.TILE_GAP


def _px(label: QLabel) -> int:
    found = re.search(r"font-size: (\d+)px", label.styleSheet())
    assert found is not None, label.objectName()
    return int(found.group(1))


# --- 타일 틀 ---


def test_tile_sizes_are_the_design_values():
    assert (tiles.TILE_RADIUS, tiles.TILE_PADDING_V, tiles.TILE_PADDING_H, tiles.TILE_GAP) == (
        16,
        14,
        16,
        10,
    )
    assert (
        tiles.FONT_TILE_NAME,
        tiles.FONT_TILE_VALUE,
        tiles.FONT_TILE_KEY,
        tiles.FONT_TILE_NOTE,
    ) == (12, 26, 38, 12)


def test_a_tile_has_the_name_value_and_note_in_order(qapp):
    tile = Tile("평가 자산", "assetTile", span=2)
    tile.set_value("1,234,567원")
    tile.set_note("오늘 +1.25%")
    margins = tile.body.contentsMargins()
    assert (margins.left(), margins.top(), margins.right(), margins.bottom()) == (16, 14, 16, 14)
    assert tile.property(tiles.TILE_PROPERTY) is True
    assert tile.span == 2
    order = [tile.body.itemAt(i).widget() for i in range(tile.body.count())]
    assert order == [tile.name_label, tile.value_label, tile.note_label]
    assert tile.name_label.objectName() == "assetTileName"
    assert tile.value_label.objectName() == "assetTileValue"
    assert tile.note_label.objectName() == "assetTileNote"
    assert (_px(tile.name_label), _px(tile.value_label), _px(tile.note_label)) == (12, 26, 12)
    assert tile.value_label.property(tiles.TILE_ROLE_PROPERTY) == tiles.ROLE_VALUE
    assert tile.value_label.text() == "1,234,567원"
    assert tile.note_label.text() == "오늘 +1.25%"


def test_the_key_tile_uses_the_38px_value(qapp):
    tile = Tile("평가 자산", "keyTile", key=True)
    assert _px(tile.value_label) == 38
    assert tile.value_label.property(tiles.TILE_ROLE_PROPERTY) == tiles.ROLE_KEY


def test_an_empty_value_and_note_are_hidden(qapp):
    host = QWidget()
    layout = QVBoxLayout(host)
    tile = Tile("오늘 손익", "todayTile")
    layout.addWidget(tile)
    host.show()
    QApplication.processEvents()
    try:
        assert tile.name_label.isVisible()
        assert not tile.value_label.isVisible()
        assert not tile.note_label.isVisible()
        tile.set_value("+1,000원")
        assert tile.value_label.isVisible()
        tile.set_value("")
        assert not tile.value_label.isVisible()
    finally:
        host.close()
        host.deleteLater()


@pytest.mark.parametrize("span", [0, 4])
def test_a_tile_is_one_to_three_columns_wide(qapp, span):
    with pytest.raises(ValueError, match="1~3"):
        Tile("x", span=span)


def test_the_definition_list_has_two_columns_with_right_aligned_values(qapp):
    rows = DefinitionList("accountList")
    value = rows.add_row("보유", "0.0041765", "accountHolding")
    rows.add_row("평균 매수가", "98,120,000원", "accountAverage")
    assert rows.row_count() == 2
    assert rows.property(tiles.DEFINITION_PROPERTY) is True
    assert value.objectName() == "accountHolding"
    assert rows.findChild(QLabel, "accountHoldingName").text() == "보유"
    assert value.alignment() & Qt.AlignmentFlag.AlignRight
    grid = rows.layout()
    assert grid.itemAtPosition(0, 0).widget().text() == "보유"
    assert grid.itemAtPosition(1, 1).widget().text() == "98,120,000원"


def test_no_color_value_is_written_in_the_tile_module():
    text = Path(tiles.__file__).read_text(encoding="utf-8")
    assert not re.search(r"#[0-9A-Fa-f]{6}\b", text)
    assert "color" not in text.lower()


# --- 놓는 차례(순수 함수) ---


def test_the_column_count_switches_at_the_threshold():
    assert tiles.THREE_COLUMN_MIN_WIDTH == 1120
    assert columns_for(1120) == 3
    assert columns_for(1119) == 2
    assert columns_for(MIN_W - 2 * SCREEN_PAD) == 2  # 최소 창은 두 칸
    assert columns_for(1920 - 2 * SCREEN_PAD) == 3


def test_tiles_are_placed_in_order_and_wrap_when_the_row_is_full():
    spans = [2, 1, 2, 1, 3, 1]
    assert place(spans, 3) == [(0, 0, 2), (0, 2, 1), (1, 0, 2), (1, 2, 1), (2, 0, 3), (3, 0, 1)]
    assert place(spans, 2) == [(0, 0, 2), (1, 0, 1), (2, 0, 2), (3, 0, 1), (4, 0, 2), (5, 0, 1)]
    assert place([1, 1, 1, 1], 3) == [(0, 0, 1), (0, 1, 1), (0, 2, 1), (1, 0, 1)]
    assert place([1, 1, 1, 1], 2) == [(0, 0, 1), (0, 1, 1), (1, 0, 1), (1, 1, 1)]
    assert place([1, 2], 2) == [(0, 0, 1), (1, 0, 2)]  # 남은 한 칸에 두 칸 타일은 다음 줄
    assert place([], 3) == []


# --- 띄운 격자 ---

SPANS = [2, 1, 1, 2, 3, 1, 2]


def _grid_window(width: int, height: int = MIN_H):
    host = QWidget()
    layout = QVBoxLayout(host)
    layout.setContentsMargins(SCREEN_PAD, SCREEN_PAD, SCREEN_PAD, SCREEN_PAD)
    grid = TileGrid("testGrid")
    for index, span in enumerate(SPANS):
        tile = grid.add_tile(Tile(f"타일 {index}", f"tile{index}", span=span, key=index == 0))
        tile.set_value("123,456,789원")
        tile.set_note("보조 글이에요")
    layout.addWidget(grid)
    layout.addStretch(1)
    host.resize(width, height)
    host.show()
    QApplication.processEvents()
    return host, grid


def _close(host: QWidget) -> None:
    host.close()
    host.deleteLater()


def test_resizing_across_the_threshold_switches_three_and_two_columns_keeping_the_order(qapp):
    wide = tiles.THREE_COLUMN_MIN_WIDTH + 2 * SCREEN_PAD + 40
    narrow = tiles.THREE_COLUMN_MIN_WIDTH + 2 * SCREEN_PAD - 40
    host, grid = _grid_window(wide)
    try:
        order = [t.objectName() for t in grid.tiles()]
        assert grid.columns() == 3
        assert grid.positions() == place(SPANS, 3)
        host.resize(narrow, MIN_H)
        QApplication.processEvents()
        assert grid.columns() == 2
        assert grid.positions() == place(SPANS, 2)
        assert [t.objectName() for t in grid.tiles()] == order
        host.resize(wide, MIN_H)
        QApplication.processEvents()
        assert grid.columns() == 3
        assert grid.positions() == place(SPANS, 3)
        assert [t.objectName() for t in grid.tiles()] == order
    finally:
        _close(host)


def _reading_order(grid: TileGrid) -> list[str]:
    tiles_ = grid.tiles()
    return [t.objectName() for t in sorted(tiles_, key=lambda t: (t.y(), t.x()))]


@pytest.mark.parametrize("width", [MIN_W, 1400])
def test_tiles_appear_in_the_order_they_were_added(qapp, width):
    host, grid = _grid_window(width)
    try:
        assert _reading_order(grid) == [f"tile{i}" for i in range(len(SPANS))]
    finally:
        _close(host)


@pytest.mark.parametrize("width", [MIN_W, 1400, 1920])
def test_nothing_is_cut_off_at_the_window_size(qapp, width):
    host, grid = _grid_window(width, 2000)
    try:
        area = QRect(0, 0, grid.width(), grid.height())
        columns = grid.columns()
        one = (grid.width() - TILE_GAP * (columns - 1)) / columns
        for tile, (_row, _column, span) in zip(grid.tiles(), grid.positions(), strict=True):
            rect = tile.geometry()
            assert area.contains(rect), tile.objectName()
            assert rect.width() >= tile.minimumSizeHint().width(), tile.objectName()
            assert rect.width() == pytest.approx(one * span + TILE_GAP * (span - 1), abs=2)
            for label in (tile.name_label, tile.value_label, tile.note_label):
                need = label.fontMetrics().horizontalAdvance(label.text())
                assert label.width() >= need, (tile.objectName(), label.objectName())
        tops = sorted({t.geometry().top() for t in grid.tiles()})
        bottoms = {t.geometry().top(): t.geometry().bottom() for t in grid.tiles()}
        for upper, lower in itertools.pairwise(tops):
            assert bottoms[upper] < lower  # 줄끼리 겹치지 않는다
    finally:
        _close(host)


def test_the_minimum_window_is_two_columns_and_the_tiles_fit(qapp):
    host, grid = _grid_window(MIN_W, MIN_H)
    try:
        assert grid.columns() == 2
        assert grid.width() == MIN_W - 2 * SCREEN_PAD
        assert grid.minimumSizeHint().width() <= grid.width()
    finally:
        _close(host)
