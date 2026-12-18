"""처음 설정의 단계 화면 틀(SCR-01. 처음 설정 명세 3.2.1, 3.3).

- 위: 제목 `setupTitle`("처음 설정"), 단계 표시 `setupProgress`("{n}/9 · {단계 이름}"), 그 곁의 'ⓘ'
  `setupInfo`(그 단계의 안내 글).
- 가운데: 단계 하나만 보이는 `setupScroll`(넘치면 가운데만 세로로 넘어간다. 3.9).
- 아래: "이전" `setupBack`(S1에는 없다), "건너뛰기" `setupSkip`(S8에만), "다음" `setupNext`(S9는
  "모의매매 시작"). "다음"이 흐릴 때 단추 곁에 까닭 한 줄 `setupReason`이 보인다.

단계 사이의 값은 메모리의 `SetupValues`에 있다. 틀은 거래소를 부르지 않고 `actions`로 시세 읽기를
청한다: S1을 열 때 한 번, "새로 고침", S1이 보이는 동안 `QUOTE_REFRESH_SECONDS`마다. 다른 단계를
보거나 창을 최소화하거나 숨기면 읽지 않는다.

S5 뒤에 단계를 더하는 자리는 `add_step`이다(S6~S9는 다음 번호가 붙인다). 마지막 단계에서 "다음"을
누르면 `step_done`(S9는 `start_requested`)이 나고 틀은 더 가지 않는다.
"""

from collections.abc import Callable
from datetime import date

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from coin_report_trader.core import (
    QUOTE_REFRESH_SECONDS,
    CoinQuoteListView,
    Market,
    SettingsView,
)
from coin_report_trader.core.ports import UiActions
from coin_report_trader.ui import theme
from coin_report_trader.ui.cards import title_row
from coin_report_trader.ui.info_icon import InfoIcon
from coin_report_trader.ui.setup_coin_step import CoinStep
from coin_report_trader.ui.setup_rest_steps import KeyStep, ModelStep, OtherStep, SummaryStep
from coin_report_trader.ui.setup_step import SetupStep
from coin_report_trader.ui.setup_steps import BudgetStep, BuyStep, CandleStep, LimitStep
from coin_report_trader.ui.setup_values import SetupValues
from coin_report_trader.ui.state import PickerMode
from coin_report_trader.ui.texts import (
    SETUP_BACK_TEXT,
    SETUP_NEXT_TEXT,
    SETUP_SKIP_TEXT,
    SETUP_START_TEXT,
    SETUP_STEP_COUNT,
    SETUP_STEP_NAMES,
    SETUP_TITLE,
    setup_progress_text,
)
from coin_report_trader.ui.widgets import make_label, set_role

SKIPPABLE_STEPS = frozenset({8})
"""'건너뛰기'가 있는 단계(S8. 3.2.1)."""


def _button(text: str, name: str) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName(name)
    button.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
    return button


class SetupFlow(QWidget):
    """단계 화면의 틀. 단계 하나만 보인다."""

    step_done = Signal(int)
    """마지막으로 더해진 단계에서 "다음"을 눌렀다(틀은 더 가지 않는다)."""
    start_requested = Signal(object)
    """S9에서 "모의매매 시작"을 눌렀다. 값은 모든 단계의 값을 담은 `SetupResult` 하나다. 모든 단계의
    검사를 지나고 읽음을 골랐을 때만 한 번 난다. 저장은 받는 쪽이 한다."""
    key_submitted = Signal(str, str, object)
    """S8에서 "키 넣기"를 눌렀다(Access Key, Secret Key, 만든 날). 이 틀은 키를 저장하지 않는다."""
    skipped = Signal(int)

    def __init__(
        self,
        actions: UiActions | None = None,
        today: Callable[[], date] = date.today,
        *,
        retry_asks_markets: bool = True,
    ) -> None:
        super().__init__()
        self.setObjectName("setupFlow")
        self._actions = actions
        self._retry_asks_markets = retry_asks_markets  # 창 안에서는 창이 코인 목록을 다시 받는다
        self.values = SetupValues()
        self.steps: list[SetupStep] = []
        self._index = 0
        self._locked = False
        self._busy = False
        self._restart = False

        self.title = make_label(SETUP_TITLE, "setupTitle")
        set_role(self.title, theme.ROLE_TITLE)
        self.progress = make_label("", "setupProgress")
        set_role(self.progress, theme.ROLE_GROUP)
        self.info = InfoIcon(SETUP_TITLE, "", "setupInfo")
        self._stack = QStackedWidget()
        self.scroll = QScrollArea()
        self.scroll.setObjectName("setupScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setWidget(self._stack)
        self.reason_label = make_label("", "setupReason")
        set_role(self.reason_label, theme.ROLE_SUB)
        self.reason_label.setWordWrap(True)
        self.back = _button(SETUP_BACK_TEXT, "setupBack")
        self.skip = _button(SETUP_SKIP_TEXT, "setupSkip")
        self.next = _button(SETUP_NEXT_TEXT, "setupNext")
        set_role(self.next, theme.ROLE_PRIMARY)  # 한 단계의 주된 단추(S9에서는 "모의매매 시작")
        self.back.clicked.connect(self.go_back)
        self.skip.clicked.connect(self._on_skip)
        self.next.clicked.connect(self.go_next)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*([theme.SCREEN_PADDING] * 4))
        layout.setSpacing(theme.CARD_GAP)
        layout.addWidget(self.title)
        head = title_row("", "setupHead", None)
        head.insertWidget(0, self.progress)
        head.insertWidget(1, self.info)
        layout.addLayout(head)
        layout.addWidget(self.scroll, 1)
        foot = QHBoxLayout()
        foot.setSpacing(theme.FIELD_GAP)
        foot.addWidget(self.reason_label, 1)
        foot.addWidget(self.back)
        foot.addWidget(self.skip)
        foot.addWidget(self.next)
        layout.addLayout(foot)

        self.coin_step = CoinStep()
        self.add_step(self.coin_step)
        for step in (
            BudgetStep(self.values),
            BuyStep(self.values),
            LimitStep(self.values),
            CandleStep(self.values),
            ModelStep(self.values),
            OtherStep(self.values),
        ):
            self.add_step(step)
        self.key_step = KeyStep(self.values, today)
        self.add_step(self.key_step)
        self.summary = SummaryStep(self.values, self._earlier_steps_ok)
        self.add_step(self.summary)
        self.key_step.key_submitted.connect(self.key_submitted)
        self.summary.edit_requested.connect(self._edit)

        self.coin_step.changed.connect(self._on_coins)
        self.coin_step.refresh_requested.connect(self.refresh_quotes)
        self.coin_step.retry_requested.connect(self._on_retry)
        self.values.changed.connect(self._refresh_buttons)

        self.timer = QTimer(self)
        self.timer.setInterval(QUOTE_REFRESH_SECONDS * 1000)
        self.timer.timeout.connect(self._on_tick)
        self.timer.start()
        self._show_step(0, enter=False)

    # --- 단계 ---

    def add_step(self, step: SetupStep) -> None:
        """다음 번호의 단계를 맨 뒤에 더한다(번호는 `len(steps) + 1`이어야 한다)."""
        if step.number != len(self.steps) + 1:
            expected = len(self.steps) + 1
            raise ValueError(f"다음 단계의 번호는 {expected}이어야 합니다: {step.number}")
        self.steps.append(step)
        self._stack.addWidget(step)
        step.changed.connect(self._refresh_buttons)

    def set_confirm_handler(self, handler: Callable[[str, str, str], bool] | None) -> None:
        """단계의 확인 창을 창의 확인 처리로 돌린다(M4 명세 3.2.2). `None`이면 진짜 창이다."""
        for step in self.steps:
            step.confirm_handler = handler

    @property
    def current(self) -> SetupStep:
        return self.steps[self._index]

    def current_number(self) -> int:
        return self._index + 1

    def set_restart(self, restart: bool) -> None:
        """처음부터 다시 시작이면 S7의 공통 값(알림 보관 기간, DB 백업)과 S8(키)을 숨기고 건너뛴다
        (지금 저장된 값을 그대로 둔다. 설정 위치 명세 3.4, 3.6, 7절의 8). 켜면 S1부터 다시 본다."""
        changed = restart != self._restart
        self._restart = restart
        other = self.steps[6]
        if isinstance(other, OtherStep):
            other.show_parts(coin_values=True, common=not restart)
        if changed and restart:
            self._show_step(0)
        else:
            self._refresh_buttons()

    def _hidden(self, index: int) -> bool:
        return self._restart and self.steps[index] is self.key_step

    def go_next(self) -> None:
        step = self.current
        if step.blocked() or self._locked:
            return
        if self._index + 1 < len(self.steps):
            target = self._index + 1
            if self._hidden(target):
                target += 1
            self._show_step(target)
        elif step.number == SETUP_STEP_COUNT:
            result = self.values.result()
            if result is not None and not self._busy and not self._locked:
                self.set_start_busy(True)
                self.start_requested.emit(result)
        else:
            self.step_done.emit(step.number)

    def _earlier_steps_ok(self) -> bool:
        """S9의 시작 검사: S1~S7이 모두 받는 값이다(S8은 건너뛸 수 있다)."""
        return not any(step.blocked() for step in self.steps[:7])

    def _edit(self, number: int) -> None:
        """요약 표의 "고치기": 그 단계로 간다(값은 그대로다)."""
        self._show_step(number - 1)

    def show_first_error(self) -> None:
        """저장 뒤 검사에 걸린 칸이 있는 맨 앞 단계(S1~S7)를 보인다. 걸린 칸이 없으면 그대로다."""
        for index, step in enumerate(self.steps[:7]):
            if step.blocked():
                if index != self._index:
                    self._show_step(index)
                return

    def set_locked(self, locked: bool) -> None:
        """설정을 읽는 중이거나 읽지 못했을 때: "다음"과 "모의매매 시작"을 누를 수 없다(3.4)."""
        self._locked = locked
        self._refresh_buttons()

    def set_start_busy(self, busy: bool) -> None:
        """시작을 보낸 뒤 저장 결과가 올 때까지 "모의매매 시작"을 흐리게 한다(두 번 보내지 않는다).
        결과가 오면(성공이든 오류든) 받는 쪽이 끈다."""
        self._busy = busy
        self._refresh_buttons()

    def load_saved(self, view: SettingsView) -> None:
        """저장된 설정으로 값을 채운다(예전 기록의 처음 설정. 3.4.4). 단계 하나를 다시 그린다."""
        self.coin_step.set_picks(view.coins)
        self.values.load_saved(view)
        self.current.on_enter()
        self._refresh_buttons()

    def set_key_state(self, present: bool, created: str | None = None) -> None:
        """키가 이미 있는지(처음 설정을 마치지 않고 닫은 뒤 다시 켠 경우)를 S8에 알린다."""
        self.key_step.set_key_state(present, created)

    def go_back(self) -> None:
        if self._index > 0:
            target = self._index - 1
            if self._hidden(target) and target > 0:
                target -= 1
            self._show_step(target)

    def _on_skip(self) -> None:
        self.skipped.emit(self.current.number)
        if self._index + 1 < len(self.steps):
            self._show_step(self._index + 1)

    def _show_step(self, index: int, *, enter: bool = True) -> None:
        if enter:
            self.current.on_leave()
        self._index = index
        step = self.current
        self._stack.setCurrentWidget(step)
        self.scroll.verticalScrollBar().setValue(0)
        name = SETUP_STEP_NAMES[step.number - 1]
        self.progress.setText(setup_progress_text(step.number, name))
        self.info.set_info(step.info, name)
        step.on_enter()
        self._refresh_buttons()
        if step is self.coin_step:
            self.refresh_quotes()

    def _refresh_buttons(self) -> None:
        step = self.current
        reason = step.reason()
        number = step.number
        self.back.setVisible(number > 1)
        self.skip.setVisible(number in SKIPPABLE_STEPS)
        self.next.setText(SETUP_START_TEXT if number == SETUP_STEP_COUNT else SETUP_NEXT_TEXT)
        last = number == SETUP_STEP_COUNT
        self.next.setEnabled(not step.blocked() and not self._locked and not (last and self._busy))
        self.reason_label.setText(reason or "")
        self.reason_label.setVisible(reason is not None)

    def _on_coins(self) -> None:
        self.values.set_coins(self.coin_step.picks())
        self._refresh_buttons()

    # --- 시세 읽기(3.3) ---

    def set_markets(self, markets: tuple[Market, ...]) -> None:
        self.coin_step.set_markets(markets)
        self.summary.names_of = {market.market: market.name for market in markets}

    def show_mode(self, mode: PickerMode) -> None:
        self.coin_step.show_mode(mode)

    def set_quotes(self, view: CoinQuoteListView) -> None:
        self.coin_step.set_quotes(view)

    def _may_read(self) -> bool:
        """S1이 보이고 창이 최소화되거나 숨겨지지 않았을 때만 읽는다."""
        if self._actions is None or self.current is not self.coin_step or not self.isVisible():
            return False
        return not self.window().isMinimized()

    def refresh_quotes(self) -> None:
        if self._may_read():
            self._actions.refresh_coin_quotes()

    def _on_tick(self) -> None:
        self.refresh_quotes()

    def _on_retry(self) -> None:
        if self._actions is not None and self._retry_asks_markets:
            self._actions.refresh_markets()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self.current is self.coin_step:
            self.refresh_quotes()
