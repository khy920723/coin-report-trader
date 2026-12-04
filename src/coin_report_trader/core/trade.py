"""매매 계산의 공용 타입(M3 명세 3.4). 값, 설정, 가상 계정과 주문의 타입.

표준 라이브러리만 쓴다. 가격, 수량, 금액, 비율은 `Decimal`, 시각은 UTC가 붙은 `datetime`이다.
비율은 퍼센트 수다(예: 20은 20%).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from coin_report_trader.core.ai import AiChoice, AiSlot
from coin_report_trader.core.alerts import Mode


class TradeMethod(StrEnum):
    MEAN_REVERSION = "mean_reversion"
    TREND = "trend"


TRADE_METHOD_TITLES: Mapping[TradeMethod, str] = MappingProxyType(
    {TradeMethod.MEAN_REVERSION: "평균회귀", TradeMethod.TREND: "추세추종"}
)


class PauseStopLoss(StrEnum):
    """'멈춤' 중 손절(11절)."""

    KEEP = "keep"
    STOP = "stop"


PAUSE_STOP_LOSS_TITLES: Mapping[PauseStopLoss, str] = MappingProxyType(
    {PauseStopLoss.KEEP: "손절 계속", PauseStopLoss.STOP: "손절 중지"}
)


class OrderSide(StrEnum):
    BUY = "buy"
    SELL = "sell"


ORDER_SIDE_TITLES: Mapping[OrderSide, str] = MappingProxyType(
    {OrderSide.BUY: "매수", OrderSide.SELL: "매도"}
)


class OrderKind(StrEnum):
    LIMIT = "limit"
    MARKET = "market"


ORDER_KIND_TITLES: Mapping[OrderKind, str] = MappingProxyType(
    {OrderKind.LIMIT: "지정가", OrderKind.MARKET: "시장가"}
)


class OrderReason(StrEnum):
    JUDGMENT = "judgment"
    STOP_LOSS = "stop_loss"
    SELL_ALL = "sell_all"


ORDER_REASON_TITLES: Mapping[OrderReason, str] = MappingProxyType(
    {
        OrderReason.JUDGMENT: "판단",
        OrderReason.STOP_LOSS: "손절",
        OrderReason.SELL_ALL: "긴급 매도",
    }
)


class OrderState(StrEnum):
    OPEN = "open"
    FILLED = "filled"
    CANCELED = "canceled"
    UNCONFIRMED = "unconfirmed"
    NOT_SENT = "not_sent"
    FAILED = "failed"


ORDER_STATE_TITLES: Mapping[OrderState, str] = MappingProxyType(
    {
        OrderState.OPEN: "걸림",
        OrderState.FILLED: "체결",
        OrderState.CANCELED: "취소",
        OrderState.UNCONFIRMED: "확인 안 됨",
        OrderState.NOT_SENT: "보내지지 않음",
        OrderState.FAILED: "실패",
    }
)


class PauseKind(StrEnum):
    USER = "user"
    ERROR = "error"


class ErrorPauseCause(StrEnum):
    EXCHANGE = "exchange"
    """거래를 계속 막는 거래소 오류."""
    UNEXPECTED = "unexpected"
    """예상하지 못한 오류."""
    SAVE = "save"
    """저장 실패."""


ERROR_PAUSE_CAUSE_TITLES: Mapping[ErrorPauseCause, str] = MappingProxyType(
    {
        ErrorPauseCause.EXCHANGE: "일시 차단",
        ErrorPauseCause.UNEXPECTED: "예상하지 못한 오류",
        ErrorPauseCause.SAVE: "저장 실패",
    }
)
"""{오류 종류}의 글(3.10.2). 3단계에 거래를 계속 막는 거래소 오류는 "일시 차단"뿐이다(3.8.4)."""


class RoundStage(StrEnum):
    """값이 곧 설계서 4.2의 3의 단계 글이다. 화면은 `CLEANUP`을 "주문 정리"로 보인다(3.17.2)."""

    CLEANUP = "정리"
    STATS = "봉 통계"
    AI = "AI 호출"
    ACCOUNT = "계정 읽기"
    ORDER = "검사와 주문"
    RECORD = "기록"


class StartupStep(StrEnum):
    """켠 직후와 절전에서 돌아온 직후의 차례의 단계(M4 명세 3.4). 값이 곧 단계 이름의 글이다."""

    NETWORK = "네트워크 확인"
    RECONCILE = "거래소와 맞춰 보기"
    STOP_CHECK = "손절 점검"
    MISSED = "놓친 회차"


class NoOrderReason(StrEnum):
    """주문하지 않은 까닭. 값이 곧 화면과 기록의 글이다(3.5.2, 3.8.2)."""

    NOTHING = "아무것도 하지 않음"
    PRICE_NOT_ABOVE_AVG = "현재가가 평균 매수가 이하"
    NOT_OVER_AVG_AND_FEE = "예측 가격이 평균 매수가와 수수료를 넘지 않음"
    FEE_UNKNOWN = "수수료율을 몰라 팔지 않음"
    NO_AVG_PRICE = "평균 매수가 없음"
    NO_JUDGMENT = "판단을 받지 못함"
    DROPPED_BY_STOP_LOSS = "손절로 판단을 버림"
    NO_BUY_AFTER_STOP_LOSS = "손절 뒤라 새로 사지 않음"
    DROPPED_BY_PAUSE = "멈춤으로 버림"
    DAILY_LOSS_LIMIT = "하루 손실 한도"
    CAUTION = "유의·주의"
    SETTINGS_CHECK = "설정이 검사에 걸림"
    ORDER_INTERVAL = "주문 간격"
    COIN_BUDGET = "코인 예산"
    BUDGET = "예산"
    NO_KRW = "가상 원화가 모자람"
    UNCONFIRMED_ORDER = "확인 안 된 주문"
    DAILY_CANCEL_CAP = "하루 걸었다 지우기 상한"
    PRICE_GUARD = "가격 안전 검사"
    BELOW_MIN_ORDER = "최소 주문 금액보다 작음"
    NO_SELLABLE_QTY = "팔 수 있는 수량이 없음"
    NO_PRICE_OR_TICK = "현재가나 호가 단위를 받지 못함"


PAPER_FEE_RATE: Final = Decimal("0.0005")
"""모의매매의 수수료율(3.7.3)."""
MIN_ORDER_FALLBACK: Final = Decimal("5000")
"""최소 주문 금액을 모를 때의 값(5.1절)."""
SAFETY_UP: Final = Decimal("0.02")
SAFETY_DOWN: Final = Decimal("0.5")
SAFETY_SELL_UP: Final = Decimal("2")
FIRST_BUY_FLOOR_FACTOR: Final = Decimal("1.1")
QTY_PLACES: Final = 8
TOLERANCE_MAX: Final = Decimal("2")
"""허용 범위의 위 끝(%). 0 이상 이것 이하(3.8.5)."""
STOP_CHECK_SECONDS: Final = 60
CANCEL_CONFIRM_SECONDS: Final = 10
UNCONFIRMED_CLOSE_SECONDS: Final = 600
DAILY_CANCEL_LIMIT: Final = 48
BACKUP_DAYS_RANGE: Final = (1, 730)
"""DB 백업을 남기는 날 수의 범위(처음 설정 명세 3.10)."""
BACKUP_DAYS_OPTIONS: Final = (30, 90, 180, 365, 730)
"""DB 백업 고르기의 목록(30·90·180·365일, 2년=730일. 처음 값은 30일)."""
BUDGET_RANGE: Final = (Decimal(100000), Decimal(100000000))
"""예산(원)의 범위. 정수(처음 설정 명세 3.5.1)."""
PAPER_FUNDS_RANGE: Final = BUDGET_RANGE
"""모의매매 가상 자금(원)의 범위. 예산과 같다."""
QUOTE_REFRESH_SECONDS: Final = 60
"""코인 표(S1)가 보이는 동안 시세를 다시 읽는 간격(처음 설정 명세 3.3)."""
FIRST_SETUP_LEVEL_COIN_SETTINGS: Final = "4"
"""`first_setup_level`의 새 값: 코인마다 값이 있는 처음 설정을 마친 기록(처음 설정 명세 3.4.4).
`"3"`(`FIRST_SETUP_LEVEL_STAGE3`)보다 크고, 글로 견주어도 그렇다."""
STARTUP_RETRY_SECONDS: Final = 60
"""켜는 차례의 단계가 실패하면 이만큼 뒤에 그 단계부터 다시 한다(M4 명세 3.4)."""
STARTUP_ALERT_AFTER: Final = 5
"""같은 단계가 이만큼 잇달아 실패하면 A-21이다(M4 명세 3.4)."""
STANDBY_GAP_SECONDS: Final = 180
"""깰 때 `Clock.suspended_seconds()`가 이만큼 넘게 늘면 절전에서 돌아온 것이다(M4 명세 3.6)."""


@dataclass(frozen=True)
class CoinTradeSettings:
    """코인마다 정하는 값(처음 설정 명세 3.4.1, 3.11). 필드의 타입은 `TradeSettings`의 같은 이름과
    같다."""

    first_ratio: Decimal | None
    """추세추종 첫 매수 비율(%). 고르지 않은 방식이면 `None`일 수 있다."""
    mr_first_ratio: Decimal | None
    """평균회귀 첫 매수 비율(%). 고르지 않은 방식이면 `None`일 수 있다."""
    add_ratio: Decimal
    """추가 한 번의 비율(%)."""
    tolerance: Decimal
    """허용 범위(%)(M3 명세 3.8.5)."""
    stop_ratio: Decimal
    """손절 비율(%)."""
    order_interval_s: int
    method: TradeMethod
    mr_sell_unknown_fee: bool
    """'팔지'."""
    mr_tolerable_loss: Decimal
    """감내할 손해(%)."""
    candle_count: int | None
    """봉 개수(100, 200, 500). 저장되지 않았으면 `None`."""
    ai: Mapping[AiSlot, AiChoice]
    """네 칸의 모델과 노력 값. 저장되지 않은 칸은 없다."""


@dataclass(frozen=True)
class TradeSettings:
    budget: Decimal
    """예산(원)."""
    coin_ratios: Mapping[str, Decimal]
    """마켓 코드에서 투자 비율(%)."""
    first_ratio: Decimal | None
    """추세추종 첫 매수 비율(%). 고르지 않은 방식이면 `None`일 수 있다.

    이 필드부터 `mr_tolerable_loss`까지의 일곱 필드와 `order_interval_s`, `method`는 코인마다 값
    (`coin_settings`)으로 옮겨 가는 중의 지금 필드다. 이 필드를 읽는 층이 다 옮겨 갈 때까지
    그대로 남기고, 새 코드는 `coin(market)`을 쓴다(처음 설정 명세 4절의 3번)."""
    mr_first_ratio: Decimal | None
    """평균회귀 첫 매수 비율(%). 고르지 않은 방식이면 `None`일 수 있다."""
    add_ratio: Decimal
    """추가 한 번의 비율(%)."""
    tolerance: Decimal
    """허용 범위(%)(3.8.5)."""
    stop_ratio: Decimal
    """손절 비율(%)."""
    daily_loss_limit: Decimal
    """하루 손실 한도(원)."""
    order_interval_s: int
    method: TradeMethod
    pause_stop_loss: PauseStopLoss
    mr_sell_unknown_fee: bool
    """'팔지'."""
    mr_tolerable_loss: Decimal
    """감내할 손해(%)."""
    paper_funds: Decimal
    """모의매매 가상 자금(원)."""
    backup_days: int
    coin_settings: Mapping[str, CoinTradeSettings] = field(
        default_factory=lambda: MappingProxyType({})
    )
    """마켓 코드에서 코인마다 값(처음 설정 명세 3.11). 없으면 `coin`이 위의 전체 하나의 값으로
    대신한다(읽기 폴백. 같은 명세 3.4.3)."""

    def coin_budget(self, market: str) -> Decimal:
        """코인 예산: `budget × coin_ratios[market] ÷ 100`. 원 아래를 버리지 않는다(5.5절)."""
        return self.budget * self.coin_ratios[market] / Decimal(100)

    def coin(self, market: str) -> CoinTradeSettings:
        """그 코인의 값. `coin_settings`에 있으면 그것이고, 없으면 전체 하나의 값으로 만든 것이다
        (봉 개수와 모델·노력은 이 값에 없으므로 `None`과 빈 묶음이다)."""
        found = self.coin_settings.get(market)
        if found is not None:
            return found
        return CoinTradeSettings(
            first_ratio=self.first_ratio,
            mr_first_ratio=self.mr_first_ratio,
            add_ratio=self.add_ratio,
            tolerance=self.tolerance,
            stop_ratio=self.stop_ratio,
            order_interval_s=self.order_interval_s,
            method=self.method,
            mr_sell_unknown_fee=self.mr_sell_unknown_fee,
            mr_tolerable_loss=self.mr_tolerable_loss,
            candle_count=None,
            ai=MappingProxyType({}),
        )


@dataclass(frozen=True)
class OrderRules:
    """주문을 만들 때마다 코인마다 쓰는 거래소 규칙(3.8.1)."""

    tick_size: Decimal
    min_order: Decimal


@dataclass(frozen=True)
class PaperHolding:
    market: str
    qty: Decimal
    """보유 전체."""
    locked_qty: Decimal
    """프로그램 매도 주문에 묶인 수량."""
    avg_price: Decimal | None
    """평균 매수가(9절). 보유가 0이면 `None`."""
    buy_amount_sum: Decimal
    buy_qty_sum: Decimal
    """보유가 0이 된 뒤의 매수 합(3.7.1)."""


@dataclass(frozen=True)
class PaperAccount:
    krw: Decimal
    """가상 원화 전체."""
    locked_krw: Decimal
    """걸린 매수 주문에 묶인 원화(수수료 포함)."""
    holdings: tuple[PaperHolding, ...]


@dataclass(frozen=True)
class OrderRecord:
    order_id: int
    uid: str
    """식별값."""
    mode: Mode
    round_id: int | None
    market: str
    side: OrderSide
    kind: OrderKind
    reason: OrderReason
    price: Decimal | None
    """시장가는 `None`."""
    qty: Decimal
    state: OrderState
    created_utc: datetime
    closed_utc: datetime | None
    error_name: str | None


@dataclass(frozen=True)
class FillRecord:
    fill_id: int
    order_id: int
    mode: Mode
    market: str
    side: OrderSide
    price: Decimal
    qty: Decimal
    fee: Decimal
    realized_pnl: Decimal | None
    """매도만."""
    filled_utc: datetime


@dataclass(frozen=True)
class OrderPlan:
    market: str
    side: OrderSide
    kind: OrderKind
    reason: OrderReason
    price: Decimal | None
    qty: Decimal
    amount: Decimal
    """가격 × 수량. 시장가 매도는 그때 최우선 매수 호가 × 수량의 어림."""
