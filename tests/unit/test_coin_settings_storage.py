"""코인마다 설정 키의 읽고 쓰기와 이전 설정 옮기기(처음 설정 명세 3.4, 3.8, 6절의 G8·G9).

v0.4.0이 저장한 꼴(전체 하나 키)은 손으로 심는다. 값은 모두 만든 값이다.
"""

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest

from coin_report_trader.core import (
    AiChoice,
    AiSlot,
    CandleUnit,
    CoinTradeSettings,
    Effort,
    PauseStopLoss,
    SettingsView,
    StorageError,
    TradeMethod,
    TradeSettings,
)
from coin_report_trader.storage import settings as store
from coin_report_trader.storage.database import migrate, open_database
from coin_report_trader.storage.settings import (
    migrate_to_coin_settings,
    read_settings,
    write_key_created,
    write_settings,
)

AAA, BBB = "KRW-AAA", "KRW-BBB"
D = Decimal
T0 = datetime(2026, 1, 5, 3, 0, tzinfo=UTC)
FIELDS = (
    "first_ratio", "mr_first_ratio", "add_ratio", "tolerance", "stop_ratio", "mr_tolerable_loss",
    "order_interval_s", "trade_method", "mr_sell_unknown_fee",
)  # fmt: skip
COIN_KEYS = {
    "coin_first_ratio", "coin_mr_first_ratio", "coin_add_ratio", "coin_tolerance",
    "coin_stop_ratio", "coin_mr_tolerable_loss", "coin_order_interval_s", "coin_candle_count",
    "coin_trade_method", "coin_mr_sell_unknown_fee",
}  # fmt: skip


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_database(tmp_path / "app.db")
    migrate(connection)
    yield connection
    connection.close()


def seed_v040(conn: sqlite3.Connection, **changes: str) -> None:
    """v0.4.0이 저장한 설정(전체 하나 키. 코인 둘, 봉 200개, AI 네 칸)과 가상 계정."""
    values = {
        "coins": f'["{AAA}", "{BBB}"]',
        "retention_days": "30",
        "candle_unit": "minute60",
        "candle_count": "200",
        "first_setup_level": "3",
        "budget": "1000000",
        f"coin_ratio:{AAA}": "60",
        f"coin_ratio:{BBB}": "40",
        "first_ratio": "20",
        "mr_first_ratio": "25",
        "add_ratio": "10",
        "tolerance": "1.5",
        "stop_ratio": "6",
        "daily_loss_limit": "3000",
        "order_interval_s": "90",
        "trade_method": "mean_reversion",
        "pause_stop_loss": "keep",
        "mr_sell_unknown_fee": "yes",
        "mr_tolerable_loss": "4",
        "paper_funds": "1000000",
        "backup_days": "30",
        "ai_model:search": "haiku",
        "ai_effort:search": "medium",
        "ai_model:session": "haiku",
        "ai_effort:session": "low",
        "ai_model:candle": "sonnet",
        "ai_effort:candle": "medium",
        "ai_model:final": "opus",
        "ai_effort:final": "high",
    }
    values.update(changes)
    conn.executemany("INSERT INTO settings VALUES (?, ?)", values.items())
    conn.execute(
        "INSERT INTO paper_accounts (mode, funds, krw, locked_krw, created_utc)"
        " VALUES ('paper', '1000000', '1000000', '0', '2026-01-05T03:00:00Z')"
    )
    conn.commit()


def keys(conn: sqlite3.Connection) -> dict[str, str]:
    return dict(conn.execute("SELECT key, value FROM settings").fetchall())


def only_coin_keys(conn: sqlite3.Connection) -> dict[str, str]:
    return {
        k: v
        for k, v in keys(conn).items()
        if k.startswith("coin_") and not k.startswith("coin_ratio:")
    }


def global_keys(conn: sqlite3.Connection) -> dict[str, str]:
    """코인마다 키와 `first_setup_level`을 뺀 모든 키(옮긴 뒤에도 그대로여야 하는 것)."""
    skip = {"first_setup_level"}
    return {k: v for k, v in keys(conn).items() if k not in skip and k not in only_coin_keys(conn)}


def level(conn: sqlite3.Connection) -> str | None:
    return keys(conn).get("first_setup_level")


AI = {
    AiSlot.SEARCH: AiChoice(AiSlot.SEARCH, "haiku", Effort.MEDIUM),
    AiSlot.SESSION: AiChoice(AiSlot.SESSION, "haiku", Effort.LOW),
    AiSlot.CANDLE: AiChoice(AiSlot.CANDLE, "sonnet", Effort.MEDIUM),
    AiSlot.FINAL: AiChoice(AiSlot.FINAL, "opus", Effort.HIGH),
}


def coin(**changes: Any) -> CoinTradeSettings:
    base: dict[str, Any] = {
        "first_ratio": D("20"),
        "mr_first_ratio": D("25"),
        "add_ratio": D("10"),
        "tolerance": D("1.5"),
        "stop_ratio": D("6"),
        "order_interval_s": 90,
        "method": TradeMethod.MEAN_REVERSION,
        "mr_sell_unknown_fee": True,
        "mr_tolerable_loss": D("4"),
        "candle_count": 200,
        "ai": MappingProxyType(dict(AI)),
    }
    base.update(changes)
    return CoinTradeSettings(**base)


def trade_of(per_coin: dict[str, CoinTradeSettings], **changes: Any) -> TradeSettings:
    """코인마다 값으로 저장하는 `TradeSettings`. 옛 필드는 맨 앞 코인의 값이다."""
    first = next(iter(per_coin.values()))
    base: dict[str, Any] = {
        "budget": D("1000000"),
        "coin_ratios": {m: D(100) / len(per_coin) for m in per_coin},
        "first_ratio": first.first_ratio,
        "mr_first_ratio": first.mr_first_ratio,
        "add_ratio": first.add_ratio,
        "tolerance": first.tolerance,
        "stop_ratio": first.stop_ratio,
        "daily_loss_limit": D("3000"),
        "order_interval_s": first.order_interval_s,
        "method": first.method,
        "pause_stop_loss": PauseStopLoss.KEEP,
        "mr_sell_unknown_fee": first.mr_sell_unknown_fee,
        "mr_tolerable_loss": first.mr_tolerable_loss,
        "paper_funds": D("1000000"),
        "backup_days": 30,
        "coin_settings": MappingProxyType(per_coin),
    }
    base.update(changes)
    return TradeSettings(**base)


def view_of(trade: TradeSettings | None, **changes: Any) -> SettingsView:
    coins = tuple(trade.coin_ratios) if trade is not None else (AAA, BBB)
    base: dict[str, Any] = {
        "coins": coins,
        "retention_days": 30,
        "first_setup_done": True,
        "candle_unit": CandleUnit.MINUTE_60,
        "trade": trade,
    }
    base.update(changes)
    return SettingsView(**base)


# --- 읽기 폴백(3.4.3. G8, G9) -------------------------------------------------------------------


def test_a_v040_store_reads_the_same_values_for_every_coin(conn: sqlite3.Connection) -> None:
    seed_v040(conn)
    before = keys(conn)
    read = read_settings(conn)
    assert read.trade is not None
    assert tuple(read.trade.coin_settings) == (AAA, BBB)
    for market in (AAA, BBB):
        assert read.trade.coin_settings[market] == coin()  # 코인마다 값이 옛 값과 같다
        assert read.trade.coin(market) == coin()
    assert read.coin_settings == read.trade.coin_settings
    assert (read.candle_count, len(read.ai_choices), read.first_setup_done) == (200, 4, True)
    assert keys(conn) == before  # 읽기는 아무것도 쓰지 않는다


def test_a_coin_with_a_coin_key_uses_only_coin_keys_and_the_others_use_the_global_keys(
    conn: sqlite3.Connection,
) -> None:
    seed_v040(conn)
    conn.executemany(
        "INSERT INTO settings VALUES (?, ?)",
        {
            f"coin_add_ratio:{BBB}": "15",
            f"coin_tolerance:{BBB}": "0.5",
            f"coin_stop_ratio:{BBB}": "7",
            f"coin_mr_tolerable_loss:{BBB}": "3",
            f"coin_order_interval_s:{BBB}": "120",
            f"coin_trade_method:{BBB}": "trend",
            f"coin_first_ratio:{BBB}": "30",
            f"coin_mr_sell_unknown_fee:{BBB}": "no",
        }.items(),
    )
    read = read_settings(conn)
    assert read.trade is not None
    assert read.trade.coin_settings[AAA] == coin()  # 코인마다 키가 없는 코인은 옛 값
    expected = coin(
        first_ratio=D("30"), mr_first_ratio=None, add_ratio=D("15"), tolerance=D("0.5"),
        stop_ratio=D("7"), mr_tolerable_loss=D("3"), order_interval_s=120,
        method=TradeMethod.TREND, mr_sell_unknown_fee=False, candle_count=None,
        ai=MappingProxyType({}),
    )  # fmt: skip
    assert (
        read.trade.coin_settings[BBB] == expected
    )  # 있는 코인은 그 키만(전체 하나 키로 채우지 않음)


def test_the_old_fields_and_the_view_follow_the_first_coin(conn: sqlite3.Connection) -> None:
    seed_v040(conn)
    conn.executemany(
        "INSERT INTO settings VALUES (?, ?)",
        {
            f"coin_add_ratio:{AAA}": "12",
            f"coin_tolerance:{AAA}": "0",
            f"coin_stop_ratio:{AAA}": "8",
            f"coin_mr_tolerable_loss:{AAA}": "2",
            f"coin_order_interval_s:{AAA}": "60",
            f"coin_trade_method:{AAA}": "mean_reversion",
            f"coin_mr_first_ratio:{AAA}": "18",
            f"coin_mr_sell_unknown_fee:{AAA}": "no",
            f"coin_candle_count:{AAA}": "500",
            f"coin_ai_model:{AAA}:final": "sonnet",
            f"coin_ai_effort:{AAA}:final": "low",
        }.items(),
    )
    read = read_settings(conn)
    assert read.trade is not None
    assert (read.trade.stop_ratio, read.trade.add_ratio, read.trade.order_interval_s) == (
        D("8"), D("12"), 60,
    )  # fmt: skip
    assert read.candle_count == 500
    assert read.ai_choices == (AiChoice(AiSlot.FINAL, "sonnet", Effort.LOW),)


def test_a_fresh_store_with_only_coin_keys_reads_without_any_global_per_coin_key(
    conn: sqlite3.Connection,
) -> None:
    trade = trade_of({AAA: coin(candle_count=100), BBB: coin(stop_ratio=D("3"))})
    write_settings(conn, view_of(trade), created_at=T0)
    stored = keys(conn)
    for name in ("first_ratio", "stop_ratio", "order_interval_s", "trade_method", "candle_count"):
        assert name not in stored, name  # 전체 하나 키는 쓰지 않는다
    assert not any(k.startswith("ai_model:") for k in stored)
    read = read_settings(conn)
    assert read.first_setup_done is True  # 봉 개수가 코인마다 키라 전체 하나의 봉 개수가 없다
    assert read.candle_count == 100
    assert read.trade is not None
    assert read.trade.coin_settings == trade.coin_settings
    assert read.trade.stop_ratio == D("6")


def test_a_coin_key_set_that_lacks_a_required_value_makes_the_trade_none(
    conn: sqlite3.Connection,
) -> None:
    seed_v040(conn)
    conn.execute("INSERT INTO settings VALUES (?, ?)", (f"coin_stop_ratio:{BBB}", "7"))
    read = read_settings(conn)
    assert read.trade is None  # 코인마다 키가 하나라도 있으면 그 키만 쓰므로 모자란 값이 있다
    assert read.coins == (AAA, BBB)  # 설정 전체를 읽지 못하지 않는다
    assert read.coin_settings == {}


def test_wrong_coin_candle_counts_and_ai_values_are_dropped_not_errors(
    conn: sqlite3.Connection,
) -> None:
    seed_v040(conn)
    migrate_to_coin_settings(conn)
    conn.execute("UPDATE settings SET value = '150' WHERE key = ?", (f"coin_candle_count:{AAA}",))
    conn.execute(
        "UPDATE settings SET value = 'warp' WHERE key = ?", (f"coin_ai_effort:{AAA}:final",)
    )
    read = read_settings(conn)
    assert read.trade is not None
    assert read.trade.coin_settings[AAA].candle_count is None
    assert set(read.trade.coin_settings[AAA].ai) == {AiSlot.SEARCH, AiSlot.SESSION, AiSlot.CANDLE}
    assert read.trade.coin_settings[BBB] == coin()


# --- 옮기기 한 번(3.4.3, 3.4.4. G8, G9) ---------------------------------------------------------


def test_the_migration_copies_every_coin_once_and_leaves_the_global_keys(
    conn: sqlite3.Connection,
) -> None:
    seed_v040(conn)
    before = keys(conn)
    read_before = read_settings(conn)
    assert migrate_to_coin_settings(conn) is True
    after = keys(conn)
    assert {k: v for k, v in after.items() if k in before and k != "first_setup_level"} == {
        k: v for k, v in before.items() if k != "first_setup_level"
    }  # 전체 하나 키는 하나도 지워지거나 바뀌지 않았다
    assert level(conn) == "4"
    for market in (AAA, BBB):
        assert after[f"coin_first_ratio:{market}"] == "20"
        assert after[f"coin_mr_first_ratio:{market}"] == "25"
        assert after[f"coin_add_ratio:{market}"] == "10"
        assert after[f"coin_tolerance:{market}"] == "1.5"
        assert after[f"coin_stop_ratio:{market}"] == "6"
        assert after[f"coin_mr_tolerable_loss:{market}"] == "4"
        assert after[f"coin_order_interval_s:{market}"] == "90"
        assert after[f"coin_candle_count:{market}"] == "200"
        assert after[f"coin_trade_method:{market}"] == "mean_reversion"
        assert after[f"coin_mr_sell_unknown_fee:{market}"] == "yes"
        assert after[f"coin_ai_model:{market}:search"] == "haiku"
        assert after[f"coin_ai_effort:{market}:final"] == "high"
    assert len(only_coin_keys(conn)) == 2 * (10 + 8)
    read_after = read_settings(conn)
    assert read_after == read_before  # 옮기기 전과 값이 같다(G8)
    assert migrate_to_coin_settings(conn) is False  # 한 번만 한다
    assert keys(conn) == after


def test_the_migration_skips_a_key_that_was_never_stored(conn: sqlite3.Connection) -> None:
    seed_v040(conn)
    conn.execute("DELETE FROM settings WHERE key IN ('first_ratio', 'candle_count')")
    conn.execute("UPDATE settings SET value = 'mean_reversion' WHERE key = 'trade_method'")
    conn.execute("DELETE FROM settings WHERE substr(key, 1, 3) = 'ai_'")
    conn.commit()
    assert migrate_to_coin_settings(conn) is True
    stored = keys(conn)
    assert f"coin_first_ratio:{AAA}" not in stored
    assert f"coin_candle_count:{AAA}" not in stored
    assert not any(k.startswith("coin_ai_") for k in stored)
    assert level(conn) == "4"


def test_deleting_the_coin_keys_returns_to_the_old_values_and_keeps_the_global_keys(
    conn: sqlite3.Connection,
) -> None:
    seed_v040(conn)
    old = read_settings(conn)
    migrate_to_coin_settings(conn)
    conn.execute("UPDATE settings SET value = '9' WHERE key = ?", (f"coin_stop_ratio:{AAA}",))
    changed = read_settings(conn).trade
    assert changed is not None
    assert changed.coin_settings[AAA].stop_ratio == D("9")  # 코인마다 키가 쓰인다
    assert changed.coin_settings[BBB].stop_ratio == D("6")
    globals_before = global_keys(conn)
    conn.execute(
        "DELETE FROM settings WHERE substr(key, 1, 5) = 'coin_' AND key NOT LIKE 'coin_ratio:%'"
    )
    assert only_coin_keys(conn) == {}
    assert global_keys(conn) == globals_before  # 전체 하나 키는 지워지지 않았다(G9)
    assert keys(conn)["stop_ratio"] == "6"
    back = read_settings(conn)
    assert back.trade == old.trade  # 읽기 폴백으로 옛 값이 그대로 쓰인다
    assert back.coin_settings == old.coin_settings


@pytest.mark.parametrize("stored_level", [None, "1", "2"])
def test_the_migration_waits_for_the_first_setup_to_be_done(
    conn: sqlite3.Connection, stored_level: str | None
) -> None:
    seed_v040(conn)
    conn.execute("DELETE FROM settings WHERE key = 'first_setup_level'")
    if stored_level is not None:
        conn.execute("INSERT INTO settings VALUES ('first_setup_level', ?)", (stored_level,))
    conn.commit()
    before = keys(conn)
    assert migrate_to_coin_settings(conn) is False
    assert keys(conn) == before


@pytest.mark.parametrize("missing", ["stop_ratio", "add_ratio", "trade_method", "coins"])
def test_the_migration_does_nothing_when_the_old_keys_are_not_whole(
    conn: sqlite3.Connection, missing: str
) -> None:
    seed_v040(conn)
    conn.execute("DELETE FROM settings WHERE key = ?", (missing,))
    conn.commit()
    before = keys(conn)
    assert migrate_to_coin_settings(conn) is False
    assert keys(conn) == before
    assert level(conn) == "3"  # 올리지 않는다


def test_a_failed_migration_write_leaves_nothing_and_raises_a_storage_error(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_v040(conn)
    before = keys(conn)
    expected = read_settings(conn)
    real_put = store._put
    calls = {"n": 0}

    def flaky(connection: sqlite3.Connection, key: str, value: str) -> None:
        calls["n"] += 1
        if calls["n"] == 12:  # 코인 키를 열한 개 쓴 뒤에 실패한다
            raise sqlite3.OperationalError("disk I/O error")
        real_put(connection, key, value)

    monkeypatch.setattr(store, "_put", flaky)
    with pytest.raises(StorageError, match="설정 저장"):
        migrate_to_coin_settings(conn)
    assert calls["n"] == 12
    assert keys(conn) == before  # 한 트랜잭션이라 코인마다 키도 `"4"`도 남지 않았다
    assert not conn.in_transaction
    assert read_settings(conn) == expected  # 읽기 폴백으로 계속한다
    monkeypatch.setattr(store, "_put", real_put)
    assert migrate_to_coin_settings(conn) is True  # 다음에 켜면 다시 해 본다


def test_a_level_four_store_whose_coin_keys_are_gone_is_copied_again_without_lowering(
    conn: sqlite3.Connection,
) -> None:
    seed_v040(conn, first_setup_level="4")
    assert migrate_to_coin_settings(conn) is True  # 코인마다 키가 하나도 없다(3.4.3의 조건)
    assert level(conn) == "4"
    assert len(only_coin_keys(conn)) == 2 * 18


# --- 설정 화면의 저장: 코인마다 키만(3.4.3) -----------------------------------------------------


def test_a_save_by_coin_writes_coin_keys_only_and_keeps_every_global_per_coin_key(
    conn: sqlite3.Connection,
) -> None:
    seed_v040(conn)
    migrate_to_coin_settings(conn)
    before = keys(conn)
    new_aaa = coin(
        stop_ratio=D("8"), method=TradeMethod.TREND, first_ratio=D("30"), candle_count=500
    )
    new_bbb = coin(add_ratio=D("12"), candle_count=None, ai=MappingProxyType({}))
    trade = trade_of({AAA: new_aaa, BBB: new_bbb}, budget=D("2000000"))
    write_settings(conn, view_of(trade, candle_count=None))
    after = keys(conn)
    assert after[f"coin_stop_ratio:{AAA}"] == "8"
    assert after[f"coin_trade_method:{AAA}"] == "trend"
    assert after[f"coin_candle_count:{AAA}"] == "500"
    assert f"coin_candle_count:{BBB}" not in after  # 없음이면 코인마다 키만 지운다
    assert after[f"coin_ai_model:{BBB}:final"] == "opus"  # 네 칸이 아니면 AI 키는 그대로 둔다
    assert after["budget"] == "2000000"
    for name in ("first_ratio", "stop_ratio", "order_interval_s", "candle_count", "ai_model:final"):
        assert after[name] == before[name], name  # 전체 하나 키는 건드리지 않는다
    assert level(conn) == "4"
    read = read_settings(conn).trade
    assert read is not None
    assert read.coin_settings[AAA] == new_aaa
    assert read.coin_settings[BBB] == replace(new_bbb, ai=MappingProxyType(dict(AI)))


def test_each_coin_keeps_its_own_values_and_ai_after_a_round_trip(
    conn: sqlite3.Connection,
) -> None:
    other_ai = {slot: AiChoice(slot, "sonnet", Effort.HIGH) for slot in AiSlot}
    per_coin = {
        AAA: coin(candle_count=100),
        BBB: coin(
            method=TradeMethod.TREND, first_ratio=D("35"), mr_first_ratio=None,
            order_interval_s=300, mr_sell_unknown_fee=False, candle_count=500,
            ai=MappingProxyType(other_ai),
        ),
    }  # fmt: skip
    write_settings(conn, view_of(trade_of(per_coin)), created_at=T0)
    read = read_settings(conn).trade
    assert read is not None
    assert dict(read.coin_settings) == per_coin
    assert "coin_mr_first_ratio:KRW-BBB" not in keys(conn)  # 없음이면 그 키를 쓰지 않는다


def test_coins_taken_out_keep_their_coin_keys_and_come_back_unchanged(
    conn: sqlite3.Connection,
) -> None:
    per_coin = {AAA: coin(), BBB: coin(stop_ratio=D("3"))}
    write_settings(conn, view_of(trade_of(per_coin)), created_at=T0)
    one = trade_of({AAA: coin()}, coin_ratios={AAA: D("100")})
    write_settings(conn, view_of(one))
    stored = keys(conn)
    assert stored[f"coin_stop_ratio:{BBB}"] == "3"  # 빼도 지우지 않는다(3.4.3)
    assert f"coin_ratio:{BBB}" not in stored  # 투자 비율은 지금처럼 지운다
    assert read_settings(conn).coins == (AAA,)


def test_a_level_four_record_is_never_lowered_by_an_old_style_save(
    conn: sqlite3.Connection,
) -> None:
    write_settings(conn, view_of(trade_of({AAA: coin(), BBB: coin()})), created_at=T0)
    assert level(conn) == "4"
    old_style = replace(trade_of({AAA: coin(), BBB: coin()}), coin_settings=MappingProxyType({}))
    write_settings(conn, view_of(old_style, candle_count=100))  # 옛 호출: `coin_settings`가 없다
    assert level(conn) == "4"
    assert keys(conn)["stop_ratio"] == "6"


def test_a_save_without_trade_keeps_level_four_and_the_coin_keys(
    conn: sqlite3.Connection,
) -> None:
    write_settings(conn, view_of(trade_of({AAA: coin(), BBB: coin()})), created_at=T0)
    before = keys(conn)
    write_settings(conn, view_of(None, coins=(AAA, BBB)))
    assert level(conn) == "4"
    assert only_coin_keys(conn) == {k: v for k, v in before.items() if k in only_coin_keys(conn)}
    assert len(only_coin_keys(conn)) == 2 * 18


# --- 처음 설정의 한 트랜잭션 저장(3.8. 3.4.4) ----------------------------------------------------


def test_the_first_setup_save_writes_everything_the_spec_lists_and_makes_the_account(
    conn: sqlite3.Connection,
) -> None:
    trade = trade_of({AAA: coin(candle_count=100), BBB: coin(candle_count=100)})
    write_settings(conn, view_of(trade, retention_days=7), created_at=T0)
    stored = keys(conn)
    assert {
        k: stored[k]
        for k in ("budget", "paper_funds", "daily_loss_limit", "pause_stop_loss", "backup_days")
    } == {
        "budget": "1000000", "paper_funds": "1000000", "daily_loss_limit": "3000",
        "pause_stop_loss": "keep", "backup_days": "30",
    }  # fmt: skip
    assert (stored["retention_days"], stored["candle_unit"], stored["first_setup_level"]) == (
        "7", "minute60", "4",
    )  # fmt: skip
    assert stored["coins"] == f'["{AAA}", "{BBB}"]'
    assert stored[f"coin_ratio:{AAA}"] == "50"
    assert {k.split(":")[0] for k in only_coin_keys(conn)} - {
        "coin_ai_model",
        "coin_ai_effort",
    } == COIN_KEYS
    assert conn.execute("SELECT mode, funds, krw FROM paper_accounts").fetchall() == [
        ("paper", "1000000", "1000000")
    ]
    read = read_settings(conn)
    assert read.first_setup_done is True
    assert (read.retention_days, read.candle_unit) == (7, CandleUnit.MINUTE_60)


def test_a_failure_midway_through_the_first_setup_save_leaves_nothing(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(connection: sqlite3.Connection, moment: datetime) -> None:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(store, "_create_paper_account", boom)  # 맨 끝의 쓰기가 실패한다
    trade = trade_of({AAA: coin(), BBB: coin()})
    with pytest.raises(StorageError, match="설정 저장"):
        write_settings(conn, view_of(trade), created_at=T0)
    assert keys(conn) == {}  # 키 하나도, 가상 계정도 남지 않았다
    assert conn.execute("SELECT count(*) FROM paper_accounts").fetchone() == (0,)
    assert not conn.in_transaction
    assert read_settings(conn).first_setup_done is False


def test_an_out_of_range_value_in_the_first_setup_save_leaves_nothing(
    conn: sqlite3.Connection,
) -> None:
    bad = trade_of({AAA: coin(), BBB: coin(candle_count=150)})  # 맨 끝 코인에서 걸린다
    with pytest.raises(ValueError, match="봉 개수"):
        write_settings(conn, view_of(bad), created_at=T0)
    assert keys(conn) == {}


def test_the_key_created_date_is_written_at_once_and_nothing_else_is(
    conn: sqlite3.Connection,
) -> None:
    write_key_created(conn, date(2026, 1, 3))  # 처음 설정을 마치기 전(3.7)
    assert keys(conn) == {"upbit_key_created": "2026-01-03"}
    read = read_settings(conn)
    assert (read.first_setup_done, read.coins, read.trade) == (False, (), None)


# --- 처음 설정을 마쳤는지(3.4.4) -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("stored_level", "count", "unit", "done"),
    [
        ("4", None, "minute60", True),  # 봉 개수는 코인마다 키라 없어도 된다
        ("4", "200", "minute60", True),
        ("4", None, None, False),  # 봉 단위는 있어야 한다
        ("3", None, "minute60", False),  # 옛 기록은 지금처럼 봉 개수가 있어야 한다
        ("3", "200", "minute60", True),
        ("1", None, "minute60", False),
    ],
)
def test_first_setup_done_needs_the_count_only_below_level_four(
    conn: sqlite3.Connection,
    stored_level: str,
    count: str | None,
    unit: str | None,
    done: bool,
) -> None:
    conn.execute("INSERT INTO settings VALUES ('first_setup_level', ?)", (stored_level,))
    if count is not None:
        conn.execute("INSERT INTO settings VALUES ('candle_count', ?)", (count,))
    if unit is not None:
        conn.execute("INSERT INTO settings VALUES ('candle_unit', ?)", (unit,))
    assert read_settings(conn).first_setup_done is done


# --- 범위 검사(3.5.1, 3.10) ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"budget": D("99999")}, "예산"),
        ({"budget": D("100000001")}, "예산"),
        ({"budget": D("100000.5")}, "예산"),
        ({"paper_funds": D("99999")}, "가상 자금"),
        ({"paper_funds": D("100000001")}, "가상 자금"),
        ({"backup_days": 0}, "백업"),
        ({"backup_days": 731}, "백업"),
    ],
)
def test_values_outside_the_ranges_are_refused_and_nothing_is_written(
    conn: sqlite3.Connection, changes: dict[str, Any], message: str
) -> None:
    trade = trade_of({AAA: coin()}, **changes)
    with pytest.raises(ValueError, match=message):
        write_settings(conn, view_of(trade), created_at=T0)
    assert keys(conn) == {}


@pytest.mark.parametrize(
    "changes",
    [
        {"budget": D("100000")},
        {"budget": D("100000000")},
        {"paper_funds": D("100000")},
        {"paper_funds": D("100000000")},
        {"backup_days": 1},
        {"backup_days": 730},
    ],
)
def test_the_ends_of_the_ranges_are_accepted(
    conn: sqlite3.Connection, changes: dict[str, Any]
) -> None:
    write_settings(conn, view_of(trade_of({AAA: coin()}, **changes)), created_at=T0)
    assert level(conn) == "4"


def test_the_funds_are_not_checked_again_after_the_account_exists(
    conn: sqlite3.Connection,
) -> None:
    write_settings(conn, view_of(trade_of({AAA: coin()})), created_at=T0)
    # 가상 자금은 시작한 뒤 고칠 수 없다(쓰지 않는다). 범위 밖의 값이 와도 거절하지 않는다.
    write_settings(conn, view_of(trade_of({AAA: coin()}, paper_funds=D("5"))))
    assert keys(conn)["paper_funds"] == "1000000"


def test_a_save_by_coin_does_not_write_the_global_ai_keys_from_the_view(
    conn: sqlite3.Connection,
) -> None:
    seed_v040(conn)
    migrate_to_coin_settings(conn)
    other = tuple(AiChoice(slot, "sonnet", Effort.LOW) for slot in AiSlot)
    trade = trade_of({AAA: coin(), BBB: coin()})
    write_settings(conn, view_of(trade, ai_choices=other))
    stored = keys(conn)
    assert (stored["ai_model:final"], stored["ai_effort:final"]) == ("opus", "high")
    assert stored[f"coin_ai_model:{AAA}:final"] == "opus"  # 코인마다 값이 쓰인다


def test_a_coin_ai_that_is_not_all_four_slots_writes_no_ai_key(conn: sqlite3.Connection) -> None:
    part = MappingProxyType({AiSlot.SEARCH: AI[AiSlot.SEARCH], AiSlot.FINAL: AI[AiSlot.FINAL]})
    write_settings(conn, view_of(trade_of({AAA: coin(ai=part)})), created_at=T0)
    assert not any(k.startswith("coin_ai_") for k in keys(conn))
