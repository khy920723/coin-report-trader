"""처음 설정 명세 6절 G18: 새 판을 처음 켜면 DB 사본(`before-v{판}-….db`)이 하나 생긴다(3.13).

진짜 `run_gui`를 `app_version="0.5.0"`으로 부른다(M4 명세 3.8.2. 시험이 새 판을 처음 켜는 길을
보려고 넣는 인자다. 프로그램의 `__version__`은 바꾸지 않는다). 바깥은 가짜(시세, 디스코드, 보관소,
시계, 실행기, 시작 앱 등록, 업비트)이고 이벤트 루프는 켜자마자 끝낸다. 거래소, 진짜 `claude`, 진짜
`keyring`, 네트워크를 쓰지 않는다. 판의 글과 DB의 값은 모두 만든 값이다.
"""

import re
from pathlib import Path
from typing import Any

import pytest
from acceptance.g_support import V040, plant_v040, sqlite_rows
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
from coin_report_trader.storage.database import open_database, schema_version
from coin_report_trader.storage.settings import FIRST_SETUP_LEVEL_STAGE3, read_last_app_version

NEW_VERSION = "0.5.0"
VERSION_COPY = re.compile(r"before-v0\.5\.0-\d{8}-\d{6}\.db")
"""명세 6절의 `backups\\before-v0.5.0-…db`."""


def services() -> Services:
    """바깥은 모두 가짜다(진짜 `claude`, 진짜 보관소, 레지스트리, 거래소를 부르지 않는다)."""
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


def stored_version(db: Path) -> str | None:
    conn = open_database(db)
    try:
        return read_last_app_version(conn)
    finally:
        conn.close()


@pytest.fixture
def old_install(qapp: Any) -> tuple[Any, Path, Path]:
    """v0.4.0이 저장한 DB(스키마 4, `last_app_version` 없음)가 있는 자료 폴더. `(앱, 폴더, DB)`."""
    root = resolve_app_paths().root
    root.mkdir(parents=True, exist_ok=True)
    db = plant_v040(root)
    assert resolve_app_paths().database_file == db  # 프로그램이 여는 DB가 심은 DB다
    assert stored_version(db) is None
    conn = open_database(db)
    try:
        assert schema_version(conn) == database.SCHEMA_VERSION == 4
    finally:
        conn.close()
    return qapp, root, db


@pytest.mark.scenario("G18")
def test_g18_the_first_start_of_the_new_version_makes_one_version_copy(
    old_install: tuple[Any, Path, Path],
) -> None:
    app, root, db = old_install
    assert start(app) == 0
    copies = [name for name in names(root) if VERSION_COPY.fullmatch(name)]
    assert len(copies) == 1  # `backups\before-v0.5.0-…db`가 하나 생긴다
    assert stored_version(db) == NEW_VERSION  # `last_app_version`이 "0.5.0"이다
    assert not any(name.startswith("before-schema-") for name in names(root))  # 스키마 사본은 없다


@pytest.mark.scenario("G18")
def test_g18_the_copy_holds_the_database_as_it_was_before_the_start(
    old_install: tuple[Any, Path, Path],
) -> None:
    app, root, _ = old_install
    assert start(app) == 0
    (name,) = [n for n in names(root) if VERSION_COPY.fullmatch(n)]
    copy = root / "backups" / name
    conn = open_database(copy)
    try:
        assert schema_version(conn) == 4
        assert read_last_app_version(conn) is None  # 올리기 전의 DB다
    finally:
        conn.close()
    rows = dict(sqlite_rows(copy, "SELECT key, value FROM settings"))
    assert rows["budget"] == V040["budget"]  # 옛 설정이 그대로 들어 있다
    assert rows["coins"] == V040["coins"]
    assert rows["first_setup_level"] == FIRST_SETUP_LEVEL_STAGE3
    assert not any(key.startswith("coin_first_ratio:") for key in rows)  # 옮기기 전이다


@pytest.mark.scenario("G18")
def test_g18_starting_the_same_version_again_makes_no_new_copy(
    old_install: tuple[Any, Path, Path],
) -> None:
    app, root, db = old_install
    assert start(app) == 0
    before = names(root)
    assert start(app) == 0
    assert [n for n in names(root) if n.startswith("before-")] == [
        n for n in before if n.startswith("before-")
    ]
    assert sum(1 for n in names(root) if VERSION_COPY.fullmatch(n)) == 1
    assert stored_version(db) == NEW_VERSION
