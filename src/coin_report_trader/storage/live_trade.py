"""실거래의 매매 설정(`live_` 키), 모의매매 설정의 복사, 가상 자금 고치기, 모의매매 다시 시작
(설정 위치 명세 3.5, 3.6, 3.7, 3.9, 3.11).

- 실거래의 값은 모의매매의 키 이름 앞에 `live_`를 붙인 키다(이미 있던 `live_budget`,
  `live_coin_ratio:{마켓}`, `live_daily_loss_limit`는 그대로다). 코인마다 값(`live_coin_…`)과
  `live_coins`, `live_candle_unit`, `live_pause_stop_loss`를 더하고 `live_trade_saved`(`"1"`)가
  저장되어 있다는 표시다. 전체 하나의 옛 키(`live_first_ratio` 등)는 쓰지 않는다.
- 이전 판의 키는 하나도 바꾸거나 지우지 않는다. 이 모듈은 새 키를 더하고, `live_` 세 키는 사용자가
  실거래 설정을 저장할 때만 고친다.
- 스키마는 바뀌지 않는다.
"""

import json
import sqlite3
from datetime import datetime
from decimal import Decimal, InvalidOperation
from types import MappingProxyType

from coin_report_trader.core import (
    BACKUP_DAYS_RANGE,
    BUDGET_RANGE,
    PAPER_FUNDS_RANGE,
    CoinTradeSettings,
    LiveSettings,
    LiveTradeSettings,
    LiveTradeView,
    Mode,
    PauseStopLoss,
    StorageError,
    TradeSettings,
)
from coin_report_trader.storage import settings as base
from coin_report_trader.storage.database import transaction, translate_errors
from coin_report_trader.storage.times import format_utc
from coin_report_trader.storage.trading import SETTING_PAPER_RESET

LIVE: str = "live_"
KEY_LIVE_TRADE_SAVED: str = "live_trade_saved"
KEY_LIVE_COINS: str = "live_coins"
KEY_LIVE_CANDLE_UNIT: str = "live_candle_unit"
KEY_LIVE_PAUSE_STOP_LOSS: str = "live_pause_stop_loss"
SAVED: str = "1"
_PAPER: str = Mode.PAPER.value
_PLACEHOLDER = Decimal(0)


class PaperFundsTooLow(ValueError):
    """가상 자금을 줄이면 쓸 수 있는 가상 원화가 모자란다(3.5). `floor`는 줄일 수 있는 최소값."""

    def __init__(self, floor: Decimal) -> None:
        super().__init__("가상 자금을 줄이면 쓸 수 있는 가상 원화가 모자랍니다")
        self.floor = floor


# --- 실거래 매매 설정 읽기와 쓰기 --------------------------------------------------------------


def read_live_trade(conn: sqlite3.Connection, as_of: datetime | None = None) -> LiveTradeView:
    """매매(실거래) 화면이 읽는 실거래 값. 저장된 것이 있으면(`live_trade_saved`) 그 값이고, 없으면
    모의매매 값을 복사해 채운 시작값이다(예산, 코인별 투자 비율, 하루 손실 한도는 저장된 것만 있다).
    값을 만들 수 없으면(모의매매 설정도 없음) `settings.trade`가 `None`이다."""
    with translate_errors("설정 읽기"):
        rows = {
            str(key)[len(LIVE) :]: str(value)
            for key, value in conn.execute(
                "SELECT key, value FROM settings WHERE substr(key, 1, ?) = ?", (len(LIVE), LIVE)
            ).fetchall()
        }
    paper = base.read_settings(conn)
    live = paper.live or LiveSettings()
    saved = rows.get("trade_saved") == SAVED
    ptrade = paper.trade
    funds = _PLACEHOLDER if ptrade is None else ptrade.paper_funds
    days = BACKUP_DAYS_RANGE[0] if ptrade is None else ptrade.backup_days
    if not saved:
        trade = (
            None
            if ptrade is None
            else _assemble(
                live, paper.coins, ptrade.coin_settings, ptrade.pause_stop_loss, funds, days
            )
        )
        settings = LiveTradeSettings(paper.coins, paper.candle_unit, trade, live)
        return LiveTradeView(settings, False, as_of)
    coins = base._decode_coins(rows.get("coins"))
    unit = base._decode_unit(rows.get("candle_unit"))
    coin_rows = {
        key: value
        for key, value in rows.items()
        if key.startswith("coin_") and not key.startswith(base.KEY_COIN_RATIO_PREFIX)
    }
    per_coin: dict[str, CoinTradeSettings] = {}
    for market in coins:
        decoded = base._decode_coin_values(
            base._coin_texts(coin_rows, market),
            base._decode_coin_count(coin_rows.get(base.KEY_COIN_CANDLE_COUNT_PREFIX + market)),
            base._decode_coin_ai(coin_rows, market),
        )
        if decoded is None:
            return LiveTradeView(LiveTradeSettings(coins, unit, None, live), True, as_of)
        per_coin[market] = decoded
    try:
        pause = PauseStopLoss(rows.get("pause_stop_loss", ""))
    except ValueError:
        pause = ptrade.pause_stop_loss if ptrade is not None else PauseStopLoss.KEEP
    trade = _assemble(live, coins, per_coin, pause, funds, days)
    return LiveTradeView(LiveTradeSettings(coins, unit, trade, live), True, as_of)


def _assemble(
    live: LiveSettings,
    coins: tuple[str, ...],
    per_coin: "dict[str, CoinTradeSettings] | MappingProxyType[str, CoinTradeSettings]",
    pause: PauseStopLoss,
    funds: Decimal,
    days: int,
) -> TradeSettings | None:
    """코인마다 값으로 `TradeSettings`를 만든다. 예산, 투자 비율, 하루 손실 한도가 없으면 자리
    값(0)이다. 고른 코인의 값이 하나라도 없으면 `None`이다."""
    if not coins or any(market not in per_coin for market in coins):
        return None
    first = per_coin[coins[0]]
    return TradeSettings(
        budget=_PLACEHOLDER if live.budget is None else live.budget,
        coin_ratios={coin: live.coin_ratios.get(coin, _PLACEHOLDER) for coin in coins},
        first_ratio=first.first_ratio,
        mr_first_ratio=first.mr_first_ratio,
        add_ratio=first.add_ratio,
        tolerance=first.tolerance,
        stop_ratio=first.stop_ratio,
        daily_loss_limit=_PLACEHOLDER if live.daily_loss_limit is None else live.daily_loss_limit,
        order_interval_s=first.order_interval_s,
        method=first.method,
        pause_stop_loss=pause,
        mr_sell_unknown_fee=first.mr_sell_unknown_fee,
        mr_tolerable_loss=first.mr_tolerable_loss,
        paper_funds=funds,
        backup_days=days,
        coin_settings=MappingProxyType({market: per_coin[market] for market in coins}),
    )


def write_live_trade(conn: sqlite3.Connection, settings: LiveTradeSettings) -> None:
    """실거래 매매 설정을 한 트랜잭션으로 쓴다(저장 단추. 예산, 코인별 투자 비율, 하루 손실 한도
    포함). 처음이면 `live_trade_saved`를 쓴다. `trade`가 없으면 `ValueError`다."""
    trade = settings.trade
    if trade is None:
        raise ValueError("실거래 매매 설정이 없다")
    budget = settings.live.budget
    if budget is not None and not base._in_range(budget, BUDGET_RANGE):
        raise ValueError("실거래 예산이 범위 밖입니다")
    with translate_errors("설정 저장"), transaction(conn):
        _put_values(conn, settings.coins, settings.candle_unit, trade)
        base._write_live(conn, settings.live)
        base._drop_other_ratios(conn, settings.coins, base.KEY_LIVE_COIN_RATIO_PREFIX)
        base._put(conn, KEY_LIVE_TRADE_SAVED, SAVED)


def _put_values(
    conn: sqlite3.Connection,
    coins: tuple[str, ...],
    unit: object,
    trade: TradeSettings,
) -> None:
    """코인, 봉 단위, '멈춤' 중 손절, 코인마다 값의 `live_` 키를 쓴다(예산, 비율, 하루 손실 한도는
    쓰지 않는다)."""
    base._put(conn, KEY_LIVE_COINS, json.dumps(list(coins), ensure_ascii=False))
    if unit is None:
        conn.execute("DELETE FROM settings WHERE key = ?", (KEY_LIVE_CANDLE_UNIT,))
    else:
        base._put(conn, KEY_LIVE_CANDLE_UNIT, str(getattr(unit, "value", unit)))
    base._put(conn, KEY_LIVE_PAUSE_STOP_LOSS, PauseStopLoss(trade.pause_stop_loss).value)
    for market in coins:
        for key, value in base._coin_pairs(market, trade.coin(market)):
            if value is None:
                conn.execute("DELETE FROM settings WHERE key = ?", (LIVE + key,))
            else:
                base._put(conn, LIVE + key, value)


def copy_paper_to_live(conn: sqlite3.Connection) -> bool:
    """모의매매의 값을 실거래 값으로 복사한다(3.9). 이미 있는 `live_budget`,
    `live_coin_ratio:*`, `live_daily_loss_limit`는 그대로 두고 나머지를 쓰고 `live_trade_saved`를
    쓴다. 모의매매 설정이 아직 없으면 아무것도 하지 않고 거짓이다."""
    with translate_errors("설정 저장"), transaction(conn):
        view = base.read_settings(conn)
        if view.trade is None:
            return False
        _put_values(conn, view.coins, view.candle_unit, view.trade)
        base._put(conn, KEY_LIVE_TRADE_SAVED, SAVED)
    return True


def upgrade_live_trade_copy(conn: sqlite3.Connection) -> bool:
    """판 1.2.0을 처음 켤 때의 복사(3.9). `live_trade_saved`가 없고 실거래의 세 값 가운데 하나라도
    있거나 저장된 모드가 `live`이면 복사한다(기존 세 값은 그대로). 아니면 하지 않는다. 복사했으면
    참이다. 이미 있으면 다시 하지 않는다(여러 번 불러도 같다)."""
    with translate_errors("설정 읽기"):
        if base._stored(conn, KEY_LIVE_TRADE_SAVED) is not None:
            return False
        has_live = (
            base._stored(conn, base.KEY_LIVE_BUDGET) is not None
            or base._stored(conn, base.KEY_LIVE_DAILY_LOSS_LIMIT) is not None
            or bool(base._read_ratios(conn, base.KEY_LIVE_COIN_RATIO_PREFIX))
        )
    if not has_live and base.read_trade_mode(conn) is not Mode.LIVE:
        return False
    return copy_paper_to_live(conn)


# --- 가상 자금 고치기 ----------------------------------------------------------------------------


def paper_funds_floor(conn: sqlite3.Connection) -> Decimal | None:
    """줄일 수 있는 가장 작은 가상 자금(3.5): `저장된 가상 자금 − (가상 원화 − 묶인 원화)`를 올려
    정수로 만든 값. 100,000원 미만이면 100,000원이다. 가상 계정이 없으면 `None`."""
    with translate_errors("설정 읽기"):
        funds = base._number(base._stored(conn, base.KEY_PAPER_FUNDS))
        row = conn.execute(
            "SELECT krw, locked_krw FROM paper_accounts WHERE mode = ?", (_PAPER,)
        ).fetchone()
    if funds is None or row is None:
        return None
    available = Decimal(str(row[0])) - Decimal(str(row[1]))
    return _floor_of(funds, available)


def _floor_of(funds: Decimal, available: Decimal) -> Decimal:
    need = (funds - available).to_integral_value(rounding="ROUND_CEILING")
    return max(need, PAPER_FUNDS_RANGE[0])


def change_paper_funds(conn: sqlite3.Connection, new_funds: Decimal) -> Decimal:
    """가상 자금을 고친다(3.5). 한 트랜잭션에서 차액 `새 값 − 저장된 값`을 가상 원화에 더하고
    (음수면 뺀다) `paper_accounts.funds`와 `paper_funds`를 새 값으로 쓴다. 가상 보유, 묶인 원화,
    기록, 센 회차는 바꾸지 않는다. 차액을 반영한 쓸 수 있는 가상 원화가 0 미만이면 아무것도 쓰지
    않고 `PaperFundsTooLow`를 낸다. 범위(100,000~100,000,000원 정수) 밖이면 `ValueError`다.
    가상 계정이 없으면(처음 설정 전) `paper_funds`만 쓴다. 차액을 돌려준다."""
    if not base._in_range(new_funds, PAPER_FUNDS_RANGE):
        raise ValueError("가상 자금이 범위 밖입니다")
    with translate_errors("설정 저장"), transaction(conn):
        old = base._number(base._stored(conn, base.KEY_PAPER_FUNDS))
        row = conn.execute(
            "SELECT krw, locked_krw FROM paper_accounts WHERE mode = ?", (_PAPER,)
        ).fetchone()
        if old is None or row is None:
            base._put(conn, base.KEY_PAPER_FUNDS, str(new_funds))
            return Decimal(0)
        try:
            krw, locked = Decimal(str(row[0])), Decimal(str(row[1]))
        except InvalidOperation as exc:
            raise StorageError("가상 계정의 값이 맞지 않습니다") from exc
        delta = new_funds - old
        if krw - locked + delta < 0:
            raise PaperFundsTooLow(_floor_of(old, krw - locked))
        conn.execute(
            "UPDATE paper_accounts SET funds = ?, krw = ? WHERE mode = ?",
            (str(new_funds), str(krw + delta), _PAPER),
        )
        base._put(conn, base.KEY_PAPER_FUNDS, str(new_funds))
    return delta


# --- 모의매매 처음부터 다시 시작 -----------------------------------------------------------------


def restart_paper_setup(conn: sqlite3.Connection, at: datetime) -> None:
    """처음부터 다시 시작의 한 저장(3.6의 차례 3). 한 트랜잭션에서 가상 계정과 가상 보유를 지우고,
    설정 바뀜에 종류 `paper_reset`(모든 코인, 모드 `paper`)을 한 줄 남기고, `first_setup_level`을
    지워 처음 설정을 마치지 않은 것으로 만든다. 다른 설정 값과 주문, 체결, 회차, 보고서, 멈춤,
    알림, 설정 바뀜의 기록은 지우지 않는다. 하나라도 실패하면 아무것도 남지 않는다."""
    with translate_errors("설정 저장"), transaction(conn):
        conn.execute("DELETE FROM paper_accounts WHERE mode = ?", (_PAPER,))
        conn.execute("DELETE FROM paper_holdings WHERE mode = ?", (_PAPER,))
        conn.execute(
            "INSERT INTO setting_events (mode, kind, market, value, utc) VALUES (?, ?, ?, ?, ?)",
            (_PAPER, SETTING_PAPER_RESET, None, None, format_utc(at)),
        )
        conn.execute("DELETE FROM settings WHERE key = ?", (base.KEY_FIRST_SETUP_LEVEL,))
