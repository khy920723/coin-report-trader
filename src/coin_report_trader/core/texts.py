"""화면과 조립이 같이 쓰는 글: 단계 이름, 알림 번호, 오류 이름, 알림과 칸 아래의 글.

M1 명세 3.9절과 화면 설계서(8.4, 12)의 글이다. `{시각}`처럼 값이 들어가는 글은 함수로 둔다.
"""

from collections.abc import Mapping
from datetime import datetime
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from types import MappingProxyType
from typing import Final

from coin_report_trader.core.ai import ModelProfile
from coin_report_trader.core.clock import KST
from coin_report_trader.core.market import CANDLE_UNIT_TITLES, CandleUnit
from coin_report_trader.core.trade import StartupStep

# --- 단계 이름("단계"에 쓴다) ---
STAGE_MARKETS: Final = "코인 목록 받기"
STAGE_CANDLES: Final = "봉 받기"
STAGE_CANDLE_SAVE: Final = "봉 저장"
STAGE_STATS: Final = "봉 통계 계산"
STAGE_SETTINGS_SAVE: Final = "설정 저장"
STAGE_ALERT_SAVE: Final = "알림 저장"
STAGE_ALERT_DELETE: Final = "알림 지우기"
STAGE_WEBHOOK_SAVE: Final = "주소 저장"
STAGE_WEBHOOK_DELETE: Final = "주소 지우기"
STAGE_STARTUP: Final = "켜기"
STAGE_PRICE: Final = "현재가 읽기"
STAGE_REPORT: Final = "AI 보고서"
STAGE_REPORT_SAVE: Final = "보고서 저장"
STAGE_ACCOUNT: Final = "계정 읽기"
STAGE_ORDER: Final = "주문"
STAGE_ORDER_SAVE: Final = "주문 저장"
STAGE_STOP_LOSS: Final = "손절"
STAGE_SELL_ALL: Final = "긴급 매도"
STAGE_RECONCILE: Final = "거래소와 맞춰 보기"
STAGE_BACKUP: Final = "DB 백업"
STAGE_PAUSE_SAVE: Final = "멈춤 저장"
STAGE_NETWORK: Final = StartupStep.NETWORK.value
STAGE_STOP_CHECK: Final = StartupStep.STOP_CHECK.value
STAGE_MISSED: Final = StartupStep.MISSED.value
STAGE_DUE_SAVE: Final = "예정 시각 저장"
"""4단계의 단계 이름 넷(M4 명세 3.10.1). "거래소와 맞춰 보기"는 `STAGE_RECONCILE`과 같은 글이라
더하지 않는다."""
STAGE_KEY_SAVE: Final = "업비트 키 저장"
STAGE_LIVE_ON: Final = "실거래 켜기"
STAGE_EXCHANGE_ACCOUNT: Final = STAGE_ACCOUNT
"""M3의 `STAGE_ACCOUNT`와 같은 글을 쓴다(M5 명세 3.4)."""
STAGES: Final = (
    STAGE_MARKETS,
    STAGE_CANDLES,
    STAGE_CANDLE_SAVE,
    STAGE_STATS,
    STAGE_SETTINGS_SAVE,
    STAGE_ALERT_SAVE,
    STAGE_ALERT_DELETE,
    STAGE_WEBHOOK_SAVE,
    STAGE_WEBHOOK_DELETE,
    STAGE_STARTUP,
    STAGE_PRICE,
    STAGE_REPORT,
    STAGE_REPORT_SAVE,
    STAGE_ACCOUNT,
    STAGE_ORDER,
    STAGE_ORDER_SAVE,
    STAGE_STOP_LOSS,
    STAGE_SELL_ALL,
    STAGE_RECONCILE,
    STAGE_BACKUP,
    STAGE_PAUSE_SAVE,
    STAGE_NETWORK,
    STAGE_STOP_CHECK,
    STAGE_MISSED,
    STAGE_DUE_SAVE,
)

# --- 알림 번호(설계서 12) ---
CODE_CANDLES_FAILED: Final = "A-1"
CODE_SAVE_FAILED: Final = "A-29"
CODE_UNEXPECTED: Final = "A-30"
CODE_MARKETS_FAILED: Final = "A-31"
CODE_PRICE_FAILED: Final = "A-2"
CODE_REPORT_FAILED: Final = "A-17"
CODE_LOGGED_OUT: Final = "A-18"
CODE_CLAUDE_OFF: Final = "A-19"
CODE_REPORT_DONE: Final = "A-26"
CODE_TOO_SMALL: Final = "A-3"
CODE_PRICE_GUARD: Final = "A-4"
CODE_STOP_FAILED: Final = "A-8"
CODE_NO_AVG: Final = "A-9"
CODE_BUDGET: Final = "A-10"
CODE_NO_KRW: Final = "A-11"
CODE_DAILY_LOSS: Final = "A-12"
CODE_CAUTION: Final = "A-13"
CODE_MIN_ORDER_CHANGED: Final = "A-15"
CODE_COIN_REMOVED: Final = "A-16"
CODE_ERROR_PAUSE: Final = "A-23"
CODE_UNKNOWN_EXCHANGE: Final = "A-24"
CODE_STARTUP_FAILED: Final = "A-21"
CODE_SELL_ALL_LEFT: Final = "A-25"
CODE_ORDER_PLACED: Final = "A-27"
CODE_FILLED: Final = "A-28"
CODE_DIRECT_LOCKED: Final = "A-6"
CODE_DIRECT_CANCELED: Final = "A-7"
CODE_LIVE_OFF: Final = "A-20"
CODE_EXTERNAL: Final = "A-22"
CODE_KEY_EXPIRY: Final = "A-32"

# --- 오류 이름: 봉 받기와 코인 목록 받기가 만나는 것(3.9) ---
ERROR_NETWORK: Final = "네트워크 끊김"
ERROR_TIMEOUT: Final = "시간 초과"
ERROR_RATE_LIMIT: Final = "요청 한도 초과"
ERROR_BLOCKED: Final = "일시 차단"
ERROR_MAINTENANCE: Final = "거래소 점검"
ERROR_SERVER: Final = "서버 오류"
ERROR_BAD_RESPONSE: Final = "응답 형식 오류"
ERROR_NOT_ENOUGH_CANDLES: Final = "봉이 모자람"
ERROR_STORAGE: Final = "DB 오류"
"""`storage/`가 낸 `StorageError`의 오류 이름(3.9). 단계와 상관없이 이 하나다."""


def error_unknown_exchange(status: int) -> str:
    return f"알 수 없는 거래소 오류({status})"


# --- 오류 이름: 보관소와 디스코드 ---
ERROR_VAULT_UNAVAILABLE: Final = "보관소를 쓸 수 없음"
ERROR_VAULT: Final = "보관소 오류"
ERROR_DISCORD_TIMEOUT: Final = "디스코드 시간 초과"
ERROR_DISCORD_NETWORK: Final = "디스코드 네트워크 끊김"
ERROR_DISCORD_RATE_LIMIT: Final = "디스코드 한도 초과"
ERROR_WEBHOOK_UNREADABLE: Final = "주소를 읽지 못함"


def error_discord_rejected(status: int) -> str:
    return f"디스코드 거절({status})"


# --- 오류 이름과 글: 2단계 AI 보고서(M2 명세 3.4) ---
# `FailureKind`의 다섯 값("한도 초과", "로그인 만료", "형식 오류", "시간 초과", "검색 실패")이
# 8절의 실패 오류 이름이다(`core/ai.py`).
ERROR_CLAUDE_NOT_FOUND: Final = "Claude Code를 찾지 못함"
ERROR_VERSION_UNREADABLE: Final = "버전을 읽지 못함"


def error_version_out_of_range(version: str) -> str:
    return f"버전 범위 밖({version})"


AI_MARK_TEXT: Final = "AI가 쓴 글입니다. 틀릴 수 있습니다."
"""보고서의 AI 표시(설계서 5.2의 4, 10절)."""
REPORT_UNREADABLE: Final = "보고서를 읽지 못했습니다."


# --- 알림의 글(앞에 코인을 붙이지 않은 글) ---
def text_candles_failed(error_name: str) -> str:
    """A-1(M1에서 쓰는 모습. M1 명세 2의 2)."""
    return f"봉 통계를 만들지 못했습니다({error_name})."


def text_save_failed(stage: str, error_name: str) -> str:
    """A-29. 단계가 "알림 지우기"나 "주소 지우기"이면 "지우지 못했습니다"다."""
    verb = "지우지" if stage in (STAGE_ALERT_DELETE, STAGE_WEBHOOK_DELETE) else "저장하지"
    return f"{verb} 못했습니다({error_name})."


def text_unexpected(error_name: str) -> str:
    """A-30."""
    return f"예상하지 못한 오류가 났습니다({error_name})."


def text_markets_failed(error_name: str) -> str:
    """A-31."""
    return f"코인 목록을 받지 못했습니다({error_name})."


# --- 알림의 내용(`AlertDetail.content`, 3.9) ---
def content_candles_failed(unit: CandleUnit) -> str:
    """A-1(요청의 실패)의 내용: 실패한 봉의 단위 이름(예: "실패한 봉: 60분봉")."""
    return f"실패한 봉: {CANDLE_UNIT_TITLES[CandleUnit(unit)]}"


def content_not_enough_candles(have: int, count: int) -> str:
    """A-1("봉이 모자람")의 내용: 완성된 봉이 고른 개수보다 적어 봉 통계를 셈하지 못했다."""
    return (
        f"완성된 봉이 고른 개수({count}개)보다 적어 봉 통계를 셈하지 못했습니다"
        f"(완성된 봉 {have}개)."
    )


CONTENT_BLOCKED: Final = "거래소가 공개 시세 요청을 잠시 막았습니다."
CONTENT_BLOCKED_NOT_REQUESTED: Final = "앞 코인에서 일시 차단을 받아 이 코인은 요청하지 않았습니다."
CONTENT_MARKETS_FAILED: Final = "코인 목록 요청이 실패했습니다."


# --- 그 뒤에 한 일(3.9) ---
def after_candles_retry(time_text: str) -> str:
    return f"다음 받는 때({time_text})에 다시 받습니다."


def after_candles_blocked(time_text: str) -> str:
    return f"{time_text}까지 봉 받기를 멈췄습니다."


AFTER_MARKETS_FAILED: Final = "처음 설정이나 설정 화면에서 다시 시도할 수 있습니다."
AFTER_SAVE_FAILED: Final[Mapping[str, str]] = MappingProxyType(
    {
        STAGE_SETTINGS_SAVE: "저장하지 못한 값은 화면에 남겨 두었습니다.",
        STAGE_CANDLE_SAVE: "다음 받는 때에 다시 받아 저장합니다.",
        STAGE_ALERT_SAVE: "이 알림은 이번 실행 동안 보이고, 다음에 켤 때 알림센터에 옮깁니다.",
        STAGE_ALERT_DELETE: "지우지 못한 알림은 남겨 두었습니다.",
        STAGE_WEBHOOK_SAVE: "주소는 저장되지 않았습니다. 다시 넣어 저장하세요.",
        STAGE_WEBHOOK_DELETE: "저장된 주소는 그대로 남아 있습니다.",
        STAGE_STARTUP: "창을 띄우지 못하고 끝냈습니다. 다음에 켤 때 다시 시도합니다.",
        STAGE_REPORT_SAVE: (
            "그 코인의 보고서를 쓰지 못해 이 회차에 그 코인의 주문을 하지 않았습니다."
        ),
        STAGE_ORDER_SAVE: "쓰지 못한 주문은 내지 않았고, 쓰지 못한 체결은 반영하지 않았습니다.",
        STAGE_PAUSE_SAVE: (
            "이번 실행에서는 멈춤 상태를 메모리에 지켜 새 주문을 내지 않습니다."
            " 다시 켜면 저장된 마지막 상태로 시작합니다."
        ),
        STAGE_BACKUP: (
            "백업을 만들거나 오래된 백업을 지우지 못했습니다. 다음 하루가 바뀌는 때에 다시 합니다."
        ),
        STAGE_DUE_SAVE: (
            "놓친 회차를 셀 마지막 예정 시각을 쓰지 못했습니다. 다음 예정 시각에 다시 씁니다."
        ),
    }
)
AFTER_UNEXPECTED: Final = "그 일을 그만두고 다음 일을 계속합니다."
AFTER_ERROR_PAUSE: Final = "오류 멈춤에 들어갔습니다. 지금 손절이 동작하지 않습니다."
"""3단계: A-30의 "그 뒤에 한 일"이고, A-29의 단계 글 뒤에 이은 글이다(M3 명세 3.10.2, 3.14.1)."""

# --- 화면의 글 ---
WEBHOOK_BAD_FORMAT: Final = "디스코드 웹후크 주소의 형식이 아닙니다."
WEBHOOK_NOT_SET: Final = "디스코드 주소를 넣지 않은 분류의 알림은 디스코드로 가지 않습니다."
WEBHOOK_SAVE_FAILED: Final = "저장하지 못했습니다."
WEBHOOK_DELETE_FAILED: Final = "지우지 못했습니다. 저장된 주소는 그대로 남아 있습니다."
TEST_SENDING: Final = "확인용 글을 보내는 중입니다."
TEST_SENT: Final = "확인용 글을 보냈습니다. 디스코드 채널을 확인하세요."
TEST_FAILED: Final = "확인용 글을 보내지 못했습니다."
TEST_MESSAGE_PREFIX: Final = "[Coin Report Trader] 확인용 글"
"""확인용 글의 정해진 첫머리. 가짜 디스코드가 이것으로 알림과 확인용 글을 가른다."""

SETTINGS_COIN_NOT_LISTED: Final = (
    "코인 목록에 없는 코인이 있어 저장하지 않았습니다. 코인 목록을 다시 받은 뒤 저장하세요."
)
CANDLES_LOADING: Final = "봉을 받는 중입니다."
MARKETS_LOADING: Final = "코인 목록을 불러오는 중입니다."
MARKETS_FAILED: Final = "코인 목록을 받지 못했습니다. 네트워크를 확인한 뒤 다시 시도하세요."
SETTINGS_UNREADABLE: Final = "설정을 읽지 못했습니다. 60분마다 다시 읽습니다."
SETTINGS_SAVED: Final = "저장했습니다."
SETTINGS_SAVE_FAILED: Final = "저장하지 못했습니다."
AUTOSTART_REGISTER_FAILED: Final = "시작 앱에 등록하지 못했습니다."
AUTOSTART_REMOVE_FAILED: Final = "시작 앱에서 지우지 못했습니다."


def kst_time_text(moment: datetime) -> str:
    """`{시각}`의 글: 한국 시간의 시와 분을 24시간제 `HH:MM`으로(날짜는 넣지 않는다)."""
    if moment.utcoffset() is None:
        raise ValueError("시간대가 없는 시각은 글로 바꿀 수 없다")
    return moment.astimezone(KST).strftime("%H:%M")


def test_message_text(category_title: str) -> str:
    """확인용 글. 비밀 값, 금액, 잔고는 넣지 않는다."""
    return f"{TEST_MESSAGE_PREFIX}입니다. 이 채널로 {category_title}이 옵니다."


def kst_datetime_text(moment: datetime) -> str:
    """`{날짜와 시각}`의 글: 한국 시간의 `YYYY-MM-DD HH:MM`(초는 넣지 않는다)."""
    if moment.utcoffset() is None:
        raise ValueError("시간대가 없는 시각은 글로 바꿀 수 없다")
    local = moment.astimezone(KST)
    return f"{local.year:04d}-{local.month:02d}-{local.day:02d} {local.hour:02d}:{local.minute:02d}"


def kst_when_text(moment: datetime, now: datetime | None) -> str:
    """지금 가까이의 때를 가리키는 `{시각}`의 글.

    `moment`와 `now`의 한국 날짜가 같으면 `HH:MM`, 다르면 `YYYY-MM-DD HH:MM`이다.
    `now`가 `None`이면 `HH:MM`이다. 시간대가 없는 값이 있으면 `ValueError`다.
    """
    time_text = kst_time_text(moment)
    if now is None:
        return time_text
    if now.utcoffset() is None:
        raise ValueError("시간대가 없는 시각은 글로 바꿀 수 없다")
    if moment.astimezone(KST).date() == now.astimezone(KST).date():
        return time_text
    return kst_datetime_text(moment)


def blocked_candles_text(time_text: str) -> str:
    """차단 중에 현황 화면의 "다시 시도"를 눌렀을 때(M1 명세 2의 3)."""
    return f"거래소가 잠시 요청을 막았습니다. {time_text} 뒤에 다시 받습니다."


def blocked_markets_text(time_text: str) -> str:
    """차단 중에 코인 목록의 "다시 시도"를 눌렀을 때(설계서 3.4)."""
    return f"거래소가 잠시 요청을 막았습니다. {time_text} 뒤에 다시 시도할 수 있습니다."


# --- 3단계: 매매 알림과 보고서의 주문 글(M3 명세 3.14.1, 3.14.2, 3.17.3) ---
def won_text(amount: Decimal) -> str:
    """금액의 글: 원 아래를 버려 쉼표를 붙인다(예: 12,345. M3 명세 3.7.3)."""
    return f"{int(amount.to_integral_value(rounding=ROUND_FLOOR)):,}"


def unit_price_text(price: Decimal) -> str:
    """가격의 글: 쉼표를 붙이고 뒤의 0은 뗀다(예: 1,010, 0.12)."""
    return format(price.normalize(), ",f")


def qty_text(qty: Decimal) -> str:
    """수량의 글: 저장된 자리 그대로이고, 정수이면 ".0"을 붙인다(예: 6.0, 20.20202020)."""
    shown = format(qty, "f")
    return shown if "." in shown else f"{shown}.0"


def order_summary_text(kind: str, side: str, price: Decimal | None, qty: Decimal) -> str:
    """{주문 요약}: "{지정가·시장가} {매수·매도} {가격}원 × {수량}", 시장가는
    "시장가 {매수·매도} {수량}"(M3 명세 3.14.1의 A-27). `kind`·`side`는 그 이름의 글이다."""
    if price is None:
        return f"{kind} {side} {qty_text(qty)}"
    return f"{kind} {side} {unit_price_text(price)}원 × {qty_text(qty)}"


def text_order_placed(summary: str) -> str:
    """A-27(매매 알림)."""
    return f"주문을 냈습니다({summary})."


def text_filled(side: str, qty: Decimal, price: Decimal) -> str:
    """A-28(매매 알림. 설계서 12)."""
    return f"{side} {qty_text(qty)}이 {unit_price_text(price)}원에 체결되었습니다."


def trade_balance_line(amount: Decimal, krw: Decimal, symbol: str, qty: Decimal) -> str:
    """디스코드 매매 알림의 셋째 줄(M3 명세 3.14.2)."""
    return (
        f"주문 금액 {won_text(amount)}원 · 계정 잔고: 원화 {won_text(krw)}원,"
        f" {symbol} {qty_text(qty)}"
    )


def order_placed_summary_text(summary: str) -> str:
    """보고서 SCR-03-14(M3 명세 3.17.3)."""
    return f"이 판단으로 낸 주문: {summary}"


def startup_step_text(step: StartupStep) -> str:
    """상태 띠의 켜는 중 글(M4 명세 3.10.1): "켜는 중: 네트워크 확인", "켜는 중: 거래소와 맞춰
    보는 중", "켜는 중: 손절 점검", "켜는 중: 놓친 회차"."""
    step = StartupStep(step)
    if step is StartupStep.RECONCILE:
        return "켜는 중: 거래소와 맞춰 보는 중"
    return f"켜는 중: {step.value}"


def text_startup_failed(step: StartupStep) -> str:
    """A-21의 보이는 글(M4 명세 3.4의 예)."""
    return (
        f"켜거나 절전에서 돌아온 뒤의 점검({StartupStep(step).value})을 마치지 못했습니다."
        " 다시 시도하는 중입니다."
    )


def content_startup_failed(step: StartupStep, count: int) -> str:
    """A-21의 내용(M4 명세 3.4의 표)."""
    return (
        f"켜거나 절전에서 돌아온 뒤 {StartupStep(step).value}를 {count}번 잇달아 마치지 못했습니다."
    )


def after_startup_failed(time_text: str) -> str:
    """A-21의 "그 뒤에 한 일"(`time_text`는 다음 시도의 때를 `kst_when_text`로 쓴 글)."""
    return f"{time_text}에 다시 시도합니다."


CONTENT_NETWORK_UNLISTED: Final = "네트워크 확인에서 거래소가 목록에 없는 오류를 냈습니다."
AFTER_NETWORK_UNLISTED: Final = (
    "거래소가 답했으므로 네트워크는 이어진 것으로 보고 다음 단계로 갑니다."
)
"""네트워크 확인의 A-24의 내용과 그 뒤에 한 일(M4 명세 3.4의 표)."""

STARTING_RECONCILE: Final = "켜는 중: 거래소와 맞춰 보는 중"
STARTING_STOP_CHECK: Final = "켜는 중: 손절 점검"
"""상태 띠의 켜는 중 칸(M3 명세 2의 3, `TradeStatusView.starting_step`)."""
STOP_ONLY_LEFT: Final = "매도 주문을 다시 걸지 못했습니다. 다음 회차까지 손절만 남습니다."
"""손절만 남음의 덧붙임(M3 명세 3.14.1)."""
BELOW_STOP_PRICE_UNREAD: Final = "현재가를 읽지 못해 확인하지 못했습니다. 다시 저장하세요."
"""손절선 아래인 보유를 보려다 현재가를 읽지 못함(M3 명세 3.11.4)."""


# --- 처음 설정 개편(처음 설정 명세 3.2, 3.5, 3.6, 3.10) ---
SETUP_PER_COIN_LABEL: Final = "코인마다 따로 정하기"
"""단계 화면의 확인란(3.2.2)."""
SETUP_SAME_FOR_ALL_TITLE: Final = "모든 코인에 같게 할까요?"
SETUP_SAME_FOR_ALL_BODY: Final = "맨 위 코인의 값이 모든 코인에 쓰입니다."
"""코인마다 값이 다른 채 확인란을 끌 때의 확인 창(3.2.2). 단추는 "확인", "취소"(기본)다."""
SETUP_EXAMPLE_NOTICE: Final = "예시 값이고 투자 판단이 아닙니다."
"""기본값 곁의 글(3.2.3)."""
SETUP_COINS_INFO: Final = (
    "코인은 1개에서 3개까지 고릅니다. 표를 누르면 고르고 다시 누르면 풉니다. 현재가, 전일대비,"
    " 거래대금은 거래소 공개 시세에서 읽은 값입니다."
)
SETUP_BUDGET_INFO: Final = (
    "예산은 고른 코인 전체의 매수 상한이고, 코인 예산은 예산 × 투자 비율입니다."
    " 모의매매 가상 자금은 모의매매의 가상 원화이고 시작한 뒤에는 고칠 수 없습니다."
    " 값은 예시 값이고 투자 판단이 아닙니다."
)
"""S1과 S2의 'ⓘ'(3.2.3)."""
TEXT_BUDGET_RANGE: Final = "100,000원에서 100,000,000원 사이로 넣으세요."
"""예산과 가상 자금이 범위 밖일 때 칸 아래의 글(3.2.3, 3.5.1)."""
TEXT_BACKUP_DAYS_RANGE: Final = "1일에서 730일 사이로 넣으세요."
"""저장된 DB 백업 날 수가 범위 밖일 때의 글(3.10)."""


def _won(amount: Decimal) -> str:
    """원 아래를 올려 쉼표를 붙인 글(최소 예산. 3.5.2)."""
    return f"{int(amount.to_integral_value(rounding=ROUND_CEILING)):,}"


def text_min_budget_hint(amount: Decimal) -> str:
    """S2의 예산 칸과 S3의 매수 비율 칸 곁의 글(3.5.2). 최소 예산을 셈한 때만 보인다."""
    return f"이 값으로 시작하려면 예산이 {_won(amount)}원 이상이어야 합니다."


def text_min_budget_error(amount: Decimal) -> str:
    """예산이 최소 예산보다 작을 때 칸 아래의 글(3.5.2. `error` 토큰의 색)."""
    return f"지금 고른 코인과 비율로는 예산이 {_won(amount)}원 이상이어야 합니다."


MODEL_PROFILE_INFO: Final[Mapping[ModelProfile, str]] = MappingProxyType(
    {
        ModelProfile.BALANCED: (
            "균형형: 코인 세션과 검색 판별은 가볍게, 최종 예측은 가장 무겁게 씁니다."
        ),
        ModelProfile.SAVER: "절약형: 한도를 아끼는 구성입니다.",
        ModelProfile.PRECISE: "정밀형: 판별에 더 무거운 모델을 씁니다.",
        ModelProfile.CUSTOM: "사용자 지정: 네 칸의 모델과 노력을 직접 고른 값입니다.",
    }
)
"""구성 고르기의 'ⓘ'에 한 줄씩(3.6). 앞의 셋은 명세의 글이고 '사용자 지정'의 글은 3번이 정했다."""
MODEL_PROFILE_CUSTOMIZED: Final = "칸을 바꿔서 '사용자 지정'이 되었습니다."
"""칸을 하나라도 바꿔 구성이 '사용자 지정'으로 바뀔 때의 글(3.6. 3번이 정한 초안, 7절의 4)."""


def backup_days_text(days: int) -> str:
    """DB 백업 고르기와 요약 표의 글(3.10): 730일은 "2년", 그 밖은 "{n}일"."""
    return "2년" if days == 730 else f"{days}일"


def backup_days_out_of_range_text(days: int) -> str:
    """저장된 값이 1~730 밖일 때 목록 맨 위에 보이는 글(3.10)."""
    return f"{days}일(범위 밖)"


# --- 프로그램 지우기(프로그램 지우기 명세 3.2, 3.4, 3.5, 3.10. 앱과 지우기 파일이 함께 쓴다) -----

UNINSTALL_TITLE: Final = "프로그램을 지울까요?"
UNINSTALL_ACTION: Final = "지우기"
UNINSTALL_CANCEL: Final = "취소"
UNINSTALL_NOTICE: Final = (
    "이 프로그램이 지워지면 손절이 동작하지 않습니다. 이 프로그램은 투자 자문이 아닙니다. "
    "AI 판단은 틀릴 수 있습니다."
)
UNINSTALL_DATA_CHECK: Final = (
    "자료도 지우기(자료 폴더를 휴지통으로 보냅니다. 휴지통을 비우기 전에는 되돌릴 수 있습니다)"
)
UNINSTALL_DATA_EXTRA: Final = (
    "자료 폴더를 지우면 이 PC의 설정, 거래·보고서 기록, 센 모의 회차가 없어집니다."
)
UNINSTALL_LIVE_ACK: Final = "위 내용을 확인했습니다."
UNINSTALL_LIVE_ON_LINE: Final = (
    "실거래가 켜진 채로 이 프로그램이 꺼져 있습니다. 거래소에 걸린 주문과 보유는 그대로 남고 "
    "손절이 없습니다. 업비트에서 직접 확인하세요."
)
UNINSTALL_SETTINGS_UNREAD_LINE: Final = (
    "저장된 설정을 읽지 못했습니다. 실거래가 켜져 있었다면 업비트에서 직접 확인하세요."
)
UNINSTALL_BLOCKED_TITLE: Final = "지금은 지울 수 없습니다"
UNINSTALL_BLOCKED_OK: Final = "확인"
UNINSTALL_BLOCK_LIVE_ON: Final = (
    "실거래가 켜져 있습니다. 실거래를 끈 뒤(멈춤 상태에서 매매(실거래) 메뉴) 지울 수 있습니다."
)
UNINSTALL_BLOCK_LIVE_ORDERS: Final = (
    "걸린 실거래 주문이 있습니다. 업비트에서 확인하거나 앱에서 처리한 뒤 지울 수 있습니다."
)
UNINSTALL_BLOCK_UNREADABLE: Final = "설정을 읽지 못했습니다."
UNINSTALL_BLOCK_NO_UNINSTALLER: Final = "지우기 파일을 찾지 못했습니다."
UNINSTALL_INFO: Final = (
    "이 프로그램을 지웁니다. 자료 폴더(설정과 기록)는 남길 수 있습니다. 지우기 전에 확인 창이 "
    "뜹니다."
)
UNINSTALL_BUTTON: Final = "프로그램 지우기…"
UNINSTALL_START_FAILED: Final = (
    "지우기 파일을 시작하지 못했습니다({}). 프로그램 폴더의 uninstall.exe를 직접 실행하세요."
)
UNINSTALL_APP_RUNNING: Final = (
    "Coin Report Trader가 켜져 있습니다. 앱의 설정 메뉴에서 '프로그램 지우기'를 누르거나, 앱을 "
    "끈 뒤 지우기 파일을 다시 실행하세요."
)
UNINSTALL_WAIT_TIMEOUT: Final = (
    "앱이 아직 끝나지 않았습니다. 앱을 끈 뒤 지우기 파일을 다시 실행하세요."
)
UNINSTALL_RESULT_TITLE: Final = "프로그램 지우기 결과"
UNINSTALL_RESULT_CLOSE: Final = "닫기"
UNINSTALL_RESULT_REMOVED: Final = "지운 것"
UNINSTALL_RESULT_KEPT: Final = "남은 것"
UNINSTALL_RESULT_FOLDER_NOTE: Final = "몇 초 뒤에도 폴더가 남아 있으면 직접 지우세요."
UNINSTALL_DONE: Final = (
    "프로그램을 지웠습니다. 프로그램 폴더는 이 창을 닫은 뒤 몇 초 안에 지워집니다. "
    "자료 폴더는 {}."
)
UNINSTALL_DATA_KEPT_WORD: Final = "남았습니다"
UNINSTALL_DATA_TRASHED_WORD: Final = "휴지통으로 보냈습니다"
UNINSTALL_VAULT_FAILED: Final = (
    "Windows 자격 증명 관리자의 항목을 지우지 못했습니다. 제어판의 자격 증명 관리자에서 이름이 "
    "coin-report-trader인 항목을 직접 지우세요."
)
UNINSTALL_AUTOSTART_FAILED: Final = (
    "시작 앱 등록을 지우지 못했습니다. 작업 관리자의 '시작 앱'에서 coin-report-trader를 끄세요."
)
UNINSTALL_AUTOSTART_OTHER_FOLDER: Final = "시작 앱 등록은 다른 폴더의 프로그램을 가리켜 남겼습니다."
UNINSTALL_DATA_FAILED: Final = (
    "자료 폴더를 휴지통으로 보내지 못했습니다. 폴더가 그대로 남았습니다. 필요하면 직접 지우세요."
)
UNINSTALL_VAULT_REMOVED: Final = "Windows 자격 증명 관리자의 항목을 지웠습니다."
UNINSTALL_AUTOSTART_REMOVED: Final = "시작 앱 등록을 지웠습니다."
UNINSTALL_AUTOSTART_NONE: Final = "시작 앱 등록이 없었습니다."
UNINSTALL_DATA_KEPT: Final = "자료 폴더는 그대로 두었습니다."
UNINSTALL_DATA_REMOVED: Final = "자료 폴더를 휴지통으로 보냈습니다."
UNINSTALL_PROGRAM_SCHEDULED: Final = "프로그램 폴더를 지우도록 맡겼습니다."


def text_uninstall_program_refused(reason: str) -> str:
    return f"프로그램 폴더를 지우지 않았습니다({reason}). 폴더를 직접 지우세요."


def text_uninstall_removed_line(program_dir: str) -> str:
    return (
        f"이 프로그램의 폴더({program_dir}), 이 프로그램이 Windows 자격 증명 관리자에 저장한 "
        "항목(업비트 키, 디스코드 주소), 이 프로그램의 시작 앱 등록."
    )


def text_uninstall_kept_line(data_dir: str) -> str:
    return (
        f"자료 폴더({data_dir}. 설정, 기록, 보고서, 백업이 들어 있습니다. 아래 칸을 고르지 않으면 "
        "남고, 이 프로그램을 다시 받아 쓰면 이어서 씁니다), 업비트 계정의 실제 잔고, 보유, 걸린 "
        "주문(이 프로그램은 거래소의 것을 지우거나 팔거나 취소하지 않습니다), 업비트 사이트에 "
        "만든 API 키(필요 없으면 업비트에서 직접 삭제하세요)."
    )
