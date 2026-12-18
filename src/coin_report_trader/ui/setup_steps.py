"""처음 설정 S2~S5: 예산과 투자 비율, 매수 비율, 손절과 한도, 봉 단위와 개수(처음 설정 명세
3.2, 3.5, 3.9. PPT 5-1 판 5의 31~37장).

칸 앞머리는 `firstSetup`이고 코인마다 칸은 `firstSetup{칸}_{마켓 코드}`다(코인마다 따로 정하기를
끈 단계의 칸 한 벌에는 뒤가 없다). 값은 `SetupValues`에 있고 화면은 글만 읽고 쓴다.

- S2: `firstSetupBudget`, `firstSetupPaperFunds`, `setupBudgetNote`, 코인마다
  `firstSetupCoinRatio_<m>`와 `firstSetupCoinBudget_<m>`, `firstSetupCoinRatioSum`,
  `firstSetupCoinRatioSumError`, 최소 예산 글 `firstSetupMinBudgetHint`.
- S3: 확인란 `setupPerCoin3`, 칸 `firstSetupMethod[_<m>]_<값>`, `firstSetupFirstRatio`,
  `firstSetupMrFirstRatio`, `firstSetupAddRatio`, `firstSetupTolerance`(코인마다는 `_<m>`),
  코인마다 금액 `firstSetupCoinBuy_<m>`, 최소 예산 글 `firstSetupBuyMinBudgetHint`.
- S4: `setupPerCoin4`, `firstSetupStopRatio`, `firstSetupOrderInterval`(코인마다는 `_<m>`),
  `firstSetupDailyLoss`, `firstSetupPauseStop_<값>`.
- S5: `setupPerCoin5`, `firstSetupUnit_<값>`, `firstSetupCount[_<m>]_<수>`.
- 코인마다 따로의 머리 `setupPanelTitle_<m>`.

칸의 높이는 `FIELD_MIN_HEIGHT` 아래로 줄지 않는다(3.9).
"""

from decimal import Decimal

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLabel, QRadioButton, QVBoxLayout, QWidget

from coin_report_trader.core import (
    CANDLE_COUNTS,
    CANDLE_UNIT_TITLES,
    PAUSE_STOP_LOSS_TITLES,
    TRADE_METHOD_TITLES,
    CandleUnit,
    PauseStopLoss,
    TradeMethod,
    coin_label,
)
from coin_report_trader.core.texts import (
    SETUP_BUDGET_INFO,
    SETUP_EXAMPLE_NOTICE,
    SETUP_PER_COIN_LABEL,
    SETUP_SAME_FOR_ALL_BODY,
    SETUP_SAME_FOR_ALL_TITLE,
    text_min_budget_hint,
)
from coin_report_trader.ui import theme
from coin_report_trader.ui.dialogs import ask_confirm
from coin_report_trader.ui.info_icon import info_text
from coin_report_trader.ui.setup_step import SetupStep
from coin_report_trader.ui.setup_values import (
    ADD,
    COUNT,
    FIRST,
    INTERVAL,
    METHOD,
    MR_FIRST,
    MR_LOSS,
    MR_SELL,
    STEP_FIELDS,
    STOP,
    TOLERANCE,
    SetupValues,
)
from coin_report_trader.ui.state import Tone
from coin_report_trader.ui.texts import (
    ADD_RATIO_LABEL,
    BUDGET_TITLE,
    CANDLE_CHOICE_NOTE,
    COIN_RATIO_LABEL,
    COUNT_LABEL,
    COUNT_OPTION_SUFFIX,
    DAILY_LOSS_LABEL,
    LIMITS_TITLE,
    LIVE_BUDGET_LABEL,
    LIVE_COIN_RATIO_LABEL,
    LIVE_DAILY_LOSS_LABEL,
    METHOD_LABEL,
    METHOD_TIPS,
    MR_FIRST_RATIO_LABEL,
    MR_LOSS_LABEL,
    MR_SELL_LABEL,
    NO_TEXT,
    ORDER_INTERVAL_LABEL,
    PAPER_FUNDS_LABEL,
    PAPER_ONLY_NOTE,
    PAUSE_STOP_LABEL,
    RATIO_INFO,
    RATIO_TITLE,
    SETUP_BUDGET_NOTE,
    SETUP_STEP_NAMES,
    STOP_RATIO_LABEL,
    TOLERANCE_LABEL,
    UNIT_LABEL,
    YES_TEXT,
    buy_amounts_text,
    candle_count_tooltip,
    coin_budget_text,
    funds_floor_text,
    ratio_sum_text,
)
from coin_report_trader.ui.trade_fields import Choice, NumberField, money_text
from coin_report_trader.ui.widgets import LOCK_PROPERTY, make_label, set_role

_PREFIX = "firstSetup"
_NAMES = {
    METHOD: "Method",
    FIRST: "FirstRatio",
    MR_FIRST: "MrFirstRatio",
    ADD: "AddRatio",
    TOLERANCE: "Tolerance",
    STOP: "StopRatio",
    INTERVAL: "OrderInterval",
    COUNT: "Count",
    MR_LOSS: "MrLoss",
    MR_SELL: "MrSell",
}
_LABELS = {
    FIRST: "첫 매수 비율(%)",
    MR_FIRST: MR_FIRST_RATIO_LABEL,
    ADD: ADD_RATIO_LABEL,
    TOLERANCE: TOLERANCE_LABEL,
    STOP: STOP_RATIO_LABEL,
    INTERVAL: ORDER_INTERVAL_LABEL,
    MR_LOSS: MR_LOSS_LABEL,
}


def number_field(name: str, label: str, *, money: bool = False) -> NumberField:
    """칸 높이가 `FIELD_MIN_HEIGHT` 아래로 줄지 않는 `NumberField`(3.9)."""
    field = NumberField(name, label, money=money)
    field.edit.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
    return field


def _keep_height(widget: QWidget) -> None:
    for button in widget.findChildren(QRadioButton):
        button.setMinimumHeight(theme.FIELD_MIN_HEIGHT)


class CoinPanel(QWidget):
    """코인 하나(`market`이 `None`이면 모든 코인에 같게 쓰는 칸 한 벌)의 코인마다 칸 묶음."""

    def __init__(
        self,
        step: int,
        values: SetupValues,
        market: str | None,
        unit: CandleUnit | None,
        keys: tuple[str, ...] | None = None,
        group: int = 0,
        pfx: str = "firstSetup",
    ) -> None:
        super().__init__()
        self.pfx = pfx
        self.area = "setup" if pfx == "firstSetup" else pfx
        self.values = values
        self.market = market
        self.step = step
        self._suffix = f"_{market}" if market else ""
        keys = keys if keys is not None else STEP_FIELDS[step]
        self.setObjectName(
            f"{self.area}Panel{step}{'g' + str(group) if group else ''}{self._suffix}"
        )
        self.fields: dict[str, NumberField] = {}
        self.choices: dict[str, Choice] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.FIELD_GAP)
        if market:
            title_name = f"{self.area}PanelTitle{'g' + str(group) if group else ''}_{market}"
            title = make_label(coin_label(market), title_name)
            set_role(title, theme.ROLE_GROUP)
            layout.addWidget(title)
        for key in keys:
            widget: QWidget
            if key == METHOD:
                widget = self._method_choice()
            elif key == COUNT:
                widget = self._count_choice(unit)
            elif key == MR_SELL:
                widget = self._sell_choice()
            else:
                field = number_field(
                    f"{self.pfx}{_NAMES[key]}{self._suffix}", _LABELS[key], money=False
                )
                field.changed.connect(lambda key=key: self._edited(key))
                self.fields[key] = field
                widget = field
            layout.addWidget(widget)
        self.load()

    def _method_choice(self) -> Choice:
        base = f"{self.pfx}Method{self._suffix}"
        choice = Choice(
            METHOD_LABEL,
            [
                (m.value, TRADE_METHOD_TITLES[m], f"{base}_{m.value}")
                for m in (TradeMethod.TREND, TradeMethod.MEAN_REVERSION)
            ],
            METHOD_TIPS,
        )
        choice.changed.connect(lambda: self._edited(METHOD))
        _keep_height(choice)
        self.choices[METHOD] = choice
        return choice

    def _sell_choice(self) -> Choice:
        base = f"{self.pfx}MrSell{self._suffix}"
        choice = Choice(
            MR_SELL_LABEL,
            [("yes", YES_TEXT, f"{base}_yes"), ("no", NO_TEXT, f"{base}_no")],
            {},
        )
        choice.changed.connect(lambda: self._edited(MR_SELL))
        _keep_height(choice)
        self.choices[MR_SELL] = choice
        return choice

    def _count_choice(self, unit: CandleUnit | None) -> Choice:
        base = f"{self.pfx}Count{self._suffix}"
        choice = Choice(
            COUNT_LABEL,
            [(str(c), f"{c}{COUNT_OPTION_SUFFIX}", f"{base}_{c}") for c in CANDLE_COUNTS],
            {},
        )
        choice.changed.connect(lambda: self._edited(COUNT))
        _keep_height(choice)
        self.choices[COUNT] = choice
        self.set_unit(unit)
        return choice

    def set_unit(self, unit: CandleUnit | None) -> None:
        """봉 개수 단추의 툴팁을 그 봉 단위의 글로 바꾼다."""
        choice = self.choices.get(COUNT)
        if choice is None:
            return
        for count in CANDLE_COUNTS:
            button = choice.buttons[str(count)]
            tip = candle_count_tooltip(unit, count)
            button.setToolTip(tip)
            button.setAccessibleDescription(tip)

    def _source(self) -> str:
        return self.market or self.values.coins[0]

    def load(self) -> None:
        """모델의 값을 칸에 채운다(칸에서 값이 나가지 않는다)."""
        if not self.values.coins:
            return
        source = self._source()
        for key, field in self.fields.items():
            field.set_text(self.values.get(source, key))
        for key, choice in self.choices.items():
            choice.set_value(self.values.get(source, key))

    def _edited(self, key: str) -> None:
        text = self.fields[key].text() if key in self.fields else self.choices[key].value() or ""
        if self.market:
            self.values.set(self.market, key, text)
        else:
            self.values.set_all(key, text)

    def show_errors(self, errors: dict[str, str]) -> None:
        for key, field in self.fields.items():
            field.set_error(errors.get(key) or None)

    def mark_required(self) -> None:
        for field in self.fields.values():
            field.set_required(True)  # 첫 매수 비율 둘 다 별표(PPT 35)
        for key in (METHOD, MR_SELL):  # 봉 개수의 이름 글에는 별표가 이미 있다
            choice = self.choices.get(key)
            if choice is not None:
                choice.set_required(True)


class PerCoinStep(SetupStep):
    """ "코인마다 따로 정하기" 확인란(3.2.2)과 칸 묶음을 가진 단계(S3, S4, S5)."""

    def __init__(
        self,
        number: int,
        info: str,
        values: SetupValues,
        card: tuple[str, str],
        groups: tuple[tuple[str, ...], ...] | None = None,
        prefix: str = "firstSetup",
    ) -> None:
        super().__init__(number, info, card, prefix)
        self.values = values
        self.check = QCheckBox(SETUP_PER_COIN_LABEL)
        self.check.setObjectName(f"{self.area}PerCoin{number}")
        self.check.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
        self.check.clicked.connect(self._on_check_clicked)
        self.body.addWidget(self.check)
        self.groups = groups or (STEP_FIELDS[number],)
        self._holders: list[QVBoxLayout] = []
        for _ in self.groups:
            holder = QVBoxLayout()
            holder.setContentsMargins(0, 0, 0, 0)
            holder.setSpacing(theme.CARD_GAP)
            self.body.addLayout(holder)
            self._holders.append(holder)
        self.panels: list[CoinPanel] = []
        self._built_for: tuple[tuple[str, ...], bool] | None = None
        values.changed.connect(self._on_values)

    # --- 쓰는 쪽이 정하는 것 ---

    def unit(self) -> CandleUnit | None:
        return None

    def extra_state(self) -> None:
        """코인마다 칸 밖의 위젯을 모델에 맞춘다."""

    def errors_for(self, market: str) -> dict[str, str]:
        """그 코인의 칸 아래 글(칸 이름에서 글)."""
        return {}

    def make_panel(self, index: int, keys: tuple[str, ...], market: str | None) -> QWidget:
        """코인 하나(없으면 모든 코인에 같게)의 칸 묶음. 단계마다 다른 묶음을 쓸 수 있다."""
        return CoinPanel(self.number, self.values, market, self.unit(), keys, index, self.pfx)

    # --- 틀 ---

    def per_coin(self) -> bool:
        return self.values.per_coin[self.number]

    def on_enter(self) -> None:
        self.load()

    def load(self) -> None:
        """모델에서 확인란과 칸을 다시 채운다. 저장된 값이 코인마다 다르면 켜진 채 열린다."""
        coins = self.values.coins
        if len(coins) > 1 and self.values.differs(self.number):
            self.values.per_coin[self.number] = True
        elif len(coins) <= 1:
            self.values.per_coin[self.number] = False
        self._build()
        self.refresh_state()

    def _build(self) -> None:
        coins = self.values.coins
        per_coin = self.per_coin()
        key = (coins, per_coin)
        self.check.setVisible(len(coins) > 1)
        self.check.blockSignals(True)
        self.check.setChecked(per_coin)
        self.check.blockSignals(False)
        if key == self._built_for:
            for panel in self.panels:
                panel.load()
            return
        self._built_for = key
        for holder in self._holders:
            while holder.count():
                item = holder.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.hide()
                    widget.setParent(None)
                    widget.deleteLater()
        self.panels = []
        if not coins:
            return
        for index, keys in enumerate(self.groups):
            for market in coins if per_coin else (None,):
                panel = self.make_panel(index, keys, market)
                self.panels.append(panel)
                self._holders[index].addWidget(panel)
        self.apply_locks()

    def apply_locks(self) -> None:
        """실거래 중의 잠금(설정 화면. M5 명세 3.7.4)을 새로 만든 칸 묶음에 다시 건다."""

    def _ask_confirm(self, title: str, body: str, ok_text: str) -> bool:
        """창의 확인 처리가 있으면 그것을 거치고, 없으면 확인 창을 띄운다(M4 명세 3.2.2)."""
        if self.confirm_handler is not None:
            return self.confirm_handler(title, body, ok_text)
        return ask_confirm(self, title, body, ok_text)

    def _on_check_clicked(self, checked: bool) -> None:
        if checked:
            self.values.per_coin[self.number] = True
            self.load()
            return
        if self.values.differs(self.number) and not self._ask_confirm(
            SETUP_SAME_FOR_ALL_TITLE, SETUP_SAME_FOR_ALL_BODY, "확인"
        ):
            self.check.blockSignals(True)
            self.check.setChecked(True)
            self.check.blockSignals(False)
            return
        self.values.per_coin[self.number] = False
        self.values.copy_first_to_all(self.number)
        self.load()

    def _on_values(self) -> None:
        if self.isVisible() or self.panels:
            self.refresh_state()

    def refresh_state(self) -> None:
        """글과 별표와 칸 아래 글을 모델에 맞춘다(칸의 글은 건드리지 않는다)."""
        for panel in self.panels:
            panel.mark_required()
            if panel.market is None:
                shown: dict[str, str] = {}
                for market in self.values.coins:
                    for key, text in self.errors_for(market).items():
                        shown.setdefault(key, text)
                panel.show_errors(shown)
            else:
                panel.show_errors(self.errors_for(panel.market))
        self.extra_state()
        self.changed.emit()

    def reason(self) -> str | None:
        for market in self.values.coins:
            for text in self.errors_for(market).values():
                return text
        return None


class BudgetStep(SetupStep):
    """S2: 예산, 모의매매 가상 자금, 코인별 투자 비율(3.2.3, 3.5)."""

    def __init__(self, values: SetupValues, prefix: str = "firstSetup") -> None:
        super().__init__(2, SETUP_BUDGET_INFO, (BUDGET_TITLE, "Budget"), prefix)
        self.values = values
        self.budget = number_field(f"{self.pfx}Budget", "예산(원)", money=True)
        self.funds = number_field(f"{self.pfx}PaperFunds", PAPER_FUNDS_LABEL, money=True)
        self.budget.set_required(True)
        self.funds.set_required(True)
        self.funds_floor = make_label("", f"{self.pfx}FundsFloor")
        set_role(self.funds_floor, theme.ROLE_SUB)
        self.funds_floor.hide()
        self.budget.changed.connect(self._on_budget)
        self.funds.changed.connect(self._on_funds)
        self._live = False
        self.hint = make_label("", f"{self.pfx}MinBudgetHint")
        set_role(self.hint, theme.ROLE_SUB)
        self.hint.setWordWrap(True)
        self.hint.hide()
        self.note = make_label(SETUP_BUDGET_NOTE, f"{self.area}BudgetNote")
        set_role(self.note, theme.ROLE_SUB)
        self.note.setWordWrap(True)
        self._ratio_box = QWidget()
        self._ratio_layout = QVBoxLayout(self._ratio_box)
        self._ratio_layout.setContentsMargins(0, 0, 0, 0)
        self._ratio_layout.setSpacing(theme.FIELD_GAP)
        self.sum_label = make_label(ratio_sum_text("0.00"), f"{self.pfx}CoinRatioSum")
        self.sum_error = make_label("", f"{self.pfx}CoinRatioSumError", Tone.WARNING)
        self.sum_error.hide()
        self.ratio_fields: dict[str, NumberField] = {}
        self.budget_labels: dict[str, QLabel] = {}
        self._built_for: tuple[str, ...] | None = None
        for widget in (
            self.budget,
            self.hint,
            self.funds,
            self.funds_floor,
            self.note,
            self._ratio_box,
            self.sum_label,
            self.sum_error,
        ):
            self.body.addWidget(widget)
        self.body.addStretch(1)
        values.changed.connect(self.refresh_state)

    def set_live_mode(self) -> None:
        """실거래의 묶음: 가상 자금 칸이 없고, 예산과 코인별 투자 비율은 꼭 넣지 않는다(비워 둘 수
        있다. 설정 위치 명세 3.7, 3.9). 값은 `values.live`가 참일 때 그렇게 검사한다."""
        self._live = True
        self.values.live = True
        self.funds.hide()
        self.note.hide()
        self.budget.set_label(LIVE_BUDGET_LABEL, required=False)

    def set_budget_locked(self, locked: bool) -> None:
        """예산과 코인별 투자 비율 칸을 흐리게 하고 고칠 수 없게 한다(실거래가 돌 때. 3.8)."""
        for widget in (self.budget, self._ratio_box):
            widget.setProperty(LOCK_PROPERTY, locked)
            widget.setEnabled(not locked)

    def set_funds_floor(self, floor: Decimal | None) -> None:
        """가상 자금 칸 곁의 "줄일 수 있는 가장 작은 값 {금액}원"(설정 위치 명세 3.5)."""
        self.funds_floor.setText(funds_floor_text(money_text(floor)) if floor is not None else "")
        self.funds_floor.setVisible(floor is not None)

    def set_funds_locked(self, locked: bool) -> None:
        """가상 자금 칸을 흐리게 하고 고칠 수 없게 한다(설정 화면. 시작한 뒤. M3 명세 3.7.1)."""
        self.funds.setProperty(LOCK_PROPERTY, locked)
        self.funds.setEnabled(not locked)

    def on_enter(self) -> None:
        self.load()

    def load(self) -> None:
        self.budget.set_text(self.values.budget)
        self.funds.set_text(self.values.paper_funds)
        coins = self.values.coins
        if coins != self._built_for:
            self._built_for = coins
            while self._ratio_layout.count():
                item = self._ratio_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.hide()
                    widget.setParent(None)
                    widget.deleteLater()
            self.ratio_fields = {}
            self.budget_labels = {}
            for market in coins:
                self._add_ratio_row(market)
        for market, field in self.ratio_fields.items():
            field.set_text(self.values.ratios.get(market, ""))
        self.refresh_state()

    def _add_ratio_row(self, market: str) -> None:
        label = LIVE_COIN_RATIO_LABEL if self._live else COIN_RATIO_LABEL
        field = number_field(f"{self.pfx}CoinRatio_{market}", label.format(coin=coin_label(market)))
        field.set_required(not self._live)
        field.changed.connect(lambda market=market: self._on_ratio(market))
        label = make_label(coin_budget_text(None), f"{self.pfx}CoinBudget_{market}")
        set_role(label, theme.ROLE_SUB)
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(theme.FIELD_GAP)
        layout.addWidget(field, 1)
        layout.addWidget(label, 0, Qt.AlignmentFlag.AlignTop)
        self._ratio_layout.addWidget(row)
        self.ratio_fields[market] = field
        self.budget_labels[market] = label

    def _on_budget(self) -> None:
        self.values.budget = self.budget.text()
        self.values.changed.emit()

    def _on_funds(self) -> None:
        self.values.paper_funds = self.funds.text()
        self.values.changed.emit()

    def _on_ratio(self, market: str) -> None:
        self.values.set_ratio(market, self.ratio_fields[market].text())

    def refresh_state(self) -> None:
        values = self.values
        budget_error = values.budget_error() or values.min_budget_error()
        self.budget.set_error(budget_error)
        self.funds.set_error(values.funds_error())
        for market, field in self.ratio_fields.items():
            field.set_error(values.ratio_error(market))
            coin_budget = values.coin_budget(market)
            self.budget_labels[market].setText(
                coin_budget_text(money_text(coin_budget) if coin_budget is not None else None)
            )
        total = values.ratio_total()
        self.sum_label.setText(ratio_sum_text(format(total.quantize(Decimal("0.01")), "f")))
        sum_error = values.ratio_sum_error()
        self.sum_error.setText(sum_error or "")
        self.sum_error.setVisible(bool(sum_error))
        needed = values.min_budget()
        self.hint.setVisible(values.min_budget_hint_visible())
        if needed is not None:
            self.hint.setText(text_min_budget_hint(needed))
        self.changed.emit()

    def reason(self) -> str | None:
        values = self.values
        problems = [values.budget_error(), values.funds_error()]
        problems += [values.ratio_error(m) for m in values.coins]
        problems += [values.ratio_sum_error(), values.min_budget_error()]
        return next((p for p in problems if p), None)


class BuyStep(PerCoinStep):
    """S3: 매매 방식과 매수 비율(3.2.3). 코인마다 첫 매수 금액과 추가 한 번의 금액을 보인다."""

    def __init__(self, values: SetupValues, prefix: str = "firstSetup") -> None:
        super().__init__(
            3,
            info_text(*RATIO_INFO, SETUP_EXAMPLE_NOTICE),
            values,
            (RATIO_TITLE, "Ratio"),
            prefix=prefix,
        )
        self.hint = make_label("", f"{self.pfx}BuyMinBudgetHint")
        set_role(self.hint, theme.ROLE_SUB)
        self.hint.setWordWrap(True)
        self.hint.hide()
        self.amounts = QVBoxLayout()
        self.amounts.setContentsMargins(0, 0, 0, 0)
        self.amounts.setSpacing(theme.LABEL_GAP)
        self.body.addLayout(self.amounts)
        self.body.addWidget(self.hint)
        self.body.addStretch(1)
        self.buy_labels: dict[str, QLabel] = {}
        self._amounts_for: tuple[tuple[str, ...], bool] | None = None
        self._method_locked = False
        self.lock_note = make_label(PAPER_ONLY_NOTE, f"{self.pfx}MethodLockNote")
        set_role(self.lock_note, theme.ROLE_SUB)
        self.lock_note.hide()
        self.body.insertWidget(self.body.indexOf(self.check) + 1, self.lock_note)

    def set_method_locked(self, locked: bool) -> None:
        """실거래 중에는 매매 방식을 바꿀 수 없다(설정 화면. M5 명세 3.7.4). 곁에 글이 보인다."""
        self._method_locked = locked
        self.lock_note.setVisible(locked)
        self.apply_locks()

    def apply_locks(self) -> None:
        for panel in self.panels:
            choice = panel.choices.get(METHOD)
            if choice is not None:
                choice.setProperty(LOCK_PROPERTY, self._method_locked)
                choice.setEnabled(not self._method_locked)

    def errors_for(self, market: str) -> dict[str, str]:
        return self.values.buy_errors(market)

    def _build_amounts(self) -> None:
        """코인마다 "{코인}: 첫 매수 금액 …원, 추가 한 번 …원"(PPT 35). 코인마다 따로이면 그 코인의
        칸 묶음 안에, 아니면 묶음 아래에 코인마다 한 줄이다."""
        while self.amounts.count():
            item = self.amounts.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self.buy_labels = {}
        per_coin = self.per_coin()
        panels = {p.market: p for p in self.panels}
        for market in self.values.coins:
            label = make_label("", f"{self.pfx}CoinBuy_{market}")
            set_role(label, theme.ROLE_SUB)
            self.buy_labels[market] = label
            if per_coin and market in panels:
                panels[market].layout().addWidget(label)
            else:
                self.amounts.addWidget(label)

    def extra_state(self) -> None:
        values = self.values
        if self._amounts_for != self._built_for or tuple(self.buy_labels) != values.coins:
            self._amounts_for = self._built_for
            self._build_amounts()
        for market, label in self.buy_labels.items():
            budget = values.coin_budget(market)
            first = values._decimal(market, values.first_key(market))
            add = values._decimal(market, ADD)
            amounts = buy_amounts_text(_amount(budget, first), _amount(budget, add))
            label.setText(f"{coin_label(market)}: {amounts}")
        needed = values.min_budget()
        self.hint.setVisible(values.min_budget_hint_visible())
        if needed is not None:
            self.hint.setText(text_min_budget_hint(needed))


def _amount(budget: Decimal | None, ratio: Decimal | None) -> str | None:
    if budget is None or ratio is None:
        return None
    return money_text(budget * ratio / Decimal(100))


class LimitStep(PerCoinStep):
    """S4: 손절 비율, 하루 손실 한도, 같은 코인 주문 간격, '멈춤' 중 손절(3.2.3의 차례).
    확인란은 손절 비율과 주문 간격(코인마다)에만 걸린다."""

    def __init__(self, values: SetupValues, prefix: str = "firstSetup") -> None:
        super().__init__(
            4,
            SETUP_EXAMPLE_NOTICE,
            values,
            (LIMITS_TITLE, "Limits"),
            groups=((STOP,), (INTERVAL,)),
            prefix=prefix,
        )
        self.daily = number_field(f"{self.pfx}DailyLoss", DAILY_LOSS_LABEL, money=True)
        self.daily.set_required(True)
        self.daily.changed.connect(self._on_daily)
        self.pause = Choice(
            PAUSE_STOP_LABEL,
            [
                (p.value, PAUSE_STOP_LOSS_TITLES[p], f"{self.pfx}PauseStop_{p.value}")
                for p in PauseStopLoss
            ],
            {},
        )
        self.pause.set_required(True)
        self.pause.changed.connect(self._on_pause)
        _keep_height(self.pause)
        self.body.insertWidget(self.body.indexOf(self._holders[1]), self.daily)
        self.body.addWidget(self.pause)
        self.body.addStretch(1)

    def set_live_mode(self) -> None:
        """실거래의 하루 손실 한도는 비워 둘 수 있다(설정 위치 명세 3.9)."""
        self.daily.set_label(LIVE_DAILY_LOSS_LABEL, required=False)

    def load(self) -> None:
        self.daily.set_text(self.values.daily_loss)
        self.pause.set_value(self.values.pause_stop)
        super().load()

    def _on_daily(self) -> None:
        self.values.daily_loss = self.daily.text()
        self.values.changed.emit()

    def _on_pause(self) -> None:
        self.values.pause_stop = self.pause.value()
        self.values.changed.emit()

    def errors_for(self, market: str) -> dict[str, str]:
        errors = {}
        for key in (STOP, INTERVAL):
            error = self.values.number_error(market, key)
            if error is not None:
                errors[key] = error
        return errors

    def extra_state(self) -> None:
        self.daily.set_error(self.values.daily_loss_error())

    def blocked(self) -> bool:
        return (
            super().blocked()
            or self.values.daily_loss_error() is not None
            or not self.values.pause_stop
        )

    def reason(self) -> str | None:
        return super().reason() or self.values.daily_loss_error()


class CandleStep(PerCoinStep):
    """S5: 봉 단위(전체)와 봉 개수(코인마다. 3.2.3)."""

    def __init__(self, values: SetupValues, prefix: str = "firstSetup") -> None:
        super().__init__(
            5,
            info_text(CANDLE_CHOICE_NOTE, SETUP_EXAMPLE_NOTICE),
            values,
            (SETUP_STEP_NAMES[4], "Candle"),
            prefix=prefix,
        )
        self.unit_choice = Choice(
            UNIT_LABEL,
            [(u.value, CANDLE_UNIT_TITLES[u], f"{self.pfx}Unit_{u.value}") for u in CandleUnit],
            {},
        )
        self.unit_choice.changed.connect(self._on_unit)
        _keep_height(self.unit_choice)
        self.body.insertWidget(self.body.indexOf(self.check) + 1, self.unit_choice)
        self._locked = False
        self.lock_note = make_label(PAPER_ONLY_NOTE, f"{self.pfx}CandleLockNote")
        set_role(self.lock_note, theme.ROLE_SUB)
        self.lock_note.hide()
        self.body.insertWidget(self.body.indexOf(self.unit_choice) + 1, self.lock_note)
        self.body.addStretch(1)

    def set_locked(self, locked: bool) -> None:
        """실거래 중에는 봉 단위와 봉 개수를 바꿀 수 없다(설정 화면. M5 명세 3.7.4)."""
        self._locked = locked
        self.lock_note.setVisible(locked)
        self.unit_choice.setProperty(LOCK_PROPERTY, locked)
        self.unit_choice.setEnabled(not locked)
        self.apply_locks()

    def apply_locks(self) -> None:
        for panel in self.panels:
            choice = panel.choices.get(COUNT)
            if choice is not None:
                choice.setProperty(LOCK_PROPERTY, self._locked)
                choice.setEnabled(not self._locked)

    def unit(self) -> CandleUnit | None:
        value = self.values.candle_unit
        return CandleUnit(value) if value else None

    def load(self) -> None:
        self.unit_choice.set_value(self.values.candle_unit)
        super().load()

    def _on_unit(self) -> None:
        self.values.candle_unit = self.unit_choice.value()
        for panel in self.panels:
            panel.set_unit(self.unit())
        self.values.changed.emit()

    def errors_for(self, market: str) -> dict[str, str]:
        error = self.values.number_error(market, COUNT)
        return {COUNT: error} if error else {}

    def blocked(self) -> bool:
        return super().blocked() or not self.values.candle_unit
