"""판 1.3.0의 타일과 타일 격자(화면 개편 명세 2절 B, 3.2 S2. 화면 설계서 20.2).

- `Tile`: 둥근 모서리 16px, 얇은 테두리, 안쪽 여백 14×16px의 칸. 안의 차례는 작은 이름(12px),
  큰 값(26px. 화면의 핵심 하나는 38px), 보조 글(12px)이다.
- `DefinitionList`: 위에 구분선이 있는 두 칸(이름–값) 목록.
- `TileGrid`: 기본 세 칸 격자. 격자 너비가 `THREE_COLUMN_MIN_WIDTH`보다 좁으면 두 칸으로 다시
  놓는다. 타일은 1칸·2칸·3칸 너비이고, 넣은 차례가 늘 그대로다.

색(바탕, 테두리, 글 색)은 여기에 적지 않는다. 타일과 라벨에 동적 속성(`TILE_PROPERTY`, 역할)을
붙여 두고, 색은 `theme.py`의 스타일시트가 입힌다(판 1.3.0의 새 틀에서 연결한다).
"""

from typing import Final

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QFrame, QGridLayout, QLabel, QVBoxLayout, QWidget

# --- 크기(화면 설계서 20.2). 단위는 px ---
TILE_RADIUS: Final = 16
TILE_PADDING_V: Final = 14
"""타일 안쪽 위·아래 여백."""
TILE_PADDING_H: Final = 16
"""타일 안쪽 왼쪽·오른쪽 여백."""
TILE_GAP: Final = 10
"""타일 사이 간격(가로, 세로)."""
TILE_INNER_GAP: Final = 4
"""타일 안의 이름·값·보조 글 사이 간격."""
FONT_TILE_NAME: Final = 12
FONT_TILE_VALUE: Final = 26
FONT_TILE_KEY: Final = 38
"""화면의 핵심 값 하나(예: 현황의 평가 자산)."""
FONT_TILE_NOTE: Final = 12
FONT_DEFINITION: Final = 14
"""정의 목록의 이름과 값."""
DEFINITION_ROW_GAP: Final = 6

THREE_COLUMN_MIN_WIDTH: Final = 1120
"""격자 너비가 이 값 이상이면 세 칸, 미만이면 두 칸이다(화면 설계서 20.2).

창 바깥 여백(왼쪽·오른쪽 24px)을 더하면 창 너비 약 1168px이다. 세 칸일 때 한 칸은 366px
이상이라 26px 큰 값도 한 칸 타일에 넉넉히 든다. 창의 최소 크기 1024 × 720에서는 두 칸이다.
"""
MAX_COLUMNS: Final = 3

# --- 동적 속성(스타일시트가 읽는다) ---
TILE_PROPERTY: Final = "tile"
"""타일 틀이면 참. 스타일시트가 바탕·테두리·모서리를 입힌다."""
TILE_ROLE_PROPERTY: Final = "tileRole"
ROLE_NAME: Final = "name"
ROLE_VALUE: Final = "value"
ROLE_KEY: Final = "key"
ROLE_NOTE: Final = "note"
DEFINITION_PROPERTY: Final = "definitionList"
"""정의 목록이면 참. 스타일시트가 위 구분선을 입힌다."""


def _label(text: str, name: str, role: str, size: int, *, bold: bool = False) -> QLabel:
    label = QLabel(text)
    if name:
        label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setProperty(TILE_ROLE_PROPERTY, role)
    weight = "bold" if bold else "normal"
    # 앱 스타일시트의 글 크기(14px)보다 앞서도록 라벨 자신의 시트에 크기만 둔다(색은 두지 않는다).
    label.setStyleSheet(f"font-size: {size}px; font-weight: {weight};")
    return label


class Tile(QFrame):
    """타일 하나. `name`은 작은 이름 글, `span`은 격자에서 차지하는 칸 수(1~3)다.

    값과 보조 글은 처음에 비어 있고 숨겨 두었다가 `set_value`, `set_note`로 채우면 보인다.
    그 밖의 내용(정의 목록, 표, 단추)은 `body`에 더한다.
    """

    def __init__(self, name: str, object_name: str = "", *, span: int = 1, key: bool = False):
        super().__init__()
        if not 1 <= span <= MAX_COLUMNS:
            raise ValueError(f"타일 너비는 1~{MAX_COLUMNS}칸이다: {span}")
        if object_name:
            self.setObjectName(object_name)
        self.span = span
        self.setProperty(TILE_PROPERTY, True)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(TILE_PADDING_H, TILE_PADDING_V, TILE_PADDING_H, TILE_PADDING_V)
        self.body.setSpacing(TILE_INNER_GAP)
        prefix = object_name or "tile"
        self.name_label = _label(name, f"{prefix}Name", ROLE_NAME, FONT_TILE_NAME)
        self.name_label.setWordWrap(True)
        role, size = (ROLE_KEY, FONT_TILE_KEY) if key else (ROLE_VALUE, FONT_TILE_VALUE)
        self.value_label = _label("", f"{prefix}Value", role, size, bold=True)
        self.note_label = _label("", f"{prefix}Note", ROLE_NOTE, FONT_TILE_NOTE)
        self.note_label.setWordWrap(True)
        self.value_label.hide()
        self.note_label.hide()
        for label in (self.name_label, self.value_label, self.note_label):
            self.body.addWidget(label)

    def set_value(self, text: str) -> None:
        self.value_label.setText(text)
        self.value_label.setVisible(bool(text))

    def set_note(self, text: str) -> None:
        self.note_label.setText(text)
        self.note_label.setVisible(bool(text))


class DefinitionList(QFrame):
    """위에 구분선이 있는 두 칸 목록. 왼쪽은 이름, 오른쪽은 오른쪽에 맞춘 값이다."""

    def __init__(self, object_name: str = "") -> None:
        super().__init__()
        if object_name:
            self.setObjectName(object_name)
        self.setProperty(DEFINITION_PROPERTY, True)
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, DEFINITION_ROW_GAP, 0, 0)
        self._grid.setHorizontalSpacing(TILE_PADDING_H)
        self._grid.setVerticalSpacing(DEFINITION_ROW_GAP)
        self._grid.setColumnStretch(1, 1)
        self._rows = 0

    def add_row(self, name: str, value: str, object_name: str) -> QLabel:
        """한 줄을 더하고 값 라벨(`object_name`)을 돌려준다. 이름 라벨은 `{object_name}Name`이다."""
        caption = _label(name, f"{object_name}Name", ROLE_NAME, FONT_DEFINITION)
        shown = _label(value, object_name, ROLE_VALUE, FONT_DEFINITION)
        shown.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        shown.setWordWrap(True)
        self._grid.addWidget(caption, self._rows, 0)
        self._grid.addWidget(shown, self._rows, 1)
        self._rows += 1
        return shown

    def row_count(self) -> int:
        return self._rows


def columns_for(width: int) -> int:
    """격자 너비에 맞는 칸 수(세 칸 또는 두 칸)."""
    return MAX_COLUMNS if width >= THREE_COLUMN_MIN_WIDTH else 2


def place(spans: list[int], columns: int) -> list[tuple[int, int, int]]:
    """타일 너비들을 차례대로 놓은 자리(줄, 칸, 너비). 줄에 남은 칸이 모자라면 다음 줄로 내린다.

    칸 수보다 넓은 타일은 그 줄 전체 너비가 된다(두 칸 격자의 3칸 타일).
    """
    spots: list[tuple[int, int, int]] = []
    row = column = 0
    for span in spans:
        width = min(span, columns)
        if column + width > columns:
            row, column = row + 1, 0
        spots.append((row, column, width))
        column += width
        if column >= columns:
            row, column = row + 1, 0
    return spots


class TileGrid(QWidget):
    """타일을 넣은 차례대로 세 칸(넓을 때)이나 두 칸(좁을 때) 격자에 놓는다."""

    def __init__(self, object_name: str = "") -> None:
        super().__init__()
        if object_name:
            self.setObjectName(object_name)
        self._tiles: list[Tile] = []
        self._columns = 0
        self._grid = QGridLayout(self)
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setSpacing(TILE_GAP)
        self._grid.setAlignment(Qt.AlignmentFlag.AlignTop)

    def add_tile(self, tile: Tile) -> Tile:
        self._tiles.append(tile)
        self._place(self._columns or columns_for(self.width()), force=True)
        return tile

    def tiles(self) -> list[Tile]:
        return list(self._tiles)

    def columns(self) -> int:
        return self._columns or columns_for(self.width())

    def positions(self) -> list[tuple[int, int, int]]:
        """타일마다 지금 놓인 자리(줄, 칸, 너비). 넣은 차례다."""
        spots = []
        for tile in self._tiles:
            index = self._grid.indexOf(tile)
            row, column, _rows, width = self._grid.getItemPosition(index)
            spots.append((row, column, width))
        return spots

    def minimumSizeHint(self) -> QSize:
        # 두 칸 격자에서 모든 타일이 들어갈 너비(한 칸 너비 × 2 + 간격). 두 칸 이상 타일은
        # 두 칸(과 그 사이 간격)에 나눠 든다.
        column = 0
        for tile in self._tiles:
            span = min(tile.span, 2)
            need = tile.minimumSizeHint().width() - TILE_GAP * (span - 1)
            column = max(column, -(-need // span))
        return QSize(column * 2 + TILE_GAP, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place(columns_for(event.size().width()))

    def _place(self, columns: int, *, force: bool = False) -> None:
        if columns == self._columns and not force:
            return
        self._columns = columns
        while self._grid.count():
            self._grid.takeAt(0)
        for column in range(MAX_COLUMNS):
            self._grid.setColumnStretch(column, 1 if column < columns else 0)
            self._grid.setColumnMinimumWidth(column, 0)
        spans = [tile.span for tile in self._tiles]
        for tile, (row, column, width) in zip(self._tiles, place(spans, columns), strict=True):
            self._grid.addWidget(tile, row, column, 1, width)
