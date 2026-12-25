"""화면이 받는 값(`UiUpdate`). 조립(`app`)이 만들어 `MainWindow.apply`로 보낸다."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from types import MappingProxyType

from coin_report_trader.core.ai import (
    AiChoice,
    AiSlot,
    AiStatus,
    Belief,
    CandleJudgment,
    Direction,
    ReportState,
    SearchJudgment,
    TokenUsage,
    Verdict,
)
from coin_report_trader.core.alerts import AlertCategory, Mode
from coin_report_trader.core.exchange import LiveConfirmView, LiveSettings, LiveTradeSettings
from coin_report_trader.core.market import CandleUnit, CoinQuote, Market
from coin_report_trader.core.stats import BarStats
from coin_report_trader.core.trade import (
    CoinTradeSettings,
    ErrorPauseCause,
    OrderRecord,
    OrderSide,
    PaperHolding,
    RoundStage,
    StartupStep,
    TradeSettings,
)

SAVE_TARGET_SETTINGS = "settings"
SAVE_TARGET_ALERT_DELETE = "alert_delete"
SAVE_TARGET_REPORT = "report"
"""보고서를 읽지 못했을 때만 쓴다(M2 명세 3.12.1)."""
SAVE_TARGET_EXPORT = "history_export"
SAVE_TARGET_UNINSTALL = "uninstall"
"""프로그램 지우기를 시작하지 못했을 때의 `SaveResult.target`(프로그램 지우기 명세 3.6)."""
"""기록 화면의 CSV 내보내기 결과(M3 명세 3.15.2)."""


class LoadState(StrEnum):
    LOADING = "loading"
    """그 코인(또는 목록)의 받기가 돌고 있다."""
    READY = "ready"
    """마지막 받기가 성공했고 값이 있다."""
    NO_DATA = "no_data"
    """값이 하나도 없다."""
    FAILED = "failed"
    """마지막 받기가 실패했다."""


@dataclass(frozen=True)
class CoinView:
    """한 코인의 현황 칸. 각 `state`에 어떤 값이 담기는지는 M1 명세 3.4절의 묶음을 따른다."""

    market: str
    state: LoadState
    last_incomplete: bool = False
    """저장된 마지막 봉(고른 단위)이 미완성인지."""
    fetched_at: datetime | None = None
    """마지막으로 성공한 받기가 끝난 때(요청과 저장이 오류 없이 끝난 것)."""
    error_name: str | None = None
    """마지막 받기가 실패했으면 그 오류 이름."""
    blocked_until: datetime | None = None
    """일시 차단 중이면 다시 받는 때."""
    as_of: datetime | None = None
    """조립이 이 값을 만든 때(`Clock.now()`). 화면은 "오늘"의 기준으로만 쓴다. 없으면 `None`."""
    stats: BarStats | None = None
    """그 코인의 봉 통계(3.4). 조립이 늘 담는다(봉이 하나도 없으면 `bar_count`가 0이고 값이 모두
    `None`). 기본값 `None`은 화면 시험이 값 없이 만들 때만 쓴다."""


@dataclass(frozen=True)
class MarketsView:
    state: LoadState
    markets: tuple[Market, ...] = ()
    error_name: str | None = None
    blocked_until: datetime | None = None
    """일시 차단 중이면 다시 받을 수 있는 때(3.4의 "일시 차단 중" 묶음)."""
    as_of: datetime | None = None
    """조립이 이 값을 만든 때(`Clock.now()`). `CoinView.as_of`와 같다."""


class UninstallBlock(StrEnum):
    """'프로그램 지우기'가 막힌 까닭(프로그램 지우기 명세 3.5, 3.8)."""

    LIVE_ON = "live_on"
    LIVE_ORDERS_OPEN = "live_orders_open"
    SETTINGS_UNREADABLE = "settings_unreadable"
    NO_UNINSTALLER = "no_uninstaller"


@dataclass(frozen=True)
class SettingsView:
    coins: tuple[str, ...] = ()
    """마켓 코드, 설정 목록 순서."""
    retention_days: int | None = None
    """7, 30, 90 가운데 하나. 고르기 전에는 `None`."""
    first_setup_done: bool = False
    state: LoadState = LoadState.READY
    """`READY`(읽었다)나 `FAILED`(켤 때 설정을 읽지 못했다). `FAILED`면 다른 세 필드는 뜻이 없다."""
    candle_unit: CandleUnit | None = None
    """고른 봉 단위(1단계 보완). 저장되지 않았으면 `None`."""
    candle_count: int | None = None
    """고른 봉 개수(1단계 보완). 저장되지 않았으면 `None`."""
    ai_choices: tuple[AiChoice, ...] = ()
    """저장된 AI의 칸만 담는다. 차례는 `AiSlot`의 차례(M2 명세 3.4)."""
    autostart: bool = False
    """PC를 켜면 자동으로 시작할지(저장된 값. M1 명세 3.16.3). 처음 값은 꺼짐."""
    autostart_supported: bool = False
    """이 실행에서 레지스트리를 쓸 수 있는지. 자료 스레드가 `supported()`로 채운다."""
    autostart_error: str | None = None
    """마지막 맞추기의 실패 글. 없으면 `None`."""
    trade: TradeSettings | None = None
    """저장된 매매 칸이 모두 있을 때만 값이 있다. 3단계 전(1·2단계)의 기록은 `None`(M3 명세 3.4)."""
    live: LiveSettings | None = None
    """저장된 실거래 설정(M5 명세 3.4). 3단계 전의 기록은 `None`."""
    coin_settings: Mapping[str, CoinTradeSettings] = field(
        default_factory=lambda: MappingProxyType({})
    )
    """마켓 코드에서 코인마다 값(처음 설정 명세 3.11). 없으면 비어 있고, 읽는 쪽이 전체 하나의
    값으로 대신한다(같은 명세 3.4.3의 읽기 폴백)."""
    funds_editable: bool = False
    """가상 자금 칸을 고칠 수 있는지(설정 위치 명세 3.5): 처음 설정을 마쳤고 모의매매이고 사용자
    멈춤이 걸려 있을 때 참이다. 값은 `app`이 채운다(처음 값은 거짓)."""
    funds_floor: Decimal | None = None
    """가상 자금을 줄일 수 있는 가장 작은 값(원. 3.5). 가상 계정이 없으면 `None`."""
    uninstall_block: UninstallBlock | None = None
    """'프로그램 지우기'가 막힌 까닭(프로그램 지우기 명세 3.5). 막힘이 없으면 `None`.
    값은 `app`이 채운다."""


@dataclass(frozen=True)
class AlertDetail:
    """오류 알림과 기타 알림의 자세한 글."""

    stage: str
    coin: str | None
    error_name: str
    content: str
    after: str
    """그 뒤에 한 일."""


@dataclass(frozen=True)
class AlertView:
    id: int
    created_at: datetime
    mode: Mode
    category: AlertCategory
    code: str
    """알림 번호. 예: `A-1`."""
    coin: str | None
    """마켓 코드."""
    text: str
    """앞에 코인을 붙이지 않은 글."""
    detail: AlertDetail | None = None
    seen: bool = False
    discord_failed: bool = False
    """`discord_state`가 `"failed"`인 것."""
    report_id: int | None = None
    """A-26이 가리키는 보고서의 `reports.id`. 다른 알림은 `None`(M2 명세 3.4, 3.10)."""


@dataclass(frozen=True)
class RecentFill:
    """최근 체결 한 건(판 1.3.0 명세 3.1의 B2)."""

    filled_utc: datetime
    market: str
    side: OrderSide
    qty: Decimal
    price: Decimal


@dataclass(frozen=True)
class TodoItem:
    """해야 할 일 한 줄(B3): 행동이 필요한 알림의 글, 시각, '가 보기' 대상."""

    alert_id: int
    created_at: datetime
    code: str
    category: AlertCategory
    coin: str | None
    text: str
    report_id: int | None = None


def _no_counts() -> Mapping[AlertCategory, int]:
    return MappingProxyType({})


@dataclass(frozen=True)
class AlertsView:
    alerts: tuple[AlertView, ...]
    """새것이 앞."""
    unseen: Mapping[AlertCategory, int] = field(default_factory=_no_counts)
    """분류마다 아직 보지 않은 알림의 수."""
    state: LoadState = LoadState.READY
    todos: tuple[TodoItem, ...] = ()
    """해야 할 일(판 1.3.0 B3): 지금 모드의 안 본 오류 분류 알림. 새것이 앞이고 없으면 빈 목록."""


@dataclass(frozen=True)
class WebhookView:
    """알림센터 탭의 디스코드 웹후크 주소 칸. 주소 자체는 담지 않는다."""

    category: AlertCategory
    saved: bool
    save_message: str | None = None
    """저장·지우기의 칸 아래 글."""
    test_message: str | None = None
    """확인용 글의 칸 아래 글. 두 글은 따로 담아 서로 덮어쓰지 않는다."""
    unreadable: bool = False
    """켤 때 보관소에서 그 분류의 주소를 읽지 못했으면 참(M2 명세 3.12.7)."""


@dataclass(frozen=True)
class SaveResult:
    target: str
    """`SAVE_TARGET_SETTINGS`나 `SAVE_TARGET_ALERT_DELETE`. 주소 칸의 결과는 쓰지 않는다."""
    ok: bool
    message: str | None = None
    field_errors: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    """칸 이름(M3 명세 3.11.2)에서 그 칸의 글."""


@dataclass(frozen=True)
class AiStatusView:
    """AI의 상태(M2 명세 3.4)."""

    status: AiStatus
    version: str | None
    """읽은 버전 글. 못 읽었으면 `None`."""
    as_of: datetime | None = None


@dataclass(frozen=True)
class RoundItem:
    """보고서 목록의 한 줄(한 회차)."""

    report_id: int
    round_number: int
    close_utc: datetime
    """그 회차의 봉 마감 시각."""
    state: ReportState
    direction: Direction | None
    failure: str | None
    """실패 종류, 쉰 까닭, 오류 이름 가운데 하나의 글."""


@dataclass(frozen=True)
class ReportListView:
    market: str
    items: tuple[RoundItem, ...]
    """새것이 앞. 많아야 `REPORT_LIST_LIMIT`개."""
    state: LoadState
    """`LOADING`, `READY`, `FAILED`."""


@dataclass(frozen=True)
class EvidenceItem:
    part: AiSlot
    """세 부분 가운데 하나."""
    seq: int
    text: str


@dataclass(frozen=True)
class ComparedItem:
    part: AiSlot
    seq: int
    text: str
    """앞 회차의 근거 글."""
    verdict: Verdict


@dataclass(frozen=True)
class ChecklistItem:
    seq: int
    text: str
    belief: Belief
    compared: int
    hits: int


@dataclass(frozen=True)
class SourceItem:
    seq: int
    title: str
    url: str


@dataclass(frozen=True)
class LastResult:
    round_number: int
    """지난 판단의 회차."""
    predicted_price: Decimal
    actual_price: Decimal | None
    diff: Decimal | None
    """비율(3.9)."""
    hit: Verdict | None
    """`HIT`나 `MISS`. 셀 수 없으면 `None`."""


@dataclass(frozen=True)
class ReportView:
    """한 회차의 보고서(M2 명세 3.4)."""

    report_id: int
    market: str
    round_number: int
    close_utc: datetime
    state: ReportState
    failure: str | None
    base_price: Decimal | None
    """최종 예측에 준 현재가."""
    search_judgment: SearchJudgment | None
    candle_judgment: CandleJudgment | None
    direction: Direction | None
    predicted_price: Decimal | None
    predicted_reason: str | None
    buy_price: Decimal | None
    sell_price: Decimal | None
    result_text: str | None
    last_result: LastResult | None
    compared: tuple[ComparedItem, ...]
    checklist: tuple[ChecklistItem, ...]
    evidence: tuple[EvidenceItem, ...]
    sources: tuple[SourceItem, ...]
    tokens: TokenUsage | None
    elapsed_report_seconds: int | None
    as_of: datetime | None = None
    order_summary: str | None = None
    no_order_reason: str | None = None
    elapsed_order_seconds: int | None = None
    """주문까지 걸린 시간(`reports.elapsed_order_s`. M3 명세 3.4)."""


@dataclass(frozen=True)
class TradeStatusView:
    """상태 띠와 상태 줄(M3 명세 3.4)."""

    user_paused: bool
    error_paused: bool
    error_cause: ErrorPauseCause | None
    error_detail: str | None
    """거래소 오류면 {오류 종류}."""
    stop_loss_off: bool
    """"지금 손절이 동작하지 않음"."""
    starting_step: StartupStep | str | None
    """켜는 중의 글."""
    next_round_utc: datetime | None
    blocked_until: datetime | None = None
    """원인이 일시 차단이면 차단이 풀리는 때(3.10.2)."""
    uncanceled: tuple[str, ...] = ()
    """오류 멈춤일 때 취소하지 못한 주문의 요약."""
    as_of: datetime | None = None
    mode: Mode = Mode.PAPER
    """그때의 모드(M5 명세 3.4)."""
    starting_retry: bool = False
    """켜는 차례의 단계가 실패해 다시 시도하는 중이다(`error` 토큰의 색. M4 명세 3.4, 3.10.1)."""


@dataclass(frozen=True)
class CoinTradeView:
    """코인 칸의 3단계 값(M3 명세 3.4)."""

    market: str
    price: Decimal | None
    price_read_utc: datetime | None
    holding: PaperHolding | None
    sellable_qty: Decimal
    value: Decimal | None
    """평가 금액."""
    stop_line: Decimal | None
    dust: bool
    """팔 수 없는 잔량."""
    last_direction: Direction | None
    last_round: int | None
    open_orders: tuple[OrderRecord, ...]
    buy_blocked: tuple[str, ...]
    """"새 매수 막힘"의 까닭들."""
    caution: bool
    sell_all: str | None
    """전량 매도 결과의 글(3.10.3)."""
    as_of: datetime | None = None


@dataclass(frozen=True)
class TodayView:
    realized_pnl: Decimal
    daily_loss_limit: Decimal
    used: Decimal
    """전체 매수 원가와 걸린 매수 주문."""
    budget: Decimal
    """예산. 고른 코인 전체의 상한(5.5절)."""
    paper_krw: Decimal
    limit_reached: bool
    as_of: datetime | None = None
    recent_fills: tuple[RecentFill, ...] = ()
    """최근 체결 3건(판 1.3.0 B2): 지금 모드의 체결 가운데 가장 늦은 3건이 늦은 순서다. 없으면
    빈 목록."""


@dataclass(frozen=True)
class RoundNowView:
    round_number: int | None
    stage: RoundStage | None
    next_round_utc: datetime | None
    paused: bool
    as_of: datetime | None = None


@dataclass(frozen=True)
class PerformanceRow:
    """모의 성적의 한 줄(M3 명세 3.16.1). 합계 줄은 `market`이 `None`이다."""

    market: str | None
    ok_rounds: int
    hits: int
    countable: int
    realized_pnl: Decimal
    wins: int
    sells: int
    unrealized_pnl: Decimal | None
    asset_change: Decimal | None
    """합계 줄만."""
    diff_mean: Decimal | None
    diff_abs_mean: Decimal | None
    """예측 차이 평균과 그 크기의 평균. 셀 수 있는 판단이 없으면 `None`."""


@dataclass(frozen=True)
class PerformanceView:
    rows: tuple[PerformanceRow, ...]
    """코인마다, 끝에 합계 한 줄."""
    as_of: datetime | None = None


class HistoryTab(StrEnum):
    ROUNDS = "rounds"
    JUDGMENTS = "judgments"
    ORDERS = "orders"
    FILLS = "fills"
    PAUSES = "pauses"
    EXTERNAL = "external"
    """외부 변동(M5 명세 3.4)."""


@dataclass(frozen=True)
class HistoryRow:
    key: str
    cells: tuple[str, ...]
    """화면에 보일 글."""
    detail: tuple[tuple[str, str], ...]
    """자세한 글의 이름과 값."""
    report_id: int | None
    market: str | None = None
    """그 줄의 코인. 판단 줄의 "보고서 보기"가 `load_reports(market)`를 부를 때 쓴다."""


@dataclass(frozen=True)
class HistoryView:
    tab: HistoryTab
    market: str | None
    """`None`은 모든 코인."""
    day: date
    """한국 날짜."""
    columns: tuple[str, ...]
    rows: tuple[HistoryRow, ...]
    state: LoadState


@dataclass(frozen=True)
class BelowStopView:
    """SCR-06-5를 띄울 값(3.11.4)."""

    market: str
    avg_price: Decimal
    price: Decimal
    stop_line: Decimal


class AccountState(StrEnum):
    """계정 화면의 상태(M5 명세 3.4, 3.15)."""

    BEFORE_SETUP = "before_setup"
    """처음 설정 전."""
    NO_KEY = "no_key"
    LOADING = "loading"
    """처음 읽는 중."""
    OK = "ok"
    FAILED = "failed"
    """읽기 실패. 마지막 값을 흐리게 보인다."""
    BLOCKED = "blocked"
    """오류 멈춤의 원인이 일시 차단이라 읽지 않음."""


@dataclass(frozen=True)
class AccountRow:
    """계정 화면의 한 줄(원화가 아닌 통화 하나)."""

    currency: str
    """코인 기호."""
    market: str | None
    """원화 마켓이 있으면 `KRW-{통화}`."""
    qty: Decimal
    """주문 가능 + 묶임."""
    locked: Decimal
    avg_buy_price: Decimal | None
    avg_modified: bool
    price: Decimal | None
    buy_amount: Decimal | None
    value: Decimal | None
    pnl: Decimal | None
    pnl_rate: Decimal | None
    picked: bool
    """이 앱이 고른 코인."""
    note: str | None
    """"원화 마켓 없음", "현재가를 읽지 못함", "평균 매수가 없음"."""


@dataclass(frozen=True)
class AccountView:
    """계정 화면의 값(M5 명세 3.4, 3.15). 금액이 없으면(처음 읽기 전) 금액 칸은 `None`이다."""

    state: AccountState
    krw_available: Decimal | None
    krw_locked: Decimal | None
    holdings_value: Decimal | None
    total_assets: Decimal | None
    total_buy: Decimal | None
    total_pnl: Decimal | None
    total_pnl_rate: Decimal | None
    rows: tuple[AccountRow, ...]
    """3.15.3의 차례."""
    excluded_value: int
    """총자산에서 뺀 줄의 수."""
    excluded_pnl: int
    """손익 합에서 뺀 줄의 수."""
    read_utc: datetime | None
    error_name: str | None
    reading: bool
    as_of: datetime | None = None


@dataclass(frozen=True)
class CoinLiveProgress:
    """코인 하나의 '실거래까지'(판 1.3.0 명세 3.1의 B1). 실거래를 켜는 조건의 셈(`LiveBlock`)과
    같은 센 수와 N을 쓴다. 읽기 전용이다."""

    market: str
    count: int
    """지금까지 센 모의 예측 횟수."""
    target: int
    """채울 횟수 N."""
    remaining: int
    """남은 횟수(`max(0, target - count)`)."""
    expected_utc: datetime | None
    """예상 날짜와 때: 지금 + 남은 횟수 × 회차 주기. 다 채웠거나 주기를 모르면 `None`."""
    hits: int
    """방향을 맞춘 수."""
    countable: int
    """맞았는지 셀 수 있는 수(방향 맞춘 비율은 hits ÷ countable)."""


@dataclass(frozen=True)
class LiveStatusView:
    mode: Mode
    allowed: bool
    """실거래 허용 값."""
    blocks: tuple[str, ...]
    """`LiveBlock`의 글."""
    counts: tuple[tuple[str, int, int], ...]
    """(코인, 센 수, N)."""
    sell_all_done: bool
    as_of: datetime | None = None
    menu_locked: bool = False
    """매매(실거래) 메뉴의 잠금 모습(메뉴 나누기 명세 3.2): `blocks`에 `NO_COINS`나
    `NOT_ENOUGH_ROUNDS`가 있고 모드가 모의매매일 때 참이다. 값은 `app`이 채운다."""
    live_values_editable: bool = False
    """실거래 값(예산과 코인별 투자 비율 말고 나머지)을 고칠 수 있는지(설정 위치 명세 3.8).
    값은 `app`이 채운다(처음 값은 거짓)."""
    live_budget_editable: bool = False
    """실거래 예산과 코인별 투자 비율을 고칠 수 있는지(3.8)."""
    live_settings_saved: bool = False
    """실거래 매매 설정이 저장되어 있는지(`live_trade_saved`. 3.9)."""
    progress: tuple[CoinLiveProgress, ...] = ()
    """코인마다 '실거래까지'(판 1.3.0 B1). 고른 코인의 차례다. 값은 `app`이 채운다."""


@dataclass(frozen=True)
class LiveTradeView:
    """매매(실거래) 화면이 읽는 실거래 값(설정 위치 명세 3.11).

    `saved`가 거짓이면 `settings`는 모의매매 값을 복사한 시작값이다(예산, 코인별 투자 비율, 하루
    손실 한도는 저장된 것만 있고 없으면 비어 있다).
    """

    settings: LiveTradeSettings
    saved: bool = False
    as_of: datetime | None = None


@dataclass(frozen=True)
class UpbitKeyView:
    """업비트 키의 상태. 키의 값은 들지 않는다."""

    present: bool
    created: date | None
    expires: date | None
    can_edit: bool
    """멈춤 상태."""
    message: str | None
    """지우지 못함 등."""


@dataclass(frozen=True)
class CoinQuoteListView:
    """`refresh_coin_quotes`의 결과: 처음 설정의 코인 표에 보일 시세(처음 설정 명세 3.3, 3.11).

    이 값은 어디에도 저장하지 않는다. 읽지 못하면 `quotes`가 비고 `error_name`이 있다(화면이
    마지막 값을 흐리게 보인다).
    """

    quotes: tuple[CoinQuote, ...] = ()
    as_of: datetime | None = None
    """읽은 때(UTC). 읽지 못했으면 `None`."""
    error_name: str | None = None
    """읽지 못했을 때의 오류 이름(`ERROR_…`). 읽었으면 `None`."""


UiUpdate = (
    CoinView
    | MarketsView
    | SettingsView
    | AlertsView
    | WebhookView
    | SaveResult
    | AiStatusView
    | ReportListView
    | ReportView
    | TradeStatusView
    | CoinTradeView
    | TodayView
    | RoundNowView
    | PerformanceView
    | HistoryView
    | BelowStopView
    | AccountView
    | LiveStatusView
    | LiveTradeView
    | UpbitKeyView
    | LiveConfirmView
    | CoinQuoteListView
)
