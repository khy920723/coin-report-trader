"""처음 설정 개편 수용 시험(`docs/specs/setup.md` 6절의 G1~G18)이 함께 쓰는 도구.

3단계의 틀(`m3_d_support`: 진짜 창, 자료 스레드, 가짜 시세, 가짜 실행기, 가짜 디스코드, 가짜 보관소,
가짜 시계)에 처음 설정 개편의 값을 더한다. 거래소, 진짜 `claude`, 진짜 `keyring`, 네트워크를 쓰지
않는다. 코인, 이름, 시세는 모두 만든 값이다.

이 파일은 시험을 담지 않는다(`test_`로 시작하지 않아 모으지 않는다).
"""

import contextlib
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from acceptance.m2_support import AAA, BBB, HOUR, THIS_HOUR, Rig, make_rig
from acceptance.m3_d_support import apply_all, close_window, open_window
from acceptance.m5_f_support import LiveWindow
from fakes.ai import FakeAiRunner
from fakes.clock import FakeClock
from fakes.live_rig import LiveRig
from fakes.quote import FakeQuoteSource, make_candles
from fakes.trade_rig import SAFETY
from fakes.trade_rig import Sink as TradeSink
from fakes.upbit import FakeUpbitTransport
from fakes.vault import FakeVault
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QWidget,
)

from coin_report_trader.app.data_thread import DataWorker
from coin_report_trader.core import Market, ScreenId, UiContext
from coin_report_trader.storage.database import migrate, open_database
from coin_report_trader.storage.settings import FIRST_SETUP_LEVEL_STAGE3
from coin_report_trader.trading.quote import MarketStat
from coin_report_trader.ui import create_main_window, screen_widget, select_screen

CCC, DDD, EEE = "KRW-CCC", "KRW-DDD", "KRW-EEE"
FIVE = (AAA, BBB, CCC, DDD, EEE)

# (마켓 코드, 한글명, 현재가, 전일대비(소수), 거래대금(원)). 모두 만든 값이다. 한글명 차례는
# "Echo"(영문이 앞), 가람, 나루, 다온, 하늘이다.
NAMES = {AAA: "다온", BBB: "가람", CCC: "Echo", DDD: "나루", EEE: "하늘"}
STATS = {
    AAA: (Decimal(1200), Decimal("0.0350"), Decimal(9_000_000_000)),
    BBB: (Decimal(85000), Decimal("-0.0120"), Decimal(24_000_000_000)),
    CCC: (Decimal(430), Decimal("0.0010"), Decimal(3_000_000_000)),
    DDD: (Decimal(15500), Decimal("0.0210"), Decimal(15_000_000_000)),
    EEE: (Decimal(7300), Decimal("-0.0450"), Decimal(5_000_000_000)),
}
MISSING = {
    # 값이 없는 줄(3.3): 코인 목록은 있고 값만 비었다
    DDD: (Decimal(15500), None, Decimal(15_000_000_000)),
    EEE: (None, Decimal("-0.0450"), None),
}
COL_MARK, COL_NAME, COL_PRICE, COL_CHANGE, COL_VALUE = range(5)


def five_markets() -> tuple[Market, ...]:
    return tuple(Market(code, NAMES[code], False) for code in FIVE)


def five_quote(clock: FakeClock, *, missing: bool = False) -> FakeQuoteSource:
    """코인 다섯의 목록과 시세(`missing`이면 일부 값이 비었다)를 가진 가짜 시세."""
    quote = FakeQuoteSource(markets=five_markets(), clock=clock)
    table = {**STATS, **MISSING} if missing else STATS
    quote.set_stats(*(MarketStat(code, *table[code]) for code in FIVE))
    quote.set_prices(dict.fromkeys(FIVE, Decimal(1000)))
    for code in FIVE:  # 시작한 뒤의 봉 받기와 호가도 가짜로 준다
        quote.set_candles(code, HOUR, make_candles(code, HOUR, 200, last_start=THIS_HOUR))
        quote.set_book(code, Decimal(1001), Decimal(999))
    return quote


def fresh_db(root: Path) -> None:
    """DB는 있고 설정은 없는 자료 폴더(처음 켠 모습)."""
    db = root / "data" / "app.db"
    db.parent.mkdir(parents=True, exist_ok=True)
    conn = open_database(db)
    try:
        migrate(conn)
    finally:
        conn.close()


def first_run_rig(root: Path, *, missing: bool = False, **kwargs: Any) -> Rig:
    """새 자료 폴더로 처음 켠 틀: 코인 다섯과 그 시세를 가진 가짜 시세."""
    fresh_db(root)
    clock = kwargs.pop("clock", None) or FakeClock()
    quote = kwargs.pop("quote", None) or five_quote(clock, missing=missing)
    return make_rig(root, fresh=False, clock=clock, quote=quote, **kwargs)


@dataclass
class Opened:
    rig: Rig
    window: Any
    cursor: int = 0
    """창에 넣은 값의 수(`rig.sink.items`의 앞쪽). 같은 값을 다시 넣어 고치던 칸을 지우지 않는다."""

    @property
    def first(self) -> Any:
        return screen_widget(self.window, ScreenId.PAPER).setup

    @property
    def flow(self) -> Any:
        return self.first.flow

    def sync(self) -> None:
        """자료 스레드가 쉴 때까지 기다리고 새로 보낸 값을 차례대로 창에 넣는다. 창이 넣는 일이 다시
        동작을 부르면(예: S1을 열면 시세를 청한다) 더 보낼 것이 없을 때까지 되풀이한다."""
        for _ in range(20):
            self.rig.settle()
            with self.rig.sink.lock:
                fresh = list(self.rig.sink.items[self.cursor :])
                self.cursor += len(fresh)
            for item in fresh:
                self.window.apply(item)
            QApplication.processEvents()
            if not fresh:
                return
        raise AssertionError("창과 자료 스레드의 일이 끝내 끝나지 않는다")


def windows_builder(tmp_path: Path) -> Iterator[Callable[..., Opened]]:
    """`windows` 픽스처의 몸(시험 파일마다 `@pytest.fixture`로 감싼다). `open(rig)`는 틀을 켜고
    진짜 창을 띄워 값을 넣어 준다. 시험이 끝나면 창을 닫고 스레드를 멈춘다."""
    made: list[Opened] = []

    def factory(rig: Rig | None = None, **kwargs: Any) -> Opened:
        rig = rig or first_run_rig(tmp_path / f"r{len(made)}", **kwargs)
        rig.start()
        window = open_window(rig)
        apply_all(window, rig)  # D27~D34처럼 한 번 더 넣어야 코인 목록이 표에 선다
        with rig.sink.lock:
            count = len(rig.sink.items)
        opened = Opened(rig, window, count)
        opened.sync()
        made.append(opened)
        return opened

    yield factory
    for opened in made:
        close_window(opened.window)
        opened.rig.stop()


# --- 코인 표 읽기와 누르기 ------------------------------------------------------------------------


def press_refresh(opened: Opened) -> None:
    """S1의 "새로 고침"을 누르고 시세가 표에 들어올 때까지 기다린다(3.3: 사용자가 누르는 단추)."""
    button = opened.first.findChild(QPushButton, "setupCoinRefresh")
    assert button is not None
    button.click()
    opened.sync()


def pick_coins(opened: Opened, *codes: str) -> None:
    """시세를 새로 읽고 표의 줄을 마우스로 눌러 코인을 차례로 고른다."""
    press_refresh(opened)
    for code in codes:
        click_row(opened.first, code)
    assert picked(opened.first) == codes


def table_of(first: Any) -> QTableWidget:
    found = first.findChild(QTableWidget, "setupCoinTable")
    assert found is not None
    return found


def table_rows(first: Any) -> list[tuple[str, str, str, str, str, str]]:
    """표에 보이는 줄(위에서부터): (마켓 코드, 고름 칸 글, 한글명 칸 글, 현재가, 전일대비,
    거래대금)."""
    table = table_of(first)
    rows = []
    for row in range(table.rowCount()):
        mark = table.item(row, COL_MARK)
        assert mark is not None
        market = mark.data(Qt.ItemDataRole.UserRole)
        label = table.cellWidget(row, COL_NAME)
        assert isinstance(label, QLabel)
        cells = [table.item(row, col) for col in (COL_PRICE, COL_CHANGE, COL_VALUE)]
        assert all(cell is not None for cell in cells)
        rows.append((market, mark.text(), label.text(), *(c.text() for c in cells)))  # type: ignore[union-attr]
    return rows


def row_markets(first: Any) -> list[str]:
    return [row[0] for row in table_rows(first)]


def click_header(first: Any, column: int) -> None:
    """네 열 머리글 하나를 마우스로 누른다."""
    header = table_of(first).horizontalHeader()
    x = header.sectionViewportPosition(column) + header.sectionSize(column) // 2
    QTest.mouseClick(
        header.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(x, header.height() // 2)
    )
    QApplication.processEvents()


def click_row(first: Any, market: str) -> None:
    """그 코인의 줄을 마우스로 누른다(현재가 칸의 가운데)."""
    table = table_of(first)
    row = row_markets(first).index(market)
    item = table.item(row, COL_PRICE)
    assert item is not None
    QTest.mouseClick(
        table.viewport(), Qt.MouseButton.LeftButton, pos=table.visualItemRect(item).center()
    )
    QApplication.processEvents()


def picked(first: Any) -> tuple[str, ...]:
    return tuple(first.flow.coin_step.picks())


def go_to(first: Any, number: int) -> None:
    """단계 틀의 "다음"과 "이전"을 눌러 그 단계로 간다(누를 수 없으면 까닭과 함께 실패한다)."""
    flow = first.flow
    while flow.current_number() > number:
        flow.back.click()
    while flow.current_number() < number:
        assert flow.next.isEnabled(), f"S{flow.current_number()}: {flow.reason_label.text()}"
        flow.next.click()


def line(parent: QWidget, name: str) -> QLineEdit:
    found = parent.findChild(QLineEdit, name)
    assert found is not None, name
    return found


def label_text(parent: QWidget, name: str) -> str | None:
    """그 글 칸의 글. 숨겨져 있으면 `None`."""
    found = parent.findChild(QLabel, name)
    assert found is not None, name
    return None if found.isHidden() else found.text()


def settings_rows(rig: Rig) -> dict[str, str]:
    return dict(rig.rows("SELECT key, value FROM settings"))


def sqlite_rows(db: Path, sql: str, *args: Any) -> list[tuple[Any, ...]]:
    conn = sqlite3.connect(db)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


# --- v0.4.0이 저장한 설정(G8, G9, G18) ------------------------------------------------------------

V040: dict[str, str] = {
    "coins": f'["{AAA}", "{BBB}"]',
    "retention_days": "30",
    "candle_unit": "minute60",
    "candle_count": "200",
    "first_setup_level": FIRST_SETUP_LEVEL_STAGE3,
    "budget": "400000",
    f"coin_ratio:{AAA}": "50",
    f"coin_ratio:{BBB}": "50",
    "first_ratio": "20",
    "mr_first_ratio": "25",
    "add_ratio": "10",
    "tolerance": "1",
    "stop_ratio": "6",
    "daily_loss_limit": "3000",
    "order_interval_s": "90",
    "trade_method": "trend",
    "pause_stop_loss": "keep",
    "mr_sell_unknown_fee": "no",
    "mr_tolerable_loss": "4",
    "paper_funds": "1000000",
    "backup_days": "30",
    "ai_model:session": "haiku",
    "ai_effort:session": "low",
    "ai_model:search": "haiku",
    "ai_effort:search": "medium",
    "ai_model:candle": "sonnet",
    "ai_effort:candle": "medium",
    "ai_model:final": "opus",
    "ai_effort:final": "high",
}
"""v0.4.0이 저장한 설정(전체 하나인 값. 코인 둘). 모두 만든 값이다. 손절 6%(기본 5%가 아니다)와 주문
간격 90초 같은 값이 코인마다 값으로 옮겨져도 그대로 쓰이는지 가려 본다."""


def plant_v040(root: Path, *, seed: Callable[[Any], None] | None = None, **changes: str) -> Path:
    """`root/data/app.db`에 v0.4.0이 저장한 설정과 가상 계정을 심는다(스키마 4).
    `changes`로 값을 바꾼다."""
    fresh_db(root)
    db = root / "data" / "app.db"
    values = {**V040, **changes}
    conn = open_database(db)
    try:
        conn.executemany("INSERT INTO settings VALUES (?, ?)", values.items())
        conn.execute(
            "INSERT INTO paper_accounts (mode, funds, krw, locked_krw, created_utc)"
            " VALUES ('paper', '1000000', '1000000', '0', '2026-01-05T03:00:00Z')"
        )
        conn.commit()
        if seed is not None:
            seed(conn)
    finally:
        conn.close()
    return db


def coin_keys(db: Path) -> dict[str, str]:
    """코인마다 키(`coin_`으로 시작하되 투자 비율이 아닌 키)."""
    rows = sqlite_rows(db, "SELECT key, value FROM settings WHERE key LIKE 'coin\\_%' ESCAPE '\\'")
    return {k: v for k, v in rows if not k.startswith("coin_ratio:")}


def global_keys(db: Path) -> dict[str, str]:
    """코인마다 키와 `first_setup_level`, `last_app_version`을 뺀 모든 키(옮기기가 건드리지
    않는 것)."""
    skip = {"first_setup_level", "last_app_version", "round_last_due_utc"}
    rows = sqlite_rows(db, "SELECT key, value FROM settings")
    coin = coin_keys(db)
    return {
        k: v for k, v in rows if k not in coin and k not in skip and not k.startswith("fetched_at:")
    }


def planted_rig(root: Path, *, seed: Callable[[Any], None] | None = None, **changes: str) -> Rig:
    """v0.4.0이 저장한 설정을 심은 DB로 켜는 틀. 현재가는 1,000, 호가 단위 1이다(D 시나리오와
    같다)."""
    plant_v040(root, seed=seed, **changes)
    rig = make_rig(root, fresh=False, coins=(AAA, BBB))
    rig.quote.set_prices(dict.fromkeys((AAA, BBB), Decimal(1000)))
    return rig


# --- 업비트 키와 실거래 켜기(G15~G17): 키 보관소와 가짜 업비트를 가진 틀 ---------------------


def first_run_live_rig(
    root: Path,
    *,
    vault: FakeVault | None = None,
    upbit: FakeUpbitTransport | None = None,
    clock: FakeClock | None = None,
    quote: FakeQuoteSource | None = None,
) -> LiveRig:
    """처음 켠 자료 폴더(설정 없음)에 키 보관소(`FakeVault`)와 가짜 업비트를 단 자료 스레드.
    `root` 아래 `app.db`와 `logs/`를 쓴다(`where_found`가 그 자리를 훑는다)."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "logs").mkdir(exist_ok=True)
    db = root / "app.db"
    conn = open_database(db)
    try:
        migrate(conn)
    finally:
        conn.close()
    clock = clock or FakeClock()
    quote = quote or five_quote(clock)
    upbit = upbit or FakeUpbitTransport(clock=clock)
    vault = vault if vault is not None else FakeVault()
    sink = TradeSink()
    worker = DataWorker(
        database_file=db,
        logs_dir=root / "logs",
        clock=clock,
        quote=quote,
        sink=sink,
        ai=FakeAiRunner(),
        sessions_root=root / "ai-sessions",
        vault=vault,
        exchange_transport=upbit,
    )
    return LiveRig(worker, sink, clock, quote, FakeAiRunner(), db, upbit=upbit, vault=vault)


def restart_live(rig: LiveRig) -> LiveRig:
    """끄고 다시 켠다: 같은 DB, 시계, 시세, 가짜 업비트, 보관소로 새 스레드를 만든다."""
    rig.worker.stop()
    rig.worker.join(SAFETY)
    sink = TradeSink()
    worker = DataWorker(
        database_file=rig.db,
        logs_dir=rig.db.parent / "logs",
        clock=rig.clock,
        quote=rig.quote,
        sink=sink,
        ai=rig.runner,
        sessions_root=rig.db.parent / "ai-sessions",
        vault=rig.vault,
        exchange_transport=rig.upbit,
    )
    return LiveRig(
        worker, sink, rig.clock, rig.quote, rig.runner, rig.db, upbit=rig.upbit, vault=rig.vault
    )


@dataclass
class LiveOpened(LiveWindow):
    """`Opened`처럼 처음 설정 화면을 다루는 도구(`pick_coins`와 `go_to`)가 쓰는 `LiveWindow`."""

    @property
    def first(self) -> Any:
        return screen_widget(self.window, ScreenId.PAPER).setup

    @property
    def flow(self) -> Any:
        return self.first.flow

    def sync(self) -> None:
        self.settle()


def open_live_first(rig: LiveRig) -> LiveOpened:
    """자료 스레드를 켜고 처음 설정 화면을 띄운다."""
    rig.start()
    window = create_main_window(UiContext("0.0.1", "X", rig.worker))
    window.resize(1100, 800)
    window.show()
    select_screen(window, ScreenId.PAPER)  # 처음 설정의 단계 화면은 모의매매 화면 안에 있다
    opened = LiveOpened(rig, window)
    opened.settle()
    opened.settle()
    return opened


def live_first_builder(tmp_path: Path) -> Iterator[Callable[..., LiveOpened]]:
    """`live_first` 픽스처의 몸. `open(rig=None)`은 처음 켠 틀에 창을 띄워 준다. 끝나면 모두
    닫는다."""
    made: list[LiveOpened] = []

    def factory(rig: LiveRig | None = None, **kwargs: Any) -> LiveOpened:
        rig = rig or first_run_live_rig(tmp_path / f"r{len(made)}", **kwargs)
        opened = open_live_first(rig)
        made.append(opened)
        return opened

    yield factory
    for opened in made:
        with contextlib.suppress(RuntimeError):  # 시험이 이미 닫은 창
            opened.close()
        opened.rig.worker.stop()
        opened.rig.worker.join(SAFETY)
