"""처음 설정의 단계 사이에 메모리에 있는 값과 그 검사(처음 설정 명세 3.2, 3.5).

칸에 넣은 글을 그대로 둔다(걸러 읽는 일은 검사가 한다). 창을 닫으면 사라지고 어디에도 저장하지
않는다. 코인마다 값은 코인마다 한 묶음이고, "코인마다 따로 정하기"가 꺼진 단계는 칸 한 벌의 값을
모든 코인에 쓴다(3.2.2).

화면은 `trading/`을 가져오지 않으므로 검사는 `core/`의 순수 계산(`min_budget`)과 M3 명세 3.11.2의
글(`ui/texts.py`)로 한다.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_CEILING, Decimal
from types import MappingProxyType

from PySide6.QtCore import QObject, Signal

from coin_report_trader.core import (
    BACKUP_DAYS_RANGE,
    CANDLE_COUNTS,
    CLAUDE_MODELS,
    MIN_ORDER_FALLBACK,
    PROFILES,
    AiChoice,
    AiSlot,
    CandleUnit,
    CoinTradeSettings,
    Effort,
    ModelProfile,
    PauseStopLoss,
    SettingsView,
    TradeMethod,
    TradeSettings,
    coin_label,
    profile_of,
)
from coin_report_trader.core.budget import first_buy_floor, min_budget
from coin_report_trader.core.texts import (
    TEXT_BACKUP_DAYS_RANGE,
    TEXT_BUDGET_RANGE,
    text_min_budget_error,
)
from coin_report_trader.core.trade import BUDGET_RANGE, FIRST_BUY_FLOOR_FACTOR, PAPER_FUNDS_RANGE
from coin_report_trader.ui.texts import (
    FIELD_MR_LOSS,
    FIELD_ORDER_INTERVAL,
    FIELD_POSITIVE,
    FIELD_REQUIRED,
    FIELD_STOP_RATIO,
    FIELD_TOLERANCE,
    add_floor_text,
    buy_sum_error_text,
    first_buy_floor_text,
    ratio_sum_error_text,
)
from coin_report_trader.ui.trade_fields import money_text, parse_integer, parse_percent
from coin_report_trader.ui.trade_fields import percent_text as _percent_text

_HUNDRED = Decimal(100)
_ZERO = Decimal(0)
_CENT = Decimal("0.01")
TOLERANCE_MAX = Decimal(2)
INTERVAL_RANGE = (1, 3600)

FIRST = "first_ratio"
MR_FIRST = "mr_first_ratio"
ADD = "add_ratio"
TOLERANCE = "tolerance"
STOP = "stop_ratio"
INTERVAL = "order_interval"
METHOD = "method"
COUNT = "candle_count"
MR_SELL = "mr_sell"
MR_LOSS = "mr_loss"
SERVER_KEYS = {
    FIRST: "first_ratio",
    MR_FIRST: "mr_first_ratio",
    ADD: "add_ratio",
    TOLERANCE: "tolerance",
    STOP: "stop_ratio",
    INTERVAL: "order_interval_s",
    MR_LOSS: "mr_tolerable_loss",
}
"""칸 이름 → 저장 뒤 검사(`SaveResult.field_errors`)의 키(M3 명세 3.11.1, 3.11.2)."""
SERVER_FLAT_KEYS = ("budget", "coin_ratios", "daily_loss_limit", "paper_funds", "backup_days")
"""코인마다 나뉘지 않는 칸의 키."""
RATIO_KEY_PREFIX = "coin_ratio:"
AI_ORDER = (AiSlot.SESSION, AiSlot.SEARCH, AiSlot.CANDLE, AiSlot.FINAL)
"""네 칸이 화면에 놓이는 차례(PPT 38장)."""


def ai_key(slot: AiSlot, part: str) -> str:
    """S6의 코인마다 값의 이름. `part`는 "model"이나 "effort"."""
    return f"ai_{slot.value}_{part}"


AI_KEYS = tuple(ai_key(slot, part) for slot in AI_ORDER for part in ("model", "effort"))

COIN_DEFAULTS: dict[str, str] = {
    METHOD: TradeMethod.TREND.value,
    FIRST: "25",
    MR_FIRST: "25",
    ADD: "20",
    TOLERANCE: "0.5",
    STOP: "5",
    INTERVAL: "60",
    COUNT: "200",
    MR_SELL: "no",
    MR_LOSS: "0",
    **{
        ai_key(choice.slot, part): value
        for choice in PROFILES[ModelProfile.BALANCED].values()
        for part, value in (("model", choice.model), ("effort", choice.effort.value))
    },
}
"""코인마다 값의 처음 값(3.2.3)."""

STEP_FIELDS: dict[int, tuple[str, ...]] = {
    3: (METHOD, FIRST, MR_FIRST, ADD, TOLERANCE),
    4: (STOP, INTERVAL),
    5: (COUNT,),
    6: AI_KEYS,
    7: (MR_SELL, MR_LOSS),
}
"""코인마다 따로 정할 수 있는 단계와 그 단계의 코인마다 값."""

DEFAULT_UNIT = CandleUnit.MINUTE_60
DEFAULT_RETENTION = 30
DEFAULT_BACKUP_DAYS = 30
RETENTION_DAYS = (7, 30, 90)
DEFAULT_BUDGET = "1,000,000"
DEFAULT_DAILY_LOSS = "3,000"


def equal_split(count: int) -> list[Decimal]:
    """코인 수로 똑같이 나눈 투자 비율(1개 100, 2개 50·50, 3개 33.34·33.33·33.33)."""
    if count <= 0:
        return []
    base = (_HUNDRED / count).quantize(_CENT, rounding="ROUND_FLOOR")
    ratios = [base] * count
    ratios[0] += _HUNDRED - sum(ratios)
    return ratios


def won_up(amount: Decimal) -> str:
    """원 아래를 올려 쉼표를 붙인 글."""
    return f"{int(amount.to_integral_value(rounding=ROUND_CEILING)):,}"


def percent_text(value: Decimal) -> str:
    return _percent_text(value)


def _range_error(
    text: str, low: int, high: int, message: str, *, parse: Callable = parse_integer
) -> tuple[int | None, str | None]:
    value, error = parse(text)
    if error is not None:
        return None, error
    if not low <= value <= high:
        return None, message
    return value, None


@dataclass(frozen=True)
class KeyEntry:
    """S8에서 넣은 업비트 키. 값은 글, 로그, 시험 출력에 찍지 않는다(`repr`에서 뺀다)."""

    access: str = field(repr=False)
    secret: str = field(repr=False)
    created: date


@dataclass(frozen=True)
class SetupResult:
    """ "모의매매 시작"에서 나가는 한 묶음: 모든 단계의 값(3.8). 저장은 이 묶음을 받는 쪽이 한다."""

    coins: tuple[str, ...]
    retention_days: int
    candle_unit: CandleUnit
    trade: TradeSettings
    key: KeyEntry | None
    key_present: bool


class SetupValues(QObject):
    """단계 사이의 값. 값이 바뀌면 `changed`가 난다(코드가 바꾼 때도)."""

    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.coins: tuple[str, ...] = ()
        self.budget = DEFAULT_BUDGET
        self.paper_funds = DEFAULT_BUDGET
        self.daily_loss = DEFAULT_DAILY_LOSS
        self.pause_stop: str | None = PauseStopLoss.KEEP.value
        self.candle_unit: str | None = DEFAULT_UNIT.value
        self.min_order = MIN_ORDER_FALLBACK
        self.ratios: dict[str, str] = {}
        self.coin_values: dict[str, dict[str, str]] = {}
        self.per_coin: dict[int, bool] = dict.fromkeys(STEP_FIELDS, False)
        self.retention_days: int | None = DEFAULT_RETENTION
        self.backup_days = DEFAULT_BACKUP_DAYS
        self.read = False
        self.key_entry: KeyEntry | None = None
        self.key_present = False
        self.key_created: str | None = None
        self.models: tuple[str, ...] = CLAUDE_MODELS
        self.live = False
        """실거래 값을 다루는 칸 묶음이다(설정 위치 명세 3.7). 예산, 코인별 투자 비율, 하루 손실
        한도는 비워 둘 수 있고(처음 칸은 비어 있다), 가상 자금은 없다."""
        self.server_errors: dict[str, str] = {}
        self._storing_errors = False
        self.changed.connect(self._drop_server_errors)

    # --- 저장 뒤 검사에 걸린 글 ---

    def _drop_server_errors(self) -> None:
        """값이 바뀌면(사용자가 고치든 코드가 채우든) 저장 뒤 글은 걷는다."""
        if not self._storing_errors:
            self.server_errors = {}

    def set_server_errors(self, errors: Mapping[str, str] | None) -> dict[str, str]:
        """저장 뒤 검사에 걸린 글(`SaveResult.field_errors`)을 칸 아래에 보이게 담는다. 칸으로
        나눌 수 없는 키(고른 코인에 없는 코인의 비율 등)는 돌려준다. 다음에 값이 바뀌면 걷는다."""
        known = {k: t for k, t in (errors or {}).items() if t and self._is_known(k)}
        self._storing_errors = True
        try:
            self.server_errors = known
            self.changed.emit()
        finally:
            self._storing_errors = False
        return {k: t for k, t in (errors or {}).items() if t and k not in known}

    def _is_known(self, key: str) -> bool:
        if key in SERVER_FLAT_KEYS or key in SERVER_KEYS.values():
            return True
        return key.startswith(RATIO_KEY_PREFIX) and key[len(RATIO_KEY_PREFIX) :] in self.coins

    def _server_error(self, key: str, market: str | None = None) -> str | None:
        """그 키의 저장 뒤 글. `market`이 있으면 코인 이름이 든 줄은 그 코인의 것만 남긴다."""
        text = self.server_errors.get(key)
        if not text:
            return None
        if market is None:
            return text
        labels = {coin_label(m): m for m in self.coins}
        lines = []
        for line in text.split("\n"):
            named = [label for label in labels if label in line]
            if not named or coin_label(market) in line:
                lines.append(line)
        return "\n".join(lines) or None

    # --- 코인 ---

    def set_coins(self, coins: Iterable[str]) -> None:
        """고른 코인을 바꾼다. 같으면 아무것도 하지 않는다. 새 코인의 코인마다 값은 맨 앞 코인의 값
        (없으면 처음 값)이고 투자 비율은 코인 수로 똑같이 나눈 값이다."""
        coins = tuple(coins)
        if coins == self.coins:
            return
        first = self.coin_values.get(self.coins[0]) if self.coins else None
        self.coin_values = {
            market: self.coin_values.get(market) or dict(first or COIN_DEFAULTS) for market in coins
        }
        self.coins = coins
        if self.live:  # 실거래의 비율은 넣은 값을 코인이 남으면 그대로 두고 새 코인은 비운다
            self.ratios = {market: self.ratios.get(market, "") for market in coins}
        else:
            self.ratios = {
                market: percent_text(ratio)
                for market, ratio in zip(coins, equal_split(len(coins)), strict=True)
            }
        for step in STEP_FIELDS:
            self.per_coin[step] = self.per_coin[step] and len(coins) > 1 and self.differs(step)
        self.changed.emit()

    def get(self, market: str, key: str) -> str:
        return self.coin_values[market][key]

    def set(self, market: str, key: str, text: str) -> None:
        if self.coin_values[market][key] != text:
            self.coin_values[market][key] = text
            self.changed.emit()

    def set_all(self, key: str, text: str) -> None:
        """코인마다 따로가 꺼진 단계: 칸 한 벌의 값을 모든 코인에 쓴다."""
        changed = False
        for values in self.coin_values.values():
            if values[key] != text:
                values[key] = text
                changed = True
        if changed:
            self.changed.emit()

    def set_ratio(self, market: str, text: str) -> None:
        if self.ratios.get(market) != text:
            self.ratios[market] = text
            self.changed.emit()

    def differs(self, step: int) -> bool:
        """그 단계의 코인마다 값이 코인끼리 다른지."""
        keys = STEP_FIELDS[step]
        rows = {tuple(self.coin_values[m][k] for k in keys) for m in self.coins}
        return len(rows) > 1

    def copy_first_to_all(self, step: int) -> None:
        """맨 위 코인의 값이 모든 코인에 쓰인다(3.2.2)."""
        if not self.coins:
            return
        head = self.coin_values[self.coins[0]]
        for market in self.coins[1:]:
            for key in STEP_FIELDS[step]:
                self.coin_values[market][key] = head[key]
        self.changed.emit()

    # --- 읽기 ---

    def budget_value(self) -> int | None:
        return self._ranged(self.budget, BUDGET_RANGE)[0]

    def _ranged(self, text: str, bounds: tuple[int, int]) -> tuple[int | None, str | None]:
        return _range_error(text, bounds[0], bounds[1], TEXT_BUDGET_RANGE)

    def _blank_ok(self, text: str) -> bool:
        return self.live and not text.strip()

    def budget_error(self) -> str | None:
        if self._blank_ok(self.budget):
            return None
        return self._ranged(self.budget, BUDGET_RANGE)[1] or self._server_error("budget")

    def funds_error(self) -> str | None:
        if self.live:
            return None
        return self._ranged(self.paper_funds, PAPER_FUNDS_RANGE)[1] or self._server_error(
            "paper_funds"
        )

    def ratio_value(self, market: str) -> Decimal | None:
        value, error = parse_percent(self.ratios.get(market, ""))
        return value if error is None else None

    def ratio_error(self, market: str) -> str | None:
        if self._blank_ok(self.ratios.get(market, "")):
            return None
        value, error = parse_percent(self.ratios.get(market, ""))
        if error is not None:
            return error
        if value <= _ZERO:
            return FIELD_POSITIVE
        return self._server_error(f"{RATIO_KEY_PREFIX}{market}")

    def ratio_total(self) -> Decimal:
        total = _ZERO
        for market in self.coins:
            value = self.ratio_value(market)
            if value is not None:
                total += value
        return total

    def ratio_sum_error(self) -> str | None:
        """합이 100이 아닐 때의 글(칸마다 글이 이미 걸린 때는 합 글을 더하지 않는다)."""
        if not self.coins or any(self.ratio_error(m) is not None for m in self.coins):
            return None
        if self.live and any(not self.ratios.get(m, "").strip() for m in self.coins):
            return None  # 실거래는 비율을 다 넣을 때만 합을 본다
        total = self.ratio_total()
        if total == _HUNDRED:
            return self._server_error("coin_ratios")
        return ratio_sum_error_text(format(total.quantize(_CENT), "f"))

    def coin_budget(self, market: str) -> Decimal | None:
        budget = self.budget_value()
        ratio = self.ratio_value(market)
        if budget is None or ratio is None:
            return None
        return Decimal(budget) * ratio / _HUNDRED

    def _decimal(self, market: str, key: str) -> Decimal | None:
        value, error = parse_percent(self.coin_values[market][key])
        return value if error is None else None

    def first_key(self, market: str) -> str:
        method = self.coin_values[market][METHOD]
        return FIRST if method == TradeMethod.TREND.value else MR_FIRST

    # --- 최소 예산(3.5.2) ---

    def _settings(self) -> TradeSettings:
        """쓸 수 있는 값만 담은 설정(`min_budget`이 쓸 수 없는 항은 셈하지 않는다)."""
        coin_settings: dict[str, CoinTradeSettings] = {}
        for market in self.coins:
            first = self._decimal(market, FIRST)
            mr_first = self._decimal(market, MR_FIRST)
            coin_settings[market] = CoinTradeSettings(
                first_ratio=first,
                mr_first_ratio=mr_first,
                add_ratio=self._decimal(market, ADD) or _ZERO,
                tolerance=self._decimal(market, TOLERANCE) or _ZERO,
                stop_ratio=self._decimal(market, STOP) or _ZERO,
                order_interval_s=1,
                method=TradeMethod(self.coin_values[market][METHOD]),
                mr_sell_unknown_fee=False,
                mr_tolerable_loss=_ZERO,
                candle_count=None,
                ai={},
            )
        return TradeSettings(
            budget=Decimal(self.budget_value() or 0),
            coin_ratios={m: r for m in self.coins if (r := self.ratio_value(m)) is not None},
            first_ratio=None,
            mr_first_ratio=None,
            add_ratio=_ZERO,
            tolerance=_ZERO,
            stop_ratio=_ZERO,
            daily_loss_limit=_ZERO,
            order_interval_s=1,
            method=TradeMethod.TREND,
            pause_stop_loss=PauseStopLoss.KEEP,
            mr_sell_unknown_fee=False,
            mr_tolerable_loss=_ZERO,
            paper_funds=_ZERO,
            backup_days=30,
            coin_settings=coin_settings,
        )

    def min_budget(self) -> Decimal | None:
        """지금 고른 코인과 비율과 값으로 셈한 최소 예산. 셈할 수 없으면 `None`."""
        if not self.coins:
            return None
        ratios = {m: r for m in self.coins if (r := self.ratio_value(m)) is not None}
        needed = min_budget(self.coins, ratios, self._settings(), self.min_order)
        return needed if needed > 0 else None

    def below_min_budget(self) -> bool:
        needed = self.min_budget()
        budget = self.budget_value()
        return needed is not None and budget is not None and Decimal(budget) < needed

    def min_budget_hint_visible(self) -> bool:
        """최소 예산 글을 보일지: 셈한 때만 보이고, 예산이 최소 예산 이상이면 숨긴다."""
        needed = self.min_budget()
        if needed is None:
            return False
        budget = self.budget_value()
        return budget is None or Decimal(budget) < needed

    def min_budget_error(self) -> str | None:
        needed = self.min_budget()
        if needed is not None and self.below_min_budget():
            return text_min_budget_error(needed)
        return None

    # --- 단계마다의 검사 ---

    def number_error(self, market: str, key: str) -> str | None:
        """코인마다 칸 하나의 검사 글(범위, 그리고 저장 뒤 검사의 글). 걸리지 않으면 `None`."""
        error = self._local_number_error(market, key)
        if error is None and key in SERVER_KEYS:
            error = self._server_error(SERVER_KEYS[key], market)
        return error

    def _local_number_error(self, market: str, key: str) -> str | None:
        text = self.coin_values[market][key]
        if key == METHOD:
            return None if text in {m.value for m in TradeMethod} else FIELD_REQUIRED
        if key == COUNT:
            return None if text in {str(c) for c in CANDLE_COUNTS} else FIELD_REQUIRED
        if key == INTERVAL:
            return _range_error(text, *INTERVAL_RANGE, FIELD_ORDER_INTERVAL)[1]
        if key == MR_SELL:
            return None if text in ("yes", "no") else FIELD_REQUIRED
        if key in AI_KEYS:
            allowed = self.models if key.endswith("_model") else tuple(e.value for e in Effort)
            return None if text in allowed else FIELD_REQUIRED
        if key == MR_LOSS:
            value, error = parse_percent(text)
            if error is not None:
                return error
            return None if _ZERO <= value < _HUNDRED else FIELD_MR_LOSS
        value, error = parse_percent(text)
        if error is not None:
            return error
        if key == TOLERANCE:
            return None if _ZERO <= value <= TOLERANCE_MAX else FIELD_TOLERANCE
        if key == STOP:
            return None if _ZERO < value < _HUNDRED else FIELD_STOP_RATIO
        return None if value > _ZERO else FIELD_POSITIVE

    def buy_errors(self, market: str) -> dict[str, str]:
        """S3의 그 코인 검사: 칸마다 범위, 첫 매수 금액 하한, 추가 한 번의 금액, 합(M3 명세
        3.11.2). 칸 이름(`FIRST`나 `MR_FIRST`, `ADD`, `TOLERANCE`)에서 글."""
        errors: dict[str, str] = {}
        first_key = self.first_key(market)
        for key in (first_key, ADD, TOLERANCE):
            error = self.number_error(market, key)
            if error is not None:
                errors[key] = error
        other = MR_FIRST if first_key == FIRST else FIRST  # 고르지 않은 방식의 칸은 저장 뒤 글만
        other_error = self._server_error(SERVER_KEYS[other], market)
        if other_error is not None:
            errors[other] = other_error
        budget = self.coin_budget(market)
        if budget is None:
            return errors
        name = coin_label(market)
        first = self._decimal(market, first_key)
        add = self._decimal(market, ADD)
        stop = self._decimal(market, STOP)
        usable_stop = stop is not None and _ZERO < stop < _HUNDRED
        if first_key not in errors and first is not None and usable_stop:
            floor = first_buy_floor(self.min_order, stop)
            amount = budget * first / _HUNDRED
            if amount < floor:
                errors[first_key] = first_buy_floor_text(name, money_text(amount), won_up(floor))
        if ADD not in errors and add is not None:
            floor = self.min_order * FIRST_BUY_FLOOR_FACTOR
            amount = budget * add / _HUNDRED
            if amount < floor:
                errors[ADD] = add_floor_text(name, money_text(amount), won_up(floor))
        if (
            ADD not in errors
            and first_key not in errors
            and first is not None
            and add is not None
            and first + add > _HUNDRED
        ):
            errors[ADD] = buy_sum_error_text(name)
        return errors

    def limit_error(self, market: str, key: str) -> str | None:
        return self.number_error(market, key)

    def daily_loss_error(self) -> str | None:
        if self._blank_ok(self.daily_loss):
            return None
        value, error = parse_integer(self.daily_loss)
        if error is not None:
            return error
        return self._server_error("daily_loss_limit") if value > 0 else FIELD_POSITIVE

    # --- S6, S7 ---

    def ai_choices(self, market: str) -> dict[AiSlot, AiChoice] | None:
        """그 코인의 네 칸. 값이 모두 고를 수 있는 값이 아니면 `None`."""
        choices: dict[AiSlot, AiChoice] = {}
        for slot in AI_ORDER:
            model = self.coin_values[market][ai_key(slot, "model")]
            effort = self.coin_values[market][ai_key(slot, "effort")]
            if model not in self.models or effort not in {e.value for e in Effort}:
                return None
            choices[slot] = AiChoice(slot, model, Effort(effort))
        return choices

    def profile(self, market: str) -> ModelProfile:
        choices = self.ai_choices(market)
        return profile_of(choices) if choices is not None else ModelProfile.CUSTOM

    def apply_profile(self, market: str | None, profile: ModelProfile) -> None:
        """구성을 고르면 네 칸이 그 값으로 채워진다(사용자 지정이면 그대로 둔다)."""
        values = PROFILES.get(profile)
        if values is None:
            return
        for choice in values.values():
            for part, value in (("model", choice.model), ("effort", choice.effort.value)):
                key = ai_key(choice.slot, part)
                if market is None:
                    self.set_all(key, value)
                else:
                    self.set(market, key, value)

    def ai_errors(self, market: str) -> dict[str, str]:
        errors = {}
        for key in AI_KEYS:
            error = self.number_error(market, key)
            if error is not None:
                errors[key] = error
        return errors

    def sell_errors(self, market: str) -> dict[str, str]:
        errors = {}
        for key in (MR_SELL, MR_LOSS):
            error = self.number_error(market, key)
            if error is not None:
                errors[key] = error
        return errors

    def set_models(self, models: tuple[str, ...]) -> None:
        """고를 수 있는 모델 목록. 비면 모델 칸의 값을 비운다(3.6)."""
        self.models = models
        if not models:
            for values in self.coin_values.values():
                for slot in AI_ORDER:
                    values[ai_key(slot, "model")] = ""
        self.changed.emit()

    def backup_error(self) -> str | None:
        low, high = BACKUP_DAYS_RANGE
        if not low <= self.backup_days <= high:
            return TEXT_BACKUP_DAYS_RANGE
        return self._server_error("backup_days")

    # --- 저장된 값 ---

    def load_saved(self, view: SettingsView) -> None:
        """저장된 설정으로 모든 값을 채운다(설정 화면과 예전 기록의 처음 설정. 3.4.4). 저장되지
        않은 값은 처음 값이다. 코인마다 값이 다른 단계는 "코인마다 따로 정하기"가 켜진다."""
        self.coins = ()
        self.coin_values = {}
        self.per_coin = dict.fromkeys(STEP_FIELDS, False)
        self.set_coins(view.coins)
        self.retention_days = (
            view.retention_days if view.retention_days is not None else DEFAULT_RETENTION
        )
        self.candle_unit = (view.candle_unit or DEFAULT_UNIT).value
        trade = view.trade
        if trade is not None:
            self.budget = f"{int(trade.budget):,}"
            self.paper_funds = f"{int(trade.paper_funds):,}"
            self.daily_loss = f"{int(trade.daily_loss_limit):,}"
            self.pause_stop = trade.pause_stop_loss.value
            self.backup_days = trade.backup_days
            for market in view.coins:
                ratio = trade.coin_ratios.get(market)
                if ratio is not None:
                    self.ratios[market] = percent_text(ratio)
                self.coin_values[market] = self._saved_coin(view, market)
        else:
            for market in view.coins:
                self.coin_values[market] = self._saved_coin(view, market)
        for step in STEP_FIELDS:
            self.per_coin[step] = len(view.coins) > 1 and self.differs(step)
        self.changed.emit()

    @staticmethod
    def _saved_coin(view: SettingsView, market: str) -> dict[str, str]:
        """그 코인의 저장된 코인마다 값(전체 하나의 값뿐이면 읽기 폴백. 3.4.3)을 글로."""
        values = dict(COIN_DEFAULTS)
        if view.trade is None:
            count = view.candle_count
            ai: dict[AiSlot, AiChoice] = {c.slot: c for c in view.ai_choices}
            coin = None
        else:
            coin = view.trade.coin(market)
            count = coin.candle_count if coin.candle_count is not None else view.candle_count
            ai = dict(coin.ai) if coin.ai else {c.slot: c for c in view.ai_choices}
        if coin is not None:
            for key, number in (
                (FIRST, coin.first_ratio),
                (MR_FIRST, coin.mr_first_ratio),
                (ADD, coin.add_ratio),
                (TOLERANCE, coin.tolerance),
                (STOP, coin.stop_ratio),
                (MR_LOSS, coin.mr_tolerable_loss),
            ):
                if number is not None:
                    values[key] = percent_text(number)
            values[INTERVAL] = str(coin.order_interval_s)
            values[METHOD] = coin.method.value
            values[MR_SELL] = "yes" if coin.mr_sell_unknown_fee else "no"
        if count is not None:
            values[COUNT] = str(count)
        for slot, choice in ai.items():
            values[ai_key(slot, "model")] = choice.model
            values[ai_key(slot, "effort")] = choice.effort.value
        return values

    # --- 시작 ---

    def result(self) -> SetupResult | None:
        """모든 값이 받는 값일 때만 시작 묶음을 만든다(아니면 `None`)."""
        if not self.coins or self.retention_days is None or not self.candle_unit:
            return None
        budget = self.budget_value()
        funds = _range_error(self.paper_funds, *PAPER_FUNDS_RANGE, TEXT_BUDGET_RANGE)[0]
        daily, _ = parse_integer(self.daily_loss)
        if budget is None or funds is None or daily is None or not self.pause_stop:
            return None
        ratios: dict[str, Decimal] = {}
        coin_settings: dict[str, CoinTradeSettings] = {}
        for market in self.coins:
            ratio = self.ratio_value(market)
            ai = self.ai_choices(market)
            if ratio is None or ai is None:
                return None
            ratios[market] = ratio
            values = self.coin_values[market]
            interval, _ = parse_integer(values[INTERVAL])
            coin_settings[market] = CoinTradeSettings(
                first_ratio=self._decimal(market, FIRST),
                mr_first_ratio=self._decimal(market, MR_FIRST),
                add_ratio=self._decimal(market, ADD) or _ZERO,
                tolerance=self._decimal(market, TOLERANCE) or _ZERO,
                stop_ratio=self._decimal(market, STOP) or _ZERO,
                order_interval_s=interval or 0,
                method=TradeMethod(values[METHOD]),
                mr_sell_unknown_fee=values[MR_SELL] == "yes",
                mr_tolerable_loss=self._decimal(market, MR_LOSS) or _ZERO,
                candle_count=int(values[COUNT]),
                ai=MappingProxyType(ai),
            )
        head = coin_settings[self.coins[0]]
        trade = TradeSettings(
            budget=Decimal(budget),
            coin_ratios=ratios,
            first_ratio=head.first_ratio,
            mr_first_ratio=head.mr_first_ratio,
            add_ratio=head.add_ratio,
            tolerance=head.tolerance,
            stop_ratio=head.stop_ratio,
            daily_loss_limit=Decimal(daily),
            order_interval_s=head.order_interval_s,
            method=head.method,
            pause_stop_loss=PauseStopLoss(self.pause_stop),
            mr_sell_unknown_fee=head.mr_sell_unknown_fee,
            mr_tolerable_loss=head.mr_tolerable_loss,
            paper_funds=Decimal(funds),
            backup_days=self.backup_days,
            coin_settings=MappingProxyType(coin_settings),
        )
        return SetupResult(
            coins=self.coins,
            retention_days=self.retention_days,
            candle_unit=CandleUnit(self.candle_unit),
            trade=trade,
            key=self.key_entry,
            key_present=self.key_present or self.key_entry is not None,
        )
