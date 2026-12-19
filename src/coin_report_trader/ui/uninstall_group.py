"""설정 화면의 "프로그램 지우기" 묶음(프로그램 지우기 명세 3.6).

안내 글 한 줄, 단추, 막혔을 때의 글로 이뤄진다. 이 묶음은 값을 저장하지 않으므로 저장·되돌리기
단추와 상관없다. 누르면 `requested`만 낸다(막힘과 확인 창은 창이 맡는다).
"""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QPushButton

from coin_report_trader.core import UninstallBlock
from coin_report_trader.ui import theme
from coin_report_trader.ui.cards import Card
from coin_report_trader.ui.state import Message, Tone
from coin_report_trader.ui.texts import (
    UNINSTALL_BLOCK_TEXTS,
    UNINSTALL_BUTTON,
    UNINSTALL_GROUP_TITLE,
    UNINSTALL_INFO,
)
from coin_report_trader.ui.widgets import make_label, show_message

GROUP_NAME = "settingsUninstall"
TITLE_NAME = "settingsUninstallTitle"
INFO_NAME = "settingsUninstallInfo"
BUTTON_NAME = "settingsUninstallButton"
REASON_NAME = "settingsUninstallReason"
MESSAGE_NAME = "settingsUninstallMessage"

# 단추가 흐린 까닭(3.5): 설정을 읽지 못함과 지우기 파일이 없음. 실거래 막힘은 단추가 켜진 채
# 누르면 "지금은 지울 수 없습니다" 창이 뜬다(글은 단추 곁에도 보인다).
_DIM_BLOCKS = (UninstallBlock.SETTINGS_UNREADABLE, UninstallBlock.NO_UNINSTALLER)


class UninstallGroup(Card):
    """`objectName`: `settingsUninstall`(묶음), `settingsUninstallTitle`, `settingsUninstallInfo`,
    `settingsUninstallButton`("프로그램 지우기…"), `settingsUninstallReason`(막혔을 때만 보이는
    글), `settingsUninstallMessage`(지우기를 시작하지 못했을 때의 '오류' 색 글)."""

    requested = Signal()

    def __init__(self) -> None:
        super().__init__(GROUP_NAME)
        self._block: UninstallBlock | None = None
        self._ready = False
        self.body.addWidget(make_label(UNINSTALL_GROUP_TITLE, TITLE_NAME))
        info = make_label(UNINSTALL_INFO, INFO_NAME)
        info.setWordWrap(True)
        self.body.addWidget(info)
        self._button = QPushButton(UNINSTALL_BUTTON)
        self._button.setObjectName(BUTTON_NAME)
        self._button.clicked.connect(self.requested)
        self.body.addWidget(self._button)
        self._reason = make_label("", REASON_NAME, Tone.WARNING)
        self._reason.setWordWrap(True)
        self._reason.hide()
        self.body.addWidget(self._reason)
        self._message = make_label("", MESSAGE_NAME, Tone.WARNING)
        self._message.setWordWrap(True)
        self._message.hide()
        self.body.addWidget(self._message)
        self.body.setSpacing(theme.LABEL_GAP)
        self._sync()

    def render(self, *, ready: bool, block: UninstallBlock | None, message: Message | None) -> None:
        """`ready`는 설정을 읽었을 때(불러오는 중과 읽지 못함이 아닐 때)다. 읽지 못했으면 `block`
        이 `SETTINGS_UNREADABLE`로 온다(창이 정한다)."""
        self._ready = ready
        self._block = block
        show_message(self._message, message)
        self._sync()

    def _sync(self) -> None:
        block = self._block
        self._button.setEnabled(self._ready and block not in _DIM_BLOCKS)
        text = UNINSTALL_BLOCK_TEXTS.get(block) if block is not None else None
        self._reason.setText(text or "")
        self._reason.setVisible(text is not None)
