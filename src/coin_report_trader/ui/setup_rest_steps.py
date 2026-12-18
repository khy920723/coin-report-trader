"""처음 설정 S6~S9: Claude 모델 구성, 그 밖의 값, 업비트 키, 요약과 시작(처음 설정 명세 3.2.2,
3.6~3.10. PPT 5-1 판 5의 38~41장).

- S6: 확인란 `setupPerCoin6`, 구성 고르기 `firstSetupAiProfile`(둥근 단추
  `firstSetupAiProfile_<balanced|saver|precise|custom>`), 네 칸 `firstSetupAiModel_<칸>`,
  `firstSetupAiEffort_<칸>`(코인마다는 뒤에 `_<마켓 코드>`), 바뀔 때의 글 `firstSetupAiCustomized`,
  칸 아래 글 `firstSetupAiNote`, 모델 목록을 받지 못했을 때의 글 `firstSetupAiModelsMissing`.
- S7: 확인란 `setupPerCoin7`, `firstSetupMrSell[_<m>]_<yes|no>`, `firstSetupMrLoss[_<m>]`,
  알림 보관 기간 `firstSetupRetention<7|30|90>`, DB 백업 콤보 `firstSetupBackupDays`.
- S8: `firstSetupKeyAccess`, `firstSetupKeySecret`(가려진 칸), `firstSetupKeyCreated`, 단추
  `firstSetupKeySet`("키 넣기"), 상태 `firstSetupKeyState`. 이 단계는 키를 저장하지 않고 거래소를
  부르지 않는다. "키 넣기"가 `key_submitted`를 낼 뿐이다(저장은 받는 쪽이 한다).
- S9: 요약 `setupSummary`(줄마다 `setupSummaryName_<줄>`, `setupSummaryValue_<줄>`,
  `setupSummaryEdit_<줄>`), 꼭 읽을 글 `firstSetupNotices`와 확인란 `firstSetupRead`.
"""

from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QVBoxLayout,
    QWidget,
)

from coin_report_trader.core import (
    AI_SLOT_TITLES,
    BACKUP_DAYS_OPTIONS,
    BACKUP_DAYS_RANGE,
    CANDLE_UNIT_TITLES,
    EFFORT_TITLES,
    PAUSE_STOP_LOSS_TITLES,
    TRADE_METHOD_TITLES,
    CandleUnit,
    Effort,
    ModelProfile,
    PauseStopLoss,
    TradeMethod,
    coin_label,
)
from coin_report_trader.core.texts import (
    MODEL_PROFILE_CUSTOMIZED,
    MODEL_PROFILE_INFO,
    SETUP_EXAMPLE_NOTICE,
    backup_days_out_of_range_text,
    backup_days_text,
)
from coin_report_trader.ui import theme
from coin_report_trader.ui.cards import Card, title_row
from coin_report_trader.ui.info_icon import InfoIcon, info_text
from coin_report_trader.ui.live_cards import key_shape_ok
from coin_report_trader.ui.retention import RetentionChoice
from coin_report_trader.ui.setup_step import SetupStep
from coin_report_trader.ui.setup_steps import PerCoinStep
from coin_report_trader.ui.setup_values import (
    ADD,
    AI_ORDER,
    COUNT,
    FIRST,
    INTERVAL,
    METHOD,
    MR_FIRST,
    MR_LOSS,
    MR_SELL,
    STOP,
    TOLERANCE,
    KeyEntry,
    SetupValues,
    ai_key,
)
from coin_report_trader.ui.state import Tone
from coin_report_trader.ui.texts import (
    ADVICE_NOTICE,
    AI_USAGE_NOTE,
    FIRST_SETUP_INTRO,
    KEY_ACCESS_LABEL,
    KEY_CREATED_LABEL,
    KEY_DATE_ERROR,
    KEY_INFO,
    KEY_SECRET_LABEL,
    KEY_SET_TEXT,
    KEY_SHAPE_ERROR,
    KEY_TITLE,
    NOTICE_AUTO_ORDER,
    NOTICE_DISCORD_NO_ADDRESS,
    NOTICE_DISCORD_OFFLINE,
    NOTICE_PERSONAL,
    NOTICE_SLEEP,
    NOTICE_STOP_OFF,
    NOTICES_TITLE,
    READ_LABEL,
    RETENTION_LABEL,
    SETUP_AI_PROFILE_KEYS,
    SETUP_AI_TITLE,
    SETUP_BACKUP_TITLE,
    SETUP_EDIT_TEXT,
    SETUP_KEY_NONE,
    SETUP_KEY_NOTE_CHECK,
    SETUP_KEY_NOTE_STORE,
    SETUP_MODELS_MISSING,
    SETUP_SELL_TITLE,
    SETUP_SUMMARY_ROWS,
    START_REASON,
    ai_effort_label,
    ai_model_label,
    setup_key_state_text,
)
from coin_report_trader.ui.trade_fields import parse_integer, percent_text
from coin_report_trader.ui.widgets import make_label, set_role

_PREFIX = "firstSetup"
_PROFILES = tuple(ModelProfile)


def _clear(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()


class AiPanel(QWidget):
    """코인 하나(`market`이 `None`이면 모든 코인에 같게 쓰는 한 벌)의 구성 고르기와 네 칸."""

    def __init__(self, values: SetupValues, market: str | None, pfx: str = "firstSetup") -> None:
        super().__init__()
        self.pfx = pfx
        self.area = "setup" if pfx == "firstSetup" else pfx
        self.values = values
        self.market = market
        self._suffix = f"_{market}" if market else ""
        self._forced_custom = False
        self.setObjectName(f"{self.area}Panel6{self._suffix}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.FIELD_GAP)
        if market:
            title = make_label(coin_label(market), f"{self.area}PanelTitle_{market}")
            set_role(title, theme.ROLE_GROUP)
            layout.addWidget(title)
        self.profile_box = QWidget()
        self.profile_box.setObjectName(f"{self.pfx}AiProfile{self._suffix}")
        row = QHBoxLayout(self.profile_box)
        row.setContentsMargins(0, 0, 0, 0)
        self._group = QButtonGroup(self)
        self.profile_buttons: dict[ModelProfile, QRadioButton] = {}
        for profile in _PROFILES:
            button = QRadioButton(profile.value)
            key = SETUP_AI_PROFILE_KEYS[profile.value]
            button.setObjectName(f"{self.pfx}AiProfile{self._suffix}_{key}")
            button.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
            button.clicked.connect(lambda _c=False, p=profile: self._on_profile(p))
            self._group.addButton(button)
            self.profile_buttons[profile] = button
            row.addWidget(button)
        row.addStretch(1)
        layout.addWidget(self.profile_box)
        self.customized = make_label(
            MODEL_PROFILE_CUSTOMIZED, f"{self.pfx}AiCustomized{self._suffix}"
        )
        set_role(self.customized, theme.ROLE_SUB)
        self.customized.hide()
        layout.addWidget(self.customized)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(theme.FIELD_GAP)
        grid.setVerticalSpacing(theme.FIELD_GAP)
        grid.setColumnStretch(1, 1)
        self.combos: dict[str, QComboBox] = {}
        for index, slot in enumerate(AI_ORDER):
            title_text = AI_SLOT_TITLES[slot]
            for offset, part in enumerate(("model", "effort")):
                name = f"{self.pfx}Ai{part.capitalize()}_{slot.value}{self._suffix}"
                combo = QComboBox()
                combo.setObjectName(name)
                combo.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
                items = values.models if part == "model" else tuple(e.value for e in Effort)
                for item in items:
                    combo.addItem(EFFORT_TITLES[Effort(item)] if part == "effort" else item, item)
                key = ai_key(slot, part)
                combo.currentIndexChanged.connect(lambda _i, k=key: self._on_combo(k))
                label_text = (
                    ai_model_label(title_text, required=True)
                    if part == "model"
                    else ai_effort_label(title_text, required=True)
                )
                caption = make_label(label_text, "")
                set_role(caption, theme.ROLE_SUB)
                caption.setBuddy(combo)
                combo.setAccessibleName(label_text)
                grid.addWidget(caption, index * 2 + offset, 0)
                grid.addWidget(combo, index * 2 + offset, 1)
                self.combos[key] = combo
        layout.addLayout(grid)
        self.load()

    def _source(self) -> str:
        return self.market or self.values.coins[0]

    def load(self) -> None:
        if not self.values.coins:
            return
        source = self._source()
        for key, combo in self.combos.items():
            combo.blockSignals(True)
            combo.setCurrentIndex(combo.findData(self.values.get(source, key)))
            combo.blockSignals(False)
        profile = self.values.profile(source)
        if self._forced_custom:
            profile = ModelProfile.CUSTOM
        for kind, button in self.profile_buttons.items():
            button.blockSignals(True)
            button.setChecked(kind is profile)
            button.blockSignals(False)
        if profile is not ModelProfile.CUSTOM:
            self.customized.hide()

    def _write(self, key: str, text: str) -> None:
        if self.market:
            self.values.set(self.market, key, text)
        else:
            self.values.set_all(key, text)

    def _on_combo(self, key: str) -> None:
        data = self.combos[key].currentData()
        self._forced_custom = False
        before = self.values.profile(self._source())
        self._write(key, data if isinstance(data, str) else "")
        self.load()
        after = self.values.profile(self._source())
        if after is ModelProfile.CUSTOM and before is not ModelProfile.CUSTOM:
            self.customized.show()

    def _on_profile(self, profile: ModelProfile) -> None:
        self.customized.hide()
        if profile is ModelProfile.CUSTOM:
            self._forced_custom = True  # 칸은 지금 값으로 남는다
            self.load()
            return
        self._forced_custom = False
        self.values.apply_profile(self.market, profile)
        self.load()

    def mark_required(self) -> None:
        """네 칸의 이름 글에는 별표가 이미 있다."""

    def show_errors(self, _errors: dict[str, str]) -> None:
        """칸은 목록 고르기라 칸 아래 글이 없다. 모델 목록이 비면 단계가 글을 보인다."""


class ModelStep(PerCoinStep):
    """S6: Claude 모델 구성(3.6). 코인마다 따로 정할 수 있다."""

    def __init__(self, values: SetupValues, prefix: str = "firstSetup") -> None:
        super().__init__(
            6,
            info_text(*MODEL_PROFILE_INFO.values()),
            values,
            (SETUP_AI_TITLE, "Ai"),
            prefix=prefix,
        )
        self.note = make_label(AI_USAGE_NOTE, f"{self.pfx}AiNote")
        set_role(self.note, theme.ROLE_SUB)
        self.note.setWordWrap(True)
        self.missing = make_label(SETUP_MODELS_MISSING, f"{self.pfx}AiModelsMissing", Tone.WARNING)
        self.missing.hide()
        self.body.addWidget(self.missing)
        self.body.addWidget(self.note)
        self.body.addStretch(1)

    def make_panel(self, index: int, keys: tuple[str, ...], market: str | None) -> QWidget:
        return AiPanel(self.values, market, self.pfx)

    def errors_for(self, market: str) -> dict[str, str]:
        return self.values.ai_errors(market)

    def extra_state(self) -> None:
        self.missing.setVisible(not self.values.models)

    def reason(self) -> str | None:
        return None  # 이 단계에는 "다음" 곁 글이 없다

    def blocked(self) -> bool:
        return not self.values.models or any(
            self.values.ai_errors(market) for market in self.values.coins
        )


class OtherStep(PerCoinStep):
    """S7: '팔지'와 감내할 손해(코인마다), 알림 보관 기간, DB 백업 날 수(전체. 3.2.3, 3.10)."""

    def __init__(self, values: SetupValues, prefix: str = "firstSetup") -> None:
        super().__init__(7, SETUP_EXAMPLE_NOTICE, values, (SETUP_SELL_TITLE, "Sell"), prefix=prefix)
        retention = Card(f"{self.area}CardRetention")
        self.retention_card = retention  # 설정 화면이 자동 시작 확인란을 이 카드에 더한다
        self.retention = RetentionChoice(self.pfx, RETENTION_LABEL)
        self.retention.changed.connect(self._on_retention)
        retention.body.addWidget(self.retention)
        self.root.addWidget(retention)
        backup = Card(f"{self.area}CardBackup")
        info = InfoIcon(SETUP_BACKUP_TITLE, SETUP_EXAMPLE_NOTICE, f"{self.pfx}BackupInfo")
        backup.body.addLayout(title_row(SETUP_BACKUP_TITLE, f"{self.pfx}BackupTitle", info))
        self.backup = QComboBox()
        self.backup.setObjectName(f"{self.pfx}BackupDays")
        self.backup.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
        self.backup.currentIndexChanged.connect(self._on_backup)
        backup.body.addWidget(self.backup)
        self.backup_error = make_label("", f"{self.pfx}BackupError", Tone.WARNING)
        self.backup_error.setWordWrap(True)
        self.backup_error.hide()
        backup.body.addWidget(self.backup_error)
        self.root.addWidget(backup)
        self.root.addStretch(1)
        self.backup_card = backup
        self.sell_card: QWidget | None = None
        first = self.root.itemAt(0)
        if first is not None and first.widget() is not None:
            self.sell_card = first.widget()  # '팔지'와 감내할 손해의 묶음(코인마다 값)
        self.set_backup_days(values.backup_days)

    def show_parts(self, *, coin_values: bool, common: bool) -> None:
        """이 단계의 두 묶음 가운데 보일 것을 고른다. `coin_values`는 '팔지'와 감내할 손해(코인마다
        값. 모의매매 화면), `common`은 알림 보관 기간과 DB 백업(공통 값. 설정 화면). 처음 설정은
        둘 다 보인다(설정 위치 명세 3.3, 3.4)."""
        if self.sell_card is not None:
            self.sell_card.setVisible(coin_values)
        self.retention_card.setVisible(common)
        self.backup_card.setVisible(common)

    def errors_for(self, market: str) -> dict[str, str]:
        return self.values.sell_errors(market)

    def extra_state(self) -> None:
        text = self.values.backup_error()
        self.backup_error.setText(text or "")
        self.backup_error.setVisible(bool(text))

    def on_enter(self) -> None:
        self.retention.set_value(self.values.retention_days)
        self.set_backup_days(self.values.backup_days)
        super().on_enter()

    def set_backup_days(self, days: int) -> None:
        """목록의 값이면 그 항목을, 아니면 그 값을 목록 맨 위의 임시 항목으로 골라 보인다(3.10)."""
        self.backup.blockSignals(True)
        self.backup.clear()
        low, high = BACKUP_DAYS_RANGE
        if days not in BACKUP_DAYS_OPTIONS:
            text = (
                backup_days_text(days)
                if low <= days <= high
                else (backup_days_out_of_range_text(days))
            )
            self.backup.addItem(text, days)
        for option in BACKUP_DAYS_OPTIONS:
            self.backup.addItem(backup_days_text(option), option)
        self.backup.setCurrentIndex(self.backup.findData(days))
        self.backup.blockSignals(False)
        if self.values.backup_days != days:  # 단계로 들어오며 채울 때는 값이 바뀌지 않는다
            self.values.backup_days = days
            self.values.changed.emit()

    def _on_retention(self) -> None:
        days = self.retention.value()
        if self.values.retention_days != days:  # 단계로 들어오며 채울 때는 값이 바뀌지 않는다
            self.values.retention_days = days
            self.values.changed.emit()

    def _on_backup(self, _index: int) -> None:
        data = self.backup.currentData()
        if isinstance(data, int):
            self.values.backup_days = data
            self.values.changed.emit()

    def blocked(self) -> bool:
        return (
            super().blocked()
            or self.values.retention_days is None
            or self.values.backup_error() is not None
        )


class KeyStep(SetupStep):
    """S8: 업비트 키(선택. 3.7). 키를 저장하지 않는다. "키 넣기"가 `key_submitted`를 낸다."""

    key_submitted = Signal(str, str, object)
    """(Access Key, Secret Key, 만든 날 `date`). 로그나 글에 찍지 않는다."""

    def __init__(self, values: SetupValues, today: Callable[[], date]) -> None:
        super().__init__(8, info_text(*KEY_INFO), (KEY_TITLE, "Key"))
        self.values = values
        self._today = today
        self.inputs = QWidget()
        form = QVBoxLayout(self.inputs)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(theme.FIELD_GAP)
        self.access, self.access_error = self._line(form, "KeyAccess", KEY_ACCESS_LABEL)
        self.secret, self.secret_error = self._line(form, "KeySecret", KEY_SECRET_LABEL)
        for edit in (self.access, self.secret):
            edit.setEchoMode(QLineEdit.EchoMode.Password)  # 가려진 칸이라 복사할 수 없다
        label = make_label(KEY_CREATED_LABEL, f"{_PREFIX}KeyCreatedLabel")
        set_role(label, theme.ROLE_SUB)
        form.addWidget(label)
        self.created = QDateEdit()
        self.created.setObjectName(f"{_PREFIX}KeyCreated")
        self.created.setCalendarPopup(True)
        self.created.setDisplayFormat("yyyy-MM-dd")
        self.created.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
        self.created.setDate(self._qdate(today()))
        form.addWidget(self.created)
        self.created_error = make_label("", f"{_PREFIX}KeyCreatedError", Tone.WARNING)
        self.created_error.hide()
        form.addWidget(self.created_error)
        self.set_button = QPushButton(KEY_SET_TEXT)
        self.set_button.setObjectName(f"{_PREFIX}KeySet")
        self.set_button.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
        self.set_button.clicked.connect(self._submit)
        form.addWidget(self.set_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.body.addWidget(self.inputs)
        self.state = make_label("", f"{_PREFIX}KeyState")
        self.state.hide()
        self.body.addWidget(self.state)
        for text, name in (
            (SETUP_KEY_NOTE_STORE, "KeyNoteStore"),
            (SETUP_KEY_NOTE_CHECK, "KeyNoteCheck"),
        ):
            note = make_label(text, f"{_PREFIX}{name}")
            set_role(note, theme.ROLE_SUB)
            note.setWordWrap(True)
            self.body.addWidget(note)
        self.body.addStretch(1)
        self._show_state()

    @staticmethod
    def _qdate(day: date) -> QDate:
        return QDate(day.year, day.month, day.day)

    def _line(self, form: QVBoxLayout, name: str, label_text: str) -> tuple[QLineEdit, QLabel]:
        label = make_label(label_text, f"{_PREFIX}{name}Label")
        set_role(label, theme.ROLE_SUB)
        form.addWidget(label)
        edit = QLineEdit()
        edit.setObjectName(f"{_PREFIX}{name}")
        edit.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
        edit.textChanged.connect(lambda _t: self._clear_errors())
        form.addWidget(edit)
        error = make_label("", f"{_PREFIX}{name}Error", Tone.WARNING)
        error.hide()
        form.addWidget(error)
        return edit, error

    def _clear_errors(self) -> None:
        for label in (self.access_error, self.secret_error, self.created_error):
            label.hide()
            label.setText("")

    def set_key_state(self, present: bool, created: str | None = None) -> None:
        """키가 이미 있을 때(처음 설정을 마치지 않고 닫은 뒤 다시 켠 경우)의 모습."""
        self.values.key_present = present
        self.values.key_created = created
        self._show_state()

    def _show_state(self) -> None:
        present = self.values.key_present or self.values.key_entry is not None
        self.inputs.setVisible(not present)
        self.state.setVisible(present)
        if present:
            created = self.values.key_created
            self.state.setText(f"상태: {setup_key_state_text(created, key_expires(created))}")

    def _submit(self) -> None:
        access, secret = self.access.text().strip(), self.secret.text().strip()
        qdate = self.created.date()
        created = date(qdate.year(), qdate.month(), qdate.day())
        ok = True
        for value, label in ((access, self.access_error), (secret, self.secret_error)):
            if not key_shape_ok(value):
                label.setText(KEY_SHAPE_ERROR)
                label.show()
                ok = False
        if created > self._today():
            self.created_error.setText(KEY_DATE_ERROR)
            self.created_error.show()
            ok = False
        if not ok:
            return
        self.values.key_entry = KeyEntry(access, secret, created)
        self.values.key_created = created.isoformat()
        self.secret.clear()
        self.access.clear()
        self._show_state()
        self.values.changed.emit()
        self.key_submitted.emit(access, secret, created)


def key_expires(created: str | None) -> str | None:
    """만료일은 만든 날 + 365일이다(3.7, PPT 40장)."""
    if not created:
        return None
    return (date.fromisoformat(created) + timedelta(days=365)).isoformat()


class SummaryStep(SetupStep):
    """S9: 요약 표, 꼭 읽을 글, "모의매매 시작"(3.8). 시작은 틀의 "다음" 단추가 맡는다."""

    edit_requested = Signal(int)

    def __init__(self, values: SetupValues, others_ok: Callable[[], bool]) -> None:
        super().__init__(9, FIRST_SETUP_INTRO)
        self.values = values
        self._others_ok = others_ok
        table = Card("setupSummary")
        grid = QGridLayout()
        grid.setHorizontalSpacing(theme.FIELD_GAP)
        grid.setVerticalSpacing(theme.FIELD_GAP)
        grid.setColumnStretch(1, 1)
        for column, head in enumerate(("항목", "값")):
            label = make_label(head, f"setupSummaryHead{column}")
            set_role(label, theme.ROLE_GROUP)
            grid.addWidget(label, 0, column)
        self.names: dict[str, QLabel] = {}
        self.cells: dict[str, QLabel] = {}
        self.edits: dict[str, QPushButton] = {}
        for row, (key, title, step) in enumerate(SETUP_SUMMARY_ROWS, start=1):
            name = make_label(title, f"setupSummaryName_{key}")
            name.setWordWrap(True)
            value = make_label("", f"setupSummaryValue_{key}")
            value.setWordWrap(True)
            value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            edit = QPushButton(SETUP_EDIT_TEXT)
            edit.setObjectName(f"setupSummaryEdit_{key}")
            edit.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
            edit.clicked.connect(lambda _c=False, n=step: self.edit_requested.emit(n))
            grid.addWidget(name, row, 0, Qt.AlignmentFlag.AlignTop)
            grid.addWidget(value, row, 1)
            grid.addWidget(edit, row, 2, Qt.AlignmentFlag.AlignTop)
            self.names[key], self.cells[key], self.edits[key] = name, value, edit
        table.body.addLayout(grid)
        self.root.addWidget(table)
        notices = Card("firstSetupNotices")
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
            "firstSetupNoticesInfo",
        )
        notices.body.addLayout(title_row(NOTICES_TITLE, "firstSetupNoticesTitle", info))
        self.read = QCheckBox(READ_LABEL)
        self.read.setObjectName("firstSetupRead")
        self.read.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
        self.read.toggled.connect(self._on_read)
        notices.body.addWidget(self.read)
        self.root.addWidget(notices)
        self.root.addStretch(1)
        self.names_of: dict[str, str] = {}

    def _on_read(self, checked: bool) -> None:
        self.values.read = checked
        self.values.changed.emit()

    def on_enter(self) -> None:
        self.read.blockSignals(True)
        self.read.setChecked(self.values.read)
        self.read.blockSignals(False)
        self.refresh()

    def blocked(self) -> bool:
        return not self.values.read or not self._others_ok()

    def reason(self) -> str | None:
        return START_REASON if self.blocked() else None

    # --- 줄의 글 ---

    def refresh(self) -> None:
        for key, text in self.rows().items():
            self.cells[key].setText(text)

    def rows(self) -> dict[str, str]:
        """줄마다의 값 글(앞 단계의 값 그대로. 코인마다 값이 다르면 코인마다 줄)."""
        v = self.values
        coins = v.coins
        if not coins:
            return {}
        symbol = {m: coin_label(m) for m in coins}

        def per_coin(step: int, text: Callable[[str], str]) -> str:
            if not v.differs(step):
                return text(coins[0])
            return "\n".join(f"{symbol[m]}: {text(m)}" for m in coins)

        def won(text: str) -> str:
            value, _ = parse_integer(text)
            return f"{value:,}원" if value is not None else text

        def pct(text: str) -> str:
            try:
                return f"{percent_text(Decimal(text.strip()))}%"
            except ArithmeticError:
                return text

        def buy(m: str) -> str:
            method = TradeMethod(v.get(m, METHOD))
            first_key = FIRST if method is TradeMethod.TREND else MR_FIRST
            first = "첫 매수" if method is TradeMethod.TREND else "평균회귀 첫 매수"
            return (
                f"{TRADE_METHOD_TITLES[method]}, {first} {pct(v.get(m, first_key))}, "
                f"추가 {pct(v.get(m, ADD))}, 허용 범위 {pct(v.get(m, TOLERANCE))}"
            )

        def limits_coin(m: str) -> str:
            return f"손절 {pct(v.get(m, STOP))}, 주문 간격 {v.get(m, INTERVAL)}초"

        pause = PAUSE_STOP_LOSS_TITLES[PauseStopLoss(v.pause_stop)] if v.pause_stop else ""
        daily = f"하루 손실 한도 {won(v.daily_loss)}"
        paused = f"'멈춤' 중 {pause}"
        if v.differs(4):
            limits = per_coin(4, limits_coin) + "\n" + f"{daily}, {paused}"
        else:
            m = coins[0]
            stop, interval = pct(v.get(m, STOP)), v.get(m, INTERVAL)
            limits = f"손절 {stop}, {daily}, 주문 간격 {interval}초, {paused}"

        unit = CANDLE_UNIT_TITLES[CandleUnit(v.candle_unit)] if v.candle_unit else ""
        if v.differs(5):
            candle = "\n".join(f"{symbol[m]}: {unit}, {v.get(m, COUNT)}개" for m in coins)
        else:
            candle = f"{unit}, {v.get(coins[0], COUNT)}개"

        def model(m: str) -> str:
            choices = v.ai_choices(m)
            if choices is None:
                return ""
            body = ", ".join(
                f"{AI_SLOT_TITLES[slot]} {choices[slot].model}·{choices[slot].effort.value}"
                for slot in AI_ORDER
            )
            return f"{v.profile(m).value}({body})"

        def sell(m: str) -> str:
            answer = "예" if v.get(m, MR_SELL) == "yes" else "아니오"
            return f"'팔지' {answer}, 감내할 손해 {pct(v.get(m, MR_LOSS))}"

        retention = f"알림 보관 {v.retention_days}일"
        other_tail = f"{retention}, DB 백업 {backup_days_text(v.backup_days)}"
        if v.differs(7):
            other = per_coin(7, sell) + "\n" + other_tail
        else:
            other = f"{sell(coins[0])}, {other_tail}"
        key = SETUP_KEY_NONE
        if v.key_present or v.key_entry is not None:
            created = v.key_created
            key = setup_key_state_text(created, key_expires(created))
        names = self.names_of
        coin_lines = "  ".join(
            f"{i}. {symbol[m]}{(' ' + names[m]) if m in names else ''}"
            for i, m in enumerate(coins, start=1)
        )
        ratios = ", ".join(f"{symbol[m]} {pct(v.ratios.get(m, ''))}" for m in coins)
        return {
            "coins": coin_lines,
            "budget": f"{won(v.budget)} / {won(v.paper_funds)}",
            "ratios": ratios,
            "buy": per_coin(3, buy),
            "limits": limits,
            "candle": candle,
            "model": per_coin(6, model),
            "other": other,
            "key": key,
        }
