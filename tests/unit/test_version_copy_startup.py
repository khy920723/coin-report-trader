"""새 판을 처음 켤 때의 DB 사본(M4 명세 3.8.2. `app/application.py`의 켜는 순서 1).

판의 기대값은 `__version__`으로 만들고, 다른 판은 `run_gui`의 `app_version` 인자로 넣는다(3.11).
"""

import json
import re
import sys
from pathlib import Path
from typing import Any

import pytest
from fakes.clock import FakeClock
from fakes.discord import FakeDiscord
from fakes.quote import FakeQuoteSource
from fakes.vault import FakeVault
from PySide6.QtCore import QTimer

from coin_report_trader import __version__
from coin_report_trader.app import application, run_gui
from coin_report_trader.app.services import Services
from coin_report_trader.config.paths import resolve_app_paths
from coin_report_trader.core import StorageError
from coin_report_trader.storage import database
from coin_report_trader.storage.database import open_database, schema_version
from coin_report_trader.storage.settings import read_last_app_version

SCHEMA_COPY = re.compile(rf"before-schema-{database.SCHEMA_VERSION}-\d{{8}}-\d{{6}}\.db")


def version_copy(version: str) -> "re.Pattern[str]":
    return re.compile(rf"before-v{re.escape(version)}-\d{{8}}-\d{{6}}\.db")


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, request: pytest.FixtureRequest) -> Any:
    data_home = tmp_path / "share"
    data_home.mkdir()
    key = "LOCALAPPDATA" if sys.platform == "win32" else "XDG_DATA_HOME"
    monkeypatch.setenv(key, str(data_home))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    return request.getfixturevalue("qapp")


def services() -> Services:
    return Services(
        quote=FakeQuoteSource(), webhook=FakeDiscord(), vault=FakeVault(), clock=FakeClock()
    )


def seed(version: int, last_version: str | None = None) -> Path:
    """스키마 `version`까지 만든 DB(`version`은 0~4. 0이면 파일만 있다)."""
    paths = resolve_app_paths()
    paths.ensure()
    conn = open_database(paths.database_file)
    try:
        if version >= 1:
            steps = (database._SCHEMA_1, database._SCHEMA_2, database._SCHEMA_3, database._SCHEMA_4)
            for statements in steps[:version]:
                for statement in statements:
                    conn.execute(statement)
            conn.execute("INSERT INTO settings VALUES ('coins', '[\"KRW-AAA\"]')")
            if last_version is not None:
                conn.execute("INSERT INTO settings VALUES ('last_app_version', ?)", (last_version,))
            conn.execute(f"PRAGMA user_version={version}")
        conn.commit()
    finally:
        conn.close()
    return paths.root


def start(app: Any, **kwargs: Any) -> int:
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(app.quit)
    timer.start(0)
    try:
        return run_gui([], services=services(), **kwargs)
    finally:
        timer.stop()


def names(root: Path) -> list[str]:
    folder = root / "backups"
    return sorted(item.name for item in folder.iterdir()) if folder.is_dir() else []


def stored_version() -> str | None:
    conn = open_database(resolve_app_paths().database_file)
    try:
        return read_last_app_version(conn)
    finally:
        conn.close()


def test_the_first_start_of_a_new_version_makes_one_copy_and_writes_the_version(env: Any) -> None:
    root = seed(database.SCHEMA_VERSION)  # `last_app_version`이 없는 지금 스키마의 DB
    assert start(env) == 0
    (name,) = names(root)
    assert version_copy(__version__).fullmatch(name)
    assert stored_version() == __version__
    copy = open_database(root / "backups" / name)
    try:
        assert schema_version(copy) == database.SCHEMA_VERSION
        assert read_last_app_version(copy) is None  # 올리기 전의 DB다
    finally:
        copy.close()
    assert start(env) == 0  # 같은 판을 다시 켜면 사본이 늘지 않는다
    assert names(root) == [name]


def test_another_version_makes_its_own_copy_and_a_lower_one_too(env: Any) -> None:
    root = seed(database.SCHEMA_VERSION, last_version=__version__)
    assert start(env) == 0
    assert names(root) == []  # 같은 판이고 스키마도 지금 것이다
    assert start(env, app_version="9.9.9") == 0
    assert start(env, app_version="9.9.10") == 0
    assert start(env, app_version="9.9.8") == 0  # 판이 낮아진 것(되돌림)도 사본을 남긴다
    assert len(names(root)) == 3
    for version in ("9.9.9", "9.9.10", "9.9.8"):
        assert sum(1 for n in names(root) if version_copy(version).fullmatch(n)) == 1
    assert stored_version() == "9.9.8"


def test_a_new_database_gets_no_copy_but_the_version_is_written(env: Any) -> None:
    root = seed(0)
    assert start(env) == 0
    assert names(root) == []
    assert stored_version() == __version__


def test_an_old_schema_and_a_new_version_make_only_the_version_copy(env: Any) -> None:
    root = seed(3)  # 스키마 3에서 바로 올린다
    assert start(env) == 0
    (name,) = names(root)
    assert version_copy(__version__).fullmatch(name)  # 스키마 사본은 따로 없다
    assert not any(SCHEMA_COPY.fullmatch(n) for n in names(root))
    copy = open_database(root / "backups" / name)
    try:
        assert schema_version(copy) == 3  # 올리기 전의 DB를 담는다
    finally:
        copy.close()
    conn = open_database(resolve_app_paths().database_file)
    try:
        assert schema_version(conn) == database.SCHEMA_VERSION
    finally:
        conn.close()


def test_an_old_schema_of_the_same_version_makes_the_schema_copy_only(env: Any) -> None:
    root = seed(3, last_version=__version__)
    assert start(env) == 0
    (name,) = names(root)
    assert SCHEMA_COPY.fullmatch(name)


def test_an_existing_schema_copy_is_kept_when_the_version_copy_is_made(env: Any) -> None:
    root = seed(database.SCHEMA_VERSION)
    folder = root / "backups"
    folder.mkdir()
    older = folder / f"before-schema-{database.SCHEMA_VERSION}-20260101-000000.db"
    older.write_bytes(b"older copy")
    assert start(env) == 0
    assert older.read_bytes() == b"older copy"
    assert len(names(root)) == 2


def test_a_newer_database_is_refused_without_a_copy(env: Any) -> None:
    root = seed(database.SCHEMA_VERSION)
    conn = open_database(resolve_app_paths().database_file)
    try:
        conn.execute(f"PRAGMA user_version={database.SCHEMA_VERSION + 1}")
        conn.commit()
    finally:
        conn.close()
    with pytest.raises(StorageError, match="높습니다"):
        run_gui([], services=services())
    assert names(root) == []
    assert stored_version() is None


def test_a_version_copy_that_cannot_be_made_stops_before_raising(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = seed(3)

    def broken(*args: Any, **kwargs: Any) -> None:
        raise StorageError("DB 백업에 실패했습니다: OSError")

    monkeypatch.setattr(application, "copy_before_start", broken)
    with pytest.raises(StorageError, match="DB 백업"):
        run_gui([], services=services())
    assert names(root) == []
    conn = open_database(resolve_app_paths().database_file)
    try:
        assert schema_version(conn) == 3  # 올리지 않았다
        assert read_last_app_version(conn) is None
    finally:
        conn.close()
    lines = [
        json.loads(line)
        for line in (root / "logs" / "startup-errors.jsonl").read_text("utf-8").splitlines()
    ]
    assert [(x["code"], x["stage"], x["error_name"]) for x in lines] == [
        ("A-29", "켜기", "DB 오류")
    ]


def test_a_folder_that_cannot_be_written_stops_the_real_copy_too(env: Any) -> None:
    root = seed(3)
    (root / "backups").write_bytes(b"a file where the folder should be")
    with pytest.raises(StorageError):
        run_gui([], services=services())
    conn = open_database(resolve_app_paths().database_file)
    try:
        assert schema_version(conn) == 3
    finally:
        conn.close()


def test_a_version_that_cannot_be_written_still_starts_with_one_copy_per_version(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = seed(database.SCHEMA_VERSION)

    def broken(*args: Any, **kwargs: Any) -> None:
        raise StorageError("설정 저장에 실패했습니다: OperationalError")

    monkeypatch.setattr(application, "write_last_app_version", broken)
    assert start(env) == 0  # 알림과 오류 멈춤 없이 그대로 켠다
    assert start(env) == 0  # 다음에도 "새 판을 처음 켬"이지만 같은 판의 사본이 있다
    (name,) = names(root)
    assert version_copy(__version__).fullmatch(name)
    assert stored_version() is None
    log = (root / "logs" / "app.log").read_text("utf-8")
    assert "마지막으로 켠 판을 쓰지 못했습니다" in log
    assert not (root / "logs" / "startup-errors.jsonl").exists()


def test_the_copy_names_are_the_ones_the_rollback_steps_point_at(env: Any) -> None:
    root = seed(3)
    assert start(env, app_version="0.5.0") == 0
    (name,) = names(root)
    assert re.fullmatch(r"before-v0\.5\.0-\d{8}-\d{6}\.db", name)  # 3.8.3: `before-v0.5.0-…`
    assert SCHEMA_COPY.fullmatch("before-schema-4-20260101-000000.db")  # 3.8.3: `before-schema-4-…`


def test_the_version_argument_defaults_to_the_package_version(env: Any) -> None:
    import inspect

    assert inspect.signature(run_gui).parameters["app_version"].default is None
    root = seed(database.SCHEMA_VERSION)
    assert start(env) == 0
    assert any(version_copy(__version__).fullmatch(n) for n in names(root))
