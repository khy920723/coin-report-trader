"""걸린 실거래 주문의 수 `open_live_orders`(프로그램 지우기 명세 3.5, 3.8)의 시험.

가짜 업비트 없이 임시 DB로 한다. 읽기 전용으로 연 연결도 받는지, 읽기만 하는지 본다. 값은 모두
만든 숫자다.
"""

import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from coin_report_trader.core.alerts import Mode
from coin_report_trader.core.errors import StorageError
from coin_report_trader.core.trade import (
    OrderKind,
    OrderPlan,
    OrderReason,
    OrderSide,
    OrderState,
)
from coin_report_trader.storage import trading as trade_store
from coin_report_trader.storage.database import migrate, open_database
from coin_report_trader.trading.live import open_live_orders

A = "KRW-AAA"
D = Decimal
T0 = datetime(2026, 1, 5, 0, 0, tzinfo=UTC)
CLOSED = (OrderState.FILLED, OrderState.CANCELED, OrderState.NOT_SENT, OrderState.FAILED)


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "app.db"
    conn = open_database(path)
    try:
        migrate(conn)
    finally:
        conn.close()
    return path


def add(conn: sqlite3.Connection, uid: str, mode: Mode, state: OrderState) -> None:
    plan = OrderPlan(
        A, OrderSide.BUY, OrderKind.LIMIT, OrderReason.JUDGMENT, D(990), D(1), D(990)
    )
    order = trade_store.insert_order(
        conn, plan, mode=mode, uid=uid, round_id=None, created_at=T0, judged_until=T0
    )
    if state is not OrderState.OPEN:
        closed = None if state is OrderState.UNCONFIRMED else T0
        trade_store.update_order(conn, order.order_id, state=state, closed_at=closed)


def write(db: Path, *orders: tuple[str, Mode, OrderState]) -> None:
    conn = open_database(db)
    try:
        for uid, mode, state in orders:
            add(conn, uid, mode, state)
    finally:
        conn.close()


def read_only(db: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)


def count(db: Path) -> int:
    conn = read_only(db)
    try:
        return open_live_orders(conn)
    finally:
        conn.close()


def test_an_empty_database_has_no_open_live_orders(db: Path) -> None:
    assert count(db) == 0


def test_open_and_unconfirmed_live_orders_are_counted(db: Path) -> None:
    write(
        db,
        ("u-1", Mode.LIVE, OrderState.OPEN),
        ("u-2", Mode.LIVE, OrderState.OPEN),
        ("u-3", Mode.LIVE, OrderState.UNCONFIRMED),
    )
    assert count(db) == 3


def test_closed_live_orders_are_not_counted(db: Path) -> None:
    write(db, *[(f"u-{i}", Mode.LIVE, state) for i, state in enumerate(CLOSED)])
    assert count(db) == 0
    write(db, ("u-open", Mode.LIVE, OrderState.OPEN))
    assert count(db) == 1


def test_paper_orders_are_never_counted(db: Path) -> None:
    write(
        db,
        ("p-1", Mode.PAPER, OrderState.OPEN),
        ("p-2", Mode.PAPER, OrderState.UNCONFIRMED),
        ("l-1", Mode.LIVE, OrderState.OPEN),
    )
    assert count(db) == 1


def test_it_agrees_with_the_order_management_open_orders(db: Path) -> None:
    write(
        db,
        ("u-1", Mode.LIVE, OrderState.OPEN),
        ("u-2", Mode.LIVE, OrderState.CANCELED),
        ("u-3", Mode.LIVE, OrderState.OPEN),
    )
    conn = open_database(db)
    try:
        listed = trade_store.list_open_orders(conn, Mode.LIVE)
        assert open_live_orders(conn) == len(listed) == 2
    finally:
        conn.close()


def test_it_only_reads(db: Path) -> None:
    write(db, ("u-1", Mode.LIVE, OrderState.OPEN))
    before = db.read_bytes()
    assert count(db) == 1
    assert db.read_bytes() == before  # 읽기 전용 연결이라 쓰지 못하고, 파일은 그대로다


def test_an_unreadable_table_is_a_storage_error(tmp_path: Path) -> None:
    path = tmp_path / "empty.db"
    sqlite3.connect(path).close()  # orders 표가 없는 DB
    conn = read_only(path)
    try:
        with pytest.raises(StorageError):
            open_live_orders(conn)
    finally:
        conn.close()
