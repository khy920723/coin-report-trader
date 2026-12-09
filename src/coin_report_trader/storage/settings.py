"""표 `settings`의 읽고 쓰기(M1 명세 3.7). 키는 이 파일 안에서만 안다.

키: `coins`(마켓 코드의 JSON 배열), `retention_days`(`"7"`, `"30"`, `"90"`),
`candle_unit`(`CandleUnit`의 값), `candle_count`(`"100"`, `"200"`, `"500"`),
`first_setup_level`(1단계 보완 전에 마치면 `"1"`, 1단계 보완에서 마치면 `"2"`),
`fetched_at:{마켓 코드}`(시각 글), `ai_model:{칸}`과 `ai_effort:{칸}`(`AiSlot` 값마다. 모델은
`CLAUDE_MODELS`의 하나, 노력은 `Effort` 값. M2 명세 3.10), `autostart`(`"on"`이나 `"off"`.
없으면 꺼짐. M1 명세 3.16.3), 3단계의 매매 칸(M3 명세 3.11.1: `budget`, `coin_ratio:{마켓 코드}`,
`first_ratio`, `mr_first_ratio`, `add_ratio`, `tolerance`, `stop_ratio`, `daily_loss_limit`,
`order_interval_s`, `trade_method`, `pause_stop_loss`, `mr_sell_unknown_fee`(`"yes"`/`"no"`),
`mr_tolerable_loss`, `paper_funds`, `backup_days`). `first_setup_level`은 3단계에서 처음 설정을
마치면 `"3"`이고 `"3"`은 내려가지 않는다. 5단계(M5 명세 3.9): `trade_mode`(`paper`/`live`. 없으면
`paper`), `upbit_key_created`(`YYYY-MM-DD`), `live_rounds_n`(10, 30, 100, 200. 없으면 30),
실거래 설정 셋(`live_budget`, `live_coin_ratio:{마켓 코드}`, `live_daily_loss_limit`. 없으면 비어
있음). 4단계(M4 명세 3.10.2): `round_last_due_utc`(마지막 예정 시각. 시각 글), `last_app_version`
(마지막으로 켠 판. `__version__`의 글). 처음 설정 개편(처음 설정 명세 3.4.2): 코인마다 키
`coin_first_ratio:{마켓}`, `coin_mr_first_ratio:{마켓}`, `coin_add_ratio:{마켓}`,
`coin_tolerance:{마켓}`, `coin_stop_ratio:{마켓}`, `coin_mr_tolerable_loss:{마켓}`(소수의 글),
`coin_order_interval_s:{마켓}`, `coin_candle_count:{마켓}`(정수의 글), `coin_trade_method:{마켓}`,
`coin_mr_sell_unknown_fee:{마켓}`(`"yes"`/`"no"`), `coin_ai_model:{마켓}:{칸}`,
`coin_ai_effort:{마켓}:{칸}`. 스키마는 바뀌지 않는다. 전체 하나 키는 지우지 않는다.
"""

import json
import sqlite3
from collections.abc import Mapping
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Final

from coin_report_trader.core import (
    BACKUP_DAYS_RANGE,
    BUDGET_RANGE,
    CANDLE_COUNTS,
    CLAUDE_MODELS,
    FIRST_SETUP_LEVEL_COIN_SETTINGS,
    PAPER_FUNDS_RANGE,
    AiChoice,
    AiSlot,
    CandleUnit,
    CoinTradeSettings,
    Effort,
    LiveSettings,
    Mode,
    PauseStopLoss,
    SettingsView,
    StorageError,
    TradeMethod,
    TradeSettings,
)
from coin_report_trader.storage.database import transaction, translate_errors
from coin_report_trader.storage.times import format_utc, parse_utc

KEY_COINS: Final = "coins"
KEY_RETENTION_DAYS: Final = "retention_days"
KEY_CANDLE_UNIT: Final = "candle_unit"
KEY_CANDLE_COUNT: Final = "candle_count"
KEY_FIRST_SETUP_LEVEL: Final = "first_setup_level"
KEY_FETCHED_AT_PREFIX: Final = "fetched_at:"
KEY_AI_MODEL_PREFIX: Final = "ai_model:"
KEY_AI_EFFORT_PREFIX: Final = "ai_effort:"
KEY_AUTOSTART: Final = "autostart"
KEY_BUDGET: Final = "budget"
KEY_COIN_RATIO_PREFIX: Final = "coin_ratio:"
KEY_FIRST_RATIO: Final = "first_ratio"
KEY_MR_FIRST_RATIO: Final = "mr_first_ratio"
KEY_ADD_RATIO: Final = "add_ratio"
KEY_TOLERANCE: Final = "tolerance"
KEY_STOP_RATIO: Final = "stop_ratio"
KEY_DAILY_LOSS_LIMIT: Final = "daily_loss_limit"
KEY_ORDER_INTERVAL_S: Final = "order_interval_s"
KEY_TRADE_METHOD: Final = "trade_method"
KEY_PAUSE_STOP_LOSS: Final = "pause_stop_loss"
KEY_MR_SELL_UNKNOWN_FEE: Final = "mr_sell_unknown_fee"
KEY_MR_TOLERABLE_LOSS: Final = "mr_tolerable_loss"
KEY_PAPER_FUNDS: Final = "paper_funds"
KEY_BACKUP_DAYS: Final = "backup_days"
KEY_TRADE_MODE: Final = "trade_mode"
KEY_UPBIT_KEY_CREATED: Final = "upbit_key_created"
KEY_LIVE_ROUNDS_N: Final = "live_rounds_n"
KEY_LIVE_BUDGET: Final = "live_budget"
KEY_LIVE_COIN_RATIO_PREFIX: Final = "live_coin_ratio:"
KEY_LIVE_DAILY_LOSS_LIMIT: Final = "live_daily_loss_limit"
KEY_ROUND_LAST_DUE: Final = "round_last_due_utc"
KEY_LAST_APP_VERSION: Final = "last_app_version"
KEY_COIN_FIRST_RATIO_PREFIX: Final = "coin_first_ratio:"
KEY_COIN_MR_FIRST_RATIO_PREFIX: Final = "coin_mr_first_ratio:"
KEY_COIN_ADD_RATIO_PREFIX: Final = "coin_add_ratio:"
KEY_COIN_TOLERANCE_PREFIX: Final = "coin_tolerance:"
KEY_COIN_STOP_RATIO_PREFIX: Final = "coin_stop_ratio:"
KEY_COIN_MR_TOLERABLE_LOSS_PREFIX: Final = "coin_mr_tolerable_loss:"
KEY_COIN_ORDER_INTERVAL_S_PREFIX: Final = "coin_order_interval_s:"
KEY_COIN_CANDLE_COUNT_PREFIX: Final = "coin_candle_count:"
KEY_COIN_TRADE_METHOD_PREFIX: Final = "coin_trade_method:"
KEY_COIN_MR_SELL_UNKNOWN_FEE_PREFIX: Final = "coin_mr_sell_unknown_fee:"
KEY_COIN_AI_MODEL_PREFIX: Final = "coin_ai_model:"
KEY_COIN_AI_EFFORT_PREFIX: Final = "coin_ai_effort:"
_COIN_VALUE_PREFIXES: Final = (
    KEY_COIN_FIRST_RATIO_PREFIX,
    KEY_COIN_MR_FIRST_RATIO_PREFIX,
    KEY_COIN_ADD_RATIO_PREFIX,
    KEY_COIN_TOLERANCE_PREFIX,
    KEY_COIN_STOP_RATIO_PREFIX,
    KEY_COIN_MR_TOLERABLE_LOSS_PREFIX,
    KEY_COIN_ORDER_INTERVAL_S_PREFIX,
    KEY_COIN_CANDLE_COUNT_PREFIX,
    KEY_COIN_TRADE_METHOD_PREFIX,
    KEY_COIN_MR_SELL_UNKNOWN_FEE_PREFIX,
)
_COIN_KEY_START: Final = "coin_"
LIVE_ROUNDS_CHOICES: Final = (10, 30, 100, 200)
LIVE_ROUNDS_DEFAULT: Final = 30
YES: Final = "yes"
NO: Final = "no"
_TRADE_KEYS: Final = (
    KEY_BUDGET,
    KEY_FIRST_RATIO,
    KEY_MR_FIRST_RATIO,
    KEY_ADD_RATIO,
    KEY_TOLERANCE,
    KEY_STOP_RATIO,
    KEY_DAILY_LOSS_LIMIT,
    KEY_ORDER_INTERVAL_S,
    KEY_TRADE_METHOD,
    KEY_PAUSE_STOP_LOSS,
    KEY_MR_SELL_UNKNOWN_FEE,
    KEY_MR_TOLERABLE_LOSS,
    KEY_PAPER_FUNDS,
    KEY_BACKUP_DAYS,
)
AUTOSTART_ON: Final = "on"
AUTOSTART_OFF: Final = "off"
_AI_KEYS: Final = tuple(
    key
    for slot in AiSlot
    for key in (KEY_AI_MODEL_PREFIX + slot.value, KEY_AI_EFFORT_PREFIX + slot.value)
)

_MIGRATION_KEYS: Final = (
    KEY_COINS,
    KEY_CANDLE_COUNT,
    KEY_FIRST_SETUP_LEVEL,
    *_AI_KEYS,
    KEY_FIRST_RATIO,
    KEY_MR_FIRST_RATIO,
    KEY_ADD_RATIO,
    KEY_TOLERANCE,
    KEY_STOP_RATIO,
    KEY_ORDER_INTERVAL_S,
    KEY_TRADE_METHOD,
    KEY_MR_SELL_UNKNOWN_FEE,
    KEY_MR_TOLERABLE_LOSS,
)
RETENTION_CHOICES: Final = (7, 30, 90)
FIRST_SETUP_LEVEL_M1: Final = "1"
FIRST_SETUP_LEVEL_STAGE1_FIX: Final = "2"
FIRST_SETUP_LEVEL_STAGE3: Final = "3"
FIRST_SETUP_LEVEL_COIN: Final = FIRST_SETUP_LEVEL_COIN_SETTINGS
"""코인마다 값이 있는 처음 설정을 마친 기록(처음 설정 명세 3.4.4. `core`가 정한 값)."""
_LEVEL_COIN_NUMBER: Final = int(FIRST_SETUP_LEVEL_COIN)
_LEVEL_STAGE3_NUMBER: Final = int(FIRST_SETUP_LEVEL_STAGE3)

_UPSERT = (
    "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = ?"
)


def _put(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(_UPSERT, (key, value, value))


def read_settings(conn: sqlite3.Connection) -> SettingsView:
    """저장된 `coins`, `retention_days`, `candle_unit`, `candle_count`, `first_setup_level`을
    `SettingsView`로 읽는다.

    값이 없는 키는 기본값(코인 없음, 보관 기간·봉 단위·봉 개수 `None`, 처음 설정 안 마침)이다.
    `first_setup_done`은 `first_setup_level`이 있고 `candle_unit`과 `candle_count`가 모두 저장되어
    있을 때만 참이다(3.7. 1단계 보완 전에 마친 기록은 `"1"`만 있어 거짓이다). 코인마다 값이 있는
    처음 설정을 마친 기록(`"4"`)은 봉 개수가 코인마다 키라 `candle_count`가 없어도 된다(처음 설정
    명세 3.4.4).
    저장된 글이 맞지 않으면 `StorageError`다. 다만 AI의 칸(`ai_model:{칸}`, `ai_effort:{칸}`)은
    틀린 값(목록에 없는 모델이나 노력 값)이 든 칸만 저장되지 않은 것으로 보고 버린다. 모델과
    노력이 둘 다 맞는 칸만 `AiSlot`의 차례로 `ai_choices`에 담고, AI 키 때문에 `StorageError`를
    내지 않는다.

    코인마다 값(처음 설정 명세 3.4.3의 읽기): 고른 코인마다 코인마다 키가 하나라도 있으면 그 코인은
    그 키만 쓰고, 하나도 없으면 같은 뜻의 전체 하나 키로 대신한다. 값은 `trade.coin_settings`와
    `coin_settings`에 코인마다 든다. 전체 하나 키는 읽기만 하고 지우지 않는다. 옛 필드(`trade`의
    `first_ratio` 등, `candle_count`, `ai_choices`)는 맨 앞 코인의 값을 뜻한다(옛 필드를 읽는 층이
    옮겨 갈 때까지 남긴 과도기의 값이다).
    """
    keys = (
        KEY_COINS,
        KEY_RETENTION_DAYS,
        KEY_CANDLE_UNIT,
        KEY_CANDLE_COUNT,
        KEY_FIRST_SETUP_LEVEL,
        KEY_AUTOSTART,
        *_AI_KEYS,
        *_TRADE_KEYS,
        KEY_LIVE_BUDGET,
        KEY_LIVE_DAILY_LOSS_LIMIT,
    )
    with translate_errors("설정 읽기"):
        rows = dict(
            conn.execute(
                f"SELECT key, value FROM settings WHERE key IN ({', '.join('?' * len(keys))})",
                keys,
            ).fetchall()
        )
        ratios = _read_ratios(conn)
        live_ratios = _read_ratios(conn, KEY_LIVE_COIN_RATIO_PREFIX)
        coin_rows = _read_coin_rows(conn)
    unit = _decode_unit(rows.get(KEY_CANDLE_UNIT))
    count = _decode_count(rows.get(KEY_CANDLE_COUNT))
    level = _decode_level(rows.get(KEY_FIRST_SETUP_LEVEL))
    coins = _decode_coins(rows.get(KEY_COINS))
    ai_choices = _decode_ai_choices(rows)
    trade = _decode_trade(rows, ratios, coins, coin_rows, count, ai_choices)
    if trade is not None and coins and _has_coin_keys(coin_rows, coins[0]):
        first = trade.coin_settings[coins[0]]
        count = first.candle_count
        ai_choices = tuple(first.ai[slot] for slot in AiSlot if slot in first.ai)
    return SettingsView(
        coins=coins,
        retention_days=_decode_retention(rows.get(KEY_RETENTION_DAYS)),
        first_setup_done=(
            level >= 1 and unit is not None and (count is not None or level >= _LEVEL_COIN_NUMBER)
        ),
        candle_unit=unit,
        candle_count=count,
        ai_choices=ai_choices,
        autostart=_decode_autostart(rows.get(KEY_AUTOSTART)),
        trade=trade,
        live=_decode_live(rows, live_ratios),
        coin_settings=MappingProxyType({}) if trade is None else trade.coin_settings,
    )


def write_settings(
    conn: sqlite3.Connection,
    settings: SettingsView,
    *,
    drop_other_unit_candles: bool = False,
    clear_fetched_at: bool = False,
    autostart: bool | None = None,
    created_at: datetime | None = None,
) -> None:
    """`SettingsView`의 다섯 값을 한 트랜잭션으로 쓴다.

    `retention_days`, `candle_unit`, `candle_count`가 `None`이면 그 키를 지운다.
    `first_setup_done`이 거짓이면 `first_setup_level`을 지우고, 참이면 봉 단위와 봉 개수가 모두
    있을 때(1단계 보완에서 마침) `"2"`, 아니면(1단계 보완 전에 마침) `"1"`을 쓴다. 보관 기간이
    7, 30, 90이 아니거나 봉 개수가 100, 200, 500이 아니면 `ValueError`다.

    `drop_other_unit_candles`가 참이면 같은 트랜잭션에서 `settings.candle_unit`이 아닌 단위의 봉을
    지운다(봉 단위가 바뀔 때. 3.5.4). `clear_fetched_at`이 참이면 모든 코인의 `fetched_at`도
    같은 트랜잭션에서 지운다. 둘 다 봉 단위가 있을 때만 뜻이 있고, 단위가 `None`이면 봉을 지우지
    않는다.

    `ai_choices`가 빈 튜플이면 ai 키를 쓰지도 지우지도 않는다(M2 명세 3.10). 네 칸(`AiSlot` 넷이
    하나씩)이 아닌 묶음은 버리고 다른 값만 저장한다(`ValueError`를 내지 않는다). 네 칸이면 여덟
    키를 같은 트랜잭션에서 쓴다.

    `autostart`가 `None`이 아니면 키 `autostart`를 같은 트랜잭션에서 쓴다(`"on"`이나 `"off"`).
    `None`이면 저장된 값을 그대로 둔다(`settings.autostart`는 쓰지 않는다. M1 명세 3.16.3).

    3단계(M3 명세 3.11.1): `settings.trade`가 있으면 매매 칸의 키를 같은 트랜잭션에서 쓴다(첫 매수
    비율 둘은 `None`이면 지운다). `None`이면 매매 칸의 키를 건드리지 않는다. 고른 코인 목록에 없는
    코인의 `coin_ratio:{마켓 코드}`는 저장할 때마다 지운다. 처음 설정을 마친 기록은 `trade`가 있거나
    3단계 키가 모두 저장되어 있거나 이미 `"3"`이면 `first_setup_level`을 `"3"`으로 쓴다(`"3"`은
    내려가지 않는다). 처음 `"3"`이 될 때 같은 트랜잭션에서 가상 계정(모드 `paper`, 가상 자금 =
    가상 원화)을 만든다(3.11.3. 때는 `created_at`, 없으면 지금). `"3"`이 된 뒤에는 `paper_funds`를
    고쳐 쓰지 않는다(3.7.1).

    5단계(M5 명세 3.7.5, 3.9): `settings.live`가 있으면 실거래 설정의 키를 같은 트랜잭션에서
    쓴다(예산과 하루 손실 한도는 `None`이면 지운다). `None`이면 건드리지 않는다. 고른 코인 목록에
    없는 코인의 `live_coin_ratio:{마켓 코드}`는 저장할 때마다 지운다.

    처음 설정 개편(처음 설정 명세 3.4.3, 3.8): `settings.trade.coin_settings`가 비어 있지 않으면
    (코인마다 값으로 저장) 고른 코인마다 코인마다 키(3.4.2)만 쓰고 전체 하나 키(`first_ratio`,
    `stop_ratio`, `candle_count`, `ai_model:{칸}` 등)는 쓰지도 지우지도 않는다. 전체 값(`budget`,
    `paper_funds`, `daily_loss_limit`, `pause_stop_loss`, `backup_days`)과 `retention_days`,
    `candle_unit`, `coins`, 투자 비율, `first_setup_level`(`"4"`), 처음 마칠 때의 가상 계정은 같은
    한 트랜잭션이라 중간에 실패하면 아무것도 남지 않는다. 고른 코인 목록에 없는 코인의 코인마다
    키는 지우지 않는다. `coin_settings`가 비어 있으면(옛 호출) 지금까지처럼 전체 하나 키를 쓴다.
    예산, 가상 자금(처음 쓸 때만), 백업 날 수가 범위(`BUDGET_RANGE`, `PAPER_FUNDS_RANGE`,
    `BACKUP_DAYS_RANGE`) 밖이거나 코인마다 봉 개수가 100, 200, 500이 아니면 `ValueError`다(3.5.1,
    3.10). `"4"` 이상인 처음 설정 기록은 내려가지 않는다.
    """
    if settings.retention_days is not None and settings.retention_days not in RETENTION_CHOICES:
        raise ValueError(f"보관 기간은 {RETENTION_CHOICES} 가운데 하나여야 합니다")
    if settings.candle_count is not None and settings.candle_count not in CANDLE_COUNTS:
        raise ValueError(f"봉 개수는 {CANDLE_COUNTS} 가운데 하나여야 합니다")
    unit = None if settings.candle_unit is None else CandleUnit(settings.candle_unit)
    coins = json.dumps(list(settings.coins), ensure_ascii=False)
    by_coin = settings.trade is not None and bool(settings.trade.coin_settings)
    with translate_errors("설정 저장"), transaction(conn):
        _put(conn, KEY_COINS, coins)
        if settings.retention_days is None:
            conn.execute("DELETE FROM settings WHERE key = ?", (KEY_RETENTION_DAYS,))
        else:
            _put(conn, KEY_RETENTION_DAYS, str(settings.retention_days))
        if unit is None:
            conn.execute("DELETE FROM settings WHERE key = ?", (KEY_CANDLE_UNIT,))
        else:
            _put(conn, KEY_CANDLE_UNIT, unit.value)
        if not by_coin:  # 코인마다 값으로 저장할 때 전체 하나의 봉 개수는 건드리지 않는다
            if settings.candle_count is None:
                conn.execute("DELETE FROM settings WHERE key = ?", (KEY_CANDLE_COUNT,))
            else:
                _put(conn, KEY_CANDLE_COUNT, str(settings.candle_count))
        stored_level = _level_number(_stored(conn, KEY_FIRST_SETUP_LEVEL))
        started = stored_level >= _LEVEL_STAGE3_NUMBER
        trade = settings.trade
        if trade is not None:
            _check_ranges(trade, keep_funds=started)
            if by_coin:
                _write_trade_by_coin(conn, trade, settings.coins, keep_funds=started)
            else:
                _write_trade(conn, trade, keep_funds=started)
        _drop_other_ratios(conn, settings.coins)
        if settings.live is not None:
            _write_live(conn, settings.live)
        _drop_other_ratios(conn, settings.coins, KEY_LIVE_COIN_RATIO_PREFIX)
        if settings.first_setup_done:
            both = unit is not None and settings.candle_count is not None
            level = FIRST_SETUP_LEVEL_STAGE1_FIX if both else FIRST_SETUP_LEVEL_M1
            if started or trade is not None or _stage3_keys_stored(conn, settings.coins):
                level = FIRST_SETUP_LEVEL_STAGE3
            if stored_level >= _LEVEL_COIN_NUMBER or (by_coin and unit is not None):
                level = FIRST_SETUP_LEVEL_COIN
            _put(conn, KEY_FIRST_SETUP_LEVEL, level)
            if int(level) >= _LEVEL_STAGE3_NUMBER and not started:
                _create_paper_account(conn, created_at or datetime.now(UTC))
        else:
            conn.execute("DELETE FROM settings WHERE key = ?", (KEY_FIRST_SETUP_LEVEL,))
        if not by_coin:  # 코인마다 값으로 저장할 때 전체 하나의 봉 개수와 AI 칸은 건드리지 않는다
            for key, value in _encode_ai_choices(settings.ai_choices):
                _put(conn, key, value)
        if autostart is not None:
            _put(conn, KEY_AUTOSTART, AUTOSTART_ON if autostart else AUTOSTART_OFF)
        if drop_other_unit_candles and unit is not None:
            conn.execute("DELETE FROM candles WHERE unit <> ?", (unit.value,))
        if clear_fetched_at:
            conn.execute(
                "DELETE FROM settings WHERE substr(key, 1, ?) = ?",
                (len(KEY_FETCHED_AT_PREFIX), KEY_FETCHED_AT_PREFIX),
            )


def read_first_setup_level(conn: sqlite3.Connection) -> str | None:
    """저장된 `first_setup_level`의 글(`"1"`, `"2"`, `"3"`). 없으면 `None`(M3 명세 3.11.3)."""
    with translate_errors("설정 읽기"):
        return _stored(conn, KEY_FIRST_SETUP_LEVEL)


def read_trade_mode(conn: sqlite3.Connection) -> Mode:
    """저장된 모드. 없으면 `Mode.PAPER`다(M5 명세 3.9)."""
    with translate_errors("설정 읽기"):
        text = _stored(conn, KEY_TRADE_MODE)
    if text is None:
        return Mode.PAPER
    try:
        return Mode(text)
    except ValueError as exc:
        raise StorageError("저장된 모드가 맞지 않습니다") from exc


def write_trade_mode(conn: sqlite3.Connection, mode: Mode) -> None:
    """모드(`paper`/`live`)를 쓴다. 매매 DB 쓰기다(M5 명세 3.9)."""
    with translate_errors("설정 저장"), transaction(conn):
        _put(conn, KEY_TRADE_MODE, Mode(mode).value)


def read_key_created(conn: sqlite3.Connection) -> date | None:
    """업비트 키를 만든 날(`upbit_key_created`). 없으면 `None`. 글이 맞지 않으면 `StorageError`."""
    with translate_errors("설정 읽기"):
        text = _stored(conn, KEY_UPBIT_KEY_CREATED)
    if text is None:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError as exc:
        raise StorageError("저장된 키를 만든 날이 맞지 않습니다") from exc


def write_key_created(conn: sqlite3.Connection, created: date) -> None:
    """키를 만든 날을 `YYYY-MM-DD`로 쓴다."""
    with translate_errors("설정 저장"), transaction(conn):
        _put(conn, KEY_UPBIT_KEY_CREATED, created.isoformat())


def delete_key_created(conn: sqlite3.Connection) -> None:
    """키를 지울 때 `upbit_key_created`도 지운다(M5 명세 3.8)."""
    with translate_errors("설정 저장"), transaction(conn):
        conn.execute("DELETE FROM settings WHERE key = ?", (KEY_UPBIT_KEY_CREATED,))


def read_live_rounds_n(conn: sqlite3.Connection) -> int:
    """실거래 전 모의 회차 수 N(10, 30, 100, 200). 없으면 30이다(M5 명세 3.9)."""
    with translate_errors("설정 읽기"):
        text = _stored(conn, KEY_LIVE_ROUNDS_N)
    if text is None:
        return LIVE_ROUNDS_DEFAULT
    if text not in {str(n) for n in LIVE_ROUNDS_CHOICES}:
        raise StorageError("저장된 모의 회차 수가 맞지 않습니다")
    return int(text)


def write_live_rounds_n(conn: sqlite3.Connection, n: int) -> None:
    """N을 쓴다. 10, 30, 100, 200이 아니면 `ValueError`다."""
    if n not in LIVE_ROUNDS_CHOICES:
        raise ValueError(f"N은 {LIVE_ROUNDS_CHOICES} 가운데 하나여야 합니다")
    with translate_errors("설정 저장"), transaction(conn):
        _put(conn, KEY_LIVE_ROUNDS_N, str(n))


def read_round_last_due(conn: sqlite3.Connection) -> datetime | None:
    """마지막 예정 시각(`round_last_due_utc`). 없으면 `None`, 글의 꼴이 맞지 않으면
    `StorageError`다(M4 명세 3.5, 3.10.2)."""
    with translate_errors("설정 읽기"):
        text = _stored(conn, KEY_ROUND_LAST_DUE)
    return None if text is None else parse_utc(text)


def write_round_last_due(conn: sqlite3.Connection, moment: datetime) -> None:
    """마지막 예정 시각을 시각 글로 쓴다(같은 키는 덮어쓴다). 매매 DB 쓰기다(M4 명세 3.5)."""
    text = format_utc(moment)
    with translate_errors("예정 시각 저장"), transaction(conn):
        _put(conn, KEY_ROUND_LAST_DUE, text)


def read_last_app_version(conn: sqlite3.Connection) -> str | None:
    """마지막으로 켠 판(`last_app_version`). 없으면 `None`(M4 명세 3.8.2, 3.10.2). `settings`
    표는 스키마 1부터 있으므로 `migrate` 전에도 읽는다(스키마 0의 DB에서는 부르지 않는다)."""
    with translate_errors("설정 읽기"):
        return _stored(conn, KEY_LAST_APP_VERSION)


def write_last_app_version(conn: sqlite3.Connection, version: str) -> None:
    """지금 판을 `last_app_version`으로 쓴다. 빈 글은 `ValueError`다."""
    if not version:
        raise ValueError("판의 글이 비어 있다")
    with translate_errors("설정 저장"), transaction(conn):
        _put(conn, KEY_LAST_APP_VERSION, version)


def read_fetched_at(conn: sqlite3.Connection, market: str) -> datetime | None:
    """그 코인의 마지막으로 성공한 받기가 끝난 때. 없으면 `None`."""
    with translate_errors("받은 때 읽기"):
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?", (KEY_FETCHED_AT_PREFIX + market,)
        ).fetchone()
    return None if row is None else parse_utc(row[0])


def write_fetched_at(conn: sqlite3.Connection, market: str, moment: datetime) -> None:
    """그 코인의 `fetched_at`을 쓴다(같은 코인은 덮어쓴다)."""
    text = format_utc(moment)
    with translate_errors("받은 때 저장"), transaction(conn):
        _put(conn, KEY_FETCHED_AT_PREFIX + market, text)


def delete_all_fetched_at(conn: sqlite3.Connection) -> int:
    """모든 코인의 `fetched_at`을 지우고 지운 수를 돌려준다(3.5.4)."""
    with translate_errors("받은 때 지우기"), transaction(conn):
        return conn.execute(
            "DELETE FROM settings WHERE substr(key, 1, ?) = ?",
            (len(KEY_FETCHED_AT_PREFIX), KEY_FETCHED_AT_PREFIX),
        ).rowcount


def _encode_ai_choices(choices: tuple[AiChoice, ...]) -> tuple[tuple[str, str], ...]:
    """네 칸이 하나씩 있는 묶음만 (키, 값) 여덟 쌍으로 바꾼다. 아니면 쌍이 없다."""
    if len(choices) != len(AiSlot) or {choice.slot for choice in choices} != set(AiSlot):
        return ()
    pairs: list[tuple[str, str]] = []
    for choice in choices:
        slot = AiSlot(choice.slot)
        pairs.append((KEY_AI_MODEL_PREFIX + slot.value, str(choice.model)))
        pairs.append((KEY_AI_EFFORT_PREFIX + slot.value, Effort(choice.effort).value))
    return tuple(pairs)


def _decode_ai_choices(rows: dict[str, str]) -> tuple[AiChoice, ...]:
    """모델과 노력이 둘 다 맞는 칸만 `AiSlot`의 차례로 담는다. 틀린 칸은 버린다."""
    choices: list[AiChoice] = []
    for slot in AiSlot:
        model = rows.get(KEY_AI_MODEL_PREFIX + slot.value)
        effort_text = rows.get(KEY_AI_EFFORT_PREFIX + slot.value)
        if model not in CLAUDE_MODELS or effort_text is None:
            continue
        try:
            effort = Effort(effort_text)
        except ValueError:
            continue
        choices.append(AiChoice(slot, model, effort))
    return tuple(choices)


def _decode_autostart(text: str | None) -> bool:
    """`"on"`만 켜짐이다. 없거나 다른 글이면 꺼짐(처음 값)이다."""
    return text == AUTOSTART_ON


def _stored(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return None if row is None else str(row[0])


def _read_ratios(conn: sqlite3.Connection, prefix: str = KEY_COIN_RATIO_PREFIX) -> dict[str, str]:
    """`coin_ratio:{마켓 코드}`(`prefix`로 `live_coin_ratio:`)의 글(마켓 코드에서 글)."""
    size = len(prefix)
    rows = conn.execute(
        "SELECT key, value FROM settings WHERE substr(key, 1, ?) = ?",
        (size, prefix),
    ).fetchall()
    return {str(key)[size:]: str(value) for key, value in rows}


def _number(text: str | None) -> Decimal | None:
    if text is None:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _integer(text: str | None) -> int | None:
    if text is None or not text.isascii() or not text.isdigit():
        return None
    return int(text)


def _legacy_texts(rows: dict[str, str]) -> dict[str, str | None]:
    """전체 하나 키의 글을 코인마다 값의 이름으로 늘어놓는다(읽기 폴백과 옮기기)."""
    return {
        "first_ratio": rows.get(KEY_FIRST_RATIO),
        "mr_first_ratio": rows.get(KEY_MR_FIRST_RATIO),
        "add_ratio": rows.get(KEY_ADD_RATIO),
        "tolerance": rows.get(KEY_TOLERANCE),
        "stop_ratio": rows.get(KEY_STOP_RATIO),
        "mr_tolerable_loss": rows.get(KEY_MR_TOLERABLE_LOSS),
        "order_interval_s": rows.get(KEY_ORDER_INTERVAL_S),
        "method": rows.get(KEY_TRADE_METHOD),
        "mr_sell_unknown_fee": rows.get(KEY_MR_SELL_UNKNOWN_FEE),
    }


def _coin_texts(rows: dict[str, str], market: str) -> dict[str, str | None]:
    """그 코인의 코인마다 키의 글을 코인마다 값의 이름으로 늘어놓는다."""
    return {
        "first_ratio": rows.get(KEY_COIN_FIRST_RATIO_PREFIX + market),
        "mr_first_ratio": rows.get(KEY_COIN_MR_FIRST_RATIO_PREFIX + market),
        "add_ratio": rows.get(KEY_COIN_ADD_RATIO_PREFIX + market),
        "tolerance": rows.get(KEY_COIN_TOLERANCE_PREFIX + market),
        "stop_ratio": rows.get(KEY_COIN_STOP_RATIO_PREFIX + market),
        "mr_tolerable_loss": rows.get(KEY_COIN_MR_TOLERABLE_LOSS_PREFIX + market),
        "order_interval_s": rows.get(KEY_COIN_ORDER_INTERVAL_S_PREFIX + market),
        "method": rows.get(KEY_COIN_TRADE_METHOD_PREFIX + market),
        "mr_sell_unknown_fee": rows.get(KEY_COIN_MR_SELL_UNKNOWN_FEE_PREFIX + market),
    }


def _decode_coin_values(
    texts: dict[str, str | None],
    candle_count: int | None,
    ai: Mapping[AiSlot, AiChoice],
) -> CoinTradeSettings | None:
    """코인마다 값 하나. 꼭 있어야 하는 값(고른 방식의 첫 매수 비율 포함)이 없거나 글이 맞지
    않으면 `None`이다."""
    try:
        method = TradeMethod(texts["method"] or "")
    except ValueError:
        return None
    fee = texts["mr_sell_unknown_fee"]
    if fee not in (YES, NO):
        return None
    add_ratio = _number(texts["add_ratio"])
    tolerance = _number(texts["tolerance"])
    stop_ratio = _number(texts["stop_ratio"])
    tolerable_loss = _number(texts["mr_tolerable_loss"])
    interval = _integer(texts["order_interval_s"])
    first_ratio = _number(texts["first_ratio"])
    mr_first_ratio = _number(texts["mr_first_ratio"])
    chosen_first = first_ratio if method is TradeMethod.TREND else mr_first_ratio
    if (
        add_ratio is None
        or tolerance is None
        or stop_ratio is None
        or tolerable_loss is None
        or interval is None
        or chosen_first is None
    ):
        return None
    return CoinTradeSettings(
        first_ratio=first_ratio,
        mr_first_ratio=mr_first_ratio,
        add_ratio=add_ratio,
        tolerance=tolerance,
        stop_ratio=stop_ratio,
        order_interval_s=interval,
        method=method,
        mr_sell_unknown_fee=fee == YES,
        mr_tolerable_loss=tolerable_loss,
        candle_count=candle_count,
        ai=MappingProxyType(dict(ai)),
    )


def _read_coin_rows(conn: sqlite3.Connection) -> dict[str, str]:
    """코인마다 키(`coin_`으로 시작하되 `coin_ratio:`가 아닌 키)의 글."""
    rows = conn.execute(
        "SELECT key, value FROM settings WHERE substr(key, 1, ?) = ?",
        (len(_COIN_KEY_START), _COIN_KEY_START),
    ).fetchall()
    return {
        str(key): str(value)
        for key, value in rows
        if not str(key).startswith(KEY_COIN_RATIO_PREFIX)
    }


def _coin_key_names(market: str) -> tuple[str, ...]:
    """그 코인의 코인마다 키 열여덟 개(값 열 개와 AI의 여덟 개)."""
    ai_keys = tuple(
        f"{prefix}{market}:{slot.value}"
        for prefix in (KEY_COIN_AI_MODEL_PREFIX, KEY_COIN_AI_EFFORT_PREFIX)
        for slot in AiSlot
    )
    return tuple(prefix + market for prefix in _COIN_VALUE_PREFIXES) + ai_keys


def _has_coin_keys(coin_rows: dict[str, str], market: str) -> bool:
    return any(key in coin_rows for key in _coin_key_names(market))


def _decode_coin_ai(rows: dict[str, str], market: str) -> dict[AiSlot, AiChoice]:
    """그 코인의 `coin_ai_model:`·`coin_ai_effort:` 가운데 모델과 노력이 둘 다 맞는 칸만."""
    found: dict[AiSlot, AiChoice] = {}
    for slot in AiSlot:
        model = rows.get(f"{KEY_COIN_AI_MODEL_PREFIX}{market}:{slot.value}")
        effort_text = rows.get(f"{KEY_COIN_AI_EFFORT_PREFIX}{market}:{slot.value}")
        if model not in CLAUDE_MODELS or effort_text is None:
            continue
        try:
            effort = Effort(effort_text)
        except ValueError:
            continue
        found[slot] = AiChoice(slot, model, effort)
    return found


def _decode_coin_count(text: str | None) -> int | None:
    """코인마다 봉 개수. 100, 200, 500이 아니면 저장되지 않은 것으로 본다."""
    if text is None or text not in {str(count) for count in CANDLE_COUNTS}:
        return None
    return int(text)


def _decode_trade(
    rows: dict[str, str],
    ratios: dict[str, str],
    coins: tuple[str, ...],
    coin_rows: dict[str, str],
    legacy_count: int | None,
    legacy_ai: tuple[AiChoice, ...],
) -> TradeSettings | None:
    """저장된 매매 칸이 모두 있고 글이 맞을 때만 `TradeSettings`다. 아니면 `None`(3단계 전의
    기록, 처음 설정 전, 글이 틀린 칸이 있음). 매매 칸 때문에 `StorageError`를 내지 않는다(켤 때
    설정 전체를 읽지 못한 것이 되지 않게. AI 칸과 같은 꼴).

    코인마다 값은 코인마다 키가 하나라도 있는 코인은 그 키만, 없는 코인은 전체 하나 키(와 전체
    하나의 봉 개수, AI 칸)로 만든다(처음 설정 명세 3.4.3). 옛 필드는 맨 앞 코인의 값이다."""
    try:
        pause = PauseStopLoss(rows.get(KEY_PAUSE_STOP_LOSS, ""))
    except ValueError:
        return None
    if not coins:
        return None
    coin_ratios: dict[str, Decimal] = {}
    for coin in coins:
        ratio = _number(ratios.get(coin))
        if ratio is None:
            return None
        coin_ratios[coin] = ratio
    numbers = {
        key: _number(rows.get(key)) for key in (KEY_BUDGET, KEY_DAILY_LOSS_LIMIT, KEY_PAPER_FUNDS)
    }
    backup_days = _integer(rows.get(KEY_BACKUP_DAYS))
    if any(value is None for value in numbers.values()) or backup_days is None:
        return None
    legacy_ai_map = {choice.slot: choice for choice in legacy_ai}
    per_coin: dict[str, CoinTradeSettings] = {}
    for coin in coins:
        if _has_coin_keys(coin_rows, coin):
            value = _decode_coin_values(
                _coin_texts(coin_rows, coin),
                _decode_coin_count(coin_rows.get(KEY_COIN_CANDLE_COUNT_PREFIX + coin)),
                _decode_coin_ai(coin_rows, coin),
            )
        else:
            value = _decode_coin_values(_legacy_texts(rows), legacy_count, legacy_ai_map)
        if value is None:
            return None
        per_coin[coin] = value
    first = per_coin[coins[0]]
    return TradeSettings(
        budget=numbers[KEY_BUDGET],  # type: ignore[arg-type]
        coin_ratios=coin_ratios,
        first_ratio=first.first_ratio,
        mr_first_ratio=first.mr_first_ratio,
        add_ratio=first.add_ratio,
        tolerance=first.tolerance,
        stop_ratio=first.stop_ratio,
        daily_loss_limit=numbers[KEY_DAILY_LOSS_LIMIT],  # type: ignore[arg-type]
        order_interval_s=first.order_interval_s,
        method=first.method,
        pause_stop_loss=pause,
        mr_sell_unknown_fee=first.mr_sell_unknown_fee,
        mr_tolerable_loss=first.mr_tolerable_loss,
        paper_funds=numbers[KEY_PAPER_FUNDS],  # type: ignore[arg-type]
        backup_days=backup_days,
        coin_settings=MappingProxyType(per_coin),
    )


def _decode_live(rows: dict[str, str], ratios: dict[str, str]) -> LiveSettings | None:
    """저장된 실거래 설정. 셋이 모두 없으면 `None`(3단계 전의 기록과 아직 넣지 않은 기록). 글이
    맞지 않은 값은 없는 값으로 본다(설정 전체를 읽지 못한 것이 되지 않게)."""
    budget = _number(rows.get(KEY_LIVE_BUDGET))
    limit = _number(rows.get(KEY_LIVE_DAILY_LOSS_LIMIT))
    coin_ratios = {
        market: value for market, text in ratios.items() if (value := _number(text)) is not None
    }
    if budget is None and limit is None and not coin_ratios:
        return None
    return LiveSettings(budget=budget, coin_ratios=coin_ratios, daily_loss_limit=limit)


def _write_live(conn: sqlite3.Connection, live: LiveSettings) -> None:
    """실거래 설정의 키를 쓴다(예산과 하루 손실 한도는 `None`이면 지운다). 저장된 비율 가운데
    `live.coin_ratios`에 없는 코인의 것은 지운다."""
    for key, value in (
        (KEY_LIVE_BUDGET, live.budget),
        (KEY_LIVE_DAILY_LOSS_LIMIT, live.daily_loss_limit),
    ):
        if value is None:
            conn.execute("DELETE FROM settings WHERE key = ?", (key,))
        else:
            _put(conn, key, str(value))
    for market in _read_ratios(conn, KEY_LIVE_COIN_RATIO_PREFIX):
        if market not in live.coin_ratios:
            conn.execute(
                "DELETE FROM settings WHERE key = ?", (KEY_LIVE_COIN_RATIO_PREFIX + market,)
            )
    for market, ratio in live.coin_ratios.items():
        _put(conn, KEY_LIVE_COIN_RATIO_PREFIX + market, str(ratio))


def _stage3_keys_stored(conn: sqlite3.Connection, coins: tuple[str, ...]) -> bool:
    """3단계의 꼭 넣는 키가 모두 저장되어 있는지(3.11.1)."""
    keys = _TRADE_KEYS
    rows = dict(
        conn.execute(
            f"SELECT key, value FROM settings WHERE key IN ({', '.join('?' * len(keys))})", keys
        ).fetchall()
    )
    return _decode_trade(rows, _read_ratios(conn), coins, {}, None, ()) is not None


def _write_trade(conn: sqlite3.Connection, trade: TradeSettings, *, keep_funds: bool) -> None:
    """매매 칸의 키를 쓴다. 수는 `Decimal`의 글, 고르기는 값, 예/아니오는 `"yes"`/`"no"`다."""
    values: dict[str, str | None] = {
        KEY_BUDGET: str(trade.budget),
        KEY_FIRST_RATIO: None if trade.first_ratio is None else str(trade.first_ratio),
        KEY_MR_FIRST_RATIO: None if trade.mr_first_ratio is None else str(trade.mr_first_ratio),
        KEY_ADD_RATIO: str(trade.add_ratio),
        KEY_TOLERANCE: str(trade.tolerance),
        KEY_STOP_RATIO: str(trade.stop_ratio),
        KEY_DAILY_LOSS_LIMIT: str(trade.daily_loss_limit),
        KEY_ORDER_INTERVAL_S: str(int(trade.order_interval_s)),
        KEY_TRADE_METHOD: TradeMethod(trade.method).value,
        KEY_PAUSE_STOP_LOSS: PauseStopLoss(trade.pause_stop_loss).value,
        KEY_MR_SELL_UNKNOWN_FEE: YES if trade.mr_sell_unknown_fee else NO,
        KEY_MR_TOLERABLE_LOSS: str(trade.mr_tolerable_loss),
        KEY_BACKUP_DAYS: str(int(trade.backup_days)),
    }
    if not keep_funds:
        values[KEY_PAPER_FUNDS] = str(trade.paper_funds)
    for key, value in values.items():
        if value is None:
            conn.execute("DELETE FROM settings WHERE key = ?", (key,))
        else:
            _put(conn, key, value)
    for market, ratio in trade.coin_ratios.items():
        _put(conn, KEY_COIN_RATIO_PREFIX + market, str(ratio))


def _in_range(value: Decimal, bounds: tuple[Decimal, Decimal]) -> bool:
    """정수(원)이고 범위(양 끝 포함) 안이다."""
    whole = value.is_finite() and value == value.to_integral_value()
    return whole and bounds[0] <= value <= bounds[1]


def _check_ranges(trade: TradeSettings, *, keep_funds: bool) -> None:
    """저장하기 전의 범위 검사(처음 설정 명세 3.5.1, 3.10). 어긋나면 `ValueError`다. 가상 자금은
    처음 쓸 때만 쓰므로 그때만 본다."""
    if not _in_range(trade.budget, BUDGET_RANGE):
        raise ValueError("예산이 범위 밖입니다")
    if not keep_funds and not _in_range(trade.paper_funds, PAPER_FUNDS_RANGE):
        raise ValueError("가상 자금이 범위 밖입니다")
    low, high = BACKUP_DAYS_RANGE
    if not low <= int(trade.backup_days) <= high:
        raise ValueError(f"DB 백업 날 수는 {low}에서 {high} 사이여야 합니다")


def _coin_pairs(market: str, coin: CoinTradeSettings) -> list[tuple[str, str | None]]:
    """코인 하나의 코인마다 키와 값. 값이 `None`이면 그 키를 지운다(첫 매수 비율, 봉 개수).
    AI는 네 칸이 모두 있을 때만 여덟 키를 쓴다(아니면 쓰지도 지우지도 않는다)."""
    if coin.candle_count is not None and coin.candle_count not in CANDLE_COUNTS:
        raise ValueError(f"봉 개수는 {CANDLE_COUNTS} 가운데 하나여야 합니다")
    first = None if coin.first_ratio is None else str(coin.first_ratio)
    mr_first = None if coin.mr_first_ratio is None else str(coin.mr_first_ratio)
    count = None if coin.candle_count is None else str(int(coin.candle_count))
    pairs: list[tuple[str, str | None]] = [
        (KEY_COIN_FIRST_RATIO_PREFIX + market, first),
        (KEY_COIN_MR_FIRST_RATIO_PREFIX + market, mr_first),
        (KEY_COIN_ADD_RATIO_PREFIX + market, str(coin.add_ratio)),
        (KEY_COIN_TOLERANCE_PREFIX + market, str(coin.tolerance)),
        (KEY_COIN_STOP_RATIO_PREFIX + market, str(coin.stop_ratio)),
        (KEY_COIN_MR_TOLERABLE_LOSS_PREFIX + market, str(coin.mr_tolerable_loss)),
        (KEY_COIN_ORDER_INTERVAL_S_PREFIX + market, str(int(coin.order_interval_s))),
        (KEY_COIN_CANDLE_COUNT_PREFIX + market, count),
        (KEY_COIN_TRADE_METHOD_PREFIX + market, TradeMethod(coin.method).value),
        (KEY_COIN_MR_SELL_UNKNOWN_FEE_PREFIX + market, YES if coin.mr_sell_unknown_fee else NO),
    ]
    if set(coin.ai) == set(AiSlot):
        for slot in AiSlot:
            choice = coin.ai[slot]
            pairs.append((f"{KEY_COIN_AI_MODEL_PREFIX}{market}:{slot.value}", str(choice.model)))
            effort = Effort(choice.effort).value
            pairs.append((f"{KEY_COIN_AI_EFFORT_PREFIX}{market}:{slot.value}", effort))
    return pairs


def _write_trade_by_coin(
    conn: sqlite3.Connection, trade: TradeSettings, coins: tuple[str, ...], *, keep_funds: bool
) -> None:
    """코인마다 값으로 저장한다(처음 설정 명세 3.4.3, 3.8). 전체 값과 투자 비율과 고른 코인마다
    코인마다 키를 쓰고, 전체 하나 키(첫 매수 비율, 손절 비율 등)는 쓰지도 지우지도 않는다. 고른
    코인 목록에 없는 코인의 `coin_settings`는 쓰지 않는다."""
    values: dict[str, str] = {
        KEY_BUDGET: str(trade.budget),
        KEY_DAILY_LOSS_LIMIT: str(trade.daily_loss_limit),
        KEY_PAUSE_STOP_LOSS: PauseStopLoss(trade.pause_stop_loss).value,
        KEY_BACKUP_DAYS: str(int(trade.backup_days)),
    }
    if not keep_funds:
        values[KEY_PAPER_FUNDS] = str(trade.paper_funds)
    for key, value in values.items():
        _put(conn, key, value)
    for market, ratio in trade.coin_ratios.items():
        _put(conn, KEY_COIN_RATIO_PREFIX + market, str(ratio))
    for market in coins:
        coin = trade.coin_settings.get(market)
        if coin is None:
            continue
        for key, value in _coin_pairs(market, coin):
            if value is None:
                conn.execute("DELETE FROM settings WHERE key = ?", (key,))
            else:
                _put(conn, key, value)


def migrate_to_coin_settings(conn: sqlite3.Connection) -> bool:
    """이전 설정(v0.4.0 이하)을 코인마다 값으로 한 번 옮긴다(처음 설정 명세 3.4.3, 3.4.4).

    처음 설정을 마쳤고(`first_setup_level`이 `"3"` 이상) 어떤 코인에도 코인마다 키가 없고 고른
    코인이 있고 전체 하나 키가 모두 맞을 때만 한다: 고른 코인마다 전체 하나 키의 값(봉 개수와 AI
    칸 포함)을 코인마다 키로 복사해 쓰고 `first_setup_level`이 `"3"`이면 `"4"`로 올린다. 읽기와
    쓰기는 한 트랜잭션이라 중간에 실패하면 아무것도 남지 않는다. 복사한 뒤에도 전체 하나 키는
    지우지 않는다. 옮겼으면 `True`, 할 일이 없었으면 `False`다. 이미 옮겼으면(코인마다 키가 있음)
    다시 쓰지 않는다. 쓰지 못하면 `StorageError`다(부르는 쪽이 A-29, 단계 "설정 저장"을 남기고
    읽기 폴백으로 계속한다. 오류 멈춤에 들지 않는다)."""
    with translate_errors("설정 저장"), transaction(conn):
        rows = dict(
            conn.execute(
                "SELECT key, value FROM settings WHERE key IN"
                f" ({', '.join('?' * len(_MIGRATION_KEYS))})",
                _MIGRATION_KEYS,
            ).fetchall()
        )
        level = _level_number(rows.get(KEY_FIRST_SETUP_LEVEL))
        if level < _LEVEL_STAGE3_NUMBER or _read_coin_rows(conn):
            return False
        coins = _decode_coins(rows.get(KEY_COINS))
        count = _decode_coin_count(rows.get(KEY_CANDLE_COUNT))
        ai = {choice.slot: choice for choice in _decode_ai_choices(rows)}
        value = _decode_coin_values(_legacy_texts(rows), count, ai)
        if not coins or value is None:
            return False
        for market in coins:
            for key, text in _coin_pairs(market, value):
                if text is not None:
                    _put(conn, key, text)
        if level < _LEVEL_COIN_NUMBER:
            _put(conn, KEY_FIRST_SETUP_LEVEL, FIRST_SETUP_LEVEL_COIN)
        return True


def _drop_other_ratios(
    conn: sqlite3.Connection, coins: tuple[str, ...], prefix: str = KEY_COIN_RATIO_PREFIX
) -> None:
    """고른 코인 목록에 없는 코인의 `coin_ratio:{마켓 코드}`(`prefix`로 `live_coin_ratio:`)를
    지운다(M3 명세 3.11.1, M5 명세 3.9)."""
    for market in _read_ratios(conn, prefix):
        if market not in coins:
            conn.execute("DELETE FROM settings WHERE key = ?", (prefix + market,))


def _create_paper_account(conn: sqlite3.Connection, moment: datetime) -> None:
    """처음 설정을 마칠 때 한 번 만드는 가상 계정(M3 명세 3.7.1). 이미 있으면 그대로 둔다."""
    funds = _stored(conn, KEY_PAPER_FUNDS)
    if funds is None:
        raise ValueError("가상 자금이 없어 가상 계정을 만들 수 없습니다")
    conn.execute(
        "INSERT INTO paper_accounts (mode, funds, krw, locked_krw, created_utc)"
        " VALUES (?, ?, ?, ?, ?) ON CONFLICT (mode) DO NOTHING",
        (Mode.PAPER.value, funds, funds, "0", format_utc(moment)),
    )


def _decode_coins(text: str | None) -> tuple[str, ...]:
    if text is None:
        return ()
    try:
        loaded = json.loads(text)
    except ValueError as exc:
        raise StorageError("저장된 코인 목록을 읽지 못했습니다") from exc
    if not isinstance(loaded, list) or not all(isinstance(item, str) for item in loaded):
        raise StorageError("저장된 코인 목록의 꼴이 맞지 않습니다")
    return tuple(loaded)


def _decode_retention(text: str | None) -> int | None:
    if text is None:
        return None
    if text not in {str(days) for days in RETENTION_CHOICES}:
        raise StorageError("저장된 보관 기간이 맞지 않습니다")
    return int(text)


def _decode_unit(text: str | None) -> CandleUnit | None:
    if text is None:
        return None
    try:
        return CandleUnit(text)
    except ValueError as exc:
        raise StorageError("저장된 봉 단위가 맞지 않습니다") from exc


def _decode_count(text: str | None) -> int | None:
    if text is None:
        return None
    if text not in {str(count) for count in CANDLE_COUNTS}:
        raise StorageError("저장된 봉 개수가 맞지 않습니다")
    return int(text)


def _decode_level(text: str | None) -> int:
    """저장된 `first_setup_level`의 수. 없으면 0이다. 글이 맞지 않으면 `StorageError`."""
    if text is None:
        return 0
    if not text.isascii() or not text.isdigit():
        raise StorageError("저장된 처음 설정 단계가 맞지 않습니다")
    return int(text)


def _level_number(text: str | None) -> int:
    """`_decode_level`과 같되 글이 맞지 않으면 오류 대신 0이다(쓰기와 옮기기에서 쓴다)."""
    if text is None or not text.isascii() or not text.isdigit():
        return 0
    return int(text)
