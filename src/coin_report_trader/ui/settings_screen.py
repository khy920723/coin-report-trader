"""설정 화면(설계서 6, 설정 위치 명세 3.4): 공통 값만 둔다.

알림 보관 기간, DB 백업을 남기는 날 수, 윈도우 시작 시 실행이다. 모의매매의 값은 모의매매 화면의
설정 묶음(`paperSet…`), 실거래의 값은 매매(실거래) 화면의 설정 묶음(`liveSet…`)이 맡는다.
"""

from collections.abc import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from coin_report_trader.core import (
    SCREEN_TITLES,
    ScreenId,
    SettingsView,
    UninstallBlock,
)
from coin_report_trader.core.texts import SETTINGS_SAVED
from coin_report_trader.ui import theme
from coin_report_trader.ui.info_icon import InfoIcon, info_text
from coin_report_trader.ui.screens import TITLE_NAME, screen_object_name, title_label
from coin_report_trader.ui.setup_rest_steps import OtherStep
from coin_report_trader.ui.setup_values import SetupValues
from coin_report_trader.ui.state import Message, Phase, Tone
from coin_report_trader.ui.texts import (
    AUTOSTART_INFO,
    AUTOSTART_LABEL,
    AUTOSTART_UNSUPPORTED,
    REVERT_TEXT,
    SAVE_TEXT,
    SETTINGS_INTRO,
)
from coin_report_trader.ui.uninstall_group import UninstallGroup
from coin_report_trader.ui.widgets import make_label, set_dim, set_role, show_message

PREFIX = "settings"
MESSAGE_NAME = "settingsMessage"
FORM_NAME = "settingsForm"
SAVE_NAME = "settingsSave"
REVERT_NAME = "settingsRevert"
INTRO_INFO_NAME = "settingsIntroInfo"
SAVE_ERRORS_NAME = "settingsSaveErrors"
AUTOSTART_NAME = "settingsAutostart"
AUTOSTART_INFO_NAME = "settingsAutostartInfo"
AUTOSTART_MESSAGE_NAME = "settingsAutostartMessage"


class AutostartChoice(QWidget):
    """ "PC를 켜면 자동으로 시작" 확인란과 그 옆 'ⓘ', 아래의 결과 글(M1 명세 3.16.1).

    `objectName`: `settingsAutostart`(확인란), `settingsAutostartInfo`('ⓘ'. 툴팁은 글 하나이고,
    이 실행에서 쓸 수 없으면 둘째 줄이 더해져 두 줄이 "• "로 시작한다), `settingsAutostartMessage`
    (`autostart_error`가 있을 때만 보이는 '오류' 색 글. `tone`이 "warning").
    쓸 수 없으면(`supported`가 거짓) 확인란은 흐리지만 골라진 값은 그대로 보이고 'ⓘ'는 듣는다.
    """

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._supported = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.LABEL_GAP)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(theme.ICON_GAP)
        self.box = QCheckBox(AUTOSTART_LABEL)
        self.box.setObjectName(AUTOSTART_NAME)
        self.box.clicked.connect(self.changed)
        self._info = InfoIcon(AUTOSTART_LABEL, AUTOSTART_INFO, AUTOSTART_INFO_NAME)
        row.addWidget(self.box)
        row.addWidget(self._info)
        row.addStretch(1)
        layout.addLayout(row)
        self._message = make_label("", AUTOSTART_MESSAGE_NAME)
        self._message.hide()
        layout.addWidget(self._message)

    def value(self) -> bool:
        return self.box.isChecked()

    def supported(self) -> bool:
        return self._supported

    def set_value(self, on: bool) -> None:
        """고른 값을 바꾼다(`changed`를 내지 않는다)."""
        self.box.setChecked(on)

    def set_support(self, supported: bool, error: str | None) -> None:
        """이 실행에서 쓸 수 있는지와 마지막 맞추기의 실패 글을 반영한다."""
        self._supported = supported
        lines = (AUTOSTART_INFO,) if supported else (AUTOSTART_INFO, AUTOSTART_UNSUPPORTED)
        self._info.set_info(info_text(*lines))
        show_message(self._message, Message(error, Tone.WARNING) if error else None)

    def apply_enabled(self, editable: bool) -> None:
        """칸을 고칠 수 있는 때(`editable`)이고 쓸 수 있을 때만 확인란을 켠다. 'ⓘ'는 늘 듣는다."""
        self.box.setEnabled(editable and self._supported)


class SettingsScreen(QWidget):
    """처음 설정을 마친 뒤에만 칸이 채워지고 고칠 수 있다(그 전에는 칸이 비어 있고 흐리다).

    칸은 알림 보관 기간, DB 백업, "PC를 켜면 자동으로 시작"이다(이름의 앞머리는 `settings`). 저장된
    값은 처음 설정의 S7과 같은 칸에서 읽는다.

    "저장"을 누르면 `save_requested(retention_days, autostart, backup_days)`가 난다. `autostart`는
    이 실행에서 쓸 수 있을 때만 확인란의 값이고 아니면 `None`이다. 다른 값(코인, 매매 값)은 이
    화면이 고치지 않으므로 창이 마지막으로 받은 `SettingsView`의 값 그대로 넘긴다(두 화면의 저장이
    서로의 값을 덮지 않는다. 설정 위치 명세 3.3). 이 화면은 동작을 직접 부르지 않고, 보관 기간을
    줄이는 확인 창도 직접 띄우지 않는다(창이 한다).
    """

    save_requested = Signal(int, object, int)
    uninstall_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName(screen_object_name(ScreenId.SETTINGS))
        self._phase = Phase.READY
        self._done = False
        self._active = False
        self._saved: SettingsView | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*(theme.SCREEN_PADDING,) * 4)
        layout.setSpacing(theme.CARD_GAP)
        title_line = QHBoxLayout()
        title_line.setContentsMargins(0, 0, 0, 0)
        title_line.setSpacing(theme.ICON_GAP)
        title_line.addWidget(title_label(SCREEN_TITLES[ScreenId.SETTINGS], TITLE_NAME))
        title_line.addWidget(
            InfoIcon(SCREEN_TITLES[ScreenId.SETTINGS], SETTINGS_INTRO, INTRO_INFO_NAME)
        )
        title_line.addStretch(1)
        layout.addLayout(title_line)
        self._message = make_label("", MESSAGE_NAME)
        self._message.hide()
        layout.addWidget(self._message)
        self._save_errors = make_label("", SAVE_ERRORS_NAME, Tone.WARNING)
        self._save_errors.setWordWrap(True)
        self._save_errors.hide()
        layout.addWidget(self._save_errors)

        self._form = QWidget()
        self._form.setObjectName(FORM_NAME)
        form_layout = QVBoxLayout(self._form)
        form_layout.setContentsMargins(0, 0, 0, 0)
        form_layout.setSpacing(theme.CARD_GAP)
        self.values = SetupValues()
        self.other_step = OtherStep(self.values, PREFIX)
        self.other_step.show_parts(coin_values=False, common=True)
        self._autostart = AutostartChoice()
        self.other_step.retention_card.body.addWidget(self._autostart)  # 알림 보관 기간 아래
        self.other_step.changed.connect(self._update_save)
        form_layout.addWidget(self.other_step)
        layout.addWidget(self._form)

        self._save = QPushButton(SAVE_TEXT)
        self._save.setObjectName(SAVE_NAME)
        set_role(self._save, theme.ROLE_PRIMARY)
        self._save.clicked.connect(self._on_save)
        self._revert = QPushButton(REVERT_TEXT)
        self._revert.setObjectName(REVERT_NAME)
        self._revert.clicked.connect(self._on_revert)
        save_row = QHBoxLayout()
        save_row.addStretch(1)
        save_row.addWidget(self._revert)
        save_row.addWidget(self._save)
        layout.addLayout(save_row)
        self._uninstall = UninstallGroup()  # 저장·되돌리기와 상관없는 묶음(3.6)
        self._uninstall.requested.connect(self.uninstall_requested)
        layout.addWidget(self._uninstall)
        layout.addStretch(1)

        self.values.changed.connect(self._update_save)
        self._autostart.changed.connect(self._update_save)
        self.render(phase=Phase.READY, done=False, message=None)

    # --- 창이 부르는 것 ---

    def load_saved(self, view: SettingsView) -> None:
        """저장된 값을 칸에 채운다(고치던 값은 버린다). 칸을 고칠 수 있을 때만 보인다."""
        self._saved = view
        if self._active:
            self._fill_saved()
        self._update_save()

    def _fill_saved(self) -> None:
        view = self._saved
        if view is None:
            return
        self.values.load_saved(view)
        self.other_step.on_enter()
        self._autostart.set_value(view.autostart)

    def set_autostart_state(self, supported: bool, error: str | None) -> None:
        """이 실행에서 쓸 수 있는지와 실패 글. 사용자가 고르던 값은 건드리지 않는다."""
        self._autostart.set_support(supported, error)
        self._autostart.apply_enabled(self._active)

    def set_confirm_handler(self, handler: Callable[[str, str, str], bool] | None) -> None:
        self.other_step.confirm_handler = handler

    def render(
        self,
        *,
        phase: Phase,
        done: bool,
        message: Message | None,
        uninstall_block: UninstallBlock | None = None,
        uninstall_message: Message | None = None,
    ) -> None:
        """`uninstall_block`은 마지막으로 받은 `SettingsView`의 값이다. 설정을 읽지 못했으면
        (`Phase.UNREADABLE`) 막힘 판정을 못 하므로 `SETTINGS_UNREADABLE`로 본다."""
        self._phase = phase
        self._done = done
        active = phase is Phase.READY and done
        if active and not self._active:
            self._active = True
            self._fill_saved()
        elif not active:
            # 처음 설정 전, 불러오는 중, 설정을 읽지 못함: 칸이 비어 있고 흐리다(6.7).
            self._autostart.set_value(False)
        self._active = active
        set_dim(self._form, not active)  # 흐린 때도 'ⓘ'는 듣는다
        self._autostart.apply_enabled(active)
        show_message(self._message, message)
        saved = (
            message is not None and message.text == SETTINGS_SAVED and message.tone is Tone.NORMAL
        )
        self._message.setProperty(theme.OK_PROPERTY, saved)  # "저장했습니다."는 '성공' 색
        self._message.style().unpolish(self._message)
        self._message.style().polish(self._message)
        self._update_save()
        if phase is Phase.UNREADABLE:
            uninstall_block = UninstallBlock.SETTINGS_UNREADABLE
        self._uninstall.render(
            ready=phase is Phase.READY, block=uninstall_block, message=uninstall_message
        )

    # --- 안쪽 ---

    def _ready(self) -> bool:
        return self._active and not self.other_step.blocked()

    def _update_save(self) -> None:
        self._save.setEnabled(self._ready())
        self._revert.setEnabled(self._active)

    def first_error_widget(self) -> QWidget | None:
        """걸린 칸 가운데 맨 위의 것(알림 A-15가 가는 곳). 없으면 `None`."""
        if self.other_step.reason() is not None:
            return self.other_step
        if not self._save_errors.isHidden():
            return self._save_errors
        return None

    def show_errors(self, errors) -> None:
        """저장 뒤 검사에 걸린 글(`SaveResult.field_errors`)을 보인다. 비면 걷는다."""
        mine = {k: t for k, t in errors.items() if not k.startswith("live_")}
        rest = self.values.set_server_errors(mine)  # 칸으로 나뉘는 글은 그 칸 아래에 보인다
        lines = [text for text in rest.values() if text]
        self._save_errors.setText("\n".join(lines))
        self._save_errors.setVisible(bool(lines))

    def _on_revert(self) -> None:
        """저장하지 않은 고침을 버리고 칸을 마지막으로 받은 값으로 되돌린다(동작은 안 부른다)."""
        if not self._revert.isEnabled():
            return
        self._fill_saved()
        self._update_save()

    def _on_save(self) -> None:
        if not self._save.isEnabled():
            return
        days = self.values.retention_days
        if days is None:
            return
        autostart = self._autostart.value() if self._autostart.supported() else None
        self.save_requested.emit(days, autostart, self.values.backup_days)
