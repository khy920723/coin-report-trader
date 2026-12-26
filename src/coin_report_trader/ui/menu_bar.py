"""판 1.3.0의 메뉴 줄(화면 개편 명세 2절 A, 3.2 S1. 화면 설계서 20.1).

창 위쪽 둘째 줄이다. 세 묶음(운영 / 살펴보기 / 관리)마다 작은 회색 제목이 있고, 묶음 사이에 세로
구분선이 있다. 메뉴는 여덟이고 고른 메뉴는 채운 알약 모양이다. 이 모듈은 동작을 부르지 않고
신호만 낸다(창이 화면을 바꾼다).

객체 이름: 줄 `screenMenu`, 메뉴 단추 `menu_<ScreenId 값>`(예: `menu_status`), 묶음 제목
`menuGroup_<0~2>`, 구분선 `menuDivider_<0~1>`. 고른 메뉴는 `isChecked()`가 참이다.
`menu_locked`인 매매(실거래)는 동적 속성 `locked`가 참이고 흐린 글 색이며, 그래도 고를 수 있다.
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from coin_report_trader.core import SCREEN_TITLES, ScreenId
from coin_report_trader.ui import theme
from coin_report_trader.ui.texts import MENU_GROUPS

MENU_NAME = "screenMenu"
ITEM_PREFIX = "menu_"
GROUP_PREFIX = "menuGroup_"
DIVIDER_PREFIX = "menuDivider_"
MENU_PROPERTY = "menuItem"
LOCKED_PROPERTY = "locked"


def menu_item_name(screen_id: ScreenId) -> str:
    return ITEM_PREFIX + screen_id.value


def menu_style() -> str:
    """메뉴 줄의 꼴. 색은 `theme`의 토큰이다(판 1.3.0의 두 벌은 앱 모드 연결 때 바꾼다)."""
    return f"""
QPushButton[{MENU_PROPERTY}="true"] {{
    background: transparent; color: {theme.TEXT_SUB}; border: 2px solid transparent;
    border-radius: {theme.TAG_RADIUS + 4}px; padding: 0 {theme.FIELD_GAP}px;
    min-width: 0px;
}}
QPushButton[{MENU_PROPERTY}="true"]:checked {{
    background: {theme.LEGACY.accent}; color: {theme.LEGACY.accent_on}; font-weight: bold;
}}
QPushButton[{MENU_PROPERTY}="true"][{LOCKED_PROPERTY}="true"] {{ color: {theme.TEXT_DISABLED}; }}
QPushButton[{MENU_PROPERTY}="true"]:focus {{ border: 2px solid {theme.FOCUS}; }}
QLabel[menuGroup="true"] {{
    color: {theme.TEXT_SUB}; font-size: {theme.FONT_SUB}px;
}}
QFrame[menuDivider="true"] {{ color: {theme.DIVIDER}; }}
"""


class MenuBar(QWidget):
    """메뉴 여덟을 세 묶음으로 둔 줄. 사용자가 누르면 `chosen(ScreenId)`를 낸다."""

    chosen = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName(MENU_NAME)
        self.setStyleSheet(menu_style())
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(theme.FIELD_GAP)
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self._buttons: dict[ScreenId, QPushButton] = {}
        for index, (title, values) in enumerate(MENU_GROUPS):
            if index:
                divider = QFrame()
                divider.setObjectName(f"{DIVIDER_PREFIX}{index - 1}")
                divider.setProperty("menuDivider", True)
                divider.setFrameShape(QFrame.Shape.VLine)
                row.addWidget(divider)
            caption = QLabel(title)
            caption.setObjectName(f"{GROUP_PREFIX}{index}")
            caption.setProperty("menuGroup", True)
            caption.setTextFormat(Qt.TextFormat.PlainText)
            row.addWidget(caption)
            for value in values:
                screen_id = ScreenId(value)
                button = QPushButton(SCREEN_TITLES[screen_id])
                button.setObjectName(menu_item_name(screen_id))
                button.setProperty(MENU_PROPERTY, True)
                button.setCheckable(True)
                button.setMinimumHeight(theme.BUTTON_HEIGHT)
                button.clicked.connect(lambda _checked=False, sid=screen_id: self.chosen.emit(sid))
                self._group.addButton(button)
                self._buttons[screen_id] = button
                row.addWidget(button)
        row.addStretch(1)
        if list(self._buttons) != sorted(self._buttons, key=list(ScreenId).index):
            raise AssertionError("메뉴 묶음의 차례가 ScreenId의 차례와 다르다")

    def button(self, screen_id: ScreenId) -> QPushButton:
        return self._buttons[screen_id]

    def current(self) -> ScreenId | None:
        for screen_id, button in self._buttons.items():
            if button.isChecked():
                return screen_id
        return None

    def set_current(self, screen_id: ScreenId) -> None:
        """고른 메뉴를 바꾼다(누른 것이 아니라서 `chosen`을 내지 않는다)."""
        self._buttons[screen_id].setChecked(True)

    def set_locked(self, screen_id: ScreenId, locked: bool) -> None:
        """흐린 글 색으로 보인다(그래도 누를 수 있다)."""
        button = self._buttons[screen_id]
        if button.property(LOCKED_PROPERTY) == locked:
            return
        button.setProperty(LOCKED_PROPERTY, locked)
        button.style().unpolish(button)
        button.style().polish(button)


__all__ = ["MENU_NAME", "MenuBar", "menu_item_name"]
