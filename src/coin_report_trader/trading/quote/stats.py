"""코인 시세 읽기의 값(처음 설정 명세 3.3, 3.11, 4절의 1번): 처음 설정의 코인 표가 보이는 값.

- `MarketStat`: 마켓, 현재가, 전일대비(전일 종가 대비 변화율. 소수이고 부호가 있다. 0.0123은
  +1.23%), 24시간 누적 거래대금(원). 현재가, 전일대비, 거래대금은 값이 없으면 `None`이다.
- `MarketStatSource`: 코인 시세를 읽는 소스의 약속. `core/`를 쓰지 않으므로(4절의 1번) 이
  폴더에 둔다. 3번의 `CoinQuote`는 11번(app)이 `MarketStat`에서 만든다.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol, runtime_checkable


@dataclass(frozen=True)
class MarketStat:
    market: str
    price: Decimal | None
    """현재가(최근 체결가)."""
    change_rate: Decimal | None
    """전일대비: 전일 종가 대비 변화율(소수, 부호 있음)."""
    trade_value: Decimal | None
    """24시간 누적 거래대금(원)."""


@runtime_checkable
class MarketStatSource(Protocol):
    def get_market_stats(self, markets: tuple[str, ...]) -> tuple[MarketStat, ...]:
        """물은 마켓의 시세를 물은 차례대로, 요청 한 번으로 읽는다. 실패는 `QuoteError`다."""
        ...
