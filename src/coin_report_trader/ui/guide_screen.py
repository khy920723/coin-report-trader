"""사용 안내 카드(SCR-01을 대신한다. 설정 위치 명세 3.14). 판 1.3.0부터 도움말 화면 맨 위에 있다.

화면 개편 명세 3.3: 옛 '사용 안내' 화면(`ScreenId.GUIDE`)은 없어지고 이 카드가 도움말 화면
(`screen_help`) 안으로 옮겨 갔다. 객체 이름 `guide*`는 그대로다.

처음 쓰는 사람이 단계별로 읽는 사용 설명서다. 읽기 전용이고 값을 넣는 칸도, 저장하는 값도 없다.
값은 모의매매 화면의 단계 화면에서 넣는다. 이 화면은 동작을 부르지 않고 신호만 낸다.

- `start_requested`: 마지막 단계의 "모의매매 설정 시작"(`guideStart`)이나, 처음 설정 전의
  "건너뛰기"(`guideSkip`)를 눌렀다. 창이 모의매매 화면으로 보낸다.
- `close_requested`: 처음 설정을 마친 뒤의 "닫기"(건너뛰기 자리)를 눌렀다. 창이 현황으로 보낸다.
- `go_requested(메뉴)`: 단계 글의 가는 단추(`guideGo{메뉴}`)를 눌렀다. 메뉴는 "Paper", "Live",
  "Status", "Settings".

객체 이름: 카드 `guideCard`, 제목 `guideTitle`("사용 안내"), 단계 표시 `guideProgress`
("{n}/9 · 이름"),
단계 글 자리 `guideStep{n}`(글 줄마다 `guideStep{n}Text{i}`), "이전" `guideBack`(1단계에는 없다),
"다음" `guideNext`(마지막 단계에는 없고 `guideStart`가 대신한다), "건너뛰기" `guideSkip`(처음
설정을 마친 뒤에는 글이 "닫기"다). 단계를 나갔다 다시 오면 1단계부터 보인다(`reset`).
"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from coin_report_trader.ui import theme
from coin_report_trader.ui.cards import Card
from coin_report_trader.ui.screens import title_label
from coin_report_trader.ui.texts import (
    GUIDE_BACK_TEXT,
    GUIDE_CLOSE_TEXT,
    GUIDE_GO_STEPS,
    GUIDE_GO_TEXTS,
    GUIDE_NEXT_TEXT,
    GUIDE_SKIP_TEXT,
    GUIDE_START_TEXT,
    GUIDE_STEP_COUNT,
    GUIDE_STEP_NAMES,
    GUIDE_STEPS,
    GUIDE_TITLE_TEXT,
    guide_progress_text,
)
from coin_report_trader.ui.widgets import make_label, set_role

GUIDE_CARD_NAME = "guideCard"
GUIDE_TITLE_NAME = "guideTitle"


def _button(text: str, name: str) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(name)
    button.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
    return button


class GuideScreen(QWidget):
    start_requested = Signal()
    close_requested = Signal()
    go_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName(GUIDE_CARD_NAME)
        self._index = 0
        self._done = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.CARD_GAP)
        layout.addWidget(title_label(GUIDE_TITLE_TEXT, GUIDE_TITLE_NAME))
        self.progress = make_label("", "guideProgress")
        set_role(self.progress, theme.ROLE_GROUP)
        layout.addWidget(self.progress)

        self._stack = QStackedWidget()
        for number, lines in enumerate(GUIDE_STEPS, start=1):
            self._stack.addWidget(self._step_page(number, lines))
        layout.addWidget(self._stack)

        self.back = _button(GUIDE_BACK_TEXT, "guideBack")
        self.next = _button(GUIDE_NEXT_TEXT, "guideNext")
        self.start = _button(GUIDE_START_TEXT, "guideStart")
        self.skip = _button(GUIDE_SKIP_TEXT, "guideSkip")
        set_role(self.next, theme.ROLE_PRIMARY)
        set_role(self.start, theme.ROLE_PRIMARY)
        foot = QHBoxLayout()
        foot.setSpacing(theme.FIELD_GAP)
        foot.addWidget(self.skip)
        foot.addStretch(1)
        foot.addWidget(self.back)
        foot.addWidget(self.next)
        foot.addWidget(self.start)
        layout.addLayout(foot)

        self.back.clicked.connect(self.go_back)
        self.next.clicked.connect(self.go_next)
        self.start.clicked.connect(self.start_requested)
        self.skip.clicked.connect(self._on_skip)
        self.reset()

    def _step_page(self, number: int, lines: tuple[str, ...]) -> QWidget:
        page = Card(f"guideStep{number}")
        for index, line in enumerate(lines):
            page.body.addWidget(make_label(line, f"guideStep{number}Text{index}"))
        menu = GUIDE_GO_STEPS.get(number)
        if menu is not None:
            go = _button(GUIDE_GO_TEXTS[menu], f"guideGo{menu}")
            go.clicked.connect(lambda _checked=False, name=menu: self.go_requested.emit(name))
            page.body.addWidget(go, 0, Qt.AlignmentFlag.AlignLeft)
        return page

    # --- 창이 부르는 것 ---

    def set_done(self, done: bool) -> None:
        """처음 설정을 마쳤는지. 마친 뒤에는 "건너뛰기"가 "닫기"다."""
        self._done = done
        self.skip.setText(GUIDE_CLOSE_TEXT if done else GUIDE_SKIP_TEXT)

    def reset(self) -> None:
        """1단계부터 다시 보인다(어느 단계에서 나가도 저장되는 것은 없다)."""
        self._show(0)

    def current_number(self) -> int:
        return self._index + 1

    def go_next(self) -> None:
        if self._index + 1 < GUIDE_STEP_COUNT:
            self._show(self._index + 1)

    def go_back(self) -> None:
        if self._index > 0:
            self._show(self._index - 1)

    # --- 안쪽 ---

    def _on_skip(self) -> None:
        if self._done:
            self.close_requested.emit()
        else:
            self.start_requested.emit()

    def _show(self, index: int) -> None:
        self._index = index
        self._stack.setCurrentIndex(index)
        self.progress.setText(guide_progress_text(index + 1, GUIDE_STEP_NAMES[index]))
        last = index + 1 == GUIDE_STEP_COUNT
        self.back.setVisible(index > 0)
        self.next.setVisible(not last)
        self.start.setVisible(last)


__all__ = ["GUIDE_CARD_NAME", "GuideScreen"]
