"""매매(실거래) 화면(SCR-10. 메뉴 나누기 명세 3.4, 3.6, 화면 설계서 19).

설정 화면에서 옮긴 묶음 셋(모드, 업비트 키, 실거래 설정)과 잠금 글이다. 새 값은 만들지 않는다.
`LiveStatusView`, `UpbitKeyView`, `SettingsView.live`가 오는 대로 보인다.

객체 이름:

- 화면 `screen_live`, 제목 옆 'ⓘ' `liveIntroInfo`, 글 하나만 보이는 모습의 글 `liveMessage`,
  묶음들을 담는 `liveContent`.
- 잠금(`menu_locked`일 때만 보인다) `liveLock`: 글 `liveLockText`, 코인마다 `liveLockCounts`.
- 모드 묶음 `liveMode*`, 업비트 키 묶음 `liveUpbitKey*`(`live_cards.py`), 실거래 설정 묶음
  `liveSettings*`(`live_fields.py`).
- 실거래 설정의 "저장" `liveSave`와 그 결과 글 `liveSaveMessage`(실거래 설정 묶음만 저장한다).

잠겨 있는 동안 "실거래 켜기"만 눌리지 않는다. 키 묶음과 실거래 설정 묶음은 쓸 수 있다.
이 화면은 동작을 직접 부르지 않고 신호만 낸다(창이 부른다).
"""

from datetime import date

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from coin_report_trader.core import (
    SCREEN_TITLES,
    LiveBlock,
    LiveStatusView,
    Mode,
    ScreenId,
    SettingsView,
    UpbitKeyView,
    coin_label,
)
from coin_report_trader.ui import theme
from coin_report_trader.ui.cards import Card
from coin_report_trader.ui.info_icon import InfoIcon
from coin_report_trader.ui.live_cards import LiveModeCard, UpbitKeyCard
from coin_report_trader.ui.live_fields import LiveFields
from coin_report_trader.ui.screens import TITLE_NAME, screen_object_name, title_label
from coin_report_trader.ui.state import Message
from coin_report_trader.ui.texts import (
    ADVICE_NOTICE,
    ROUNDS_N_DEFAULT,
    SAVE_TEXT,
    live_count_line,
    live_lock_text,
)
from coin_report_trader.ui.widgets import make_label, set_dim, set_role, show_message

MESSAGE_NAME = "liveMessage"
CONTENT_NAME = "liveContent"
LOCK_NAME = "liveLock"
SAVE_NAME = "liveSave"
SAVE_MESSAGE_NAME = "liveSaveMessage"
INTRO_INFO_NAME = "liveIntroInfo"


class LiveScreen(QWidget):
    """매매(실거래) 화면. 설정을 불러오는 중, 처음 설정 전, 설정을 읽지 못함에는 글 하나만 보인다.

    "저장"을 누르면 `save_requested(live)`가 난다. `live`는 실거래 설정 칸을 읽은 `LiveSettings`
    이고, 칸이 모두 비었거나 실거래 중이라 칸이 흐리거나 어느 칸이 꼴이 틀리면 나지 않는다.
    """

    save_requested = Signal(object)
    key_set_requested = Signal()
    key_delete_requested = Signal()
    live_on_requested = Signal()
    live_off_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName(screen_object_name(ScreenId.LIVE))
        self._active = False
        self._saved: SettingsView | None = None
        self._live_state: tuple | None = None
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
        self._live_fields = LiveFields()
        self._key_card = UpbitKeyCard()
        self._mode_card = LiveModeCard()
        for card in (self._key_card, self._live_fields.card(), self._mode_card):
            form.addWidget(card)
        content.addWidget(self._form)
        self._save = QPushButton(SAVE_TEXT)
        self._save.setObjectName(SAVE_NAME)
        set_role(self._save, theme.ROLE_PRIMARY)
        self._save.clicked.connect(self._on_save)
        self._save_message = make_label("", SAVE_MESSAGE_NAME)
        self._save_message.hide()
        save_row = QHBoxLayout()
        save_row.addWidget(self._save_message, 1)
        save_row.addWidget(self._save)
        content.addLayout(save_row)
        layout.addWidget(self._content)
        layout.addStretch(1)
        self._content.hide()

        self._key_card.set_requested.connect(self.key_set_requested)
        self._key_card.delete_requested.connect(self.key_delete_requested)
        self._mode_card.live_on_requested.connect(self.live_on_requested)
        self._mode_card.live_off_requested.connect(self.live_off_requested)
        self._live_fields.changed.connect(self._update_save)
        self._update_save()

    # --- 창이 부르는 것 ---

    def load_saved(self, view: SettingsView) -> None:
        """저장된 실거래 설정을 칸에 채운다(고치던 값은 버린다). 칸을 고칠 수 있을 때만 보인다."""
        self._saved = view
        if self._active:
            self._fill_saved()
        self._update_save()

    def _fill_saved(self) -> None:
        view = self._saved
        if view is None:
            return
        self._live_fields.set_coins(view.coins)
        self._live_fields.set_values(view.live)

    def render(self, *, active: bool, message: Message | None, lock: LiveStatusView | None) -> None:
        """`active`는 설정을 읽고 처음 설정을 마친 때(칸을 쓸 수 있는 때)다. `message`가 있으면 그
        글 하나만 보인다. `lock`은 잠금 글의 바탕인 `LiveStatusView`다(`menu_locked`가 참일 때만
        잠금 글이 보인다)."""
        if active and not self._active:
            self._active = True
            self._fill_saved()
        elif not active:
            self._live_fields.set_coins(())
            self._live_fields.set_values(None)
        self._active = active
        show_message(self._message, message)
        self._content.setVisible(message is None)
        self._render_lock(lock if message is None else None)
        set_dim(self._form, not active)  # 흐린 때도 'ⓘ'는 듣는다
        self._apply_live_state()
        if not active:  # 실거래 잠금이 칸을 다시 켜지 않게, 흐릴 때는 한 번 더 흐리게 한다
            set_dim(self._form, True)
        self._update_save()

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
        """세 묶음의 모습을 반영한다(M5 명세 3.7.4, 3.11). 실거래 중에는 실거래 설정이 흐리고 곁에
        글이 보인다. 키 단추는 멈춤 상태(그리고 실거래가 아닐 때)에서만 켜진다."""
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
        self._live_fields.set_locked(live, usable=usable)
        self._key_card.render(key, active=usable, live=live, today=today, message=key_message)
        self._mode_card.render(
            mode,
            live_status,
            paused=paused,
            active=usable,
            message=mode_message,
            user_paused=user_paused,
        )
        self._update_save()

    def show_errors(self, errors) -> None:
        """저장 뒤 검사에 걸린 글(`SaveResult.field_errors`의 `live_…` 키)을 칸 아래에 보인다."""
        self._live_fields.show_errors(errors)

    def set_save_message(self, message: Message | None) -> None:
        show_message(self._save_message, message)

    def first_error_widget(self) -> QWidget | None:
        """걸린 칸 가운데 맨 위의 것(알림 A-15가 가는 곳). 없으면 `None`."""
        return self._live_fields.first_error_widget()

    def key_widget(self) -> QWidget:
        """업비트 키 묶음(계정 화면의 "업비트 키 넣으러 가기"와 알림 A-32가 가는 곳)."""
        return self._key_card

    def settings_widget(self) -> QWidget:
        """실거래 설정 묶음."""
        return self._live_fields.card()

    # --- 안쪽 ---

    def _update_save(self) -> None:
        self._save.setEnabled(self._active and not self._live_fields.is_locked())

    def _on_save(self) -> None:
        if not self._save.isEnabled():
            return
        valid, live = self._live_fields.live()
        if not valid or live is None:
            return
        self.save_requested.emit(live)


__all__ = ["LiveScreen"]
