"""메뉴 나누기 명세 6절 J9: 1.0.x의 스키마 4 DB를 판 1.1.0으로 처음 켠다.

진짜 `run_gui`를 `app_version="1.1.0"`으로 부른다(시험이 새 판을 처음 켜는 길을 보려고 넣는 인자다.
프로그램의 `__version__`은 바꾸지 않는다. M4 명세 3.11. 판 올리기 번호가 `__version__`을 1.1.0으로
바꾸기 전에도 이 시험이 도는 까닭이다). 바깥은 가짜(시세, 디스코드, 보관소, 시계, 실행기, 시작 앱
등록, 업비트)이고 이벤트 루프는 새 화면에 값이 보이면 끝낸다. 거래소, 진짜 `claude`, 레지스트리,
네트워크를 쓰지 않는다. 값은 모두 만든 값이다.
"""

import re
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.g_support import AAA, BBB, plant_v040
from fakes.ai import FakeAiRunner
from fakes.autostart import FakeAutostart
from fakes.clock import FakeClock
from fakes.discord import FakeDiscord
from fakes.live_rig import KEYS
from fakes.quote import FakeQuoteSource
from fakes.upbit import FakeUpbitTransport
from fakes.vault import FakeVault
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit

from coin_report_trader import ui
from coin_report_trader.app import run_gui
from coin_report_trader.app.services import Services
from coin_report_trader.config.paths import resolve_app_paths
from coin_report_trader.storage.database import open_database
from coin_report_trader.storage.settings import read_last_app_version

NEW_VERSION = "1.1.0"
PREVIOUS_VERSION = "1.0.1"
VERSION_COPY = re.compile(rf"before-v{re.escape(NEW_VERSION)}-\d{{8}}-\d{{6}}\.db")
SCHEMA = 4
LIVE_VALUES = {
    "live_budget": "100000",
    f"live_coin_ratio:{AAA}": "50",
    f"live_coin_ratio:{BBB}": "50",
    "live_daily_loss_limit": "3000",
    "live_rounds_n": "100",
    "upbit_key_created": "2025-12-01",
}
"""1.0.x가 저장한 실거래 값(예산, 코인별 투자 비율, 하루 손실 한도, N, 키를 만든 날)."""


@pytest.fixture(autouse=True)
def no_registry_writes(winreg_guard: Any) -> Iterator[None]:
    """`winreg`의 쓰기 수는 0이다."""
    yield
    assert winreg_guard.take_attempts() == []


def services() -> Services:
    """바깥은 모두 가짜다. 보관소에는 만든 키가 있다."""
    clock = FakeClock()
    quote = FakeQuoteSource(clock=clock)
    quote.set_prices(dict.fromkeys((AAA, BBB), Decimal(1000)))  # 만든 현재가(없으면 일이 실패한다)
    return Services(
        quote=quote,
        webhook=FakeDiscord(),
        vault=FakeVault(KEYS),
        clock=clock,
        ai=FakeAiRunner(),
        autostart=FakeAutostart(),
        exchange_transport=FakeUpbitTransport(clock=clock),
    )


def seen_on_screens(window: Any) -> dict[str, Any]:
    """새 두 화면과 설정 화면에서 읽은 값."""
    budget = window.findChild(QLineEdit, "liveSetBudget")
    ratio = window.findChild(QLineEdit, f"liveSetCoinRatio_{AAA}")
    daily = window.findChild(QLineEdit, "liveSetDailyLoss")
    combo = window.findChild(QComboBox, "paperRoundsN")
    state = window.findChild(QLabel, "liveUpbitKeyState")
    created = window.findChild(QLabel, "liveUpbitKeyCreated")
    assert None not in (budget, ratio, daily, combo, state, created)
    return {
        "budget": budget.text(),
        "ratio": ratio.text(),
        "daily": daily.text(),
        "n": combo.currentData(),
        "key": state.text(),
        "created": created.text(),
    }


def start(app: Any, monkeypatch: pytest.MonkeyPatch, seen: list[dict[str, Any]]) -> int:
    """창을 띄우고 새 화면에 저장된 값이 보일 때까지 기다렸다가 이벤트 루프를 끝낸다."""
    real_create = ui.create_main_window
    holder: list[Any] = []

    def create(context: Any) -> Any:
        window = real_create(context)
        holder.append(window)
        return window

    ticks = {"n": 0}

    def poll() -> None:
        ticks["n"] += 1
        window = holder[0] if holder else None
        ready = False
        if window is not None:
            # 설정, 센 수와 N, 키의 상태가 모두 자료 스레드에서 와서 화면에 들어간 때
            budget = window.findChild(QLineEdit, "liveSetBudget")
            combo = window.findChild(QComboBox, "paperRoundsN")
            state = window.findChild(QLabel, "liveUpbitKeyState")
            ready = (
                budget is not None
                and budget.text() != ""
                and combo is not None
                and combo.currentData() == int(LIVE_VALUES["live_rounds_n"])
                and state is not None
                and state.text() == "넣음"
            )
        if ready or ticks["n"] > 1200:
            if window is not None:
                seen.append(seen_on_screens(window))
            app.quit()

    monkeypatch.setattr(ui, "create_main_window", create)
    timer = QTimer()
    timer.setInterval(25)
    timer.timeout.connect(poll)
    timer.start()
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


def read_db(db: Path) -> tuple[str | None, int]:
    """(`last_app_version`, 스키마 버전)."""
    conn = open_database(db)
    try:
        return read_last_app_version(conn), int(conn.execute("PRAGMA user_version").fetchone()[0])
    finally:
        conn.close()


def plant(root: Path) -> Path:
    """1.0.1이 저장한 스키마 4의 DB: 처음 설정을 마쳤고 실거래 값과 N, 키를 만든 날이 있다."""
    db = plant_v040(root)
    conn = open_database(db)
    try:
        values = {**LIVE_VALUES, "last_app_version": PREVIOUS_VERSION}
        conn.executemany("INSERT OR REPLACE INTO settings VALUES (?, ?)", values.items())
        conn.commit()
    finally:
        conn.close()
    return db


@pytest.mark.scenario("J9")
def test_j9_the_first_start_of_1_1_0_makes_one_copy_and_marks_the_version(
    qapp: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = resolve_app_paths().root
    root.mkdir(parents=True, exist_ok=True)
    db = plant(root)
    assert read_db(db) == (PREVIOUS_VERSION, SCHEMA)
    seen: list[dict[str, Any]] = []
    assert start(qapp, monkeypatch, seen) == 0
    copies = [name for name in names(root) if VERSION_COPY.fullmatch(name)]
    assert len(copies) == 1  # `backups\before-v1.1.0-…db`가 하나 생긴다
    version, schema = read_db(db)
    assert version == NEW_VERSION  # `last_app_version`이 "1.1.0"이다
    assert schema == SCHEMA  # 스키마는 4 그대로다
    # 사본은 켜기 전의 모습이다
    assert read_db(root / "backups" / copies[0]) == (PREVIOUS_VERSION, SCHEMA)


@pytest.mark.scenario("J9")
def test_j9_the_saved_values_show_the_same_on_the_new_screens(
    qapp: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = resolve_app_paths().root
    root.mkdir(parents=True, exist_ok=True)
    plant(root)
    seen: list[dict[str, Any]] = []
    assert start(qapp, monkeypatch, seen) == 0
    (values,) = seen
    assert values["budget"] == "100,000"  # 매매(실거래) 화면의 실거래 설정
    assert values["ratio"] == "50"
    assert values["daily"] == "3,000"
    assert values["n"] == 100  # 모의매매 화면의 N
    assert values["key"] == "넣음"  # 매매(실거래) 화면의 업비트 키
    assert values["created"] == "만든 날: 2025-12-01"


@pytest.mark.scenario("J9")
def test_j9_a_second_start_makes_no_new_copy(qapp: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    root = resolve_app_paths().root
    root.mkdir(parents=True, exist_ok=True)
    db = plant(root)
    assert start(qapp, monkeypatch, []) == 0
    first = copy_names(root)
    assert start(qapp, monkeypatch, []) == 0
    assert copy_names(root) == first
    assert read_db(db) == (NEW_VERSION, SCHEMA)
