"""하루 실현 손익과 '처음부터 다시 시작' 뒤의 체결(모의매매 설정 명세 3.6).

순수 함수다. 하루 손실 한도, 오늘 실현 손익, 모의 성적은 마지막 `paper_reset` 뒤의 체결만 센다(같은
날 지난 체결이 새 한도에 섞이지 않게). `reset_at`이 `None`이면 걸러내지 않는다.
"""

from collections.abc import Iterable
from datetime import datetime
from decimal import Decimal

from coin_report_trader.core.alerts import Mode
from coin_report_trader.core.trade import FillRecord, OrderSide


def fills_since_reset(
    fills: Iterable[FillRecord], reset_at: datetime | None
) -> tuple[FillRecord, ...]:
    """`reset_at`보다 뒤에 체결한 것만(같은 때는 뺀다). `reset_at`이 없으면 모두."""
    if reset_at is None:
        return tuple(fills)
    return tuple(fill for fill in fills if fill.filled_utc > reset_at)


def day_realized_pnl(
    fills: Iterable[FillRecord],
    mode: Mode,
    *,
    start: datetime,
    end: datetime,
    reset_at: datetime | None = None,
) -> Decimal:
    """그날(`start` 이상 `end` 미만) 그 모드의 프로그램이 판 체결의 실현 손익 합. 모의매매는
    `reset_at`(마지막 `paper_reset`)보다 뒤의 체결만 센다."""
    total = Decimal(0)
    for fill in fills_since_reset(fills, reset_at if mode is Mode.PAPER else None):
        if fill.mode is not mode or not start <= fill.filled_utc < end:
            continue
        if fill.side is OrderSide.SELL and fill.realized_pnl is not None:
            total += fill.realized_pnl
    return total
