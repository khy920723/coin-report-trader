"""설정 화면(설계서 6, M1 명세 4절 15번)."""

from collections.abc import Callable

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from coin_report_trader.core import (
    QUOTE_REFRESH_SECONDS,
    SCREEN_TITLES,
    CoinQuoteListView,
    Market,
    Mode,
    ScreenId,
    SettingsView,
)
from coin_report_trader.core.ports import UiActions
from coin_report_trader.core.texts import SETTINGS_SAVED
from coin_report_trader.ui import theme
from coin_report_trader.ui.info_icon import InfoIcon, info_text
from coin_report_trader.ui.screens import TITLE_NAME, screen_object_name, title_label
from coin_report_trader.ui.setup_coin_step import CoinStep
from coin_report_trader.ui.setup_rest_steps import ModelStep, OtherStep
from coin_report_trader.ui.setup_step import SetupStep
from coin_report_trader.ui.setup_steps import BudgetStep, BuyStep, CandleStep, LimitStep
from coin_report_trader.ui.setup_values import SetupValues
from coin_report_trader.ui.state import Message, Phase, PickerKind, PickerMode, Tone
from coin_report_trader.ui.texts import (
    AUTOSTART_INFO,
    AUTOSTART_LABEL,
    AUTOSTART_UNSUPPORTED,
    REVERT_TEXT,
    SAVE_TEXT,
    SETTINGS_INTRO,
)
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
    """처음 설정을 마친 뒤에만 칸이 채워지고 고칠 수 있다(그 전에는 칸이 보이지 않고 흐리다).

    칸은 처음 설정의 단계 화면과 같은 묶음이다(처음 설정 명세 3.2, 3.9. 설계서 6.1): 코인 표(S1),
    예산과 투자 비율(S2), 매수 비율(S3), 손절과 한도(S4), 봉 단위와 봉 개수(S5), 모델 구성(S6), 그
    밖의 값(S7. 자동 시작이 함께 든다). 이름의 앞머리는 `settings`다. 값은 코인마다이고 코인마다
    값이 다르면 "코인마다 따로 정하기"가 켜진 채 열린다(3.2.2).

    "저장"을 누르면 `save_requested(coins, retention_days, candle_unit, autostart, trade, live)`가
    난다. `trade`는 코인마다 값(`coin_settings`)을 담은 `TradeSettings`이고(봉 개수와 모델·노력도
    그 안에 든다), `autostart`는 이 실행에서 쓸 수 있을 때만 확인란의 값이고 아니면 `None`,
    `live`는 늘 `None`이다(메뉴 나누기 뒤에 실거래 설정은 매매(실거래) 화면이 자기 "저장"으로
    저장한다. 이 화면의 저장은 실거래 설정을 함께 저장하지 않는다). 어느 칸이 받지 않는 값이면
    "저장"이 흐리다. "다시 시도"를 누르면 `retry_requested`가
    난다. 이 화면은 동작을 직접 부르지 않고(시세 읽기만 `actions`로 청한다), 보관 기간을 줄이는
    확인 창도 직접 띄우지 않는다(창이 한다).
    """

    save_requested = Signal(object, int, object, object, object, object)
    retry_requested = Signal()

    def __init__(self, actions: UiActions | None = None) -> None:
        super().__init__()
        self.setObjectName(screen_object_name(ScreenId.SETTINGS))
        self._actions = actions
        self._phase = Phase.READY
        self._done = False
        self._active = False
        self._saved: SettingsView | None = None
        self._live = False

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
        self.coin_step = CoinStep(PREFIX)
        self.budget_step = BudgetStep(self.values, PREFIX)
        self.buy_step = BuyStep(self.values, PREFIX)
        self.limit_step = LimitStep(self.values, PREFIX)
        self.candle_step = CandleStep(self.values, PREFIX)
        self.model_step = ModelStep(self.values, PREFIX)
        self.other_step = OtherStep(self.values, PREFIX)
        self.steps: list[SetupStep] = [
            self.coin_step,
            self.budget_step,
            self.buy_step,
            self.limit_step,
            self.candle_step,
            self.model_step,
            self.other_step,
        ]
        self.budget_step.set_funds_locked(True)  # 모의매매를 시작한 뒤에는 고칠 수 없다(M3 3.7.1)
        self._autostart = AutostartChoice()
        self.other_step.retention_card.body.addWidget(self._autostart)  # 알림 보관 기간 아래
        for step in self.steps:
            form_layout.addWidget(step)
            step.changed.connect(self._update_save)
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
        layout.addStretch(1)

        self.coin_step.changed.connect(self._on_picks)
        self.coin_step.retry_requested.connect(self.retry_requested)
        self.coin_step.refresh_requested.connect(self.refresh_quotes)
        self.values.changed.connect(self._update_save)
        self._autostart.changed.connect(self._update_save)
        self.timer = QTimer(self)
        self.timer.setInterval(QUOTE_REFRESH_SECONDS * 1000)
        self.timer.timeout.connect(self.refresh_quotes)
        self.timer.start()
        self.render(phase=Phase.READY, done=False, picker=PickerMode(PickerKind.IDLE), message=None)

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
        self.coin_step.set_picks(view.coins)
        self.values.load_saved(view)
        for step in self.steps:
            step.on_enter()
        self._autostart.set_value(view.autostart)

    def set_autostart_state(self, supported: bool, error: str | None) -> None:
        """이 실행에서 쓸 수 있는지와 실패 글. 사용자가 고르던 값은 건드리지 않는다."""
        self._autostart.set_support(supported, error)
        self._autostart.apply_enabled(self._active)

    def set_markets(self, markets: tuple[Market, ...]) -> None:
        self.coin_step.set_markets(markets)

    def set_quotes(self, view: CoinQuoteListView) -> None:
        self.coin_step.set_quotes(view)

    def render(
        self, *, phase: Phase, done: bool, picker: PickerMode, message: Message | None
    ) -> None:
        self._phase = phase
        self._done = done
        active = phase is Phase.READY and done
        if active and not self._active:
            self._active = True
            self._fill_saved()
        elif not active:
            # 처음 설정 전, 불러오는 중, 설정을 읽지 못함: 칸이 비어 있고 흐리다(6.7).
            self.coin_step.set_picks(())
            self._autostart.set_value(False)
        self._active = active
        set_dim(self._form, not active)  # 흐린 때도 'ⓘ'는 듣는다
        self._autostart.apply_enabled(active)
        self._apply_live_state()
        if not active:  # 실거래 잠금이 칸을 다시 켜지 않게, 흐릴 때는 한 번 더 흐리게 한다
            set_dim(self._form, True)
            self._autostart.apply_enabled(False)
        self.coin_step.show_mode(picker)
        show_message(self._message, message)
        saved = (
            message is not None and message.text == SETTINGS_SAVED and message.tone is Tone.NORMAL
        )
        self._message.setProperty(theme.OK_PROPERTY, saved)  # "저장했습니다."는 '성공' 색
        self._message.style().unpolish(self._message)
        self._message.style().polish(self._message)
        self._update_save()

    # --- 시세 읽기(3.3) ---

    def _may_read(self) -> bool:
        """이 화면이 보이고 칸을 쓸 수 있고 창이 최소화되지 않았을 때만 읽는다."""
        if self._actions is None or not self._active or not self.isVisible():
            return False
        return not self.window().isMinimized()

    def refresh_quotes(self) -> None:
        if self._may_read():
            self._actions.refresh_coin_quotes()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.refresh_quotes()

    # --- 안쪽 ---

    def _ready(self) -> bool:
        return (
            self._active
            and not any(step.blocked() for step in self.steps)
            and self.values.result() is not None
        )

    def _update_save(self) -> None:
        self._save.setEnabled(self._ready())
        self._revert.setEnabled(self._active)

    def _on_picks(self) -> None:
        self.values.set_coins(self.coin_step.picks())
        for step in self.steps[1:]:
            step.on_enter()
        self._update_save()

    def set_live_state(self, *, mode: Mode) -> None:
        """실거래 중에는 새 코인, 매매 방식, 봉 개수가 흐리고 곁에 글이 보인다(M5 명세 3.7.4,
        3.11)."""
        self._live = mode is Mode.LIVE
        self._apply_live_state()

    def _apply_live_state(self) -> None:
        """`set_live_state`의 값을 칸에 반영한다. 칸을 흐리게 하는 `set_dim` 뒤에도 다시 부른다."""
        self.coin_step.set_adding_locked(self._live)
        self.buy_step.set_method_locked(self._live)
        self.candle_step.set_locked(self._live)

    def first_error_widget(self) -> QWidget | None:
        """걸린 칸 가운데 맨 위의 것(알림 A-15가 가는 곳). 없으면 `None`."""
        for step in self.steps:
            if step.reason() is not None:
                return step
        if not self._save_errors.isHidden():  # 저장 뒤 검사에 걸린 글(칸 이름으로 나뉘지 않는다)
            return self._save_errors
        return None

    def set_confirm_handler(self, handler: Callable[[str, str, str], bool] | None) -> None:
        """단계의 확인 창을 창의 확인 처리로 돌린다(M4 명세 3.2.2)."""
        for step in self.steps:
            step.confirm_handler = handler

    def coins_widget(self) -> QWidget:
        """코인 고르기(알림 A-16이 가는 곳)."""
        return self.coin_step

    def show_errors(self, errors) -> None:
        """저장 뒤 검사에 걸린 글(`SaveResult.field_errors`)을 보인다. 비면 걷는다."""
        rest = self.values.set_server_errors(errors)  # 칸으로 나뉘는 글은 그 칸 아래에 보인다
        # 실거래 설정의 글(`live_…`)은 매매(실거래) 화면의 칸 아래에 보인다.
        lines = [text for key, text in rest.items() if text and not key.startswith("live_")]
        self._save_errors.setText("\n".join(lines))
        self._save_errors.setVisible(bool(lines))

    def _on_revert(self) -> None:
        """저장하지 않은 고침을 버리고 칸을 마지막으로 받은 값으로 되돌린다(동작은 안 부른다)."""
        if not self._revert.isEnabled():
            return
        self._fill_saved()
        self._update_save()

    def _on_save(self) -> None:
        result = self.values.result() if self._save.isEnabled() else None
        if result is None:
            return
        autostart = self._autostart.value() if self._autostart.supported() else None
        self.save_requested.emit(
            result.coins, result.retention_days, result.candle_unit, autostart, result.trade, None
        )
