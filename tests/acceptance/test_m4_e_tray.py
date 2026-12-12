"""M4 명세 6절 E1~E5: 창을 닫으면 트레이로 숨고, 트레이에서 열고 끝낸다. 한 번 더 켜면 숨은 창이
열린다.

`run_gui`를 그대로 돌리고 `services`에 `FakeTray`(`Services.tray`), 가짜 실행기, 가짜 시세, 가짜
시계를 넣는다(`acceptance.m2_window`). 진짜 시스템 트레이, 거래소, 진짜 `claude`는 쓰지 않는다.
자료 폴더는 `tests/conftest.py`가 시험마다 `tmp_path` 아래로 바꾼다. 값은 모두 만든 값이다.

E1의 "알림이 없다": `TrayPort`에는 풍선 알림(`showMessage`류) 함수가 없다. 시험은 트레이가 받은 것이
아이콘 한 번과 툴팁뿐이고 회차가 도는 동안 아이콘이 다시 나오지 않는 것을 본다.
"""

import os
import subprocess
import sys
import textwrap
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

import pytest
from acceptance.m2_support import AAA, fake_quote, seed_db
from acceptance.m2_window import App, data_root, run_app
from acceptance.m3_d_support import D_PRICE, d_trade, holding_seed, order_seed, seeds
from fakes.ai import FakeAiRunner
from fakes.clock import FakeClock
from fakes.discord import FakeDiscord
from fakes.tray import FakeTray
from fakes.vault import FakeVault
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from coin_report_trader.app import run_gui, single_instance
from coin_report_trader.app.services import Services
from coin_report_trader.core import Mode, OrderKind, OrderSide, ScreenId
from coin_report_trader.storage import trading as trade_store
from coin_report_trader.storage.database import open_database
from coin_report_trader.ui import current_screen, select_screen
from coin_report_trader.ui.texts import QUIT_TITLE


@pytest.fixture(autouse=True)
def no_registry_writes(winreg_guard: Any) -> Iterator[None]:
    """모든 E 시나리오에서 `winreg`의 쓰기 수는 0이다(명세 6절. 3.11)."""
    yield
    assert winreg_guard.take_attempts() == []



def tray_services(tray: FakeTray | None, clock: FakeClock, ai: FakeAiRunner) -> Services:
    quote = fake_quote(clock, (AAA,))
    quote.set_prices({AAA: D_PRICE})  # 3단계의 현재가(1,000)
    return Services(
        quote=quote,
        webhook=FakeDiscord(),
        vault=FakeVault(),
        clock=clock,
        ai=ai,
        tray=tray,
    )


def read(sql: str) -> list[tuple[Any, ...]]:
    conn = open_database(data_root() / "data" / "app.db")
    try:
        return conn.execute(sql).fetchall()
    finally:
        conn.close()


def read_account() -> Any:
    conn = open_database(data_root() / "data" / "app.db")
    try:
        found = trade_store.read_paper_account(conn, Mode.PAPER)
    finally:
        conn.close()
    assert found is not None
    return found


# --- E1, E2: 닫으면 숨고, 트레이의 열기로 돌아온다 ------------------------------------------------


@pytest.mark.scenario("E1")
@pytest.mark.scenario("E2")
def test_e1_e2_closing_hides_the_window_the_rounds_go_on_and_the_tray_open_shows_the_history(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_db(data_root(), coins=(AAA,))
    clock, ai, tray = FakeClock(), FakeAiRunner(), FakeTray()
    seen: dict[str, Any] = {}

    def to_history_then_close(app: App) -> bool:
        QApplication.processEvents()
        # 창이 처음 화면(현황)을 고른 뒤에 옮긴다(그 뒤에 온 값이 화면을 되돌리지 않게)
        if not app.idle() or current_screen(app.window) is not ScreenId.STATUS:
            return False
        select_screen(app.window, ScreenId.HISTORY)  # E2: 숨기 전 화면이 기록 화면
        QApplication.processEvents()
        assert current_screen(app.window) is ScreenId.HISTORY
        assert app.window.isVisible()
        app.window.close()  # E1: 창을 닫음
        return True

    def hidden_then_next_bar(app: App) -> bool:
        seen["hidden"] = not app.window.isVisible()
        seen["alive"] = QApplication.instance() is not None
        due = app.worker._next_due
        assert due is not None
        clock.advance((due - clock.now()).total_seconds() + 10)  # 다음 봉의 때
        return True

    def round_done(app: App) -> bool:
        if app.worker._pending or not app.idle() or not ai.requests:
            return False
        if read("SELECT state FROM rounds ORDER BY id") != [("done",)]:
            return False
        seen["still_hidden"] = not app.window.isVisible()
        seen["shown"] = tray.shown
        seen["tips"] = len(tray.tooltips)
        return True

    def tray_open(app: App) -> bool:
        tray.open()  # E2: 트레이의 열기
        return True

    def reopened(app: App) -> bool:
        if not app.window.isVisible():
            return False
        seen["screen"] = current_screen(app.window)
        return True

    code, _ = run_app(
        monkeypatch,
        tray_services(tray, clock, ai),
        [to_history_then_close, hidden_then_next_bar, round_done, tray_open, reopened],
    )
    assert code == 0
    assert seen["hidden"] is True  # 창이 숨었다
    assert seen["alive"] is True  # 이벤트 루프가 계속 돈다(다음 단계가 이어졌다)
    assert seen["still_hidden"] is True  # 회차가 도는 동안 창은 저절로 나오지 않는다
    assert seen["shown"] == 1  # 아이콘은 한 번이고, 회차가 도는 동안 다시 나오지 않는다
    assert seen["screen"] is ScreenId.HISTORY  # E2: 창이 보이고 기록 화면이다
    assert tray.tooltip is not None
    assert "Coin Report Trader" in tray.tooltip


# --- E3: 트레이가 없으면 닫기가 끝내기다 ----------------------------------------------------------


@pytest.mark.scenario("E3")
def test_e3_without_a_tray_closing_the_window_ends_the_program(
    qapp: QApplication,
) -> None:
    seed_db(data_root(), coins=(AAA,))
    tray = FakeTray(available=False)
    fired = {"safety": False}

    def close_window() -> None:
        windows = [w for w in QApplication.topLevelWidgets() if w.objectName() == "mainWindow"]
        assert len(windows) == 1
        windows[0].close()

    def too_late() -> None:
        fired["safety"] = True
        QApplication.quit()

    safety = QTimer()
    safety.setSingleShot(True)
    safety.timeout.connect(too_late)
    safety.start(10_000)
    QTimer.singleShot(0, close_window)
    code = run_gui([], services=tray_services(tray, FakeClock(), FakeAiRunner()))
    safety.stop()
    assert code == 0
    assert fired["safety"] is False  # 안전 타이머가 아니라 창을 닫아서 끝났다
    assert tray.shown == 0  # 쓸 수 없는 트레이에는 아이콘을 내지 않는다


# --- E4: 트레이의 끝내기 --------------------------------------------------------------------------


@pytest.mark.scenario("E4")
def test_e4_the_tray_quit_asks_even_when_hidden_cancel_keeps_running_and_ok_leaves_the_db_alone(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    trade = d_trade((AAA,))
    seed_db(
        data_root(),
        coins=(AAA,),
        trade=trade,
        seed=seeds(
            holding_seed(AAA, "10", "1000"),
            order_seed(AAA, OrderSide.BUY, OrderKind.LIMIT, Decimal(990), "5"),
        ),
    )
    before_orders = None
    clock, ai, tray = FakeClock(), FakeAiRunner(), FakeTray()
    asked: list[tuple[str, bool]] = []
    answers = [False, True]

    def handler(title: str, body: str) -> bool:
        asked.append((title, window_visible()))
        return answers[len(asked) - 1]

    windows: list[Any] = []

    def window_visible() -> bool:
        return windows[0].isVisible()

    def hide_and_cancel(app: App) -> bool:
        if not app.idle():
            return False
        nonlocal before_orders
        before_orders = read("SELECT state FROM orders ORDER BY id")
        windows.append(app.window)
        app.window.set_confirm_handler(handler)
        app.window.close()  # 창이 숨어 있다
        assert not app.window.isVisible()
        tray.quit()  # 끝내기 → 취소
        return True

    def still_running(app: App) -> bool:
        assert len(asked) == 1  # 숨은 창에서도 SCR-06-8이 떴다
        assert not app.worker._stop.is_set()  # 취소면 계속 돈다(자료 스레드를 멈추지 않았다)
        tray.quit()  # 끝내기 → 확인: 프로그램이 끝난다
        return True

    code, _ = run_app(
        monkeypatch, tray_services(tray, clock, ai), [hide_and_cancel, still_running]
    )
    assert code == 0
    assert [title for title, _ in asked] == [QUIT_TITLE, QUIT_TITLE]
    assert [visible for _, visible in asked] == [False, False]  # 창이 숨은 채로 물었다
    assert before_orders == [("open",)]
    assert read("SELECT state FROM orders ORDER BY id") == [("open",)]  # 주문은 그대로 걸려 있다
    account = read_account()
    assert [(h.market, h.qty) for h in account.holdings] == [(AAA, Decimal(10))]  # 보유는 그대로
    assert read("SELECT count(*) FROM orders WHERE state = 'canceled'") == [(0,)]


# --- E5: 한 번 더 켜면 숨은 창이 열린다 ----------------------------------------------------------

CHILD_START = textwrap.dedent(
    """
    import sys
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from coin_report_trader.app import single_instance
    app = QApplication([])
    result = single_instance.start(Path(sys.argv[1]), name=sys.argv[2])
    print("later" if result.later else "first", flush=True)
    result.close()
    """
)


@pytest.mark.scenario("E5")
def test_e5_a_second_start_shows_the_hidden_window_of_the_first(
    qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    seed_db(data_root(), coins=(AAA,))
    clock, ai, tray = FakeClock(), FakeAiRunner(), FakeTray()
    children: list[subprocess.Popen[str]] = []

    def hide_then_start_again(app: App) -> bool:
        if not app.idle():
            return False
        app.window.close()  # 창이 숨음. 잠금은 이 앱이 쥐고 있다
        assert not app.window.isVisible()
        root = data_root()
        children.append(
            subprocess.Popen(
                [sys.executable, "-c", CHILD_START, str(root), single_instance.server_name(root)],
                stdout=subprocess.PIPE,
                text=True,
                env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
            )
        )
        return True

    def reopened(app: App) -> bool:
        return bool(app.window.isVisible())  # `show` 줄을 받아 `bring_to_front()`가 불렸다

    code, _ = run_app(
        monkeypatch, tray_services(tray, clock, ai), [hide_then_start_again, reopened]
    )
    assert code == 0
    (child,) = children
    assert child.stdout is not None
    assert child.wait(30) == 0
    assert child.stdout.read().strip() == "later"  # 두 번째 켠 쪽은 새 창을 만들지 않고 물러났다
