"""실거래 매매 설정의 저장, 모의매매 값의 복사와 올릴 때의 복사, 가상 자금 고치기, 모의매매
다시 시작(설정 위치 명세 3.5, 3.6, 3.7, 3.9, 3.11. 시나리오 K4, K5, K6, K10, K11).
값은 모두 만든 값이다."""

import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from coin_report_trader.core import (
    CandleUnit,
    LiveSettings,
    LiveStatusView,
    Mode,
    ScreenId,
    SettingsView,
    StorageError,
)
from coin_report_trader.core.screens import SCREEN_TITLES
from coin_report_trader.storage import live_trade as lt
from coin_report_trader.storage import settings as store
from coin_report_trader.storage import trading as trade_store
from coin_report_trader.storage.database import migrate, open_database
from coin_report_trader.storage.settings import migrate_to_coin_settings, read_settings

AAA, BBB = "KRW-AAA", "KRW-BBB"
D = Decimal
T0 = datetime(2026, 1, 5, 3, 0, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_database(tmp_path / "app.db")
    migrate(connection)
    yield connection
    connection.close()


def seed(conn: sqlite3.Connection, **changes: str) -> None:
    """처음 설정을 마친 모의매매(코인 둘, 코인마다 값, 가상 계정)."""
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
        " VALUES ('paper', '1000000', '900000', '0', '2026-01-05T03:00:00Z')"
    )
    conn.execute(
        "INSERT INTO paper_holdings VALUES ('paper', ?, '10', '0', '100000', '10')", (AAA,)
    )
    conn.commit()
    assert migrate_to_coin_settings(conn)


def settings_rows(conn: sqlite3.Connection) -> dict[str, str]:
    return dict(conn.execute("SELECT key, value FROM settings").fetchall())


def paper_rows(conn: sqlite3.Connection) -> dict[str, str]:
    return {k: v for k, v in settings_rows(conn).items() if not k.startswith("live_")}


def test_the_screen_list_ends_with_help_and_keeps_eight_screens() -> None:
    # 판 1.3.0(화면 개편 명세 2절 A, 3.3): 사용 안내 화면(`GUIDE`, 옛 이름 `FIRST_SETUP`)은 없어지고
    # 그 카드는 도움말 화면 맨 위로 옮겼다. 메뉴 차례는 현황이 처음, 도움말이 끝이다.
    order = list(ScreenId)
    assert order[0] is ScreenId.STATUS
    assert order[-1] is ScreenId.HELP
    assert len(order) == 8
    assert not hasattr(ScreenId, "GUIDE")
    assert not hasattr(ScreenId, "FIRST_SETUP")
    assert SCREEN_TITLES[ScreenId.HELP] == "도움말"


def test_new_view_fields_start_closed() -> None:
    settings = SettingsView()
    assert (settings.funds_editable, settings.funds_floor) == (False, None)
    live = LiveStatusView(Mode.PAPER, True, (), (), False)
    assert (live.live_values_editable, live.live_budget_editable, live.live_settings_saved) == (
        False,
        False,
        False,
    )


def test_live_settings_start_as_a_copy_of_the_paper_values_without_the_three(
    conn: sqlite3.Connection,
) -> None:
    seed(conn)
    view = lt.read_live_trade(conn, T0)
    assert view.saved is False
    settings = view.settings
    assert settings.coins == (AAA, BBB)
    assert settings.candle_unit is CandleUnit.MINUTE_60
    assert settings.trade is not None
    assert settings.trade.coin(AAA).stop_ratio == D(6)
    assert settings.live == LiveSettings()  # 예산, 비율, 하루 손실 한도는 비어 있다
    assert settings.complete() is False
    assert not [k for k in settings_rows(conn) if k.startswith("live_")]  # 읽기는 쓰지 않는다


def test_saving_live_settings_is_separate_from_the_paper_values(conn: sqlite3.Connection) -> None:
    seed(conn)
    before = paper_rows(conn)
    view = lt.read_live_trade(conn, T0)
    trade = view.settings.trade
    assert trade is not None
    coin = replace(trade.coin(AAA), stop_ratio=D(9))
    changed = replace(
        trade,
        coin_settings={**trade.coin_settings, AAA: coin},
        coin_ratios={AAA: D(70), BBB: D(30)},
    )
    live = LiveSettings(D(500000), {AAA: D(70), BBB: D(30)}, D(2000))
    lt.write_live_trade(conn, replace(view.settings, trade=changed, live=live))
    assert paper_rows(conn) == before  # 모의매매 키는 하나도 바뀌지 않는다
    again = lt.read_live_trade(conn, T0)
    assert again.saved is True
    assert again.settings.trade is not None
    assert again.settings.trade.coin(AAA).stop_ratio == D(9)
    assert again.settings.trade.coin(BBB).stop_ratio == D(6)
    assert again.settings.live == live
    assert again.settings.complete() is True
    assert again.settings.apply().budget == D(500000)
    assert read_settings(conn).trade.coin(AAA).stop_ratio == D(6)  # type: ignore[union-attr]
    # 모의매매 값을 고쳐도 실거래 값은 그대로다
    store._put(conn, "coin_stop_ratio:" + AAA, "3")
    assert lt.read_live_trade(conn).settings.trade.coin(AAA).stop_ratio == D(9)  # type: ignore[union-attr]


def test_the_upgrade_copy_keeps_the_three_live_values_and_every_earlier_key(
    conn: sqlite3.Connection,
) -> None:
    seed(conn)
    conn.executemany(
        "INSERT INTO settings VALUES (?, ?)",
        [
            ("live_budget", "400000"),
            (f"live_coin_ratio:{AAA}", "55"),
            (f"live_coin_ratio:{BBB}", "45"),
            ("live_daily_loss_limit", "1500"),
            ("live_rounds_n", "30"),
        ],
    )
    conn.commit()
    before = settings_rows(conn)
    assert lt.upgrade_live_trade_copy(conn) is True
    after = settings_rows(conn)
    for key, value in before.items():
        assert after[key] == value  # 이전 판의 키는 하나도 바뀌거나 지워지지 않는다
    assert after["live_trade_saved"] == "1"
    view = lt.read_live_trade(conn)
    assert view.saved is True
    assert view.settings.live.budget == D(400000)
    assert view.settings.coins == (AAA, BBB)
    assert view.settings.trade is not None
    assert view.settings.trade.coin(BBB).method.value == "mean_reversion"
    assert lt.upgrade_live_trade_copy(conn) is False  # 다시 하지 않는다


def test_the_upgrade_copy_does_nothing_for_users_who_never_set_live(
    conn: sqlite3.Connection,
) -> None:
    seed(conn)
    before = settings_rows(conn)
    assert lt.upgrade_live_trade_copy(conn) is False
    assert settings_rows(conn) == before


def test_the_upgrade_copy_runs_when_the_saved_mode_is_live(conn: sqlite3.Connection) -> None:
    seed(conn, trade_mode="live")
    assert lt.upgrade_live_trade_copy(conn) is True
    assert settings_rows(conn)["live_trade_saved"] == "1"


def test_the_upgrade_copy_needs_a_paper_setup(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO settings VALUES ('live_budget', '400000')")
    conn.commit()
    assert lt.upgrade_live_trade_copy(conn) is False
    assert "live_trade_saved" not in settings_rows(conn)


def test_a_failed_live_copy_leaves_nothing(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(conn)
    before = settings_rows(conn)

    def boom(*args: object) -> None:
        raise sqlite3.OperationalError("시험")

    monkeypatch.setattr(store, "_coin_pairs", boom)
    with pytest.raises(StorageError):
        lt.copy_paper_to_live(conn)
    assert settings_rows(conn) == before


def account(conn: sqlite3.Connection) -> tuple[str, str, str]:
    row = conn.execute("SELECT funds, krw, locked_krw FROM paper_accounts").fetchone()
    return str(row[0]), str(row[1]), str(row[2])


def test_changing_the_paper_funds_moves_the_virtual_won_by_the_difference(
    conn: sqlite3.Connection,
) -> None:
    seed(conn)  # 가상 자금 1,000,000, 가상 원화 900,000, 보유 AAA
    assert lt.change_paper_funds(conn, D(1300000)) == D(300000)
    assert account(conn) == ("1300000", "1200000", "0")
    assert settings_rows(conn)["paper_funds"] == "1300000"
    assert lt.change_paper_funds(conn, D(700000)) == D(-600000)
    assert account(conn) == ("700000", "600000", "0")
    holding = conn.execute("SELECT qty FROM paper_holdings").fetchall()
    assert [str(r[0]) for r in holding] == ["10"]  # 가상 보유는 그대로다


def test_funds_outside_the_range_are_refused(conn: sqlite3.Connection) -> None:
    seed(conn)
    with pytest.raises(ValueError, match="범위"):
        lt.change_paper_funds(conn, D(99999))
    assert account(conn) == ("1000000", "900000", "0")


def test_a_cut_that_leaves_too_little_virtual_won_changes_nothing(
    conn: sqlite3.Connection,
) -> None:
    seed(conn)
    conn.execute("UPDATE paper_accounts SET krw = '50000'")
    conn.commit()
    assert lt.paper_funds_floor(conn) == D(950000)
    with pytest.raises(lt.PaperFundsTooLow) as raised:
        lt.change_paper_funds(conn, D(940000))
    assert raised.value.floor == D(950000)
    assert account(conn) == ("1000000", "50000", "0")
    assert settings_rows(conn)["paper_funds"] == "1000000"
    assert lt.change_paper_funds(conn, D(950000)) == D(-50000)
    assert account(conn) == ("950000", "0", "0")


def test_the_floor_is_the_range_bottom_when_the_account_has_plenty(
    conn: sqlite3.Connection,
) -> None:
    seed(conn)
    conn.execute("UPDATE paper_accounts SET krw = '5000000'")
    conn.commit()
    assert lt.paper_funds_floor(conn) == D(100000)


def test_locked_won_counts_against_the_available_amount(conn: sqlite3.Connection) -> None:
    seed(conn)
    conn.execute("UPDATE paper_accounts SET krw = '100000', locked_krw = '40000'")
    conn.commit()
    assert lt.paper_funds_floor(conn) == D(940000)  # 1,000,000 − (100,000 − 40,000)


def test_without_an_account_only_the_key_is_written(conn: sqlite3.Connection) -> None:
    conn.execute("INSERT INTO settings VALUES ('paper_funds', '1000000')")
    conn.commit()
    assert lt.paper_funds_floor(conn) is None
    assert lt.change_paper_funds(conn, D(2000000)) == D(0)
    assert settings_rows(conn)["paper_funds"] == "2000000"


TABLES = ("orders", "fills", "rounds", "reports", "pauses", "setting_events", "alerts")


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    return {t: int(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]) for t in TABLES}


def test_restarting_the_paper_setup_clears_only_the_account_and_the_level(
    conn: sqlite3.Connection,
) -> None:
    seed(conn)
    before_counts = counts(conn)
    before_values = {
        k: v for k, v in settings_rows(conn).items() if k != "first_setup_level"
    }
    lt.restart_paper_setup(conn, T0)
    assert conn.execute("SELECT COUNT(*) FROM paper_accounts").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM paper_holdings").fetchone()[0] == 0
    assert "first_setup_level" not in settings_rows(conn)
    after = settings_rows(conn)
    assert after == before_values  # 다른 값은 하나도 지우지 않는다
    after_counts = counts(conn)
    assert after_counts.pop("setting_events") == before_counts.pop("setting_events") + 1
    assert after_counts == before_counts
    events = trade_store.list_setting_events(conn, Mode.PAPER)
    assert [(e.kind, e.market) for e in events] == [("paper_reset", None)]
    view = read_settings(conn)
    assert view.first_setup_done is False
    assert view.trade is not None
    assert view.trade.paper_funds == D(1000000)  # 값이 채워져 보인다


def test_after_a_restart_finishing_the_setup_makes_a_new_account_with_the_saved_funds(
    conn: sqlite3.Connection,
) -> None:
    seed(conn)
    lt.restart_paper_setup(conn, T0)
    view = read_settings(conn)
    store.write_settings(conn, replace(view, first_setup_done=True), created_at=T0)
    assert account(conn) == ("1000000", "1000000", "0")
    assert read_settings(conn).first_setup_done is True
    assert conn.execute("SELECT COUNT(*) FROM paper_holdings").fetchone()[0] == 0


def test_restart_keeps_the_live_values(conn: sqlite3.Connection) -> None:
    seed(conn)
    lt.copy_paper_to_live(conn)
    live_before = {k: v for k, v in settings_rows(conn).items() if k.startswith("live_")}
    lt.restart_paper_setup(conn, T0)
    live_after = {k: v for k, v in settings_rows(conn).items() if k.startswith("live_")}
    assert live_after == live_before


def test_a_restart_that_fails_leaves_everything(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed(conn)
    conn.execute("DROP TABLE setting_events")  # 둘째 쓰기가 실패하게 한다
    conn.commit()
    before = (settings_rows(conn), account(conn))
    with pytest.raises(StorageError):
        lt.restart_paper_setup(conn, T0)
    assert (settings_rows(conn), account(conn)) == before
