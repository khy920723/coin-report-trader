"""설정 위치 명세(`docs/specs/paper-setup.md`) 6절 K1~K14: 사용 안내, 모의매매 화면의 설정,
가상 자금, 처음부터 다시 시작·멈춤, 실거래 매매 설정(복사, 도중 수정, 예산 검사, 모의 회차 검사).

진짜 창과 진짜 자료 스레드(`DataWorker`)를 잇고 바깥은 가짜(업비트, 시세, 실행기, 보관소, 시계)로
둔다. 업비트, 진짜 `claude`, 진짜 `keyring`, 네트워크를 쓰지 않는다(모든 K에서 바깥 연결은 0).
값은 모두 만든 값이다. 사람이 하는 일은 창의 칸과 단추로 한다.
"""

import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.m3_d_support import (
    Rig,
    apply_all,
    blank_rig,
    choose_first_setup,
    close_window,
    fill_seed,
)
from acceptance.m3_support import fill_trade_fields, start_first_setup
from acceptance.m5_f_support import LiveWindow, live_window_builder, tree_texts
from fakes.live_rig import AAA, BBB
from fakes.release_dbs import build as build_release_db
from fakes.trade_rig import holding_seed, order_seed, seeds
from fakes.upbit import Reply
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
)

from coin_report_trader.config.paths import resolve_app_paths
from coin_report_trader.core import (
    LiveStatusView,
    LiveTradeSettings,
    LiveTradeView,
    Mode,
    OrderKind,
    OrderSide,
    SaveResult,
    ScreenId,
    SettingsView,
    TodayView,
    TradeMethod,
    TradeStatusView,
    UiContext,
)
from coin_report_trader.storage import trading as trade_store
from coin_report_trader.storage.database import open_database
from coin_report_trader.ui import (
    create_main_window,
    current_screen,
    screen_widget,
    select_screen,
)
from coin_report_trader.ui.texts import AUTOSTART_LABEL, RESTART_CONFIRM_TITLE

D = Decimal
LOCK_TEXT = "실거래는 고른 코인이 모두 모의 회차 {}회를 채운 뒤에 켤 수 있습니다."
# 판 1.3.0(화면 개편 명세 2절 A): 사용 안내 화면은 도움말 화면 맨 위 카드로 옮겼다.
TITLES = ["현황", "모의매매", "매매(실거래)", "보고서", "기록", "계정", "설정", "도움말"]
CONNECT = "업비트에 연결하지 못했습니다({}). 키, 허용 IP, 권한을 확인하세요."
COUNTED = ("orders", "fills", "rounds", "reports", "pauses", "setting_events")
FUNDS = "paperSetPaperFunds"


@pytest.fixture
def build(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., LiveWindow]]:
    yield from live_window_builder(tmp_path, qapp, screen=None)


def shown_texts(live: LiveWindow, screen: ScreenId) -> list[str]:
    """그 화면에 보이는 모든 글 칸의 글."""
    return [
        label.text()
        for label in screen_widget(live.window, screen).findChildren(QLabel)
        if label.text() and label.isVisibleTo(live.window)
    ]


def has_text(live: LiveWindow, screen: ScreenId, wanted: str) -> bool:
    return any(wanted in text for text in shown_texts(live, screen))


def set_line(live: LiveWindow, name: str, value: str) -> None:
    live.line(name).setText(value)
    QApplication.processEvents()


def view(live: LiveWindow) -> SettingsView:
    return live.rig.sink.of(SettingsView)[-1]


def result(live: LiveWindow) -> SaveResult:
    return live.rig.sink.of(SaveResult)[-1]


def paper_account(live: LiveWindow) -> tuple[D, D, dict[str, D]]:
    """가상 원화, 처음 가상 자금, 코인별 가상 보유 수량."""
    rows = live.rig.query("SELECT krw, funds FROM paper_accounts WHERE mode = 'paper'")
    holdings = live.rig.query("SELECT market, qty FROM paper_holdings WHERE mode = 'paper'")
    krw, funds = (D(value) for value in rows[0])
    return krw, funds, {market: D(qty) for market, qty in holdings}


def rounds_counted(live: LiveWindow) -> list[tuple[Any, ...]]:
    return live.rig.query("SELECT mode, state FROM rounds WHERE state = 'done' ORDER BY id")


def row_counts(live: LiveWindow) -> dict[str, int]:
    return {name: live.rig.query(f"SELECT COUNT(*) FROM {name}")[0][0] for name in COUNTED}


def settings_rows(live: LiveWindow) -> dict[str, str]:
    return dict(live.rig.query("SELECT key, value FROM settings"))


def paper_rows(live: LiveWindow) -> dict[str, str]:
    return {k: v for k, v in settings_rows(live).items() if not k.startswith("live")}


def shortcut(live: LiveWindow, number: int) -> None:
    wanted = QKeySequence(f"Ctrl+{number}").toString()
    for item in live.window.findChildren(QShortcut):
        if item.key().toString() == wanted:
            item.activated.emit()
            QApplication.processEvents()
            live.settle()
            return
    raise AssertionError(f"Ctrl+{number}이 없다")


class Confirm:
    """글 확인 창(SCR-06-13 등)을 대신한다. 보인 제목과 글을 적고 정한 답을 준다."""

    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.asked: list[tuple[str, str]] = []

    def __call__(self, title: str, body: str) -> bool:
        self.asked.append((title, body))
        return self.answer


def set_krw(krw: str) -> Callable[[Any], None]:
    """가상 원화(쓸 수 있는)를 정한다."""

    def seed(conn: sqlite3.Connection) -> None:
        account = trade_store.read_paper_account(conn, Mode.PAPER)
        assert account is not None
        trade_store.write_paper_account(conn, Mode.PAPER, replace(account, krw=D(krw)))

    return seed


# --- K1, K2: 처음 켬과 처음 설정 ---


@pytest.fixture
def fresh(tmp_path: Path, qapp: Any) -> Iterator[Callable[[], tuple[Rig, Any]]]:
    """처음 켠 모습(설정이 없다)의 자료 스레드와 창. 처음 화면을 고르지 않는다."""
    made: list[tuple[Rig, Any]] = []

    def factory() -> tuple[Rig, Any]:
        rig = blank_rig(tmp_path / f"r{len(made)}", coins=(AAA, BBB))
        rig.start()
        window = create_main_window(UiContext("0.0.1", "X", rig.data))
        window.resize(1100, 900)
        window.show()
        apply_all(window, rig)
        made.append((rig, window))
        return rig, window

    yield factory
    for rig, window in made:
        close_window(window)
        rig.stop()


def nav_titles(window: Any) -> list[str]:
    """메뉴 줄(`screenMenu`)의 메뉴 글. 판 1.3.0부터 사이드바 대신이다."""
    buttons = [window.findChild(QPushButton, f"menu_{screen.value}") for screen in ScreenId]
    assert None not in buttons
    return [button.text() for button in buttons]


@pytest.mark.scenario("K1")
def test_k1_the_guide_comes_first_and_the_other_screens_point_to_the_paper_screen(
    fresh: Callable[[], tuple[Rig, Any]],
) -> None:
    _rig, window = fresh()
    assert current_screen(window) is ScreenId.HELP  # 도움말 화면 맨 위가 사용 안내다
    progress = window.findChild(QLabel, "guideProgress")
    assert progress is not None
    assert progress.text().startswith("1/9")  # 사용 안내 1/9가 먼저 보인다
    assert nav_titles(window) == TITLES
    shortcuts = {s.key().toString(): s for s in window.findChildren(QShortcut)}
    for key in ("F1", "Ctrl+8"):
        select_screen(window, ScreenId.SETTINGS)
        shortcuts[QKeySequence(key).toString()].activated.emit()
        QApplication.processEvents()
        assert current_screen(window) is ScreenId.HELP, key  # F1과 Ctrl+8이 그 화면이다
    for screen in (ScreenId.STATUS, ScreenId.LIVE):
        select_screen(window, screen)
        QApplication.processEvents()
        widget = screen_widget(window, screen)
        assert any(
            "처음 설정을 마치면" in label.text() and label.isVisibleTo(window)
            for label in widget.findChildren(QLabel)
        ), screen
        go = widget.findChild(QPushButton, "goPaper")
        assert go is not None
        assert go.text() == "모의매매로 가기"
        go.click()
        assert current_screen(window) is ScreenId.PAPER


@pytest.mark.scenario("K1")
def test_k1_skip_goes_to_the_first_step_screen_of_the_paper_screen(
    fresh: Callable[[], tuple[Rig, Any]],
) -> None:
    _rig, window = fresh()
    select_screen(window, ScreenId.HELP)
    skip = window.findChild(QPushButton, "guideSkip")
    assert skip is not None
    assert skip.text() == "건너뛰기"
    skip.click()
    assert current_screen(window) is ScreenId.PAPER
    setup = screen_widget(window, ScreenId.PAPER).setup
    assert setup.flow.current_number() == 1  # 단계 화면 S1


@pytest.mark.scenario("K2")
def test_k2_finishing_the_first_setup_goes_to_the_status_and_opens_the_paper_cards(
    fresh: Callable[[], tuple[Rig, Any]],
) -> None:
    rig, window = fresh()
    select_screen(window, ScreenId.PAPER)
    setup = screen_widget(window, ScreenId.PAPER).setup
    choose_first_setup(setup, AAA, BBB)
    fill_trade_fields(setup)
    start_first_setup(setup)
    rig.settle()
    apply_all(window, rig)
    assert current_screen(window) is ScreenId.STATUS  # 현황으로 간다
    select_screen(window, ScreenId.PAPER)
    paper = screen_widget(window, ScreenId.PAPER)
    for name in ("paperSetCard", "paperAccount", "paperRestartCard"):
        assert paper.findChild(object, name) is not None, name
    funds = settings_funds(rig)
    krw = paper.findChild(QLabel, "paperAccountKrw")
    assert krw is not None
    assert f"{int(funds):,}" in krw.text()  # 가상 원화 = 가상 자금
    settings = screen_widget(window, ScreenId.SETTINGS)
    names = {c.objectName() for c in settings.findChildren(QLineEdit) if c.objectName()}
    assert not any(n.startswith(("paperSet", "liveSet", "settingsBudget")) for n in names)
    texts = tree_texts(settings)
    for wanted in ("알림 보관 기간", "DB 백업", AUTOSTART_LABEL):  # 윈도우 시작 시 실행
        assert any(wanted in text for text in texts), wanted


def settings_funds(rig: Rig) -> D:
    conn = open_database(rig.db)
    try:
        row = conn.execute("SELECT value FROM settings WHERE key = 'paper_funds'").fetchone()
    finally:
        conn.close()
    return D(row[0])


# --- K3~K5: 모의매매 설정과 가상 자금 ---


@pytest.mark.scenario("K3")
def test_k3_stop_ratio_and_method_are_saved_while_running_and_funds_stay_dim(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=False)
    live.select(ScreenId.PAPER)
    assert not live.line(FUNDS).isEnabled()  # 가상 자금 칸이 흐리고 고칠 수 없다
    assert view(live).funds_editable is False
    set_line(live, "paperSetStopRatio", "7")
    live.find(QRadioButton, "paperSetMethod_mean_reversion").click()
    live.click("paperSetSave")
    assert result(live).ok is True
    saved = view(live).trade
    assert saved is not None
    assert saved.coin(AAA).stop_ratio == D(7)
    assert saved.coin(AAA).method is TradeMethod.MEAN_REVERSION
    run = live.rig.worker._trade()  # 다음 주문부터 쓰이는 값
    assert run is not None
    assert run.coin(AAA).stop_ratio == D(7)
    assert run.coin(AAA).method is TradeMethod.MEAN_REVERSION
    assert not live.line(FUNDS).isEnabled()


@pytest.mark.scenario("K4")
@pytest.mark.parametrize(("new", "krw"), [("1,300,000", "1200000"), ("700,000", "600000")])
def test_k4_funds_change_moves_the_paper_krw_by_the_difference_only(
    build: Callable[..., LiveWindow], new: str, krw: str
) -> None:
    live = build(
        paused=True, seed=seeds(holding_seed(AAA, "100", "1000"), set_krw("900000"))
    )  # 가상 자금 1,000,000원, 가상 원화 900,000원, 보유 KRW-AAA 100,000원어치
    live.select(ScreenId.PAPER)
    assert live.line(FUNDS).isEnabled()
    holdings_before = paper_account(live)[2]
    counted_before = rounds_counted(live)
    set_line(live, FUNDS, new)
    live.click("paperSetSave")
    assert result(live).ok is True
    now_krw, funds, holdings = paper_account(live)
    assert now_krw == D(krw)
    assert funds == D(new.replace(",", ""))  # 자산 변화의 바탕은 새 값
    assert holdings == holdings_before == {AAA: D(100)}  # 가상 보유는 그대로
    assert rounds_counted(live) == counted_before  # 센 회차 수도 그대로


@pytest.mark.scenario("K4")
def test_k4_a_funds_value_out_of_range_is_not_saved_and_says_the_range(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=True, seed=seeds(holding_seed(AAA, "100", "1000"), set_krw("900000")))
    live.select(ScreenId.PAPER)
    before = paper_rows(live)
    saves = len(live.rig.sink.of(SaveResult))
    set_line(live, FUNDS, "99,999")
    assert has_text(live, ScreenId.PAPER, "100,000원에서 100,000,000원 사이로 넣으세요.")
    assert not live.button("paperSetSave").isEnabled()  # 칸의 오류가 걷힐 때까지 저장되지 않는다
    assert len(live.rig.sink.of(SaveResult)) == saves
    assert paper_rows(live) == before
    assert paper_account(live)[0] == D(900000)


@pytest.mark.scenario("K5")
def test_k5_lowering_funds_below_the_floor_is_refused_and_the_floor_is_saved(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=True, seed=set_krw("50000"))  # 가상 원화 50,000원, 가상 자금 1,000,000원
    live.select(ScreenId.PAPER)
    before = paper_rows(live)
    stop_before = view(live).trade.coin(AAA).stop_ratio  # type: ignore[union-attr]
    set_line(live, FUNDS, "940,000")
    set_line(live, "paperSetStopRatio", str(int(stop_before) + 1))  # 다른 값도 저장되지 않는다
    live.click("paperSetSave")
    assert result(live).ok is False
    wanted = (
        "가상 자금을 줄이면 쓸 수 있는 가상 원화가 모자랍니다. "
        "줄일 수 있는 가장 작은 값은 950,000원입니다."
    )
    assert has_text(live, ScreenId.PAPER, wanted)
    assert paper_rows(live) == before
    assert paper_account(live)[:2] == (D(50000), D(1_000_000))
    set_line(live, FUNDS, "950,000")
    live.click("paperSetSave")
    assert result(live).ok is True
    assert paper_account(live)[:2] == (D(0), D(950_000))  # 가상 원화 0원


# --- K6~K9: 처음부터 다시 시작과 멈춤 ---


def open_orders_seed() -> Callable[[Any], None]:
    return seeds(
        holding_seed(AAA, "3", "1000"),
        order_seed(AAA, OrderSide.BUY, OrderKind.LIMIT, D(900), "1"),
        order_seed(AAA, OrderSide.BUY, OrderKind.LIMIT, D(800), "2"),
    )


def restart(live: LiveWindow, confirm: Confirm) -> None:
    live.window.set_confirm_handler(confirm)
    live.click("paperRestart")


@pytest.mark.scenario("K6")
def test_k6_cancel_changes_nothing_and_restart_clears_the_account_but_keeps_the_records(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=False, rounds=12, seed=open_orders_seed())
    live.select(ScreenId.PAPER)
    assert live.label("paperRoundsCounts") == "AAA 12/30회"
    assert live.rig.query("SELECT COUNT(*) FROM orders WHERE state = 'open'") == [(2,)]
    held = paper_account(live)[2]
    assert held == {AAA: D(3)}
    cells = {
        name: live.rig.query(f"SELECT * FROM {name} ORDER BY 1")
        for name in (*COUNTED, "paper_accounts")
    }
    cancel = Confirm(False)
    restart(live, cancel)
    assert [title for title, _ in cancel.asked] == [RESTART_CONFIRM_TITLE]
    body = cancel.asked[0][1]
    assert "걸린 모의 주문은 취소됩니다" in body
    assert "지난 거래와 보고서 기록은 지워지지 않습니다" in body
    for name, rows in cells.items():  # 취소를 누르면 아무것도 바뀌지 않는다
        assert live.rig.query(f"SELECT * FROM {name} ORDER BY 1") == rows, name
    before = row_counts(live)
    old_ids = {name: live.rig.query(f"SELECT id FROM {name}") for name in COUNTED}
    restart(live, Confirm(True))
    assert live.rig.query("SELECT COUNT(*) FROM orders WHERE state = 'open'") == [(0,)]  # 취소됨
    assert live.rig.query("SELECT COUNT(*) FROM paper_accounts") == [(0,)]
    assert live.rig.query("SELECT COUNT(*) FROM paper_holdings") == [(0,)]
    assert view(live).first_setup_done is False
    assert live.shown("paperSetup")  # 모의매매 화면이 단계 화면이다
    setup = screen_widget(live.window, ScreenId.PAPER).setup
    assert setup.flow.next.isEnabled()  # S1의 코인이 지금 저장된 값으로 채워져 있다
    setup.flow.next.click()
    budget = setup.findChild(QLineEdit, "firstSetupBudget")
    assert budget is not None
    assert budget.text() == "1,000,000"  # S2의 예산도 지금 저장된 값이다
    after = row_counts(live)
    for name in COUNTED:  # 기록은 지워지지 않는다(줄은 같거나 는다)
        assert after[name] >= before[name], name
        assert set(old_ids[name]) <= set(live.rig.query(f"SELECT id FROM {name}")), name
    assert live.rig.query("SELECT COUNT(*) FROM reports")[0][0] >= 12  # 보고서 기록이 그대로 있다
    assert "paper_reset" in [r[0] for r in live.rig.query("SELECT kind FROM setting_events")]
    live.select(ScreenId.HISTORY)
    live.select(ScreenId.REPORTS)  # 기록·보고서 화면이 그대로 열린다


def nav_item_is_dim(live: LiveWindow, screen: ScreenId) -> bool:
    """메뉴 줄의 그 메뉴가 흐린가(동적 속성 `locked`, 글 색은 `theme.TEXT_DISABLED`)."""
    item = live.find(QPushButton, f"menu_{screen.value}")
    return bool(item.property("locked"))


def lock_lines(live: LiveWindow) -> list[str]:
    if not live.shown("liveLock"):
        return []
    text = live.label("liveLockText")
    counts = live.label("liveLockCounts")
    assert text is not None
    return [text, *(counts.splitlines() if counts else [])]


def today(live: LiveWindow) -> TodayView:
    return live.rig.sink.of(TodayView)[-1]


@pytest.mark.scenario("K7")
def test_k7_after_the_restart_live_is_locked_and_finishing_the_setup_starts_a_new_account(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=False, rounds=30, seed=fill_seed(AAA, "-2000"))
    assert not nav_item_is_dim(live, ScreenId.LIVE)  # 고른 코인이 모두 N회를 채웠다
    assert today(live).realized_pnl == D(-2000)  # 다시 시작 앞의 체결이 오늘 손익에 있다
    live.select(ScreenId.PAPER)
    restart(live, Confirm(True))
    live.select(ScreenId.LIVE)
    # 단계 화면을 마치기 전에도 다시 시작 뒤 상태가 보인다: 흐린 사이드바, 잠금 글, 코인마다 0/N
    assert nav_item_is_dim(live, ScreenId.LIVE)
    assert lock_lines(live) == [LOCK_TEXT.format(30), "AAA 0/30회"]
    live.select(ScreenId.PAPER)
    setup = screen_widget(live.window, ScreenId.PAPER).setup
    fill_trade_fields(setup)
    start_first_setup(setup)
    live.settle()
    assert result(live).ok is True
    assert live.rig.query("SELECT COUNT(*) FROM paper_accounts") == [(1,)]  # 새 가상 계정
    krw, funds, holdings = paper_account(live)
    assert krw == funds == D(1_000_000)  # 가상 자금으로 만든다
    assert holdings == {}
    # 이 다시 시작이 건 사용자 멈춤이 풀린다
    assert live.rig.query("SELECT COUNT(*) FROM pauses WHERE released_utc IS NULL") == [(0,)]
    assert current_screen(live.window) is ScreenId.STATUS  # 현황으로 간다
    assert nav_item_is_dim(live, ScreenId.LIVE)  # 사이드바의 매매(실거래)가 흐리다
    live.select(ScreenId.LIVE)
    assert lock_lines(live) == [LOCK_TEXT.format(30), "AAA 0/30회"]  # 잠금 글과 코인마다 0/N
    assert today(live).realized_pnl == D(0)  # 하루 손실 한도 셈에 다시 시작 앞의 체결이 들지 않는다


@pytest.mark.scenario("K8")
def test_k8_restart_is_dim_while_live_runs_and_says_why(build: Callable[..., LiveWindow]) -> None:
    live = build(paused=False, mode=Mode.LIVE)
    live.select(ScreenId.PAPER)
    assert not live.button("paperRestart").isEnabled()
    assert live.label("paperRestartNote") == (
        "실거래 중에는 처음부터 다시 시작할 수 없습니다. 실거래를 끈 뒤에 하세요."
    )
    live.rig.worker.restart_paper_setup()  # 직접 불러도 아무것도 지워지지 않는다
    live.settle()
    assert live.rig.query("SELECT COUNT(*) FROM paper_accounts") == [(1,)]
    assert view(live).first_setup_done is True


@pytest.mark.scenario("K8")
def test_k8_an_order_that_cannot_be_cancelled_stops_the_restart_and_nothing_is_cleared(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=False, seed=open_orders_seed())
    live.rig.worker._cancel_order = lambda order: None  # type: ignore[method-assign]
    live.select(ScreenId.PAPER)
    cells = {name: live.rig.query(f"SELECT * FROM {name}") for name in (*COUNTED, "paper_accounts")}
    old_pauses = cells.pop("pauses")  # 다시 시작이 먼저 거는 사용자 멈춤 줄은 는다
    restart(live, Confirm(True))
    assert set(old_pauses) <= set(live.rig.query("SELECT * FROM pauses"))
    assert live.label("paperRestartMessage") == (
        "취소하지 못한 모의 주문이 있어 다시 시작하지 못했습니다. 잠시 뒤 다시 누르세요."
    )
    for name, rows in cells.items():
        assert live.rig.query(f"SELECT * FROM {name}") == rows, name
    assert view(live).first_setup_done is True
    # 이 다시 시작이 건 사용자 멈춤은 풀린다
    assert live.rig.query("SELECT COUNT(*) FROM pauses WHERE released_utc IS NULL") == [(0,)]


@pytest.mark.scenario("K8")
def test_k8_a_stopped_restart_keeps_a_pause_the_user_set_before(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=False, seed=open_orders_seed())
    live.rig.worker._cancel_order = lambda order: None  # type: ignore[method-assign]
    live.select(ScreenId.PAPER)
    live.click("paperPause")  # 사용자가 먼저 건 멈춤
    before = live.rig.query("SELECT * FROM pauses WHERE released_utc IS NULL")
    assert len(before) == 1
    restart(live, Confirm(True))
    assert live.rig.query("SELECT * FROM pauses WHERE released_utc IS NULL") == before
    assert live.rig.sink.of(TradeStatusView)[-1].user_paused is True


@pytest.mark.scenario("K9")
def test_k9_pause_and_resume_buttons_work_like_the_status_strip(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=False)
    live.select(ScreenId.PAPER)
    live.click("paperPause")
    assert live.rig.query("SELECT COUNT(*) FROM pauses WHERE released_utc IS NULL") == [(1,)]
    assert live.rig.sink.of(TradeStatusView)[-1].user_paused is True
    assert live.shown("resumeUserButton")  # 상태 띠도 같은 상태를 보인다
    live.click("paperResume")
    assert live.rig.query("SELECT COUNT(*) FROM pauses WHERE released_utc IS NULL") == [(0,)]
    live.click("pauseButton")  # 상태 띠의 단추
    assert live.rig.query("SELECT COUNT(*) FROM pauses WHERE released_utc IS NULL") == [(1,)]
    assert live.rig.sink.of(TradeStatusView)[-1].user_paused is True
    assert live.button("paperResume").isEnabled()  # 모의매매 화면도 같은 상태를 본다
    live.click("resumeUserButton")
    assert live.rig.sink.of(TradeStatusView)[-1].user_paused is False


@pytest.mark.scenario("K9")
def test_k9_the_paper_buttons_are_dim_while_live_runs(build: Callable[..., LiveWindow]) -> None:
    live = build(paused=False, mode=Mode.LIVE)
    live.select(ScreenId.PAPER)
    assert not live.button("paperPause").isEnabled()
    assert not live.button("paperResume").isEnabled()
    assert live.label("paperPauseLiveNote") == "지금은 실거래가 돌고 있습니다."


# --- K10~K13: 실거래 매매 설정 ---


@pytest.mark.scenario("K10")
def test_k10_the_live_form_starts_as_a_copy_and_the_two_sets_of_values_stay_apart(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=False, coins=(AAA, BBB), live=None, method=TradeMethod.TREND)
    assert live.rig.query("SELECT value FROM settings WHERE key = 'live_trade_saved'") == []
    live.select(ScreenId.LIVE)
    assert (
        live.line("liveSetBudget").text() == ""
    )  # 예산, 코인별 투자 비율, 하루 손실 한도는 비어 있다
    assert live.line("liveSetDailyLoss").text() == ""
    assert live.line(f"liveSetCoinRatio_{AAA}").text() == ""
    assert live.find(QRadioButton, "liveSetMethod_trend").isChecked()  # 모의매매의 값이 채워져 있다
    assert live.label("liveSetCopiedNote") is not None  # 복사한 시작값이라는 글
    copied = live.find(QLabel, "liveSetCopiedNote").text()
    assert "복사한 시작값" in copied
    paper_before = paper_rows(live)
    live.click("liveSetSave")
    assert result(live).ok is True
    keys = settings_rows(live)
    assert keys["live_trade_saved"] == "1"  # `live_` 키가 쓰이고 `live_trade_saved`가 생긴다
    assert any(key.startswith("live_coin_") for key in keys)
    assert live.label("liveSetCopiedNote") is None
    assert paper_rows(live) == paper_before  # 모의매매 값은 그대로다
    # 모의매매의 방식을 고쳐도 실거래 값은 그대로다
    live.select(ScreenId.PAPER)
    live.find(QRadioButton, "paperSetMethod_mean_reversion").click()
    live.click("paperSetSave")
    assert result(live).ok is True
    saved = live.rig.sink.of(LiveTradeView)[-1].settings.trade
    assert saved is not None
    assert saved.coin(AAA).method is TradeMethod.TREND
    assert view(live).trade.coin(AAA).method is TradeMethod.MEAN_REVERSION  # type: ignore[union-attr]
    # 실거래 값을 고쳐도 모의매매 값은 그대로다
    paper_after = paper_rows(live)
    live.select(ScreenId.LIVE)
    set_line(live, "liveSetStopRatio", "9")
    live.click("liveSetSave")
    assert result(live).ok is True
    assert paper_rows(live) == paper_after
    stored = live.rig.sink.of(LiveTradeView)[-1].settings.trade
    assert stored is not None
    assert stored.coin(AAA).stop_ratio == D(9)


@pytest.mark.scenario("K11")
@pytest.mark.parametrize("has_live", [True, False], ids=["with-live-values", "without-live-values"])
def test_k11_the_first_start_of_this_version_copies_the_paper_values_to_live(
    qapp: Any, has_live: bool
) -> None:
    from acceptance.test_keep_settings import VERSION_COPY, start

    root = resolve_app_paths().root
    db = root / "data" / "app.db"
    build_release_db(db, "1.1.2")
    live_keys = ("live_budget", f"live_coin_ratio:{AAA}", f"live_coin_ratio:{BBB}")
    conn = open_database(db)
    try:
        if not has_live:
            conn.execute(
                "DELETE FROM settings WHERE key IN (?, ?, ?, ?)",
                (*live_keys, "live_daily_loss_limit"),
            )
            conn.commit()
        before = dict(conn.execute("SELECT key, value FROM settings").fetchall())
    finally:
        conn.close()
    assert start(qapp) == 0
    conn = open_database(db)
    try:
        after = dict(conn.execute("SELECT key, value FROM settings").fetchall())
    finally:
        conn.close()
    copies = [p for p in (root / "backups").iterdir() if VERSION_COPY.fullmatch(p.name)]
    assert len(copies) == 1  # `before-v…db`가 생긴다
    if has_live:
        assert after["live_trade_saved"] == "1"
        for key in (*live_keys, "live_daily_loss_limit"):
            assert after[key] == before[key], key  # 실거래의 예산, 비율, 하루 손실 한도는 그대로다
        assert after["live_coins"] == after["coins"]  # 나머지는 켠 때의 모의매매 값을 복사한 것이다
        for market in (AAA, BBB):
            assert (
                after[f"live_coin_trade_method:{market}"] == before[f"coin_trade_method:{market}"]
            )
            assert after[f"live_coin_stop_ratio:{market}"] == before[f"coin_stop_ratio:{market}"]
    else:
        assert "live_trade_saved" not in after  # 실거래 설정이 없던 DB는 복사하지 않는다
        assert not [key for key in after if key.startswith("live_coin_")]


@pytest.mark.scenario("K12")
def test_k12_paused_live_saves_every_value(build: Callable[..., LiveWindow]) -> None:
    live = build(paused=True, mode=Mode.LIVE)
    live.select(ScreenId.LIVE)
    paper_before = paper_rows(live)
    set_line(live, "liveSetBudget", "150,000")
    set_line(live, f"liveSetCoinRatio_{AAA}", "100")
    set_line(live, "liveSetStopRatio", "8")
    set_line(live, "liveSetDailyLoss", "4,000")
    live.find(QRadioButton, "liveSetCount_500").click()
    live.click("liveSetSave")
    assert result(live).ok is True
    saved = live.rig.sink.of(LiveTradeView)[-1].settings
    assert saved.live is not None
    assert saved.live.budget == D(150_000)
    assert saved.live.daily_loss_limit == D(4000)
    assert saved.trade is not None
    assert saved.trade.coin(AAA).stop_ratio == D(8)
    assert saved.trade.coin(AAA).candle_count == 500
    assert paper_rows(live) == paper_before  # 모의매매 값은 그대로다


@pytest.mark.scenario("K12")
def test_k12_running_live_dims_budget_and_ratios_but_saves_the_rest_for_the_next_round(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=False, mode=Mode.LIVE)
    live.select(ScreenId.LIVE)
    assert not live.line(
        "liveSetBudget"
    ).isEnabled()  # 예산과 코인별 투자 비율 칸이 흐려 고칠 수 없다
    assert not live.line(f"liveSetCoinRatio_{AAA}").isEnabled()
    assert live.line("liveSetStopRatio").isEnabled()
    paper_before = paper_rows(live)
    set_line(live, "liveSetStopRatio", "8")
    set_line(live, "liveSetDailyLoss", "4,000")
    live.find(QRadioButton, "liveSetCount_500").click()
    live.click("liveSetSave")
    assert result(live).ok is True
    saved = live.rig.sink.of(LiveTradeView)[-1].settings
    assert saved.live is not None
    assert saved.live.budget == D(100_000)  # 예산은 그대로다
    assert saved.live.daily_loss_limit == D(4000)
    assert saved.trade is not None
    assert saved.trade.coin(AAA).stop_ratio == D(8)
    run = live.rig.worker._trade()  # 다음 회차부터 쓰인다
    assert run is not None
    assert run.coin(AAA).stop_ratio == D(8)
    assert paper_rows(live) == paper_before


@pytest.mark.scenario("K13")
def test_k13_a_budget_over_the_account_total_is_refused_and_a_lower_one_does_not_read_it(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(
        paused=True, mode=Mode.LIVE, krw=D(200_000), holdings={"AAA": (D(50), D(1000))}
    )  # 원화 200,000원과 KRW-AAA 50개(현재가 1,000원)
    live.select(ScreenId.LIVE)
    set_line(live, "liveSetBudget", "250,000")
    live.click("liveSetSave")
    assert result(live).ok is True  # 250,000원은 저장된다
    assert live.rig.query("SELECT value FROM settings WHERE key = 'live_budget'") == [("250000",)]
    set_line(live, "liveSetBudget", "300,000")
    live.click("liveSetSave")
    assert result(live).ok is False
    wanted = (
        "실거래 예산이 원화 잔고와 보유 평가 금액의 합보다 큽니다(예산 300,000원, 합 250,000원)"
    )
    assert has_text(live, ScreenId.LIVE, wanted)
    assert live.rig.query("SELECT value FROM settings WHERE key = 'live_budget'") == [("250000",)]
    # 예산을 줄이는 저장은 계정을 읽지 않는다
    reads = len(live.rig.upbit_calls())
    set_line(live, "liveSetBudget", "200,000")
    live.click("liveSetSave")
    assert result(live).ok is True
    assert len(live.rig.upbit_calls()) == reads


@pytest.mark.scenario("K13")
def test_k13_an_unreadable_account_does_not_save_the_raised_budget(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=True, mode=Mode.LIVE, krw=D(200_000))
    live.select(ScreenId.LIVE)
    live.rig.upbit.script(Reply(401, "no_authorization_ip"), method="GET", path="/v1/accounts")
    set_line(live, "liveSetBudget", "150,000")
    live.click("liveSetSave")
    assert result(live).ok is False
    assert has_text(live, ScreenId.LIVE, CONNECT.format("IP 미등록"))
    assert live.rig.query("SELECT value FROM settings WHERE key = 'live_budget'") == [("100000",)]


# --- K14: 모의 회차가 모자란 코인 ---


def two_coins_rounds(conn: sqlite3.Connection) -> None:
    from fakes.live_rig import seed_rounds

    seed_rounds(conn, BBB, 3, TradeMethod.TREND)


@pytest.mark.scenario("K14")
def test_k14_a_coin_or_method_without_enough_paper_rounds_is_refused_while_live_runs(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=False, mode=Mode.LIVE, coins=(AAA,), seed=two_coins_rounds)
    live.select(ScreenId.LIVE)
    now = view(live)
    base = LiveTradeSettings(now.coins, now.candle_unit, now.trade, now.live)
    assert base.trade is not None
    # 코인 KRW-BBB를 더함(KRW-BBB의 모의 회차는 3/30이다)
    more = LiveTradeSettings((AAA, BBB), base.candle_unit, _with_coin(base.trade, BBB), base.live)
    live.rig.worker.save_live_settings(more)
    live.settle()
    assert result(live).ok is False
    assert "BBB의 모의 회차가 모자랍니다(3/30)" in " ".join(result(live).field_errors.values())
    # KRW-AAA의 매매 방식을 모의에서 센 적이 없는 방식으로 바꿈
    coin = replace(base.trade.coin(AAA), method=TradeMethod.MEAN_REVERSION)
    trade = replace(base.trade, coin_settings={**base.trade.coin_settings, AAA: coin})
    live.rig.worker.save_live_settings(
        LiveTradeSettings(base.coins, base.candle_unit, trade, base.live)
    )
    live.settle()
    assert result(live).ok is False
    assert "모의 회차가 모자랍니다(0/30)" in " ".join(result(live).field_errors.values())
    assert live.rig.query("SELECT value FROM settings WHERE key = 'live_coins'") == []


def _with_coin(trade: Any, market: str) -> Any:
    coin = trade.coin(AAA)
    ratios = {**trade.coin_ratios, market: D(0)}
    return replace(trade, coin_ratios=ratios, coin_settings={**trade.coin_settings, market: coin})


@pytest.mark.scenario("K14")
def test_k14_live_pause_and_resume_work_and_the_live_screen_has_no_restart(
    build: Callable[..., LiveWindow],
) -> None:
    live = build(paused=False, mode=Mode.LIVE)
    live.select(ScreenId.LIVE)
    assert not [
        b
        for b in screen_widget(live.window, ScreenId.LIVE).findChildren(QPushButton)
        if "다시 시작" in b.text()
    ]  # 실거래 화면에는 '처음부터 다시 시작'이 없다
    live.click("livePause")
    assert live.rig.sink.of(TradeStatusView)[-1].user_paused is True
    live.click("liveResume")
    assert live.rig.sink.of(TradeStatusView)[-1].user_paused is False
    status = live.rig.sink.of(LiveStatusView)[-1]
    assert status.mode is Mode.LIVE
