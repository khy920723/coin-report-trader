"""최소 예산(처음 설정 명세 3.5.2. 제품 규칙 6절, 5.5절).

화면이 `trading/`를 가져오지 않고 쓸 수 있게 `core/`에 둔 순수 계산이다(Qt와 `trading/`를 가져오지
않는다). `trading/orders/`는 이것을 가져와 다시 내보낸다.

고른 코인이 모두 최소 주문 금액 검사를 지나는 가장 작은 예산이다. 계산만 한다. 코인 i의 투자 비율을
r_i(소수), 첫 매수 비율을 f_i, 추가 한 번의 비율을 a_i(소수), 첫 매수 금액의 하한을 L_i라 하면

    최소 예산 = max_i max( L_i ÷ (r_i × f_i), 최소 주문 금액 × 1.1 ÷ (r_i × a_i) )

를 원 아래를 올린 값이다. 하한 L_i는 최소 주문 금액 ÷ (1 − 손절 비율) × 1.1이고, f_i는 그 코인의
매매 방식에 따라 `first_ratio`(추세추종)나 `mr_first_ratio`(평균회귀), 손절 비율과 a_i도 그 코인의
값이다(`settings.coin(market)`). 쓸 수 없는 값(비율이 없거나 0 이하, 손절 비율이 0 초과 100 미만이
아님)인 항은 셈하지 않는다. 고른 코인이 없으면 0이다.
"""

from collections.abc import Iterable, Mapping
from decimal import ROUND_CEILING, Decimal

from coin_report_trader.core.trade import FIRST_BUY_FLOOR_FACTOR, TradeMethod, TradeSettings

_HUNDRED = Decimal(100)


def first_buy_floor(min_order: Decimal, stop_ratio: Decimal) -> Decimal:
    """첫 매수 금액의 하한: 최소 주문 금액 ÷ (1 − 손절 비율) × 1.1(5.5절)."""
    return min_order / (1 - stop_ratio / _HUNDRED) * FIRST_BUY_FLOOR_FACTOR


def min_budget(
    coins: Iterable[str],
    ratios: Mapping[str, Decimal],
    settings: TradeSettings,
    min_order: Decimal,
) -> Decimal:
    """최소 예산(원. 원 아래는 올린다).

    - `coins`: 고른 코인의 마켓 코드. `ratios`: 마켓 코드에서 투자 비율(%. `coin_ratios`와 같은 꼴).
    - `settings`: 코인마다 값(`settings.coin(market)`)을 읽는다. 예산과 투자 비율은 읽지 않는다.
    - `min_order`: 거래소의 최소 주문 금액(읽지 못했으면 5,000원. M3 명세 3.8.1).
    """
    needed = Decimal(0)
    add_floor = min_order * FIRST_BUY_FLOOR_FACTOR
    for market in coins:
        ratio = ratios.get(market)
        if ratio is None or ratio <= 0:
            continue
        coin = settings.coin(market)
        first = coin.first_ratio if coin.method is TradeMethod.TREND else coin.mr_first_ratio
        if first is not None and first > 0 and 0 < coin.stop_ratio < _HUNDRED:
            floor = first_buy_floor(min_order, coin.stop_ratio)
            needed = max(needed, floor * _HUNDRED * _HUNDRED / (ratio * first))
        if coin.add_ratio > 0:
            needed = max(needed, add_floor * _HUNDRED * _HUNDRED / (ratio * coin.add_ratio))
    return needed.to_integral_value(rounding=ROUND_CEILING)
