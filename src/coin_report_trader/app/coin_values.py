"""코인마다 값을 읽는 도우미(처음 설정 명세 3.4.1, 4절의 11번).

`SettingsView`와 `TradeSettings`는 코인마다 값(`trade.coin(market)`)을 든다. 저장된 값은
`storage/`가 읽기 폴백(3.4.3)으로 채워 주므로 여기서는 그 코인의 값을 꺼내기만 한다.
매매 칸이 아직 없는 설정(처음 설정 전)은 전체 하나의 값
(`SettingsView.candle_count`, `ai_choices`)으로 대신한다.
"""

from dataclasses import replace

from coin_report_trader.core import AiChoice, AiSlot, SettingsView, TradeSettings


def coin_ai_choices(settings: SettingsView, market: str) -> tuple[AiChoice, ...]:
    """그 코인의 모델·노력(`AiSlot`의 차례). 코인마다 값에 없으면 전체 하나의 칸이다."""
    trade = settings.trade
    if trade is not None:
        ai = trade.coin(market).ai
        if ai:
            return tuple(ai[slot] for slot in AiSlot if slot in ai)
    return tuple(settings.ai_choices)


def coin_candle_count(settings: SettingsView, market: str) -> int | None:
    """그 코인의 봉 개수. 코인마다 값에 없으면 전체 하나의 봉 개수다."""
    trade = settings.trade
    if trade is not None:
        count = trade.coin(market).candle_count
        if count is not None:
            return count
    return settings.candle_count


def ai_choices_saved(settings: SettingsView) -> bool:
    """모든 고른 코인의 네 칸이 저장되어 있다(코인이 없으면 전체 하나의 칸이다)."""
    markets = settings.coins or (None,)
    for market in markets:
        choices = settings.ai_choices if market is None else coin_ai_choices(settings, market)
        if {choice.slot for choice in choices} != set(AiSlot):
            return False
    return True


def coin_rows_for_legacy_save(
    current: SettingsView,
    trade: TradeSettings | None,
    coins: tuple[str, ...],
    candle_count: int | None,
    ai_choices: tuple[AiChoice, ...] | None,
) -> TradeSettings | None:
    """전체 하나의 값으로 온 저장(코인마다 값이 없는 옛 호출)을, 저장된 코인마다 값이 있을 때
    코인마다 값으로 바꾼다. 전체 하나의 값(`trade`의 옛 필드, `candle_count`, 네 칸)이 고른 모든
    코인에 간다. 바꿀 것이 없거나 저장된 값이 코인마다 값이 아니면 `None`(그대로 쓴다)."""
    stored = current.trade
    if stored is None or not stored.coin_settings:
        return None
    if trade is not None and trade.coin_settings:
        return None
    if trade is None and candle_count is None and not ai_choices:
        return None
    base = stored if trade is None else trade
    ai = {choice.slot: choice for choice in ai_choices or ()}
    rows = {}
    for market in coins:
        old = stored.coin_settings.get(market)
        row = base.coin(market) if trade is not None or old is None else old
        count = row.candle_count if candle_count is None else candle_count
        if count is None and old is not None:
            count = old.candle_count
        if count is None:
            count = coin_candle_count(current, market)
        rows[market] = replace(
            row, candle_count=count, ai=ai or (row.ai if old is None else old.ai)
        )
    return replace(base, coin_settings=rows)
