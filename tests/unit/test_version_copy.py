"""새 판을 처음 켤 때의 사본과 설정 키 둘, 하루 회차 수(M4 명세 3.5, 3.8.2, 3.10.2).

판의 기대값은 `__version__`으로 만든다(M4 명세 3.11). 값과 시각은 모두 만든 값이다.
"""

import re
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from coin_report_trader import __version__
from coin_report_trader.core import SettingsView, StorageError
from coin_report_trader.storage import database
from coin_report_trader.storage.backups import (
    copy_before_start,
    has_version_copy,
    version_copy_name,
)
from coin_report_trader.storage.database import migrate, open_database, schema_version
from coin_report_trader.storage.reports import count_rounds_on_day
from coin_report_trader.storage.settings import (
    read_last_app_version,
    read_round_last_due,
    write_last_app_version,
    write_round_last_due,
    write_settings,
)

NOW = datetime(2026, 12, 1, 0, 30, 0, tzinfo=UTC)  # 한국 09:30:00
VERSION_COPY = re.compile(rf"before-v{re.escape(__version__)}-\d{{8}}-\d{{6}}\.db")


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    connection = open_database(tmp_path / "app.db")
    migrate(connection)
    yield connection
    connection.close()


def old_conn(path: Path, version: int) -> sqlite3.Connection:
    """스키마 `version`(1 이상)까지만 만든 옛 DB."""
    connection = open_database(path)
    for statements in (database._SCHEMA_1, database._SCHEMA_2, database._SCHEMA_3)[:version]:
        for statement in statements:
            connection.execute(statement)
    connection.execute("INSERT INTO settings VALUES ('coins', '[\"KRW-AAA\"]')")
    connection.execute(f"PRAGMA user_version={version}")
    connection.commit()
    return connection


def names(folder: Path) -> list[str]:
    return sorted(item.name for item in folder.iterdir()) if folder.is_dir() else []


# --- 설정 키 둘 -----------------------------------------------------------------------------


def test_the_round_last_due_is_none_until_written_and_round_trips(conn: sqlite3.Connection) -> None:
    assert read_round_last_due(conn) is None
    write_round_last_due(conn, datetime(2026, 12, 1, 13, 0, 0, tzinfo=UTC))
    assert read_round_last_due(conn) == datetime(2026, 12, 1, 13, 0, 0, tzinfo=UTC)
    raw = conn.execute("SELECT value FROM settings WHERE key = 'round_last_due_utc'").fetchone()
    assert raw == ("2026-12-01T13:00:00Z",)  # 시각 글의 꼴(M1 명세 3.7)
    write_round_last_due(conn, datetime(2026, 12, 1, 14, 0, 0, tzinfo=UTC))
    assert read_round_last_due(conn) == datetime(2026, 12, 1, 14, 0, 0, tzinfo=UTC)
    assert conn.execute("SELECT count(*) FROM settings").fetchone() == (1,)


def test_the_round_last_due_rejects_a_naive_time_and_a_broken_text(
    conn: sqlite3.Connection,
) -> None:
    with pytest.raises(ValueError, match="시간대"):
        write_round_last_due(conn, datetime(2026, 12, 1, 13, 0, 0))
    assert read_round_last_due(conn) is None
    conn.execute("INSERT INTO settings VALUES ('round_last_due_utc', 'not a time')")
    with pytest.raises(StorageError):
        read_round_last_due(conn)


def test_the_last_app_version_round_trips_and_rejects_an_empty_text(
    conn: sqlite3.Connection,
) -> None:
    assert read_last_app_version(conn) is None
    write_last_app_version(conn, __version__)
    assert read_last_app_version(conn) == __version__
    write_last_app_version(conn, "9.9.9")
    assert read_last_app_version(conn) == "9.9.9"
    with pytest.raises(ValueError, match="비어"):
        write_last_app_version(conn, "")
    assert read_last_app_version(conn) == "9.9.9"


def test_saving_the_settings_keeps_the_two_keys(conn: sqlite3.Connection) -> None:
    write_round_last_due(conn, datetime(2026, 12, 1, 13, 0, 0, tzinfo=UTC))
    write_last_app_version(conn, __version__)
    write_settings(conn, SettingsView(("KRW-AAA",), 7, True))
    assert read_round_last_due(conn) == datetime(2026, 12, 1, 13, 0, 0, tzinfo=UTC)
    assert read_last_app_version(conn) == __version__


def test_a_database_error_on_the_two_keys_is_a_storage_error(conn: sqlite3.Connection) -> None:
    conn.execute("DROP TABLE settings")
    with pytest.raises(StorageError):
        read_round_last_due(conn)
    with pytest.raises(StorageError):
        read_last_app_version(conn)
    with pytest.raises(StorageError):
        write_round_last_due(conn, NOW)
    with pytest.raises(StorageError):
        write_last_app_version(conn, __version__)


# --- 하루 회차 수 ---------------------------------------------------------------------------


def add_round(
    conn: sqlite3.Connection, number: int, started: str, *, mode: str = "paper",
    trigger: str = "bar_close", state: str = "done",
) -> None:  # fmt: skip
    conn.execute(
        'INSERT INTO rounds (mode, number, "trigger", unit, close_utc, next_utc, started_utc,'
        " state) VALUES (?, ?, ?, 'minute60', ?, ?, ?, ?)",
        (mode, number, trigger, started, started, started, state),
    )


def test_the_rounds_of_a_day_are_counted_from_nine_in_the_korean_morning(
    conn: sqlite3.Connection,
) -> None:
    assert count_rounds_on_day(conn, date(2026, 12, 5)) == 0
    # 한국 09:00은 UTC 00:00이다. 12-05의 하루는 UTC 12-05 00:00:00부터 12-05 23:59:59까지다.
    add_round(conn, 1, "2026-12-04T23:59:59Z")
    add_round(conn, 2, "2026-12-05T00:00:00Z")
    add_round(conn, 3, "2026-12-05T12:00:00Z")
    add_round(conn, 4, "2026-12-05T23:59:59Z")
    add_round(conn, 5, "2026-12-06T00:00:00Z")
    assert count_rounds_on_day(conn, date(2026, 12, 4)) == 1
    assert count_rounds_on_day(conn, date(2026, 12, 5)) == 3
    assert count_rounds_on_day(conn, date(2026, 12, 6)) == 1


def test_every_state_trigger_and_mode_counts(conn: sqlite3.Connection) -> None:
    day = "2026-12-05T01:00:00Z"
    add_round(conn, 1, day, state="done")
    add_round(conn, 2, day, state="running")
    add_round(conn, 3, day, state="interrupted")
    add_round(conn, 4, day, state="discarded")
    add_round(conn, 5, day, trigger="missed")
    add_round(conn, 6, day, trigger="manual")
    add_round(conn, 7, day, mode="live")
    assert count_rounds_on_day(conn, date(2026, 12, 5)) == 7


def test_counting_the_rounds_fails_as_a_storage_error(conn: sqlite3.Connection) -> None:
    conn.execute("DROP TABLE rounds")
    with pytest.raises(StorageError):
        count_rounds_on_day(conn, date(2026, 12, 5))


# --- 새 판을 처음 켤 때의 사본 --------------------------------------------------------------


def test_the_version_copy_name_has_the_version_and_the_korean_time() -> None:
    assert version_copy_name(__version__, NOW) == f"before-v{__version__}-20261201-093000.db"
    assert VERSION_COPY.fullmatch(version_copy_name(__version__, NOW))


def test_a_new_database_gets_no_copy(tmp_path: Path) -> None:
    conn = open_database(tmp_path / "app.db")  # user_version 0
    try:
        assert copy_before_start(conn, tmp_path / "backups", NOW, __version__, None) is None
    finally:
        conn.close()
    assert names(tmp_path / "backups") == []


def test_a_new_version_gets_one_version_copy_with_the_database_before_raising(
    tmp_path: Path,
) -> None:
    folder = tmp_path / "backups"
    conn = old_conn(tmp_path / "app.db", 3)
    try:
        copy = copy_before_start(conn, folder, NOW, __version__, None)
    finally:
        conn.close()
    assert copy is not None
    assert VERSION_COPY.fullmatch(copy.name)
    assert names(folder) == [copy.name]  # 스키마 사본은 따로 없다
    saved = open_database(copy)
    try:
        assert schema_version(saved) == 3  # 올리기 전의 DB
        assert saved.execute("SELECT value FROM settings").fetchall() == [('["KRW-AAA"]',)]
    finally:
        saved.close()


@pytest.mark.parametrize("last", [None, "0.0.1", "9.9.9"])
def test_the_version_copy_is_made_when_the_last_version_is_missing_or_differs(
    tmp_path: Path, conn: sqlite3.Connection, last: str | None
) -> None:
    folder = tmp_path / "backups"
    copy = copy_before_start(conn, folder, NOW, __version__, last)
    assert copy is not None
    assert VERSION_COPY.fullmatch(copy.name)
    assert has_version_copy(folder, __version__)


def test_the_same_version_gets_no_version_copy_and_no_schema_copy_when_current(
    tmp_path: Path, conn: sqlite3.Connection
) -> None:
    assert copy_before_start(conn, tmp_path / "backups", NOW, __version__, __version__) is None
    assert names(tmp_path / "backups") == []


def test_the_same_version_with_an_old_schema_gets_the_schema_copy_only(tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    conn = old_conn(tmp_path / "app.db", 2)
    try:
        copy = copy_before_start(conn, folder, NOW, __version__, __version__)
    finally:
        conn.close()
    assert copy is not None
    assert copy.name == f"before-schema-{database.SCHEMA_VERSION}-20261201-093000.db"
    assert names(folder) == [copy.name]


def test_a_copy_of_the_same_version_that_already_exists_is_not_made_again(
    tmp_path: Path, conn: sqlite3.Connection
) -> None:
    folder = tmp_path / "backups"
    first = copy_before_start(conn, folder, NOW, __version__, None)
    later = datetime(2026, 12, 2, 0, 30, 0, tzinfo=UTC)
    assert copy_before_start(conn, folder, later, __version__, None) is None
    assert names(folder) == [first.name]  # 판마다 하나를 넘지 않는다
    other = copy_before_start(conn, folder, later, "9.9.9", __version__)
    assert other is not None
    assert other.name.startswith("before-v9.9.9-")
    assert len(names(folder)) == 2


def test_an_existing_schema_copy_is_neither_deleted_nor_changed(
    tmp_path: Path, conn: sqlite3.Connection
) -> None:
    folder = tmp_path / "backups"
    folder.mkdir()
    old = folder / f"before-schema-{database.SCHEMA_VERSION}-20260101-000000.db"
    old.write_bytes(b"older copy")
    copy_before_start(conn, folder, NOW, __version__, None)
    assert old.read_bytes() == b"older copy"
    assert len(names(folder)) == 2


def test_a_version_text_does_not_match_a_longer_version(tmp_path: Path) -> None:
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / "before-v1.2.30-20261201-093000.db").write_bytes(b"x")
    assert not has_version_copy(folder, "1.2.3")
    assert has_version_copy(folder, "1.2.30")
    assert not has_version_copy(tmp_path / "missing", "1.2.3")


def test_a_copy_that_cannot_be_made_is_a_storage_error(
    tmp_path: Path, conn: sqlite3.Connection
) -> None:
    blocker = tmp_path / "backups"
    blocker.write_bytes(b"a file, not a folder")
    with pytest.raises(StorageError):
        copy_before_start(conn, blocker, NOW, __version__, None)
    assert not blocker.is_dir()
