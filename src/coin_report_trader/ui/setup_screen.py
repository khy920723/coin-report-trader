"""처음 설정 화면(SCR-01. 처음 설정 명세 3.2, 3.4, 3.8)의 창 쪽 껍데기.

단계 화면 아홉을 가진 틀(`SetupFlow`) 위에 창이 보이는 모습을 얹는다: 위쪽 글 자리(불러오는 중,
설정을 읽지 못함, 저장 실패), 저장 뒤 검사에 걸린 칸의 글, 처음 설정을 마친 뒤의 끝 글과 "설정
화면으로". 이 화면은 동작을 직접 부르지 않는다(창이 부른다).

- `start_requested(SetupResult)`: S9에서 "모의매매 시작"을 눌렀다(모든 검사를 지났을 때만. 틀이 한
  번만 낸다. 저장 결과가 오면 창이 `finish_start`로 다시 누를 수 있게 한다).
- `key_submitted(access, secret, created)`: S8에서 "키 넣기"를 눌렀다(키 받기로 가는 값).
- `retry_requested`: 코인 목록의 "다시 시도". `open_settings_requested`: "설정 화면으로".

객체 이름: 모의매매 화면 안의 몸통 `paperSetup`(설정 위치 명세 3.2), 위쪽 글
`firstSetupMessage`, 칸 아래 글 대신의 저장 검사 글 `firstSetupSaveErrors`, 끝 묶음
`firstSetupDonePanel`(글 `firstSetupDone`, 단추 `firstSetupToSettings`).
"""

from collections.abc import Callable
from datetime import date

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget

from coin_report_trader.core import (
    CoinQuoteListView,
    Market,
    SettingsView,
)
from coin_report_trader.core.ports import UiActions
from coin_report_trader.ui import theme
from coin_report_trader.ui.cards import Card, title_row
from coin_report_trader.ui.info_icon import InfoIcon, info_text
from coin_report_trader.ui.setup_flow import SetupFlow
from coin_report_trader.ui.state import Message, Phase, PickerMode, Tone
from coin_report_trader.ui.texts import (
    ADVICE_NOTICE,
    AI_USAGE_NOTE,
    FIRST_SETUP_DONE,
    NOTICE_AUTO_ORDER,
    NOTICE_DISCORD_NO_ADDRESS,
    NOTICE_DISCORD_OFFLINE,
    NOTICE_PERSONAL,
    NOTICE_SLEEP,
    NOTICE_STOP_OFF,
    NOTICES_TITLE,
    TO_SETTINGS_TEXT,
)
from coin_report_trader.ui.widgets import make_label, set_dim, show_message

SETUP_NAME = "paperSetup"
MESSAGE_NAME = "firstSetupMessage"
SAVE_ERRORS_NAME = "firstSetupSaveErrors"
DONE_PANEL_NAME = "firstSetupDonePanel"
DONE_NAME = "firstSetupDone"
TO_SETTINGS_NAME = "firstSetupToSettings"
NOTICES_NAME = "firstSetupNotices"
NOTICES_TITLE_NAME = "firstSetupNoticesTitle"
NOTICES_INFO_NAME = "firstSetupNoticesInfo"


class SetupScreen(QWidget):
    """처음 설정 화면. 처음 설정을 마치기 전에는 단계 화면이, 마친 뒤에는 꼭 읽을 글과 끝 글과
    "설정 화면으로"만 보인다(3.4의 "처음 설정을 마친 뒤")."""

    start_requested = Signal(object)
    key_submitted = Signal(str, str, object)
    retry_requested = Signal()
    open_settings_requested = Signal()

    def __init__(
        self, actions: UiActions | None = None, today: Callable[[], date] = date.today
    ) -> None:
        super().__init__()
        self.setObjectName(SETUP_NAME)
        self._phase = Phase.READY
        self._done = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        message_box = QWidget()
        box_layout = QVBoxLayout(message_box)
        box_layout.setContentsMargins(theme.SCREEN_PADDING, theme.SCREEN_PADDING, 0, 0)
        box_layout.setSpacing(theme.LABEL_GAP)
        self._message = make_label("", MESSAGE_NAME)
        self._message.hide()
        self._save_errors = make_label("", SAVE_ERRORS_NAME, Tone.WARNING)
        self._save_errors.setWordWrap(True)
        self._save_errors.hide()
        box_layout.addWidget(self._message)
        box_layout.addWidget(self._save_errors)
        self._message_box = message_box
        message_box.hide()
        layout.addWidget(message_box)

        self.flow = SetupFlow(actions, today, retry_asks_markets=False)
        layout.addWidget(self.flow, 1)

        self._done_panel = QWidget()
        self._done_panel.setObjectName(DONE_PANEL_NAME)
        done_layout = QVBoxLayout(self._done_panel)
        done_layout.setContentsMargins(*([theme.SCREEN_PADDING] * 4))
        done_layout.setSpacing(theme.CARD_GAP)
        notices = Card(NOTICES_NAME)
        info = InfoIcon(
            NOTICES_TITLE,
            info_text(
                ADVICE_NOTICE,
                NOTICE_STOP_OFF,
                NOTICE_SLEEP,
                NOTICE_AUTO_ORDER,
                NOTICE_DISCORD_OFFLINE,
                NOTICE_DISCORD_NO_ADDRESS,
                NOTICE_PERSONAL,
                AI_USAGE_NOTE,
            ),
            NOTICES_INFO_NAME,
        )
        notices.body.addLayout(title_row(NOTICES_TITLE, NOTICES_TITLE_NAME, info))
        done_layout.addWidget(notices)
        done_layout.addWidget(make_label(FIRST_SETUP_DONE, DONE_NAME))
        to_settings = QPushButton(TO_SETTINGS_TEXT)
        to_settings.setObjectName(TO_SETTINGS_NAME)
        to_settings.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
        to_settings.clicked.connect(self.open_settings_requested)
        done_layout.addWidget(to_settings, 0, Qt.AlignmentFlag.AlignLeft)
        done_layout.addStretch(1)
        layout.addWidget(self._done_panel, 1)
        self._done_panel.hide()

        self.flow.start_requested.connect(self.start_requested)
        self.flow.key_submitted.connect(self.key_submitted)
        self.flow.coin_step.retry_requested.connect(self.retry_requested)

    # --- 창이 부르는 것 ---

    def set_confirm_handler(self, handler: Callable[[str, str, str], bool] | None) -> None:
        """단계의 확인 창을 창의 확인 처리로 돌린다(M4 명세 3.2.2)."""
        self.flow.set_confirm_handler(handler)

    def load_saved(self, view: SettingsView) -> None:
        """저장된 값을 채운다(예전 기록이면 저장된 값이 처음 값이다. 3.4.4)."""
        self.flow.load_saved(view)

    def set_markets(self, markets: tuple[Market, ...]) -> None:
        self.flow.set_markets(markets)

    def set_quotes(self, view: CoinQuoteListView) -> None:
        self.flow.set_quotes(view)

    def set_key_state(self, present: bool, created: str | None = None) -> None:
        self.flow.set_key_state(present, created)

    def set_restart(self, restart: bool) -> None:
        """처음부터 다시 시작(설정 위치 명세 3.6)이면 S7의 공통 값과 S8을 숨기고 S1부터 보인다."""
        self.flow.set_restart(restart)

    def finish_start(self) -> None:
        """저장 결과가 왔다(성공이든 오류든). 오류면 "모의매매 시작"을 다시 누를 수 있다."""
        self.flow.set_start_busy(False)

    def render(
        self, *, phase: Phase, done: bool, picker: PickerMode, message: Message | None
    ) -> None:
        self._phase = phase
        self._done = done
        finished = phase is Phase.READY and done
        self.flow.setVisible(not finished)
        self._done_panel.setVisible(finished)
        editing = phase is Phase.READY and not done
        # 불러오는 중이거나 설정을 읽지 못했으면 칸은 흐리고 "다음"과 시작은 누를 수 없다(3.4).
        set_dim(self.flow, not editing)
        self.flow.set_locked(not editing)
        self.flow.show_mode(picker)
        show_message(self._message, message)
        self._sync_message_box()

    def show_errors(self, errors) -> None:
        """저장 뒤 검사에 걸린 글(`SaveResult.field_errors`)을 위쪽에 보인다. 비면 걷는다."""
        rest = self.flow.values.set_server_errors(errors)  # 칸으로 나뉘는 글은 그 칸 아래에 보인다
        lines = [text for text in rest.values() if text]
        self._save_errors.setText("\n".join(lines))
        self._save_errors.setVisible(bool(lines))
        self._sync_message_box()
        if errors and len(rest) < len([t for t in errors.values() if t]):
            self.flow.show_first_error()  # 칸 아래 글이 보이는 맨 앞 단계로 간다

    def _sync_message_box(self) -> None:
        shown = not self._message.isHidden() or not self._save_errors.isHidden()
        self._message_box.setVisible(shown)
