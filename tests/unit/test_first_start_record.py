"""새 판을 처음 켤 때: 사본 뒤 곧바로 `last_app_version`을 쓰고, 단계마다 로그를 남기고,
네이티브 충돌의 흔적을 남긴다(`app/crash_dump.py`)."""

import sys
from pathlib import Path
from typing import Any

import pytest
from fakes.clock import FakeClock
from fakes.discord import FakeDiscord
from fakes.quote import FakeQuoteSource
from fakes.vault import FakeVault
from PySide6.QtCore import QTimer

from coin_report_trader.app import application, crash_dump, run_gui
from coin_report_trader.app.services import Services
from coin_report_trader.config.paths import resolve_app_paths
from coin_report_trader.storage import database
from coin_report_trader.storage.database import open_database
from coin_report_trader.storage.settings import read_last_app_version


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, request: pytest.FixtureRequest) -> Any:
    data_home = tmp_path / "share"
    data_home.mkdir()
    key = "LOCALAPPDATA" if sys.platform == "win32" else "XDG_DATA_HOME"
    monkeypatch.setenv(key, str(data_home))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    return request.getfixturevalue("qapp")


def seed(last_version: str) -> None:
    paths = resolve_app_paths()
    paths.ensure()
    conn = open_database(paths.database_file)
    try:
        database.migrate(conn)
        conn.execute("INSERT INTO settings VALUES ('last_app_version', ?)", (last_version,))
        conn.commit()
    finally:
        conn.close()


def start(app: Any, version: str) -> int:
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(app.quit)
    timer.start(0)
    sv = Services(
        quote=FakeQuoteSource(), webhook=FakeDiscord(), vault=FakeVault(), clock=FakeClock()
    )
    try:
        return run_gui([], services=sv, app_version=version)
    finally:
        timer.stop()


def test_the_version_is_written_right_after_the_copy_and_before_the_schema_step(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed("0.0.1")
    order: list[str] = []
    real_copy, real_write, real_migrate = (
        application.copy_before_start,
        application.write_last_app_version,
        application.migrate,
    )

    def copy(*args: Any) -> Any:
        order.append("copy")
        return real_copy(*args)

    def write(conn: Any, version: str) -> None:
        order.append("write")
        real_write(conn, version)

    def migrate(conn: Any) -> int:
        order.append("migrate")
        return real_migrate(conn)

    monkeypatch.setattr(application, "copy_before_start", copy)
    monkeypatch.setattr(application, "write_last_app_version", write)
    monkeypatch.setattr(application, "migrate", migrate)
    assert start(env, "9.9.9") == 0
    assert order == ["copy", "write", "migrate"]


def test_a_stop_after_the_copy_does_not_make_a_second_copy_or_repeat_the_first_start(
    env: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed("0.0.1")

    def stop_here(conn: Any) -> int:
        raise RuntimeError("스키마 단계에서 멈춤")

    with monkeypatch.context() as patch:
        patch.setattr(application, "migrate", stop_here)
        with pytest.raises(RuntimeError):
            start(env, "9.9.9")
    paths = resolve_app_paths()
    conn = open_database(paths.database_file)
    try:
        assert read_last_app_version(conn) == "9.9.9"  # 사본 뒤 곧바로 기록되었다
    finally:
        conn.close()
    assert start(env, "9.9.9") == 0
    copies = [p.name for p in (paths.root / "backups").iterdir() if p.name.startswith("before-v")]
    assert len(copies) == 1  # 한 판에 한 번


def test_each_step_of_the_first_start_leaves_a_log_line(env: Any) -> None:
    seed("0.0.1")
    assert start(env, "9.9.9") == 0
    log = resolve_app_paths().log_file.read_text(encoding="utf-8")
    steps = (
        "판 비교: 마지막으로 켠 판 0.0.1, 지금 판 9.9.9",
        "올리기 전의 사본을 만들었습니다: before-v9.9.9-",
        "마지막으로 켠 판을 9.9.9로 썼습니다",
        "스키마 번호를 확인했습니다",
        "창을 만듭니다",
        "창을 만들었습니다",
        "자료 스레드를 시작합니다",
    )
    positions = [log.index(step) for step in steps]
    assert positions == sorted(positions)


def test_a_new_data_folder_writes_the_version_after_the_schema_exists(env: Any) -> None:
    assert start(env, "9.9.9") == 0
    conn = open_database(resolve_app_paths().database_file)
    try:
        assert read_last_app_version(conn) == "9.9.9"
    finally:
        conn.close()


class FakeFaulthandler:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.enabled = False

    def is_enabled(self) -> bool:
        return self.enabled

    def enable(self, file: Any, all_threads: bool) -> None:
        self.calls.append("enable")
        self.enabled = True

    def disable(self) -> None:
        self.calls.append("disable")
        self.enabled = False


def test_the_crash_file_is_removed_when_empty_and_kept_when_it_has_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    fake = FakeFaulthandler()
    monkeypatch.setattr(crash_dump, "faulthandler", fake)
    dump = crash_dump.CrashDump()
    dump.start(tmp_path)
    assert (tmp_path / crash_dump.FILE_NAME).exists()
    dump.stop()
    assert not (tmp_path / crash_dump.FILE_NAME).exists()
    assert fake.calls == ["enable", "disable"]
    (tmp_path / crash_dump.FILE_NAME).write_text("Windows fatal exception\n", encoding="utf-8")
    again = crash_dump.CrashDump()
    with caplog.at_level("WARNING"):
        again.start(tmp_path)
    assert "네이티브 충돌" in caplog.text  # 앞 실행의 흔적을 알린다
    again.stop()
    assert (tmp_path / crash_dump.FILE_NAME).read_text(encoding="utf-8").startswith("Windows")
