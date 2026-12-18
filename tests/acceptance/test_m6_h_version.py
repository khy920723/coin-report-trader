"""M6 명세 6절 H8: 새 판(1.0.0)을 처음 켜면 `backups\before-v1.0.0-….db`가 하나 생기고, 한 번 더
켜도 늘지 않는다(E15의 6단계판). 상태 줄은 "판 v{판} · …"이다.

진짜 `run_gui`를 `app_version="1.0.0"`으로 부른다(시험이 새 판을 처음 켜는 길을 보려고 넣는 인자다.
프로그램의 `__version__`은 바꾸지 않는다. M4 명세 3.11). 판의 기대값은 이 파일의 `NEW_VERSION`과
`PREVIOUS_VERSION`으로 만들고, 상태 줄의 판은 `__version__`으로 만든다(판을 올리는 번호가 그 글을
1.0.0으로 바꾼다). 바깥은 가짜(시세, 디스코드, 보관소, 시계, 실행기, 시작 앱 등록, 업비트)이고
이벤트 루프는 켜자마자 끝낸다. 거래소, 진짜 `claude`, 레지스트리, 네트워크를 쓰지 않는다. 값은
모두 만든 값이다.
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
from PySide6.QtWidgets import QLabel

from coin_report_trader import __version__, ui
from coin_report_trader.app import run_gui
from coin_report_trader.app.services import Services
from coin_report_trader.config.paths import resolve_app_paths
from coin_report_trader.storage.database import open_database
from coin_report_trader.storage.settings import read_last_app_version

NEW_VERSION = "1.0.0"
PREVIOUS_VERSION = "0.6.0"
VERSION_COPY = re.compile(rf"before-v{re.escape(NEW_VERSION)}-\d{{8}}-\d{{6}}\.db")


@pytest.fixture(autouse=True)
def no_registry_writes(winreg_guard: Any) -> Iterator[None]:
    """모든 H 시나리오에서 `winreg`의 쓰기 수는 0이다."""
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


def start(app: Any, monkeypatch: pytest.MonkeyPatch, seen: list[str] | None = None) -> int:
    """창을 띄웠다가 이벤트 루프를 곧바로 끝낸다. `seen`이 있으면 그 사이의 상태 줄을 적는다."""
    real_create = ui.create_main_window
    holder: list[Any] = []

    def create(context: Any) -> Any:
        window = real_create(context)
        holder.append(window)
        return window

    def finish() -> None:
        if seen is not None and holder:
            label = holder[0].findChild(QLabel, "statusLine")
            assert label is not None
            seen.append(label.text())
        app.quit()

    monkeypatch.setattr(ui, "create_main_window", create)
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(finish)
    timer.start(0)
    try:
        return run_gui([], services=services(), app_version=NEW_VERSION)
    finally:
        timer.stop()
        monkeypatch.setattr(ui, "create_main_window", real_create)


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


def mark_version(db: Path, version: str) -> None:
    conn = open_database(db)
    try:
        conn.execute("INSERT OR REPLACE INTO settings VALUES ('last_app_version', ?)", (version,))
        conn.commit()
    finally:
        conn.close()


@pytest.mark.scenario("H8")
def test_h8_the_first_start_of_1_0_0_makes_one_copy_and_a_restart_makes_none(
    qapp: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = resolve_app_paths().root
    root.mkdir(parents=True, exist_ok=True)
    db = plant_v040(root)  # 스키마 4의 DB
    mark_version(db, PREVIOUS_VERSION)  # `last_app_version` "0.6.0"
    lines: list[str] = []
    assert start(qapp, monkeypatch, lines) == 0
    copies = [name for name in names(root) if VERSION_COPY.fullmatch(name)]
    assert len(copies) == 1  # `backups\before-v1.0.0-…db`가 하나 생긴다
    assert stored_version(db) == NEW_VERSION  # 그 뒤 `last_app_version`은 "1.0.0"이다
    first = copy_names(root)
    assert start(qapp, monkeypatch) == 0  # 한 번 더 켬
    assert copy_names(root) == first  # 사본이 늘지 않는다
    assert stored_version(db) == NEW_VERSION
    (line,) = lines
    assert line.startswith(f"판 v{__version__} · ")  # 상태 줄의 판


@pytest.mark.scenario("H8")
def test_h8_the_copy_holds_the_database_as_it_was_before_the_start(
    qapp: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = resolve_app_paths().root
    root.mkdir(parents=True, exist_ok=True)
    db = plant_v040(root)
    mark_version(db, PREVIOUS_VERSION)
    assert start(qapp, monkeypatch) == 0
    (name,) = [item for item in names(root) if VERSION_COPY.fullmatch(item)]
    conn = open_database(root / "backups" / name)
    try:
        assert read_last_app_version(conn) == PREVIOUS_VERSION  # 켜기 전의 모습이다
    finally:
        conn.close()
