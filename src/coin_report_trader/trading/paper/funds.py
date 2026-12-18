"""가상 자금 고치기의 경계 검사(모의매매 설정 명세 3.5).

순수 함수다. 저장(백엔드)이 이 함수를 불러 결과대로 쓴다. 새 가상 자금과 저장된 가상 자금의 차액이
가상 원화에 더해지고, 쓸 수 있는 가상 원화(`krw − locked_krw`)에 차액을 더한 값이 0 이상이어야
한다. 가상 보유, 묶인 원화, 기록은 바꾸지 않는다.
"""

from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal
from enum import StrEnum

from coin_report_trader.core.trade import PAPER_FUNDS_RANGE


class FundsErrorKind(StrEnum):
    OUT_OF_RANGE = "out_of_range"
    """범위(100,000~100,000,000원, 정수) 밖이다."""
    TOO_LOW = "too_low"
    """줄이면 쓸 수 있는 가상 원화가 모자란다(`FundsError.floor`가 줄일 수 있는 가장 작은 값)."""


@dataclass(frozen=True)
class PaperFundsChange:
    """받을 수 있는 가상 자금 변경."""

    delta: Decimal
    """새 가상 자금 − 저장된 가상 자금(가상 원화에 더하는 값. 음수이면 뺀다)."""
    new_krw: Decimal
    """차액을 반영한 가상 원화."""


@dataclass(frozen=True)
class FundsError:
    kind: FundsErrorKind
    floor: Decimal | None = None
    """`TOO_LOW`일 때 줄일 수 있는 가장 작은 값(원)."""


def funds_floor(old_funds: Decimal, krw: Decimal, locked_krw: Decimal) -> Decimal:
    """줄일 수 있는 가장 작은 가상 자금: `저장된 가상 자금 − (krw − locked_krw)`를 올려 정수로
    만든 값. 범위의 아래 끝(100,000원)보다 작으면 그 값이다."""
    need = (old_funds - (krw - locked_krw)).to_integral_value(rounding=ROUND_CEILING)
    return max(need, PAPER_FUNDS_RANGE[0])


def paper_funds_change(
    old_funds: Decimal, new_funds: Decimal, krw: Decimal, locked_krw: Decimal
) -> PaperFundsChange | FundsError:
    """가상 자금을 `old_funds`에서 `new_funds`로 고쳐도 되는지. 범위가 먼저, 그 뒤에 경계다."""
    low, high = PAPER_FUNDS_RANGE
    if not new_funds.is_finite() or new_funds != new_funds.to_integral_value():
        return FundsError(FundsErrorKind.OUT_OF_RANGE)
    if not low <= new_funds <= high:
        return FundsError(FundsErrorKind.OUT_OF_RANGE)
    delta = new_funds - old_funds
    if krw - locked_krw + delta < 0:
        return FundsError(FundsErrorKind.TOO_LOW, funds_floor(old_funds, krw, locked_krw))
    return PaperFundsChange(delta, krw + delta)
