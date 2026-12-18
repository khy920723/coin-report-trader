"""판을 올려도 이전 판의 설정과 자료가 그대로 이어진다(요구: 판 올리기 때 설정 유지).

출시한 판마다 그 판이 만든 모양의 DB(`fakes/release_dbs.py`)를 자료 폴더에 두고, 진짜 `run_gui`를
지금 판으로 켠 뒤(판 비교, `before-v` 사본, 스키마 올리기) 아래를 본다. 바깥은 가짜이고 거래소, 진짜
`claude`, 레지스트리, 네트워크를 쓰지 않는다. 값은 모두 만든 값이다.

- `settings`의 옛 키 값은 모두 그대로다. 달라도 되는 키는 `CHANGES_BY_DESIGN`에 그 까닭(명세 절)과
  함께 적은 것뿐이고, 새 판이 더하는 키는 더해져도 된다.
- 모의 계좌, 보유, 주문, 체결, 라운드, 보고서, 멈춤, 설정 바뀜의 줄 수가 같다.
- `logs` 폴더의 옛 파일이 남는다.
- 처음 설정 화면으로 돌아가지 않는다(`first_setup_level` 유지, `first_setup_done` 참).

판 올리기 규칙: 판 올리기 PR은 직전 판의 DB 모양을 `fakes/release_dbs.py`에 더한다. 마지막
시험이 그것을 본다.
"""

import re
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes.ai import FakeAiRunner
from fakes.autostart import FakeAutostart
from fakes.clock import FakeClock
from fakes.discord import FakeDiscord
from fakes.quote import FakeQuoteSource
from fakes.release_dbs import AAA, BBB, RELEASES, SHAPES, build
from fakes.upbit import FakeUpbitTransport
from fakes.vault import FakeVault
from PySide6.QtCore import QTimer

from coin_report_trader import __version__
from coin_report_trader.app import run_gui
from coin_report_trader.app.services import Services
from coin_report_trader.config.paths import resolve_app_paths
from coin_report_trader.storage.database import SCHEMA_VERSION, open_database, schema_version
from coin_report_trader.storage.settings import read_last_app_version, read_settings

CHANGES_BY_DESIGN: dict[str, str] = {
    "last_app_version": "켠 판을 적는 키다(M4 명세 3.8.2). 켜면 지금 판이 된다",
    "round_last_due_utc": "라운드를 돌리면 마지막 기준 시각이 앞으로 간다(M3 명세)",
    "first_setup_level": "단계는 올라가기만 한다(아래 `test_the_first_setup_...`가 따로 본다)",
}
"""달라져도 되는 키와 그 까닭. 여기에 없는 키가 달라지면 시험이 실패한다."""

COUNTED = (
    "paper_accounts",
    "paper_holdings",
    "orders",
    "fills",
    "rounds",
    "reports",
    "report_rows",
    "pauses",
    "setting_events",
)
OLD_LOG = "old-run.log"
VERSION_COPY = re.compile(r"before-v[\d.]+-\d{8}-\d{6}\.db")


@pytest.fixture(autouse=True)
def no_registry_writes(winreg_guard: Any) -> Iterator[None]:
    """`winreg`의 쓰기 수는 0이다."""
    yield
    assert winreg_guard.take_attempts() == []


def services() -> Services:
    clock = FakeClock()
    quote = FakeQuoteSource(clock=clock)
    quote.set_prices(dict.fromkeys((AAA, BBB), Decimal(1000)))
    return Services(
        quote=quote,
        webhook=FakeDiscord(),
        vault=FakeVault(),
        clock=clock,
        ai=FakeAiRunner(),
        autostart=FakeAutostart(),
        exchange_transport=FakeUpbitTransport(clock=clock),
    )


def start(app: Any) -> int:
    timer = QTimer()
    timer.setSingleShot(True)
    timer.timeout.connect(app.quit)
    timer.start(0)
    try:
        return run_gui([], services=services())
    finally:
        timer.stop()


def tables(conn: Any) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {name for (name,) in rows}


def counts(db: Path) -> dict[str, int]:
    conn = open_database(db)
    try:
        return {
            name: int(conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
            for name in COUNTED
            if name in tables(conn)
        }
    finally:
        conn.close()


def settings_rows(db: Path) -> dict[str, str]:
    conn = open_database(db)
    try:
        return dict(conn.execute("SELECT key, value FROM settings").fetchall())
    finally:
        conn.close()


@pytest.fixture(params=sorted(RELEASES, key=lambda text: tuple(map(int, text.split(".")))))
def old_install(request: pytest.FixtureRequest, qapp: Any) -> tuple[Any, str, Path, Path]:
    """판 하나가 만든 DB와 옛 로그 파일을 둔 자료 폴더."""
    version = str(request.param)
    root = resolve_app_paths().root
    db = root / "data" / "app.db"
    build(db, version)
    logs = root / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / OLD_LOG).write_text("만든 줄\n", encoding="utf-8")
    return qapp, version, root, db


def test_every_old_setting_survives_the_start_of_this_version(
    old_install: tuple[Any, str, Path, Path],
) -> None:
    app, version, _, db = old_install
    before = settings_rows(db)
    assert start(app) == 0
    after = settings_rows(db)
    changed = {
        key: (before[key], after.get(key))
        for key in before
        if after.get(key) != before[key] and key not in CHANGES_BY_DESIGN
    }
    assert changed == {}, f"판 {version}의 설정 값이 바뀌었거나 사라졌습니다"


def test_the_rows_of_the_old_data_stay(old_install: tuple[Any, str, Path, Path]) -> None:
    app, _, _, db = old_install
    before = counts(db)
    assert start(app) == 0
    after = counts(db)
    assert {name: after[name] for name in before} == before  # 새로 생긴 표는 비어 있어도 된다


def test_the_old_log_file_is_not_deleted(old_install: tuple[Any, str, Path, Path]) -> None:
    app, _, root, _ = old_install
    assert start(app) == 0
    assert (root / "logs" / OLD_LOG).read_text(encoding="utf-8") == "만든 줄\n"


def test_the_first_setup_is_not_asked_again(old_install: tuple[Any, str, Path, Path]) -> None:
    """`first_setup_level`은 내려가지 않는다. 3 이상이면 처음 설정을 마친 채로 있고, 단계 3의
    설정이 코인마다 값으로 옮겨지면 "4"가 된다(M5 명세 3.9의 옮기기). "1"과 "2"는 예전 기록이라
    그 값 그대로이고, 처음 설정 화면을 다시 보이는 것은 M3 명세 3.11.3의 규칙이다."""
    app, _, _, db = old_install
    level = settings_rows(db)["first_setup_level"]
    assert start(app) == 0
    conn = open_database(db)
    try:
        assert int(settings_rows(db)["first_setup_level"]) >= int(level)
        if int(level) >= 3:
            assert read_settings(conn).first_setup_done
        else:
            assert settings_rows(db)["first_setup_level"] == level  # 예전 기록은 그대로
        assert schema_version(conn) == SCHEMA_VERSION
        assert read_last_app_version(conn) == __version__
    finally:
        conn.close()


def test_the_database_before_the_start_is_kept_in_a_copy(
    old_install: tuple[Any, str, Path, Path],
) -> None:
    app, _, root, db = old_install
    before = settings_rows(db)
    assert start(app) == 0
    (copy,) = [p for p in (root / "backups").iterdir() if VERSION_COPY.fullmatch(p.name)]
    assert settings_rows(copy) == before  # 옛 값 그대로 사본에 있다


def test_the_previous_release_has_a_database_shape_here() -> None:
    """판 올리기 PR은 직전 판의 DB 모양을 `fakes/release_dbs.py`에 더한다. 지금 판이 patch가 0이
    아니면 바로 앞 patch가, 0이면 앞 minor(minor가 0이면 앞 major)의 어느 판이 있어야 한다."""
    major, minor, patch = (int(part) for part in __version__.split("."))
    known = {tuple(int(part) for part in text.split(".")) for text in RELEASES}
    if patch > 0:
        assert (major, minor, patch - 1) in known, f"{major}.{minor}.{patch - 1}의 DB 모양이 없다"
    elif minor > 0:
        assert any(m == major and n == minor - 1 for m, n, _ in known), "앞 minor의 DB 모양이 없다"
    elif major > 0:
        assert any(m == major - 1 for m, _, _ in known), "앞 major의 DB 모양이 없다"
    assert set(RELEASES.values()) <= set(SHAPES)
