"""매매(실거래) 화면(SCR-10. 메뉴 나누기 명세 3.4, 3.6, 설정 위치 명세 3.7, 3.8, 화면 설계서 19).

잠금 글, 업비트 키, 실거래 매매 설정(모의매매와 따로 저장하는 값 전부), 모드, 멈춤 묶음이다.
`LiveStatusView`, `UpbitKeyView`, `LiveTradeView`(없으면 `SettingsView`의 값)가 오는 대로 보인다.

객체 이름:

- 화면 `screen_live`, 제목 옆 'ⓘ' `liveIntroInfo`, 글 하나만 보이는 모습의 글 `liveMessage`,
  묶음들을 담는 `liveContent`.
- 잠금(`menu_locked`일 때만 보인다) `liveLock`: 글 `liveLockText`, 코인마다 `liveLockCounts`.
- 모드 묶음 `liveMode*`, 업비트 키 묶음 `liveUpbitKey*`(`live_cards.py`).
- 실거래 매매 설정 `liveSetCard`: 'ⓘ' `liveSetInfo`, 복사한 시작값이라는 글 `liveSetCopiedNote`,
  묶음 `liveSetForm`(`trade_form.py`. "저장" `liveSetSave`, "되돌리기" `liveSetRevert`, 결과 글
  `liveSetMessage`), 실거래 중 곁의 글 `liveSetLockNote`.
- 멈춤 `livePauseCard`: '멈춤' `livePause`, '다시 돌리기' `liveResume`, 모의매매 중 곁의 글
  `livePauseNote`.

잠겨 있는 동안 "실거래 켜기"만 눌리지 않는다. 키 묶음과 실거래 설정 묶음은 쓸 수 있다.
실거래가 돌고 있을 때는 예산과 코인별 투자 비율 칸만 흐리다.
이 화면은 동작을 직접 부르지 않고 신호만 낸다(창이 부른다).
"""

from datetime import date

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from coin_report_trader.core import (
    SCREEN_TITLES,
    LiveBlock,
    LiveStatusView,
    LiveTradeSettings,
    Mode,
    ScreenId,
    UpbitKeyView,
    coin_label,
)
from coin_report_trader.core.ports import UiActions
from coin_report_trader.ui import theme
from coin_report_trader.ui.cards import Card, title_row
from coin_report_trader.ui.info_icon import InfoIcon, info_text
from coin_report_trader.ui.live_cards import LiveModeCard, UpbitKeyCard
from coin_report_trader.ui.screens import TITLE_NAME, screen_object_name, title_label
from coin_report_trader.ui.state import Message
from coin_report_trader.ui.texts import (
    ADVICE_NOTICE,
    LIVE_PAUSE_PAPER_NOTE,
    LIVE_PAUSE_TITLE,
    LIVE_SET_COPIED_INFO,
    LIVE_SET_INFO,
    LIVE_SET_LOCKED_NOTE,
    LIVE_SET_TITLE,
    PAPER_PAUSE_BUTTON,
    PAPER_RESUME_BUTTON,
    ROUNDS_N_DEFAULT,
    live_count_line,
    live_lock_text,
)
from coin_report_trader.ui.trade_form import LiveSetForm
from coin_report_trader.ui.widgets import make_label, set_dim, set_role, show_message

MESSAGE_NAME = "liveMessage"
CONTENT_NAME = "liveContent"
LOCK_NAME = "liveLock"
INTRO_INFO_NAME = "liveIntroInfo"


class LivePauseCard(Card):
    """멈춤: '멈춤'과 '다시 돌리기'(설정 위치 명세 3.8). 모드가 실거래이고 처음 설정을 마쳤을 때만
    눌린다. 상태 띠의 단추와 같은 동작이다."""

    pause_requested = Signal()
    resume_requested = Signal()

    def __init__(self) -> None:
        super().__init__("livePauseCard")
        self.body.addLayout(title_row(LIVE_PAUSE_TITLE, "livePauseTitle"))
        self.pause = QPushButton(PAPER_PAUSE_BUTTON)
        self.pause.setObjectName("livePause")
        self.resume = QPushButton(PAPER_RESUME_BUTTON)
        self.resume.setObjectName("liveResume")
        self.pause.clicked.connect(self.pause_requested)
        self.resume.clicked.connect(self.resume_requested)
        self._note = make_label(LIVE_PAUSE_PAPER_NOTE, "livePauseNote")
        set_role(self._note, theme.ROLE_SUB)
        self._note.hide()
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(theme.FIELD_GAP)
        row.addWidget(self.pause)
        row.addWidget(self.resume)
        row.addWidget(self._note, 1)
        self.body.addLayout(row)
        self._active = False
        self._live = False
        self._user_paused = False
        self.render(active=False, live=False, user_paused=False)

    def render(self, *, active: bool, live: bool, user_paused: bool) -> None:
        self._active, self._live, self._user_paused = active, live, user_paused
        self.reapply()

    def reapply(self) -> None:
        usable = self._active and self._live
        self.pause.setEnabled(usable and not self._user_paused)
        self.resume.setEnabled(usable and self._user_paused)
        self._note.setVisible(self._active and not self._live)


class LiveScreen(QWidget):
    """매매(실거래) 화면. 설정을 불러오는 중, 처음 설정 전, 설정을 읽지 못함에는 글 하나만 보인다.

    실거래 설정 묶음의 "저장"을 누르면 `save_requested(LiveTradeSettings)`가 난다(칸이 모두 받는
    값일 때만. 칸이 흐릴 때는 나지 않는다).
    """

    save_requested = Signal(object)
    key_set_requested = Signal()
    key_delete_requested = Signal()
    live_on_requested = Signal()
    live_off_requested = Signal()
    pause_requested = Signal()
    resume_requested = Signal()

    def __init__(self, actions: UiActions | None = None) -> None:
        super().__init__()
        self.setObjectName(screen_object_name(ScreenId.LIVE))
        self._active = False
        self._live_state: tuple | None = None
        self._saved_flag = False
        self._form_lock: tuple[bool, bool] | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(*(theme.SCREEN_PADDING,) * 4)
        layout.setSpacing(theme.CARD_GAP)
        title_line = QHBoxLayout()
        title_line.setContentsMargins(0, 0, 0, 0)
        title_line.setSpacing(theme.ICON_GAP)
        title_line.addWidget(title_label(SCREEN_TITLES[ScreenId.LIVE], TITLE_NAME))
        title_line.addWidget(InfoIcon(SCREEN_TITLES[ScreenId.LIVE], ADVICE_NOTICE, INTRO_INFO_NAME))
        title_line.addStretch(1)
        layout.addLayout(title_line)
        self._message = make_label("", MESSAGE_NAME)
        self._message.hide()
        layout.addWidget(self._message)

        self._content = QWidget()
        self._content.setObjectName(CONTENT_NAME)
        content = QVBoxLayout(self._content)
        content.setContentsMargins(0, 0, 0, 0)
        content.setSpacing(theme.CARD_GAP)
        self._lock = Card(LOCK_NAME)
        self._lock_text = make_label("", "liveLockText")
        self._lock_counts = make_label("", "liveLockCounts")
        self._lock.body.addWidget(self._lock_text)
        self._lock.body.addWidget(self._lock_counts)
        self._lock.hide()
        content.addWidget(self._lock)
        self._form = QWidget()
        self._form.setObjectName("liveForm")
        form = QVBoxLayout(self._form)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(theme.CARD_GAP)
        self.set_form = LiveSetForm(actions)
        self._key_card = UpbitKeyCard()
        self._mode_card = LiveModeCard()
        self._pause_card = LivePauseCard()
        self._set_card = Card("liveSetCard")
        set_info = InfoIcon(LIVE_SET_TITLE, info_text(*LIVE_SET_INFO), "liveSetInfo")
        self._set_card.body.addLayout(title_row(LIVE_SET_TITLE, "liveSetTitle", set_info))
        self._copied = make_label(LIVE_SET_COPIED_INFO, "liveSetCopiedNote")
        set_role(self._copied, theme.ROLE_SUB)
        self._copied.hide()
        self._lock_note = make_label(LIVE_SET_LOCKED_NOTE, "liveSetLockNote")
        set_role(self._lock_note, theme.ROLE_SUB)
        self._lock_note.hide()
        self._set_card.body.addWidget(self._copied)
        self._set_card.body.addWidget(self._lock_note)
        self._set_card.body.addWidget(self.set_form)
        for card in (self._key_card, self._set_card, self._mode_card, self._pause_card):
            form.addWidget(card)
        content.addWidget(self._form)
        layout.addWidget(self._content)
        layout.addStretch(1)
        self._content.hide()

        self._key_card.set_requested.connect(self.key_set_requested)
        self._key_card.delete_requested.connect(self.key_delete_requested)
        self._mode_card.live_on_requested.connect(self.live_on_requested)
        self._mode_card.live_off_requested.connect(self.live_off_requested)
        self._pause_card.pause_requested.connect(self.pause_requested)
        self._pause_card.resume_requested.connect(self.resume_requested)
        self.set_form.save_requested.connect(self.save_requested)

    # --- 창이 부르는 것 ---

    def load_settings(self, settings: LiveTradeSettings, *, saved: bool) -> None:
        """실거래의 저장된 값(또는 모의매매 값을 복사한 시작값. `saved`가 거짓)을 칸에 채운다."""
        self._saved_flag = saved
        self._copied.setVisible(not saved and self._active)
        self.set_form.load_settings(settings)

    def render(self, *, active: bool, message: Message | None, lock: LiveStatusView | None) -> None:
        """`active`는 설정을 읽고 처음 설정을 마친 때(칸을 쓸 수 있는 때)다. `message`가 있으면 그
        글 하나만 보인다. `lock`은 잠금 글의 바탕인 `LiveStatusView`다(`menu_locked`가 참일 때만
        잠금 글이 보인다)."""
        self._active = active
        show_message(self._message, message)
        self._content.setVisible(message is None)
        self._render_lock(lock if message is None else None)
        set_dim(self._form, not active)  # 흐린 때도 'ⓘ'는 듣는다
        self._apply_live_state()

    def _render_lock(self, status: LiveStatusView | None) -> None:
        locked = status is not None and status.menu_locked
        self._lock.setVisible(locked)
        if not locked or status is None:
            self._lock_text.setText("")
            self._lock_counts.setText("")
            return
        counts = status.counts
        needed = counts[0][2] if counts else ROUNDS_N_DEFAULT
        self._lock_text.setText(live_lock_text(needed))
        if counts:
            lines = [live_count_line(coin_label(m), c, n) for m, c, n in counts]
        else:
            lines = [LiveBlock.NO_COINS.value]
        self._lock_counts.setText("\n".join(lines))

    def set_live_state(
        self,
        *,
        mode: Mode,
        live_status: LiveStatusView | None,
        key: UpbitKeyView | None,
        paused: bool,
        user_paused: bool,
        today: date,
        key_message: Message | None,
        mode_message: Message | None,
    ) -> None:
        """묶음들의 모습을 반영한다(M5 명세 3.7.4, 3.11, 설정 위치 명세 3.8). 실거래 설정은 처음
        설정을 마치면 쓸 수 있고, 실거래가 돌고 있으면 예산과 코인별 투자 비율만 흐리다. 키 단추는
        멈춤 상태(그리고 실거래가 아닐 때)에서만 켜진다."""
        self._live_state = (
            mode,
            live_status,
            key,
            paused,
            user_paused,
            today,
            key_message,
            mode_message,
        )
        self._apply_live_state()

    def _apply_live_state(self) -> None:
        """`set_live_state`의 값을 칸에 반영한다. 칸을 흐리게 하는 `set_dim` 뒤에도 다시 부른다."""
        if self._live_state is None:
            return
        mode, live_status, key, paused, user_paused, today, key_message, mode_message = (
            self._live_state
        )
        live = mode is Mode.LIVE
        usable = self._active
        if live_status is None:
            values_ok, budget_ok = True, True
        else:
            values_ok = live_status.live_values_editable
            budget_ok = live_status.live_budget_editable
        self.set_form.set_state(
            active=usable, values_editable=values_ok, budget_editable=budget_ok
        )
        self._lock_note.setVisible(usable and live and not budget_ok)
        self._copied.setVisible(not self._saved_flag and usable)
        self._key_card.render(key, active=usable, live=live, today=today, message=key_message)
        self._mode_card.render(
            mode,
            live_status,
            paused=paused,
            active=usable,
            message=mode_message,
            user_paused=user_paused,
        )
        self._pause_card.render(active=usable, live=live, user_paused=user_paused)

    def show_errors(self, errors) -> None:
        """저장 뒤 검사에 걸린 글(`SaveResult.field_errors`의 `live_…` 키)을 칸 아래에 보인다."""
        self.set_form.show_errors(errors)

    def set_save_message(self, message: Message | None) -> None:
        self.set_form.set_message(message)

    def first_error_widget(self) -> QWidget | None:
        """걸린 칸 가운데 맨 위의 것(알림 A-15가 가는 곳). 없으면 `None`."""
        return self.set_form.first_error_widget()

    def key_widget(self) -> QWidget:
        """업비트 키 묶음(계정 화면의 "업비트 키 넣으러 가기"와 알림 A-32가 가는 곳)."""
        return self._key_card

    def settings_widget(self) -> QWidget:
        """실거래 설정 묶음."""
        return self._set_card

    def coins_widget(self) -> QWidget:
        """실거래의 코인 고르기."""
        return self.set_form.coins_widget()


__all__ = ["LivePauseCard", "LiveScreen"]
