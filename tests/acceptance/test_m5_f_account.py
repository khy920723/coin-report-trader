"""M5 명세 6절 F26~F33: 계정 화면(SCR-08. 3.15).

진짜 창과 진짜 자료 스레드(`DataWorker`)를 잇고 바깥은 가짜(업비트, 시세, 실행기, 보관소, 시계)로
둔다. 업비트, 진짜 `claude`, 진짜 `keyring`, 네트워크를 쓰지 않는다. 사람이 하는 일은 창의 단축키
(Ctrl+3), 단추, 창의 최소화와 숨음으로 하고, 시간은 가짜 시계만 옮긴다. 값은 모두 만든 값이다.

가짜 시계의 처음은 한국 시간 12:00이다(그래서 읽은 시각은 "12:00"이다).

표와 다르게 맞춘 것(시험 안의 주석에도 적었다):
- F31: 표는 "계정 화면이 60초씩 세 번 읽음"이다. 실거래 중에는 매매 엔진의 1분 점검도 60초마다
  계정을 읽어 A-22를 만들므로, 60초를 옮기면 엔진의 읽기가 끼어든다. 그래서 세 번의 읽기는
  '보이게 됨 한 번과 새로 고침 두 번'으로 하고(시계는 옮기지 않는다), 그 뒤에 60초를 옮겨
  '다음 1분 점검의 엔진 읽기'를 본다.
- F27: `CCC`는 평균 매수가를 주지 않았으므로 평균 0(없음)이다(3.15.2의 예에서 `CCC`의 칸이
  모두 "-"다).
- F29: 읽는 때가 1분 점검의 때와 같아지면 그 읽기는 건너뛰므로(그것은 따로 본다), 다시 보이기 전에
  시계를 반 걸음(30초) 옮겨 두 때가 어긋나게 한다.
"""

import logging
import sqlite3
import threading
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.m5_f_support import (
    ACCOUNTS,
    LiveWindow,
    db_cells,
    live_window_builder,
    set_krw_locked,
    where_found,
)
from fakes.ai import answered, good_answers
from fakes.live_rig import AAA, BBB
from fakes.quote import PRICES
from fakes.trade_rig import SAFETY
from fakes.upbit import Reply
from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QScrollArea,
    QTableWidget,
    QWidget,
)

from coin_report_trader.core import Mode, QuoteError, ScreenId
from coin_report_trader.ui import current_screen

D = Decimal
READ_AT = "12:00에 읽음"
"""가짜 시계의 처음(한국 시간 12:00)에 읽은 값의 읽은 시각 글."""
NO_KEY = "업비트 키가 없습니다"
BEFORE_SETUP = "처음 설정을 마치면 계정을 볼 수 있습니다."
BLOCKED_TEXT = "오류 멈춤(일시 차단) 동안에는 계정을 읽지 않습니다."
EXCLUDED_EXAMPLE = "평가하지 못해 총자산에서 뺀 코인 1개 · 손익을 셈하지 못한 코인 2개"
COLUMNS = (
    "코인",
    "보유 수량",
    "평균 매수가",
    "현재가",
    "매수 금액",
    "평가 금액",
    "평가 손익",
    "수익률",
    "고른 코인",
    "비고",
)
EXAMPLE_HOLDINGS = {
    "AAA": (D(10), D(1000)),
    "BBB": (D(2), D(0)),  # 평균 매수가 없음
    "CCC": (D(5), D(0)),  # 평균 매수가 없음(원화 마켓도 없다)
}
"""3.15.2의 예(F27): `AAA` 10개 평균 1,000, `BBB` 2개 평균 없음, `CCC` 5개."""
ACCOUNT_SCREEN_REQUESTS = {ACCOUNTS}


@pytest.fixture
def build(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., LiveWindow]]:
    yield from live_window_builder(tmp_path, qapp)


# --- 도우미 --------------------------------------------------------------------------------


def ctrl(live: LiveWindow, number: int) -> None:
    """단축키 Ctrl+{number}를 누른 것과 같다(창의 `QShortcut`의 `activated`를 낸다)."""
    wanted = QKeySequence(f"Ctrl+{number}").toString()
    for shortcut in live.window.findChildren(QShortcut):
        if shortcut.key().toString() == wanted:
            shortcut.activated.emit()
            QApplication.processEvents()
            live.settle()
            return
    raise AssertionError(f"Ctrl+{number} 단축키가 없다")


def example_account(live: LiveWindow) -> None:
    """F27의 가짜 계정: 원화 주문 가능 100,000원·묶임 20,000원, 코인 셋. 현재가 1,100·500."""
    rig = live.rig
    rig.upbit.set_account(krw=D(100_000), coins=EXAMPLE_HOLDINGS)
    for currency in EXAMPLE_HOLDINGS:
        rig.upbit.set_coin_details(currency)  # 평균 매수가의 기준 화폐 KRW, 고치지 않음
    set_krw_locked(rig, 20_000)
    rig.quote.set_prices({AAA: D(1100), BBB: D(500)})


def build_example(build: Callable[..., LiveWindow], **kwargs: Any) -> LiveWindow:
    """모의매매, 키 있음, F27의 계정. 멈춤은 풀려 있다(엔진이 가상 계정으로 도는 것을 보려고)."""
    live = build(paused=False, **kwargs)
    example_account(live)
    return live


def text(live: LiveWindow, name: str) -> str | None:
    return live.label(name)


def table_rows(live: LiveWindow) -> list[list[str]]:
    table = live.find(QTableWidget, "accountTable")
    assert [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())] == list(
        COLUMNS
    )
    return [
        [table.item(r, c).text() for c in range(table.columnCount())]
        for r in range(table.rowCount())
    ]


def reads(live: LiveWindow) -> int:
    return len(live.rig.upbit_calls(*ACCOUNTS))


def account_message(live: LiveWindow) -> str | None:
    return live.label("accountMessage")


def refresh_enabled(live: LiveWindow) -> bool:
    return live.button("accountRefresh").isEnabled()


def values_dim(live: LiveWindow) -> bool:
    """요약의 값과 표가 흐린가('ⓘ'는 설명이라 흐린 때도 듣는다)."""
    total = live.window.findChild(QWidget, "accountTotalAssets")
    table = live.window.findChild(QWidget, "accountTable")
    assert total is not None
    assert table is not None
    info = live.find(QWidget, "accountSummaryInfo")
    assert info.isEnabled()
    return not total.isEnabled() and not table.isEnabled()


def trade_tables(live: LiveWindow) -> dict[str, str]:
    """DB의 모든 표(F27의 '가상 계정 그대로', F30·F33의 'DB가 바뀌지 않음'에 쓴다)."""
    return db_cells(live.rig.db)


class Hold:
    """가짜 업비트의 계좌 조회를 풀어 줄 때까지 붙잡아 둔다(읽는 중의 모습을 보려고).

    기다림은 `threading.Event`로만 하고(실제 시간에 기대지 않는다), `SAFETY`는 시험이 멈춰 버리는
    것을 막는 안전 시간일 뿐이다.
    """

    def __init__(self, live: LiveWindow, monkeypatch: pytest.MonkeyPatch) -> None:
        upbit = live.rig.upbit
        self._real = upbit.request
        self.entered = threading.Event()
        self.release = threading.Event()
        self.release.set()
        monkeypatch.setattr(upbit, "request", self._request)

    def arm(self) -> None:
        self.entered.clear()
        self.release.clear()

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        if (method, path) == ACCOUNTS and not self.release.is_set():
            self.entered.set()
            assert self.release.wait(SAFETY), "붙잡은 계좌 조회가 풀리지 않았다"
        return self._real(method, path, **kwargs)

    def wait_entered(self) -> None:
        assert self.entered.wait(SAFETY), "계좌 조회가 오지 않았다"


# --- F26: 키 없음, 처음 설정 전 ----------------------------------------------------------------


@pytest.mark.scenario("F26")
def test_f26_without_a_key_it_says_so_and_the_button_goes_to_the_key_group(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(key=False)
    quotes = len(live.rig.quote.requests)
    ctrl(live, 3)
    assert current_screen(live.window) is ScreenId.ACCOUNT
    assert account_message(live) == NO_KEY
    assert live.button("accountGoKey").text() == "업비트 키 넣으러 가기"
    assert live.shown("accountGoKey")
    assert not live.shown("accountSummary")  # 값도 표도 없다
    assert not live.shown("accountTableCard")
    assert not refresh_enabled(live)
    # 가짜 업비트와 가짜 시세에 요청이 없다
    assert live.rig.upbit.requests == []
    assert live.rig.quote.prices_requests() == []
    assert len(live.rig.quote.requests) == quotes
    # 누르면 설정의 업비트 키 묶음으로 간다
    live.click("accountGoKey")
    assert current_screen(live.window) is ScreenId.SETTINGS
    key = live.find(QWidget, "settingsUpbitKey")
    scroll = live.find(QScrollArea, "screenScroll_settings")
    assert scroll.isAncestorOf(key)
    QApplication.processEvents()
    assert scroll.verticalScrollBar().value() > 0  # 키 묶음이 보이게 넘어갔다
    top = key.mapTo(scroll.viewport(), key.rect().topLeft()).y()
    assert 0 <= top < scroll.viewport().height()
    assert live.label("settingsUpbitKeyState") == "넣지 않음"
    # 가기만 했다: 계정 화면의 요청은 여전히 없다(설정 화면이 코인 목록을 받는 것은 따로다)
    assert live.rig.upbit.requests == []
    assert live.rig.quote.prices_requests() == []


def _undo_first_setup(conn: sqlite3.Connection) -> None:
    """처음 설정을 마치기 전의 DB로 만든다(`first_setup_level`이 없으면 마치지 않은 것이다)."""
    conn.execute("DELETE FROM settings WHERE key = 'first_setup_level'")
    conn.commit()


@pytest.mark.scenario("F26")
def test_f26_before_the_first_setup_only_one_line_is_shown_and_nothing_is_requested(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(seed=_undo_first_setup)  # 키는 있다. 막는 것은 처음 설정이다
    quotes = len(live.rig.quote.requests)
    ctrl(live, 3)
    assert current_screen(live.window) is ScreenId.ACCOUNT  # 설정 전에도 고를 수 있다
    assert account_message(live) == BEFORE_SETUP
    assert not live.shown("accountGoKey")  # 그 글 하나만 보인다
    assert not live.shown("accountSummary")
    assert not live.shown("accountTableCard")
    assert not live.shown("accountTableNote")
    assert live.rig.upbit.requests == []
    assert live.rig.quote.prices_requests() == []
    assert len(live.rig.quote.requests) == quotes
    ctrl(live, 2)  # 떠났다가 다시 골라도 요청이 없다
    ctrl(live, 3)
    assert account_message(live) == BEFORE_SETUP
    assert live.rig.upbit.requests == []
    assert len(live.rig.quote.requests) == quotes


# --- F27: 읽기와 셈 ----------------------------------------------------------------------------


@pytest.mark.scenario("F27")
def test_f27_the_example_values_are_shown(build: Callable[..., LiveWindow]) -> None:
    live = build_example(build)
    assert live.rig.mode() == "paper"
    ctrl(live, 3)
    assert current_screen(live.window) is ScreenId.ACCOUNT
    title = live.find(QWidget, "screen_account").findChild(QLabel, "screenTitle")
    assert title is not None
    assert title.text() == "계정"
    assert text(live, "accountKrwAvailable") == "100,000원"
    assert text(live, "accountKrwLocked") == "20,000원"
    assert text(live, "accountHoldingsValue") == "12,000원"
    assert text(live, "accountTotalAssets") == "132,000원"
    assert text(live, "accountTotalBuy") == "10,000원"
    assert text(live, "accountTotalPnl") == "▲ +1,000원"
    assert text(live, "accountTotalPnlRate") == "▲ +10.00%"
    assert text(live, "accountReadAt") == READ_AT
    assert text(live, "accountExcluded") == EXCLUDED_EXAMPLE
    assert account_message(live) is None  # 읽었으니 상태 글은 없다
    assert refresh_enabled(live)
    assert not values_dim(live)
    # 표: 평가 금액이 큰 것이 위, 평가하지 못한 줄은 아래
    assert table_rows(live) == [
        [
            "AAA",
            "10",
            "1,000",
            "1,100",
            "10,000원",
            "11,000원",
            "▲ +1,000원",
            "▲ +10.00%",
            "고름",
            "",
        ],
        ["BBB", "2", "-", "500", "-", "1,000원", "-", "-", "", "평균 매수가 없음"],
        ["CCC", "5", "-", "-", "-", "-", "-", "-", "", "원화 마켓 없음"],
    ]


@pytest.mark.scenario("F27")
def test_f27_one_bundled_price_request_and_no_order_cancel_or_sell(
    build: Callable[..., LiveWindow],
) -> None:
    live = build_example(build)
    prices_before = len(live.rig.quote.prices_requests())
    upbit_before = len(live.rig.upbit.requests)
    ctrl(live, 3)
    # 가짜 시세: `KRW-AAA`·`KRW-BBB`를 묶은 요청 한 번(`CCC`는 원화 마켓이 없어 묻지 않는다)
    sent = live.rig.quote.prices_requests()[prices_before:]
    assert len(sent) == 1
    assert set((sent[0].market or "").split(",")) == {AAA, BBB}
    assert sent[0].error_name is None
    # 가짜 업비트: 계좌 조회 한 번뿐이다. 주문, 취소, 매도(POST·DELETE)가 없다
    asked = live.rig.upbit.requests[upbit_before:]
    assert [(r.method, r.path) for r in asked] == [ACCOUNTS]
    assert [r for r in live.rig.upbit.requests if r.method != "GET"] == []
    assert live.rig.upbit_calls("POST", "/v1/orders") == []
    assert live.rig.upbit_calls("DELETE") == []


@pytest.mark.scenario("F27")
def test_f27_the_trading_engine_goes_on_with_the_virtual_account(
    build: Callable[..., LiveWindow],
) -> None:
    live = build_example(build)
    ctrl(live, 3)
    assert text(live, "accountTotalAssets") == "132,000원"
    assert live.rig.query("SELECT funds, krw, locked_krw FROM paper_accounts") == [
        ("1000000", "1000000", "0")  # 가상 계정(만든 가상 자금). 실제 계정의 값이 아니다
    ]
    # 현재가가 1,100이라 가짜 실행기의 예측은 1,110으로 준다
    live.rig.runner.plan(
        AAA,
        lambda req: answered(
            good_answers(AAA, buy_price="990", predicted="1110", result_text="지난 결과")
        ),
    )
    live.rig.round()  # 회차: 매매 엔진이 가상 계정으로 모의 주문을 낸다
    live.settle()
    assert live.rig.query("SELECT mode, state FROM orders ORDER BY id") == [("paper", "open")]
    assert live.rig.mode() == "paper"
    funds, krw, locked = live.rig.query("SELECT funds, krw, locked_krw FROM paper_accounts")[0]
    assert (funds, krw) == ("1000000", "1000000")  # 가상 자금 그대로이고
    assert D(locked) > 0  # 가상 계정에서 주문 금액이 묶였다(실제 원화 100,000원과 상관없다)
    assert live.rig.status().mode is Mode.PAPER
    # 계정 화면의 읽기는 엔진의 기록에 들지 않는다
    assert live.rig.query("SELECT count(*) FROM live_snapshots") == [(0,)]
    assert live.rig.query("SELECT count(*) FROM external_changes") == [(0,)]
    # 업비트에 간 요청은 계정 화면의 계좌 조회뿐이다(주문, 취소, 매도, 주문 가능 정보 없음)
    assert {(r.method, r.path) for r in live.rig.upbit.requests} == ACCOUNT_SCREEN_REQUESTS


# --- F28: 묶은 현재가 요청의 실패 --------------------------------------------------------------


@pytest.mark.scenario("F28")
def test_f28_a_failed_price_request_leaves_the_priced_coins_out_of_the_total(
    build: Callable[..., LiveWindow],
) -> None:
    live = build_example(build)
    live.rig.quote.script(QuoteError("서버 오류"), kind=PRICES)
    ctrl(live, 3)
    assert len(live.rig.quote.prices_requests()) == 1  # 묶은 요청은 한 번 가서 실패했다
    assert live.rig.quote.prices_requests()[0].error_name == "서버 오류"
    assert account_message(live) is None  # 계좌는 읽었다(읽음)
    assert refresh_enabled(live)
    assert text(live, "accountKrwAvailable") == "100,000원"
    assert text(live, "accountKrwLocked") == "20,000원"
    assert text(live, "accountHoldingsValue") == "0원"  # 평가 합에 들지 않는다
    assert text(live, "accountTotalAssets") == "120,000원"  # 원화 둘의 합이다
    assert text(live, "accountExcluded") == (
        "평가하지 못해 총자산에서 뺀 코인 3개 · 손익을 셈하지 못한 코인 3개"
    )
    rows = table_rows(live)
    assert [row[0] for row in rows] == ["AAA", "BBB", "CCC"]
    assert rows[0][9] == rows[1][9] == "현재가를 읽지 못함"
    for row in rows[:2]:
        assert row[3] == row[5] == row[6] == row[7] == "-"  # 현재가, 평가 금액, 손익, 수익률
    assert rows[2][9] == "원화 마켓 없음"
    assert live.rig.codes() == []  # 알림도 없다


# --- F29: 읽는 때 ------------------------------------------------------------------------------


def _off_the_minute_check(live: LiveWindow) -> None:
    """계정 화면이 다시 보이기 전에 시계를 반 걸음 옮겨, 읽는 때가 1분 점검의 때와 같아지지
    않게 한다(같은 때면 1분 점검이 먼저이고 그 때의 읽기는 건너뛴다. 그것은 다음 시험이 본다)."""
    live.rig.advance(30)


@pytest.mark.scenario("F29")
def test_f29_reads_every_sixty_seconds_while_visible_and_not_while_hidden(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=False)
    window = live.window
    _off_the_minute_check(live)
    ctrl(live, 3)
    assert reads(live) == 1  # 보이게 되면 한 번
    for expected in (2, 3, 4):  # 보이는 동안 60초마다 하나씩(1분 점검의 때와 1초 이상 다르다)
        live.rig.advance(61)
        assert reads(live) == expected
    # 다른 화면을 고르면 읽지 않고, 다시 계정을 고르면 한 번
    ctrl(live, 2)
    live.rig.advance(61)
    live.rig.advance(61)
    assert reads(live) == 4
    _off_the_minute_check(live)
    ctrl(live, 3)
    assert reads(live) == 5
    # 창을 최소화하면 읽지 않고, 되돌리면 한 번
    window.setWindowState(Qt.WindowState.WindowMinimized)
    QApplication.processEvents()
    live.settle()
    live.rig.advance(61)
    live.rig.advance(61)
    assert reads(live) == 5
    _off_the_minute_check(live)
    window.setWindowState(Qt.WindowState.WindowNoState)
    QApplication.processEvents()
    live.settle()
    assert reads(live) == 6
    # 트레이로 숨으면 읽지 않고, 다시 보이면 한 번
    window.hide()
    QApplication.processEvents()
    live.settle()
    live.rig.advance(61)
    live.rig.advance(61)
    assert reads(live) == 6
    _off_the_minute_check(live)
    window.show()
    QApplication.processEvents()
    live.settle()
    assert reads(live) == 7
    live.rig.advance(61)  # 다시 보이는 동안은 60초마다 읽는다
    assert reads(live) == 8
    # 읽은 것은 계좌 조회뿐이다(주문 없음)
    assert {(r.method, r.path) for r in live.rig.upbit.requests} == ACCOUNT_SCREEN_REQUESTS


@pytest.mark.scenario("F29")
def test_f29_the_minute_check_goes_first_and_the_read_at_the_same_time_is_skipped(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=False)
    ctrl(live, 3)  # 1분 점검과 같은 단조 시각에서 센다
    assert reads(live) == 1
    checks = len(live.rig.quote.price_requests(AAA))
    live.rig.advance(60)
    assert len(live.rig.quote.price_requests(AAA)) > checks  # 1분 점검은 했다
    assert reads(live) == 1  # 같은 때의 읽기는 건너뛰었다
    live.rig.advance(60)
    live.rig.advance(60)
    assert reads(live) == 2  # 다음 60초의 때에 읽는다
    live.rig.advance(60)
    assert reads(live) == 3


@pytest.mark.scenario("F29")
def test_f29_the_refresh_button_is_dim_while_reading_and_one_read_at_a_time(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    live = build_example(build)
    hold = Hold(live, monkeypatch)
    ctrl(live, 3)
    assert refresh_enabled(live)
    assert reads(live) == 1
    hold.arm()
    live.button("accountRefresh").click()  # "새로 고침"
    hold.wait_entered()  # 읽는 중이다(조회는 붙잡혀 있어 아직 가짜 업비트의 기록에 없다)
    live.pump()
    assert reads(live) == 1
    assert not refresh_enabled(live)  # 읽는 중에는 흐리다
    assert text(live, "accountTotalAssets") == "132,000원"  # 마지막 값은 그대로 보인다
    live.button("accountRefresh").click()  # 흐린 단추는 눌리지 않는다
    live.rig.worker.refresh_account()  # 자료 스레드도 읽는 중에는 받지 않는다
    hold.release.set()
    live.settle()
    assert reads(live) == 2  # 읽기는 한 번에 하나다
    assert refresh_enabled(live)  # 다 읽으면 다시 눌린다
    live.click("accountRefresh")
    assert reads(live) == 3


# --- F30: 읽기 실패 ----------------------------------------------------------------------------


def _fail_with_expired_key(live: LiveWindow, monkeypatch: pytest.MonkeyPatch) -> str:
    live.rig.upbit.script(Reply(401, "expired_access_key"), method="GET", path="/v1/accounts")
    return "키 만료"


def _fail_with_unreadable_answer(live: LiveWindow, monkeypatch: pytest.MonkeyPatch) -> str:
    live.rig.upbit.script(Reply(200), method="GET", path="/v1/accounts")  # 읽을 수 없는 2xx
    return "응답 형식 오류"


def _fail_with_exception(live: LiveWindow, monkeypatch: pytest.MonkeyPatch) -> str:
    real = live.rig.upbit.request
    done = {"raised": False}

    def request(method: str, path: str, **kwargs: Any) -> Any:
        if (method, path) == ACCOUNTS and not done["raised"]:
            done["raised"] = True
            raise ZeroDivisionError("만든 예외 100000 KRW-AAA")
        return real(method, path, **kwargs)

    monkeypatch.setattr(live.rig.upbit, "request", request)
    return "ZeroDivisionError"


@pytest.mark.scenario("F30")
@pytest.mark.parametrize(
    "failure",
    [_fail_with_expired_key, _fail_with_unreadable_answer, _fail_with_exception],
    ids=["expired-key", "unreadable-answer", "exception"],
)
def test_f30_a_failed_read_dims_the_last_values_and_raises_nothing(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch, failure: Callable[..., str]
) -> None:
    live = build_example(build)
    ctrl(live, 3)
    assert text(live, "accountTotalAssets") == "132,000원"
    assert account_message(live) is None
    before = trade_tables(live)
    codes = live.rig.codes()
    error_name = failure(live, monkeypatch)
    live.click("accountRefresh")
    assert account_message(live) == (
        f"계정을 읽지 못했습니다(마지막으로 읽은 시각 12:00). {error_name}"
    )
    message = live.find(QWidget, "accountMessage")
    assert message.property("tone") == "warning"
    assert "color:" in message.styleSheet().replace(" ", "")
    assert values_dim(live)  # 마지막 값이 흐리다
    assert text(live, "accountTotalAssets") == "132,000원"  # 마지막 값 그대로
    assert text(live, "accountReadAt") == READ_AT
    assert [row[0] for row in table_rows(live)] == ["AAA", "BBB", "CCC"]
    assert refresh_enabled(live)  # 다시 읽을 수 있다
    # 모의매매 중이므로 멈춤도 알림도 디스코드도 문제 보고도 없다
    assert live.rig.mode() == "paper"
    assert live.rig.status().error_paused is False
    assert live.rig.codes() == codes
    assert trade_tables(live) == before  # DB의 어느 표도 바뀌지 않았다(알림, 디스코드 줄 포함)
    problems = live.rig.db.parent / "problems"
    assert not problems.exists() or not any(problems.iterdir())
    # 다시 읽으면 흐림이 걷힌다
    live.click("accountRefresh")
    assert account_message(live) is None
    assert not values_dim(live)


# --- F31: 매매 엔진과 따로 ---------------------------------------------------------------------


def _live_with_three_aaa(build: Callable[..., LiveWindow]) -> LiveWindow:
    """실거래 중, 앞 계정에 `AAA` 3개(평균 900). 멈춤은 그대로다(사용자 멈춤)."""
    return build(mode=Mode.LIVE, holdings={"AAA": (D(3), D(900))})


def _external_aaa(live: LiveWindow, qty: int) -> None:
    """가짜 계정이 `AAA`를 `qty`개 가진 꼴이 된다(앞 읽기 뒤에 사용자가 직접 산 것)."""
    live.rig.upbit.set_account(krw=D(200_000), coins={"AAA": (D(qty), D(900))})


@pytest.mark.scenario("F31")
def test_f31_account_reads_write_nothing_and_only_the_next_engine_read_raises_a22(
    build: Callable[..., LiveWindow],
) -> None:
    live = _live_with_three_aaa(build)
    rig = live.rig
    snapshots = rig.query("SELECT * FROM live_snapshots ORDER BY market")
    assert snapshots != []  # 켤 때 엔진이 읽어 둔 앞 계정
    assert rig.query("SELECT count(*) FROM external_changes") == [(0,)]
    codes = rig.codes()
    upbit_start = len(rig.upbit.requests)
    prices_start = len(rig.quote.prices_requests())
    _external_aaa(live, 5)  # 그 사이 외부에서 2개가 더 생겼다
    # 계정 화면이 세 번 읽는다(표의 '60초씩'은 파일 첫머리의 설명대로 맞췄다)
    ctrl(live, 3)
    live.click("accountRefresh")
    live.click("accountRefresh")
    # 계정 화면이 낸 요청은 계좌 조회와 묶은 현재가뿐이다
    asked = rig.upbit.requests[upbit_start:]
    assert [(r.method, r.path) for r in asked] == [ACCOUNTS] * 3
    sent = rig.quote.prices_requests()[prices_start:]
    assert len(sent) == 3
    assert all((r.market or "") == AAA for r in sent)
    assert text(live, "accountTotalAssets") is not None
    assert text(live, "accountKrwAvailable") == "200,000원"
    assert [row[1] for row in table_rows(live)] == ["5"]  # 화면은 지금 계정(5개)을 본다
    # live_snapshots, external_changes가 바뀌지 않고 A-6·A-22가 생기지 않는다
    assert rig.query("SELECT * FROM live_snapshots ORDER BY market") == snapshots
    assert rig.query("SELECT count(*) FROM external_changes") == [(0,)]
    assert rig.codes() == codes
    assert "A-6" not in rig.codes()
    assert "A-22" not in rig.codes()
    # 다음 1분 점검의 엔진 읽기에서만 A-22가 생긴다
    rig.advance(60)
    assert rig.codes().count("A-22") == 1
    assert "A-6" not in rig.codes()
    changes = rig.query("SELECT market, qty_delta FROM external_changes ORDER BY id")
    assert [(m, D(str(q))) for m, q in changes] == [(AAA, D(2))]
    assert rig.query("SELECT * FROM live_snapshots ORDER BY market") != snapshots


@pytest.mark.scenario("F31")
def test_f31_reads_after_an_engine_read_still_leave_the_engine_records_alone(
    build: Callable[..., LiveWindow],
) -> None:
    live = _live_with_three_aaa(build)
    rig = live.rig
    _external_aaa(live, 5)
    rig.advance(60)  # 엔진의 1분 점검이 읽어 A-22 하나(+2)
    assert rig.codes().count("A-22") == 1
    _external_aaa(live, 6)  # 또 하나가 더 생겼다
    snapshots = rig.query("SELECT * FROM live_snapshots ORDER BY market")
    changes = rig.query("SELECT * FROM external_changes ORDER BY id")
    ctrl(live, 3)
    live.click("accountRefresh")
    live.click("accountRefresh")
    assert [row[1] for row in table_rows(live)] == ["6"]
    assert rig.query("SELECT * FROM live_snapshots ORDER BY market") == snapshots
    assert rig.query("SELECT * FROM external_changes ORDER BY id") == changes
    assert rig.codes().count("A-22") == 1
    rig.advance(60)  # 다음 1분 점검의 엔진 읽기에서만 두 번째 A-22
    assert rig.codes().count("A-22") == 2
    assert [
        (m, D(str(q)))
        for m, q in rig.query("SELECT market, qty_delta FROM external_changes ORDER BY id")
    ] == [(AAA, D(2)), (AAA, D(1))]


# --- F32: 일시 차단 ----------------------------------------------------------------------------


@pytest.mark.scenario("F32")
def test_f32_a_418_in_paper_trading_is_only_a_failed_read_and_makes_no_pause(
    build: Callable[..., LiveWindow],
) -> None:
    live = build_example(build)
    rig = live.rig
    rig.upbit.script(Reply(418, headers={"Retry-After": "120"}), method="GET", path="/v1/accounts")
    before = trade_tables(live)
    ctrl(live, 3)
    # 읽은 적이 없으므로 시각은 "-"이고 값은 없다
    assert account_message(live) == "계정을 읽지 못했습니다(마지막으로 읽은 시각 -). 일시 차단"
    assert not live.shown("accountSummary")
    assert refresh_enabled(live)
    assert rig.status().error_paused is False
    assert rig.codes() == []
    assert trade_tables(live) == before
    requests = len(rig.upbit.requests)
    rig.advance(60)  # 장치에 차단이 남아 있어 다음 읽기도 요청을 내지 않는다
    assert len(rig.upbit.requests) == requests
    assert rig.status().error_paused is False
    assert "A-23" not in rig.codes()
    assert account_message(live) is not None
    assert "일시 차단" in (account_message(live) or "")


@pytest.mark.scenario("F32")
def test_f32_a_418_in_live_trading_stops_the_next_engine_request_and_the_screen_stops_asking(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(mode=Mode.LIVE)
    rig = live.rig
    live.click("resumeUserButton")  # 멈춤을 풀어 엔진의 1분 점검이 돌게 한다
    assert rig.status().error_paused is False
    rig.upbit.script(Reply(418, headers={"Retry-After": "120"}), method="GET", path="/v1/accounts")
    ctrl(live, 3)
    # 계정 화면은 읽기 실패의 모습이고 멈춤을 만들지 않는다
    assert account_message(live) == "계정을 읽지 못했습니다(마지막으로 읽은 시각 -). 일시 차단"
    assert rig.status().error_paused is False
    assert "A-23" not in rig.codes()
    count = len(rig.upbit.requests)
    # 다음 엔진 요청(1분 점검)이 장치에 걸려 '일시 차단'의 오류 멈춤과 A-23이 된다
    rig.advance(60)
    status = rig.status()
    assert (status.error_paused, status.error_detail) == (True, "일시 차단")
    assert rig.codes().count("A-23") == 1
    (alert,) = [a for a in rig.alerts() if a.code == "A-23"]
    assert "지금 손절이 동작하지 않습니다" in repr(alert)
    assert len(rig.upbit.requests) == count  # 막힌 동안 업비트에 내지 않았다
    # 계정 화면은 BLOCKED로 요청하지 않는다
    quotes = len(rig.quote.requests)
    rig.advance(60)
    live.pump()
    assert account_message(live) == BLOCKED_TEXT
    assert not refresh_enabled(live)
    assert len(rig.upbit.requests) == count
    assert len(rig.quote.requests) == quotes  # 현재가도 묻지 않았다
    assert rig.codes().count("A-23") == 1


# --- F33: 개인정보 -----------------------------------------------------------------------------

AMOUNT_NEEDLES = ("132,000", "132000", "12,000", "12000", "11,000", "11000", "10,000", "20,000")
"""금액, 수량, 가격의 글(만든 값). 설정의 예산(100,000)처럼 DB에 원래 있는 값은 DB 비교로 본다."""
NAME_NEEDLES = ("AAA", "BBB", "CCC")
MARKET_LIST_NEEDLES = ("KRW-AAA,KRW-BBB", "KRW-BBB,KRW-AAA")
"""현재가를 물은 마켓의 목록(쉼표로 이은 글)."""


def _log_size(live: LiveWindow) -> dict[str, int]:
    return {
        path.name: len(path.read_bytes())
        for path in sorted((live.rig.db.parent / "logs").rglob("*"))
        if path.is_file()
    }


def _log_added(live: LiveWindow, before: dict[str, int]) -> str:
    added = []
    for path in sorted((live.rig.db.parent / "logs").rglob("*")):
        if path.is_file():
            data = path.read_bytes()[before.get(path.name, 0) :]
            added.append(data.decode("utf-8", errors="replace"))
    return "\n".join(added)


def _no_account_text_anywhere(
    live: LiveWindow, log_text: str, logs_before: dict[str, int], tables_before: dict[str, str]
) -> None:
    """금액, 수량, 가격, 코인 이름, 물은 마켓의 목록이 로그, 알림, 문제 보고 표에 없고 DB가
    그대로다."""
    quiet = ("log", "alerts", "problems")
    unique = (*MARKET_LIST_NEEDLES, "BBB", "CCC")  # 고른 코인(AAA)이 아니라 어디에도 원래 없다
    assert where_found(live, unique, log_text=log_text, places=quiet) == []
    # 코인 `AAA`와 금액은 원래 있던 글(고른 코인, 설정)일 수 있으니, 계정을 읽은 뒤에 더해진
    # 로그만 본다
    added = _log_added(live, logs_before) + "\n" + log_text
    for needle in (*AMOUNT_NEEDLES, *NAME_NEEDLES, *MARKET_LIST_NEEDLES, "1,100", "1100"):
        assert needle not in added, needle
    alerts_and_problems = where_found(
        live,
        (*AMOUNT_NEEDLES, *NAME_NEEDLES, *MARKET_LIST_NEEDLES, "1,100", "1100"),
        places=("alerts", "problems"),
    )
    assert alerts_and_problems == []
    assert trade_tables(live) == tables_before  # DB의 어느 표도 바뀌지 않았다
    assert live.rig.query("SELECT count(*) FROM live_snapshots") == [(0,)]
    assert live.rig.query("SELECT count(*) FROM external_changes") == [(0,)]


@pytest.mark.scenario("F33")
def test_f33_a_read_leaves_no_amounts_coins_or_markets_in_logs_alerts_problems_or_db(
    build: Callable[..., LiveWindow], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    live = build_example(build)
    logs_before = _log_size(live)
    tables_before = trade_tables(live)
    caplog_before = len(caplog.text)
    ctrl(live, 3)
    assert text(live, "accountTotalAssets") == "132,000원"  # 화면에는 보인다
    live.click("accountRefresh")
    log_text = caplog.text[caplog_before:]
    _no_account_text_anywhere(live, log_text, logs_before, tables_before)
    assert live.rig.codes() == []


@pytest.mark.scenario("F33")
def test_f33_failed_reads_leave_only_path_status_and_error_name_in_the_log(
    build: Callable[..., LiveWindow],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    caplog.set_level(logging.DEBUG)
    live = build_example(build)
    logs_before = _log_size(live)
    tables_before = trade_tables(live)
    caplog_before = len(caplog.text)
    # 1. 묶은 현재가 요청이 서버 오류
    live.rig.quote.script(QuoteError("서버 오류"), kind=PRICES)
    ctrl(live, 3)
    # 2. 계좌 조회가 서버 오류(응답의 오류 글에 금액과 코인 이름이 들었다)
    live.rig.upbit.script(
        Reply(500, message="만든 오류 KRW-BBB 100000 132,000"), method="GET", path="/v1/accounts"
    )
    live.click("accountRefresh")
    assert account_message(live) == "계정을 읽지 못했습니다(마지막으로 읽은 시각 12:00). 서버 오류"
    # 3. 예상하지 못한 예외(예외의 글에 금액, 코인 이름, 마켓이 들었다)
    real = live.rig.upbit.request
    raised: list[bool] = []

    def request(method: str, path: str, **kwargs: Any) -> Any:
        if (method, path) == ACCOUNTS and not raised:
            raised.append(True)
            raise ZeroDivisionError("만든 예외 KRW-BBB,KRW-AAA 100000 132,000 CCC 1,100")
        return real(method, path, **kwargs)

    monkeypatch.setattr(live.rig.upbit, "request", request)
    live.click("accountRefresh")
    assert account_message(live) == (
        "계정을 읽지 못했습니다(마지막으로 읽은 시각 12:00). ZeroDivisionError"
    )
    log_text = caplog.text[caplog_before:]
    assert log_text.count("계정 화면의 읽기가 실패했습니다") == 3  # 쓴 것은 있다
    assert "/v1/ticker" in log_text  # 경로(쿼리 글 없이)와 HTTP 상태와 오류 이름과 예외의 종류
    assert "HTTP 상태 500" in log_text
    assert "ZeroDivisionError" in log_text
    _no_account_text_anywhere(live, log_text, logs_before, tables_before)
    assert live.rig.codes() == []
    assert live.rig.status().error_paused is False
    assert live.rig.upbit_calls("POST", "/v1/orders") == []
