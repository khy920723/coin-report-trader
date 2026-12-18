"""매매 설정 묶음: 모의매매 화면의 `paperSet…`과 매매(실거래) 화면의 `liveSet…`(설정 위치 명세 3.3,
3.7, 3.8, 화면 설계서 18, 19).

두 묶음은 처음 설정의 단계와 같은 칸을 쓴다(코인 표, 예산과 투자 비율, 매수 방식, 손절과 한도, 봉,
모델, '팔지'와 감내할 손해). 설정 화면에는 공통 값(알림 보관 기간, DB 백업, 윈도우 시작 시 실행)만
남는다. 이 묶음은 동작을 직접 부르지 않고(시세 읽기만 `actions`로 청한다) 신호만 낸다.

- `PaperSetForm`: "저장"을 누르면 `save_requested(coins, days, candle_unit, trade)`가 난다. 가상
  자금 칸은 `funds_editable`일 때만 열리고 그 곁에 "줄일 수 있는 가장 작은 값"이 보인다.
- `LiveSetForm`: "저장"을 누르면 `save_requested(LiveTradeSettings)`가 난다. 가상 자금 칸이 없고,
  예산, 코인별 투자 비율, 하루 손실 한도는 비워 둘 수 있다. 칸은 `values_editable`일 때만 열리고,
  예산과 코인별 투자 비율은 `budget_editable`일 때만 열린다(실거래가 돌면 둘 다 흐리다).

객체 이름: 묶음 `{prefix}Form`, "저장" `{prefix}Save`, "되돌리기" `{prefix}Revert`, 결과 글
`{prefix}Message`, 저장 뒤 검사 글(칸으로 나뉘지 않는 것) `{prefix}SaveErrors`. 칸은
`{prefix}Budget`, `{prefix}PaperFunds`, `{prefix}CoinRatio_<m>`, `{prefix}Method…` 같은 처음 설정의
칸 이름에서 앞머리만 바꾼 것이다.
"""

import dataclasses
from collections.abc import Callable, Mapping
from decimal import Decimal

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from coin_report_trader.core import (
    QUOTE_REFRESH_SECONDS,
    CoinQuoteListView,
    LiveSettings,
    LiveTradeSettings,
    Market,
    SettingsView,
)
from coin_report_trader.core.ports import UiActions
from coin_report_trader.ui import theme
from coin_report_trader.ui.setup_coin_step import CoinStep
from coin_report_trader.ui.setup_rest_steps import ModelStep, OtherStep
from coin_report_trader.ui.setup_step import SetupStep
from coin_report_trader.ui.setup_steps import BudgetStep, BuyStep, CandleStep, LimitStep
from coin_report_trader.ui.setup_values import SetupValues
from coin_report_trader.ui.state import Message, PickerMode, Tone
from coin_report_trader.ui.texts import REVERT_TEXT, SAVE_TEXT
from coin_report_trader.ui.trade_fields import money_text, parse_integer, percent_text
from coin_report_trader.ui.widgets import make_label, set_dim, set_role, show_message

PAPER_PREFIX = "paperSet"
LIVE_PREFIX = "liveSet"
_PLACEHOLDER_RATIO = "1"


def load_live(values: SetupValues, settings: LiveTradeSettings) -> None:
    """실거래의 저장된(또는 복사한 시작) 값으로 칸의 값을 채운다. 예산, 투자 비율, 하루 손실 한도는
    저장된 것만 채우고 없으면 비운다(설정 위치 명세 3.9)."""
    values.live = True
    view = SettingsView(
        settings.coins,
        None,
        True,
        candle_unit=settings.candle_unit,
        trade=settings.trade,
    )
    values.load_saved(view)
    live = settings.live
    values.budget = money_text(live.budget) if live.budget is not None else ""
    limit = live.daily_loss_limit
    values.daily_loss = money_text(limit) if limit is not None else ""
    values.ratios = {
        m: percent_text(live.coin_ratios[m]) for m in settings.coins if m in live.coin_ratios
    }
    values.changed.emit()


def live_result(values: SetupValues) -> LiveTradeSettings | None:
    """칸이 모두 받는 값이면 `LiveTradeSettings`를 만든다(비운 예산, 투자 비율, 하루 손실 한도는
    `LiveSettings`에서 없는 값이다). 아니면 `None`."""
    budget_text, daily_text, ratios = values.budget, values.daily_loss, dict(values.ratios)
    live_budget = values.budget_value()
    live_daily = None if not daily_text.strip() else values.daily_loss
    live_ratios = {m: values.ratio_value(m) for m in values.coins if ratios.get(m, "").strip()}
    try:
        if not budget_text.strip():
            values.budget = "100,000"
        if not daily_text.strip():
            values.daily_loss = "1"
        values.ratios = {
            m: (ratios[m] if ratios.get(m, "").strip() else _PLACEHOLDER_RATIO)
            for m in values.coins
        }
        result = values.result()
    finally:
        values.budget, values.daily_loss, values.ratios = budget_text, daily_text, ratios
    if result is None or any(ratio is None for ratio in live_ratios.values()):
        return None
    daily = None
    if live_daily is not None:
        number, error = parse_integer(live_daily)
        if error is not None:
            return None
        daily = Decimal(number)
    trade = dataclasses.replace(
        result.trade,
        budget=Decimal(live_budget) if live_budget is not None else Decimal(0),
        coin_ratios={m: r for m, r in live_ratios.items() if r is not None},
        daily_loss_limit=daily if daily is not None else Decimal(0),
    )
    return LiveTradeSettings(
        coins=result.coins,
        candle_unit=result.candle_unit,
        trade=trade,
        live=LiveSettings(
            budget=Decimal(live_budget) if live_budget is not None else None,
            coin_ratios={m: r for m, r in live_ratios.items() if r is not None},
            daily_loss_limit=daily,
        ),
    )


class TradeForm(QWidget):
    """두 묶음의 바탕. 칸을 읽을 수 있을 때만(`active`) 값이 채워지고 고칠 수 있다."""

    retry_requested = Signal()

    def __init__(self, prefix: str, actions: UiActions | None, *, live: bool) -> None:
        super().__init__()
        self._prefix = prefix
        self._actions = actions
        self._live = live
        self._active = False
        self.setObjectName(f"{prefix}Form")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.CARD_GAP)
        self._save_errors = make_label("", f"{prefix}SaveErrors", Tone.WARNING)
        self._save_errors.setWordWrap(True)
        self._save_errors.hide()
        layout.addWidget(self._save_errors)

        self._body = QWidget()
        self._body.setObjectName(f"{prefix}Body")
        body = QVBoxLayout(self._body)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(theme.CARD_GAP)
        self.values = SetupValues()
        self.coin_step = CoinStep(prefix)
        self.budget_step = BudgetStep(self.values, prefix)
        self.buy_step = BuyStep(self.values, prefix)
        self.limit_step = LimitStep(self.values, prefix)
        self.candle_step = CandleStep(self.values, prefix)
        self.model_step = ModelStep(self.values, prefix)
        self.other_step = OtherStep(self.values, prefix)
        self.other_step.show_parts(coin_values=True, common=False)
        if live:
            self.budget_step.set_live_mode()
            self.limit_step.set_live_mode()
        else:
            self.budget_step.set_funds_locked(True)  # 사용자 멈춤 중에만 열린다(3.5)
        self.steps: list[SetupStep] = [
            self.coin_step,
            self.budget_step,
            self.buy_step,
            self.limit_step,
            self.candle_step,
            self.model_step,
            self.other_step,
        ]
        for step in self.steps:
            body.addWidget(step)
            step.changed.connect(self._update_save)
        layout.addWidget(self._body)

        self._message = make_label("", f"{prefix}Message")
        self._message.hide()
        self._save = QPushButton(SAVE_TEXT)
        self._save.setObjectName(f"{prefix}Save")
        set_role(self._save, theme.ROLE_PRIMARY)
        self._save.clicked.connect(self._on_save)
        self._revert = QPushButton(REVERT_TEXT)
        self._revert.setObjectName(f"{prefix}Revert")
        self._revert.clicked.connect(self._on_revert)
        row = QHBoxLayout()
        row.addWidget(self._message, 1)
        row.addWidget(self._revert)
        row.addWidget(self._save)
        layout.addLayout(row)

        self.coin_step.changed.connect(self._on_picks)
        self.coin_step.retry_requested.connect(self.retry_requested)
        self.coin_step.refresh_requested.connect(self.refresh_quotes)
        self.values.changed.connect(self._update_save)
        self.timer = QTimer(self)
        self.timer.setInterval(QUOTE_REFRESH_SECONDS * 1000)
        self.timer.timeout.connect(self.refresh_quotes)
        self.timer.start()
        self._values_editable = True
        self._budget_editable = True
        self._update_save()

    # --- 창이 부르는 것 ---

    def set_confirm_handler(self, handler: Callable[[str, str, str], bool] | None) -> None:
        for step in self.steps:
            step.confirm_handler = handler

    def set_markets(self, markets: tuple[Market, ...]) -> None:
        self.coin_step.set_markets(markets)

    def set_quotes(self, view: CoinQuoteListView) -> None:
        self.coin_step.set_quotes(view)

    def show_mode(self, picker: PickerMode) -> None:
        self.coin_step.show_mode(picker)

    def set_message(self, message: Message | None) -> None:
        show_message(self._message, message)

    def coins_widget(self) -> QWidget:
        """코인 고르기(알림 A-16, A-31이 가는 곳)."""
        return self.coin_step

    def first_error_widget(self) -> QWidget | None:
        """걸린 칸 가운데 맨 위의 것(알림 A-15가 가는 곳). 없으면 `None`."""
        for step in self.steps:
            if step.reason() is not None:
                return step
        if not self._save_errors.isHidden():
            return self._save_errors
        return None

    def show_errors(self, errors: Mapping[str, str]) -> None:
        """저장 뒤 검사에 걸린 글(`SaveResult.field_errors`)을 칸 아래에 보인다. 칸으로 나뉘지 않는
        글은 묶음 위에 모은다. 비면 걷는다."""
        mine = {}
        for key, text in errors.items():
            name = key.removeprefix("live_") if self._live else key
            if self._live and not key.startswith("live_"):
                continue
            if not self._live and key.startswith("live_"):
                continue
            mine[name] = text
        rest = self.values.set_server_errors(mine)
        lines = [text for text in rest.values() if text]
        self._save_errors.setText("\n".join(lines))
        self._save_errors.setVisible(bool(lines))

    # --- 시세 읽기 ---

    def _may_read(self) -> bool:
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

    def _fill(self) -> None:  # 아래 두 묶음이 정한다
        raise NotImplementedError

    def _result(self):  # 아래 두 묶음이 정한다
        raise NotImplementedError

    def _emit(self, result) -> None:
        raise NotImplementedError

    def _ready(self) -> bool:
        return (
            self._active
            and self._values_editable
            and not any(step.blocked() for step in self.steps)
            and self._result() is not None
        )

    def _update_save(self) -> None:
        self._save.setEnabled(self._ready())
        self._revert.setEnabled(self._active)

    def _on_picks(self) -> None:
        self.values.set_coins(self.coin_step.picks())
        for step in self.steps[1:]:
            step.on_enter()
        self._update_save()

    def _fill_steps(self) -> None:
        for step in self.steps:
            step.on_enter()
        self._update_save()

    def _on_revert(self) -> None:
        if not self._revert.isEnabled():
            return
        self._fill()
        self._update_save()

    def _on_save(self) -> None:
        if not self._save.isEnabled():
            return
        result = self._result()
        if result is not None:
            self._emit(result)

    def _dim(self, active: bool, editable: bool) -> None:
        """칸이 흐린 때를 반영한다(흐려도 'ⓘ'는 듣는다). 잠금은 `apply_locks`가 다시 맞춘다."""
        set_dim(self._body, not (active and editable))
        self.apply_locks()
        self._update_save()

    def apply_locks(self) -> None:  # 아래 두 묶음이 더한다
        """`set_dim`이 칸을 다시 켠 뒤 칸마다의 잠금을 다시 맞춘다."""


class PaperSetForm(TradeForm):
    """모의매매 설정 묶음(3.3). 가상 자금 칸은 사용자 멈춤 중에만 열린다(3.5)."""

    save_requested = Signal(object, int, object, object)

    def __init__(self, actions: UiActions | None = None) -> None:
        super().__init__(PAPER_PREFIX, actions, live=False)
        self._saved: SettingsView | None = None
        self._live_running = False
        self._funds_editable = False
        self._funds_floor: Decimal | None = None

    def load_saved(self, view: SettingsView) -> None:
        self._saved = view
        if self._active:
            self._fill()
        self._update_save()

    def _fill(self) -> None:
        view = self._saved
        if view is None:
            return
        self.coin_step.set_picks(view.coins)
        self.values.load_saved(view)
        self._fill_steps()

    def set_state(
        self,
        *,
        active: bool,
        live_running: bool,
        funds_editable: bool,
        funds_floor: Decimal | None,
    ) -> None:
        """`active`는 설정을 읽고 처음 설정을 마친 때다. 실거래 중에는 새 코인, 매매 방식, 봉 개수가
        흐리다(M5 명세 3.7.4). 가상 자금은 실거래 중에도 흐리다(3.3)."""
        if active and not self._active:
            self._active = True
            self._fill()
        elif not active:
            self.coin_step.set_picks(())
        self._active = active
        self._live_running = live_running
        self._funds_editable = funds_editable and not live_running
        self._funds_floor = funds_floor
        self._dim(active, True)

    def apply_locks(self) -> None:
        self.coin_step.set_adding_locked(self._live_running)
        self.buy_step.set_method_locked(self._live_running)
        self.candle_step.set_locked(self._live_running)
        self.budget_step.set_funds_locked(not (self._active and self._funds_editable))
        self.budget_step.set_funds_floor(
            self._funds_floor if self._active and self._funds_editable else None
        )

    def _result(self):
        return self.values.result()

    def _emit(self, result) -> None:
        self.save_requested.emit(
            result.coins, self.values.retention_days, result.candle_unit, result.trade
        )


class LiveSetForm(TradeForm):
    """실거래 매매 설정 묶음(3.7, 3.8)."""

    save_requested = Signal(object)

    def __init__(self, actions: UiActions | None = None) -> None:
        super().__init__(LIVE_PREFIX, actions, live=True)
        self._start: LiveTradeSettings | None = None
        self._budget_ok = True

    def load_settings(self, settings: LiveTradeSettings) -> None:
        """저장된 값 또는 복사한 시작값(3.9)으로 칸을 채운다(고치던 값은 버린다)."""
        self._start = settings
        if self._active:
            self._fill()
        self._update_save()

    def _fill(self) -> None:
        settings = self._start
        if settings is None:
            return
        self.coin_step.set_picks(settings.coins)
        load_live(self.values, settings)
        self._fill_steps()

    def set_state(self, *, active: bool, values_editable: bool, budget_editable: bool) -> None:
        if active and not self._active:
            self._active = True
            self._fill()
        elif not active:
            self.coin_step.set_picks(())
        self._active = active
        self._values_editable = values_editable
        self._budget_editable = budget_editable
        self._dim(active, values_editable)

    def apply_locks(self) -> None:
        self.budget_step.set_budget_locked(
            not (self._active and self._values_editable and self._budget_editable)
        )

    def _result(self):
        return live_result(self.values)

    def _emit(self, result) -> None:
        self.save_requested.emit(result)

    def is_empty_start(self) -> bool:
        return self._start is None


__all__ = ["LiveSetForm", "PaperSetForm", "TradeForm", "live_result", "load_live"]
