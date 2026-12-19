"""M4 명세 6절 E15: 새 판을 처음 켜면 `backups\\before-v{판}-….db`가 하나 생기고, 스키마를 올리는
켜기와 겹쳐도 사본은 하나다(REQ-MAINT-006. 3.8.2).

진짜 `run_gui`를 `app_version="0.6.0"`으로 부른다(시험이 새 판을 처음 켜는 길을 보려고 넣는 인자다.
프로그램의 `__version__`은 바꾸지 않는다. 3.11). 판의 기대값은 이 파일의 `NEW_VERSION`과
`PREVIOUS_VERSION`으로 만든다. 바깥은 가짜(시세, 디스코드, 보관소, 시계, 실행기, 시작 앱 등록,
업비트)이고 이벤트 루프는 켜자마자 끝낸다. 거래소, 진짜 `claude`, 레지스트리, 네트워크를 쓰지
않는다. 값은 모두 만든 값이다.
"""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from acceptance.g_support import plant_v040
from fakes.ai import FakeAiRunner
from fakes.autostart import FakeAutostart
from fakes.clock import FakeClock
from fakes.discord import FakeDiscord
from fakes.quote import FakeQuoteSource
from fakes.upbit import FakeUpbitTransport
from fakes.vault import FakeVault
from PySide6.QtCore import QTimer

from coin_report_trader.app import run_gui
from coin_report_trader.app.services import Services
from coin_report_trader.config.paths import resolve_app_paths
from coin_report_trader.storage import database
from coin_report_trader.storage.database import SCHEMA_VERSION, open_database, schema_version
from coin_report_trader.storage.settings import read_last_app_version

NEW_VERSION = "0.6.0"
PREVIOUS_VERSION = "0.5.0"
VERSION_COPY = re.compile(rf"before-v{re.escape(NEW_VERSION)}-\d{{8}}-\d{{6}}\.db")
SCHEMA_COPY = re.compile(rf"before-schema-{SCHEMA_VERSION}-\d{{8}}-\d{{6}}\.db")
OLD_SCHEMA_COPY = "before-schema-4-20260101-000000.db"
"""앞의 켜기가 이미 만든 스키마 사본의 이름(명세 6절: 이미 있던 사본은 그대로다)."""

@pytest.fixture(autouse=True)
def no_registry_writes(winreg_guard: Any) -> Iterator[None]:
    """모든 E 시나리오에서 `winreg`의 쓰기 수는 0이다(명세 6절. 3.11)."""
    yield
    assert winreg_guard.take_attempts() == []



def services() -> Services:
    """바깥은 모두 가짜다."""
    clock = FakeClock()
    return Services(
        quote=FakeQuoteSource(clock=clock),
        webhook=FakeDiscord(),
        vault=FakeVault(),
        clock=clock,
        ai=FakeAiRunner(),
        autostart=FakeAutostart(),
        exchange_transport=FakeUpbitTransport(clock=clock),
    )


def start(app: Any, version: str = NEW_VERSION) -> int:
    """창을 띄웠다가 이벤트 루프를 곧바로 끝낸다."""
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(app.quit)
    timer.start(0)
    try:
        return run_gui([], services=services(), app_version=version)
    finally:
        timer.stop()


def names(root: Path) -> list[str]:
    folder = root / "backups"
    return sorted(item.name for item in folder.iterdir()) if folder.is_dir() else []


def copy_names(root: Path) -> list[str]:
    """`backups`의 판 사본과 스키마 사본(`before-…`)의 이름. 날마다 백업(`app-…db`)은 자료 스레드가
    만들고 쓰는 중에는 `.part` 파일이 보이므로, 사본이 늘지 않는지 볼 때는 세지 않는다."""
    return [name for name in names(root) if name.startswith("before-")]


def stored_version(db: Path) -> str | None:
    conn = open_database(db)
    try:
        return read_last_app_version(conn)
    finally:
        conn.close()


def version_copies(root: Path) -> list[str]:
    return [name for name in names(root) if VERSION_COPY.fullmatch(name)]


def schema_copies(root: Path) -> list[str]:
    return [name for name in names(root) if name.startswith("before-schema-")]


def mark_version(db: Path, version: str) -> None:
    conn = open_database(db)
    try:
        conn.execute("INSERT OR REPLACE INTO settings VALUES ('last_app_version', ?)", (version,))
        conn.commit()
    finally:
        conn.close()


def schema_three_db(root: Path) -> Path:
    """v0.3.x가 저장한 DB: 스키마 3, `last_app_version`이 없다."""
    db = root / "data" / "app.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = open_database(db)
    try:
        for statements in (database._SCHEMA_1, database._SCHEMA_2, database._SCHEMA_3):
            for statement in statements:
                conn.execute(statement)
        conn.execute("INSERT INTO settings VALUES ('coins', '[\"KRW-AAA\"]')")
        conn.execute("PRAGMA user_version=3")
        conn.commit()
    finally:
        conn.close()
    return db


@pytest.mark.scenario("E15")
def test_e15_the_first_start_of_a_new_version_makes_one_copy_and_a_restart_makes_none(
    qapp: Any,
) -> None:
    root = resolve_app_paths().root
    root.mkdir(parents=True, exist_ok=True)
    db = plant_v040(root)  # 스키마 4의 DB
    mark_version(db, PREVIOUS_VERSION)  # (1) 앞 판이 켰던 DB
    assert start(qapp) == 0
    assert len(version_copies(root)) == 1  # `backups\before-v0.6.0-…db`가 하나 생긴다
    assert stored_version(db) == NEW_VERSION  # 그 뒤 `last_app_version`은 "0.6.0"이다
    assert schema_copies(root) == []  # 스키마는 그대로라 스키마 사본은 없다
    first = copy_names(root)
    assert start(qapp) == 0  # 다시 켬
    assert copy_names(root) == first  # 사본이 더 생기지 않는다
    assert stored_version(db) == NEW_VERSION


@pytest.mark.scenario("E15")
def test_e15_the_copy_holds_the_database_as_it_was_before_the_start(qapp: Any) -> None:
    root = resolve_app_paths().root
    root.mkdir(parents=True, exist_ok=True)
    db = plant_v040(root)
    mark_version(db, PREVIOUS_VERSION)
    assert start(qapp) == 0
    (name,) = version_copies(root)
    conn = open_database(root / "backups" / name)
    try:
        assert read_last_app_version(conn) == PREVIOUS_VERSION  # 켜기 전의 모습이다
    finally:
        conn.close()


@pytest.mark.scenario("E15")
def test_e15_a_start_that_raises_the_schema_and_is_a_new_version_makes_only_the_version_copy(
    qapp: Any,
) -> None:
    root = resolve_app_paths().root
    root.mkdir(parents=True, exist_ok=True)
    db = schema_three_db(root)  # (2) `last_app_version` 없음, 스키마 3
    (root / "backups").mkdir(parents=True, exist_ok=True)
    old = root / "backups" / OLD_SCHEMA_COPY  # 이미 있던 스키마 사본
    old.write_bytes(b"before")
    assert start(qapp) == 0
    conn = open_database(db)
    try:
        assert schema_version(conn) == SCHEMA_VERSION  # 스키마가 4로 올라갔다
    finally:
        conn.close()
    assert len(version_copies(root)) == 1  # `before-v0.6.0-…db` 하나만 생기고
    assert schema_copies(root) == [OLD_SCHEMA_COPY]  # 새 `before-schema-4-…db`는 없다
    assert old.read_bytes() == b"before"  # 이미 있던 사본은 그대로다
    assert stored_version(db) == NEW_VERSION
    after = copy_names(root)
    assert start(qapp) == 0  # 다시 켬
    assert copy_names(root) == after  # 사본이 더 늘지 않는다
    assert len(version_copies(root)) == 1
    assert schema_copies(root) == [OLD_SCHEMA_COPY]
    copy = open_database(root / "backups" / version_copies(root)[0])
    try:
        assert schema_version(copy) == 3  # 올리기 전의 모습이다
    finally:
        copy.close()


@pytest.mark.scenario("E15")
def test_e15_a_brand_new_database_makes_no_copy(qapp: Any) -> None:
    root = resolve_app_paths().root
    assert start(qapp) == 0  # `user_version` 0의 새 DB
    assert names(root) == []  # 사본이 없다(`backups` 폴더에 쓴 것이 없다)
    assert stored_version(resolve_app_paths().database_file) == NEW_VERSION
