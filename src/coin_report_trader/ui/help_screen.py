"""도움말 화면(`ScreenId.HELP`. 판 1.3.0 화면 개편 명세 2절 F8, 3.2 S8. 화면 설계서 20.12).

맨 위에 사용 안내 9단계 카드(`GuideScreen`)가 있고, 그 아래에 '전체 안내 보기' 단추와 안내 문서
전문의 글 칸(`GuideText`)이 있다. 글 칸은 단추를 누르기 전에는 숨어 있고, 누를 때마다 파일을 다시
읽는다. F1과 Ctrl+8이 이 화면을 연다. 처음 설정 전에 켜면 이 화면(사용 안내 1단계)이 먼저 보인다.
안내 문서 절을 줄인 요약 타일은 다음 단계(화면 ⑨)에서 더한다.

객체 이름: 화면 `screen_help`, 제목 `screenTitle`("도움말"), 사용 안내 카드 `guideCard`(안의 이름은
`guide_screen.py`), 단추 `helpShowAll`, 글 칸 `helpGuide`(안의 `helpText`, `helpMessage`).
"""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

from coin_report_trader.core import SCREEN_TITLES, ScreenId
from coin_report_trader.ui import theme
from coin_report_trader.ui.guide_screen import GuideScreen
from coin_report_trader.ui.help import GuideText
from coin_report_trader.ui.screens import TITLE_NAME, screen_object_name, title_label
from coin_report_trader.ui.texts import HELP_SHOW_ALL_TEXT

SHOW_ALL_NAME = "helpShowAll"


class HelpScreen(QWidget):
    def __init__(self, guide_file: Path) -> None:
        super().__init__()
        self.setObjectName(screen_object_name(ScreenId.HELP))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*(theme.SCREEN_PADDING,) * 4)
        layout.setSpacing(theme.GROUP_GAP)
        layout.addWidget(title_label(SCREEN_TITLES[ScreenId.HELP], TITLE_NAME))
        self.guide = GuideScreen()
        layout.addWidget(self.guide)
        self.show_all = QPushButton(HELP_SHOW_ALL_TEXT)
        self.show_all.setObjectName(SHOW_ALL_NAME)
        self.show_all.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
        layout.addWidget(self.show_all, 0, Qt.AlignmentFlag.AlignLeft)
        self.text = GuideText(guide_file)
        self.text.hide()
        layout.addWidget(self.text)
        layout.addStretch(1)
        self.show_all.clicked.connect(self.open_all)

    def open_all(self) -> None:
        """'전체 안내 보기': 파일을 다시 읽어 글 칸을 보이고 그 글 칸으로 초점을 옮긴다."""
        self.text.reload()
        self.text.show()
        self.text.setFocus()


__all__ = ["SHOW_ALL_NAME", "HelpScreen"]
