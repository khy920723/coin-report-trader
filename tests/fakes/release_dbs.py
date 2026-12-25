"""출시한 판이 만든 모양의 DB(판 올리기 때 설정과 자료가 이어지는지 보는 시험 자료).

판마다 그 판이 쓰던 스키마 번호와 설정 키, 표의 줄을 만들어 쓴다. 스키마는 `storage.database`의
옛 묶음(`_SCHEMA_1`~`_SCHEMA_4`)을 번호까지만 돌려 만든다. 이미 낸 묶음은 고치지 않으므로 지금 판의
스키마 번호가 올라가도 옛 판의 모양은 그대로다. 값은 모두 만든 값이다(실제 키, 잔고, 주문 기록, 경로
없음).

판 올리기 규칙: 판 올리기 PR(판을 올리는 여섯 곳을 고치는 PR)은 직전 판의 DB 모양을 `RELEASES`에
더한다(`tests/acceptance/test_keep_settings.py`가 직전 판이 있는지 본다). 모양이 앞 판과 같으면
`SHAPES`의 이름만 가리키고, 설정 키나 표가 바뀐 판이면 새 모양을 `SHAPES`에 더한다.
"""

import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from coin_report_trader.storage import database
from coin_report_trader.storage.database import open_database

_STEPS: Final = (
    database._SCHEMA_1,
    database._SCHEMA_2,
    database._SCHEMA_3,
    database._SCHEMA_4,
)
AAA: Final = "KRW-AAA"
BBB: Final = "KRW-BBB"
_COINS: Final = f'["{AAA}", "{BBB}"]'
_AI: Final = {
    "ai_model:session": "haiku",
    "ai_effort:session": "low",
    "ai_model:search": "haiku",
    "ai_effort:search": "medium",
    "ai_model:candle": "sonnet",
    "ai_effort:candle": "medium",
    "ai_model:final": "opus",
    "ai_effort:final": "high",
}
_BASE: Final = {
    "coins": _COINS,
    "retention_days": "30",
    "candle_unit": "minute60",
    "candle_count": "200",
}
_TRADE: Final = {
    "budget": "400000",
    f"coin_ratio:{AAA}": "50",
    f"coin_ratio:{BBB}": "50",
    "first_ratio": "20",
    "mr_first_ratio": "25",
    "add_ratio": "10",
    "tolerance": "1",
    "stop_ratio": "6",
    "daily_loss_limit": "3000",
    "order_interval_s": "90",
    "trade_method": "trend",
    "pause_stop_loss": "keep",
    "mr_sell_unknown_fee": "no",
    "mr_tolerable_loss": "4",
    "paper_funds": "1000000",
    "backup_days": "30",
}
_LIVE: Final = {
    "trade_mode": "paper",
    "live_budget": "100000",
    f"live_coin_ratio:{AAA}": "50",
    f"live_coin_ratio:{BBB}": "50",
    "live_daily_loss_limit": "3000",
    "live_rounds_n": "100",
    "upbit_key_created": "2025-12-01",
}
_PER_COIN: Final = {
    **{
        f"coin_{name}:{market}": value
        for market in (AAA, BBB)
        for name, value in (
            ("first_ratio", "20"),
            ("mr_first_ratio", "25"),
            ("add_ratio", "10"),
            ("tolerance", "1"),
            ("stop_ratio", "6"),
            ("order_interval_s", "90"),
            ("trade_method", "trend"),
            ("mr_sell_unknown_fee", "no"),
            ("mr_tolerable_loss", "4"),
            ("candle_count", "200"),
        )
    },
    **{
        f"coin_ai_{part}:{market}:{slot}": value
        for market in (AAA, BBB)
        for slot in ("session", "search", "candle", "final")
        for part, value in (("model", "haiku"), ("effort", "low"))
    },
}

T0: Final = "2999-01-01T00:00:00Z"
T1: Final = "2999-01-01T01:00:00Z"
Row = dict[str, object]
_CANDLE: Final = {
    "market": AAA, "unit": "minute60", "start_utc": T0, "open": "100", "high": "110",
    "low": "90", "close": "105", "volume": "10", "value": "1000",
}  # fmt: skip
_ROUND: Final = {
    "mode": "paper", "number": 1, "trigger": "schedule", "unit": "minute60", "close_utc": T0,
    "next_utc": T1, "started_utc": T0, "ended_utc": T1, "state": "done",
}  # fmt: skip
_REPORT: Final = {
    "round_id": 1, "mode": "paper", "market": AAA, "state": "failed", "failure": "만든 실패",
    "created_utc": T0,
}  # fmt: skip
_REPORT_ROW: Final = {
    "report_id": 1, "answer_part": "final", "kind": "text", "seq": 1, "text": "만든 글",
}  # fmt: skip


def _order(number: int, side: str, price: str) -> Row:
    return {
        "uid": f"u{number}", "mode": "paper", "round_id": 1, "market": AAA, "side": side,
        "kind": "limit", "reason": "round", "price": price, "qty": "5", "state": "filled",
        "sent": 1, "created_utc": T0, "closed_utc": T1, "judged_until_utc": T1,
    }  # fmt: skip


def _fill(order_id: int, side: str, price: str) -> Row:
    return {
        "order_id": order_id, "mode": "paper", "market": AAA, "side": side, "price": price,
        "qty": "5", "fee": "2.5", "filled_utc": T1, "trade_key": "paper",
    }  # fmt: skip


@dataclass(frozen=True)
class Shape:
    """판이 만든 DB의 모양: 스키마 번호, 설정 키와 값, 표마다 심는 줄."""

    schema: int
    settings: dict[str, str]
    rows: dict[str, tuple[Row, ...]]


_V2_ROWS: Final = {
    "candles": (_CANDLE,),
    "rounds": (_ROUND,),
    "reports": (_REPORT,),
    "report_rows": (_REPORT_ROW,),
}
_V4_ROWS: Final = {
    **_V2_ROWS,
    "paper_accounts": (
        {"mode": "paper", "funds": "1000000", "krw": "900000", "locked_krw": "0",
         "created_utc": T0},
    ),
    "paper_holdings": (
        {"mode": "paper", "market": BBB, "qty": "3", "locked_qty": "0",
         "buy_amount_sum": "3000", "buy_qty_sum": "3"},
    ),
    "orders": (_order(1, "buy", "1000"), _order(2, "sell", "1100")),
    "fills": (_fill(1, "buy", "1000"), _fill(2, "sell", "1100")),
    "pauses": (
        {"mode": "paper", "kind": "stop_loss", "cause": "만든 까닭", "sell_all": 0,
         "started_utc": T0, "released_utc": T1},
    ),
    "setting_events": (
        {"mode": "paper", "kind": "budget", "value": "400000", "utc": T0},
        {"mode": "paper", "kind": "coin_added", "market": BBB, "utc": T0},
    ),
    "external_changes": (
        {"mode": "paper", "market": AAA, "qty_delta": "1", "utc": T0},
    ),
}  # fmt: skip

SHAPES: Final = {
    "schema1": Shape(
        1, {**_BASE, "first_setup_level": "1"}, {"candles": (_CANDLE,)}
    ),
    "schema2": Shape(
        2, {**_BASE, **_AI, "autostart": "off", "first_setup_level": "2"}, _V2_ROWS
    ),
    # 0.4.0 ~ 0.6.0: 전체 하나인 매매 설정(코인마다 설정 키는 아직 없다).
    "single-trade": Shape(
        4,
        {**_BASE, **_AI, **_TRADE, **_LIVE, "autostart": "on", "first_setup_level": "3"},
        _V4_ROWS,
    ),
    # 1.0.0 이후: 코인마다 설정, 마지막으로 켠 판, 라운드 기준 시각이 더해진다.
    "per-coin": Shape(
        4,
        {
            **_BASE, **_AI, **_TRADE, **_PER_COIN, **_LIVE, "autostart": "on",
            "first_setup_level": "4", "last_app_version": "0.0.0", "round_last_due_utc": T0,
        },
        _V4_ROWS,
    ),
}  # fmt: skip
"""모양 이름 → 모양."""

RELEASES: Final = {
    "0.1.0": "schema1",
    "0.1.1": "schema1",
    "0.1.2": "schema1",
    "0.1.3": "schema1",
    "0.1.4": "schema2",
    "0.4.0": "single-trade",
    "0.5.0": "single-trade",
    "0.6.0": "single-trade",
    "1.0.0": "per-coin",
    "1.0.1": "per-coin",
    "1.1.0": "per-coin",
    "1.1.1": "per-coin",
    "1.1.2": "per-coin",
    "1.2.0": "per-coin",
    "1.2.1": "per-coin",
}
"""출시한 판 → 그 판이 만든 DB의 모양 이름. 판 올리기 PR이 직전 판을 더한다."""


def build(path: Path, version: str) -> Shape:
    """`path`에 `version`이 만든 모양의 DB를 만들고 그 모양을 돌려준다."""
    shape = SHAPES[RELEASES[version]]
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = open_database(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        for statements in _STEPS[: shape.schema]:
            for statement in statements:
                conn.execute(statement)
        conn.execute(f"PRAGMA user_version={shape.schema}")
        conn.executemany("INSERT INTO settings VALUES (?, ?)", shape.settings.items())
        for table, lines in shape.rows.items():
            for line in lines:
                _insert(conn, table, line)
        conn.commit()
    finally:
        conn.close()
    return shape


def _insert(conn: sqlite3.Connection, table: str, line: Row) -> None:
    names = ", ".join(f'"{name}"' for name in line)
    marks = ", ".join("?" * len(line))
    conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(line.values()))
