"""판 1.3.0 화면 개편의 백엔드 읽기 값(명세 3.1의 B1~B5). 가짜 시계, 만든 값만 쓴다."""

import sys
import types
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes.appearance import FakeAppearance
from fakes.live_rig import AAA, BBB, LiveRig, live_rig_builder

from coin_report_trader.app import appearance
from coin_report_trader.app.overview_flow import RECENT_FILLS, todo_items
from coin_report_trader.core import (
    AlertCategory,
    AlertsView,
    AppearancePort,
    AppMode,
    FillRecord,
    LiveStatusView,
    Mode,
    OrderKind,
    OrderPlan,
    OrderReason,
    OrderSide,
    RoundNowView,
    TodayView,
    TradeStatusView,
)
from coin_report_trader.core.views import AlertView
from coin_report_trader.storage import alerts as alert_store
from coin_report_trader.storage import trading as trade_store

AT = datetime(2026, 1, 5, 1, tzinfo=UTC)


@pytest.fixture
def build(tmp_path: Path) -> Iterator[Callable[..., LiveRig]]:
    yield from live_rig_builder(tmp_path)


def started(rig: LiveRig) -> LiveRig:
    rig.start()
    return rig


# --- B1: 코인별 실거래까지 ---------------------------------------------------------------------


def test_progress_has_the_counts_remaining_and_the_expected_time_per_coin(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(coins=(AAA, BBB), rounds=12, paused=False))
    view = rig.sink.of(LiveStatusView)[-1]
    now = rig.clock.now()
    by_coin = {item.market: item for item in view.progress}
    assert list(by_coin) == [AAA, BBB]
    for item in by_coin.values():
        assert (item.count, item.target, item.remaining) == (12, 30, 18)
        assert item.expected_utc == now + timedelta(hours=18)  # 남은 횟수 × 회차 주기(60분)
    # 켜는 조건(`counts`)과 같은 센 수와 N이다
    assert view.counts == tuple((c, 12, 30) for c in (AAA, BBB))


def test_progress_is_complete_without_an_expected_time_when_n_is_filled(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(rounds=30, paused=False))
    (item,) = rig.sink.of(LiveStatusView)[-1].progress
    assert (item.count, item.target, item.remaining, item.expected_utc) == (30, 30, 0, None)


def test_progress_counts_each_coin_on_its_own(build: Callable[..., LiveRig]) -> None:
    def fewer_bbb(conn: Any) -> None:
        conn.execute("DELETE FROM reports WHERE market = ? AND id % 2 = 0", (BBB,))
        conn.commit()

    rig = started(build(coins=(AAA, BBB), rounds=30, paused=False, seed=fewer_bbb))
    by_coin = {item.market: item for item in rig.sink.of(LiveStatusView)[-1].progress}
    assert by_coin[AAA].remaining == 0
    assert by_coin[BBB].remaining == by_coin[BBB].target - by_coin[BBB].count
    assert by_coin[BBB].count < 30


def test_progress_hits_are_the_judged_direction_counts(build: Callable[..., LiveRig]) -> None:
    rig = started(build(rounds=12, paused=False))
    (item,) = rig.sink.of(LiveStatusView)[-1].progress
    assert 0 <= item.hits <= item.countable <= item.count


# --- B2: 최근 체결 3건 -------------------------------------------------------------------------


def fills_seed(count: int) -> Callable[[Any], None]:
    def seed(conn: Any) -> None:
        for index in range(count):
            side = OrderSide.BUY if index % 2 == 0 else OrderSide.SELL
            plan = OrderPlan(
                AAA, side, OrderKind.MARKET, OrderReason.JUDGMENT, None, Decimal(1), Decimal(1)
            )
            order = trade_store.insert_order(
                conn, plan, mode=Mode.PAPER, uid=f"u{index}", round_id=None,
                created_at=AT, judged_until=AT,
            )  # fmt: skip
            account = trade_store.read_paper_account(conn, Mode.PAPER)
            assert account is not None
            fill = FillRecord(
                0, order.order_id, Mode.PAPER, AAA, side, Decimal(100 + index),
                Decimal(index + 1), Decimal(0), None, AT + timedelta(minutes=index),
            )  # fmt: skip
            trade_store.record_fill(conn, fill, account)

    return seed


def today(rig: LiveRig) -> TodayView:
    return rig.sink.of(TodayView)[-1]


def test_the_latest_three_fills_come_latest_first(build: Callable[..., LiveRig]) -> None:
    rig = started(build(paused=False, seed=fills_seed(5)))
    fills = today(rig).recent_fills
    assert RECENT_FILLS == 3
    assert len(fills) == 3
    assert [f.filled_utc for f in fills] == [AT + timedelta(minutes=m) for m in (4, 3, 2)]
    assert [f.price for f in fills] == [Decimal(104), Decimal(103), Decimal(102)]
    assert [f.qty for f in fills] == [Decimal(5), Decimal(4), Decimal(3)]
    assert [f.side for f in fills] == [OrderSide.BUY, OrderSide.SELL, OrderSide.BUY]
    assert {f.market for f in fills} == {AAA}


def test_no_fills_is_an_empty_list(build: Callable[..., LiveRig]) -> None:
    rig = started(build(paused=False))
    assert today(rig).recent_fills == ()


# --- B3: 해야 할 일 ----------------------------------------------------------------------------


def alert(
    index: int, category: AlertCategory, *, seen: bool = False, mode: Mode = Mode.PAPER
) -> AlertView:
    return AlertView(
        index, AT + timedelta(minutes=index), mode, category, f"A-{index}", AAA, f"글{index}",
        seen=seen,
    )  # fmt: skip


def test_only_unseen_error_alerts_of_this_mode_are_todos_newest_first() -> None:
    alerts = [
        alert(1, AlertCategory.ERROR),
        alert(2, AlertCategory.TRADE),
        alert(3, AlertCategory.ERROR),
        alert(4, AlertCategory.OTHER),
        alert(5, AlertCategory.ERROR, seen=True),
        alert(6, AlertCategory.ERROR, mode=Mode.LIVE),
    ]
    todos = todo_items(alerts, Mode.PAPER)
    assert [t.alert_id for t in todos] == [3, 1]
    assert (todos[0].text, todos[0].code, todos[0].coin) == ("글3", "A-3", AAA)
    assert todo_items([], Mode.PAPER) == ()
    assert todo_items([alert(2, AlertCategory.TRADE)], Mode.PAPER) == ()


def test_alerts_view_carries_the_todos(build: Callable[..., LiveRig]) -> None:
    def seed(conn: Any) -> None:
        for category, code in (
            (AlertCategory.ERROR, "A-23"),
            (AlertCategory.TRADE, "A-28"),
            (AlertCategory.OTHER, "A-20"),
        ):
            alert_store.insert_alert(
                conn, created_at=AT, mode=Mode.PAPER, category=category, code=code, coin=None,
                text=f"{code}의 글",
            )  # fmt: skip

    rig = started(build(paused=False, seed=seed))
    view = rig.sink.of(AlertsView)[-1]
    assert [t.code for t in view.todos] == ["A-23"]
    empty = started_empty_todos(build)
    assert empty == ()


def started_empty_todos(build: Callable[..., LiveRig]) -> tuple[Any, ...]:
    rig = started(build(paused=False))
    return rig.sink.of(AlertsView)[-1].todos


# --- 멈춤일 때 다음 회차는 없음 ---------------------------------------------------------------


def test_next_round_is_none_while_paused_and_back_after_the_pause(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build(paused=False))
    assert rig.sink.of(RoundNowView)[-1].next_round_utc is not None
    assert rig.sink.of(TradeStatusView)[-1].next_round_utc is not None
    rig.worker.pause()
    rig.settle()
    assert rig.sink.of(RoundNowView)[-1].next_round_utc is None
    assert rig.sink.of(RoundNowView)[-1].paused is True
    assert rig.sink.of(TradeStatusView)[-1].next_round_utc is None
    rig.worker.resume_user()
    rig.settle()
    assert rig.sink.of(RoundNowView)[-1].next_round_utc is not None
    assert rig.sink.of(TradeStatusView)[-1].next_round_utc is not None


def test_next_round_is_none_while_paused_from_the_start(build: Callable[..., LiveRig]) -> None:
    rig = started(build(paused=True))
    assert rig.sink.of(RoundNowView)[-1].next_round_utc is None


# --- B5: Windows 앱 모드 -----------------------------------------------------------------------


def test_the_fake_appearance_follows_the_port() -> None:
    port: AppearancePort = FakeAppearance("light")
    assert port.read() == "light"
    fake = FakeAppearance()
    assert fake.read() == "dark"
    fake.mode = "light"
    assert fake.read() == "light"


def fake_winreg(monkeypatch: pytest.MonkeyPatch, value: object) -> list[str]:
    calls: list[str] = []
    module = types.ModuleType("winreg")
    module.HKEY_CURRENT_USER = "HKCU"  # type: ignore[attr-defined]
    module.KEY_READ = 1  # type: ignore[attr-defined]

    class Key:
        def __enter__(self) -> "Key":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    def open_key(root: str, path: str, reserved: int, access: int) -> Key:
        calls.append(f"open {root} {path}")
        assert access == module.KEY_READ  # type: ignore[attr-defined]
        return Key()

    def query(key: Key, name: str) -> tuple[object, int]:
        calls.append(f"query {name}")
        if isinstance(value, Exception):
            raise value
        return value, 4

    module.OpenKey = open_key  # type: ignore[attr-defined]
    module.QueryValueEx = query  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "winreg", module)
    monkeypatch.setattr(sys, "platform", "win32")
    return calls


@pytest.mark.parametrize(
    ("value", "expected"),
    [(1, "light"), (0, "dark"), (2, "dark"), ("1", "dark"), (True, "dark"), (None, "dark")],
)
def test_the_windows_reader_maps_the_registry_value(
    monkeypatch: pytest.MonkeyPatch, value: object, expected: AppMode
) -> None:
    calls = fake_winreg(monkeypatch, value)
    assert appearance.WindowsAppearance().read() == expected
    # 읽기만 한다: 열기와 값 읽기 둘뿐이고, 그 키와 값 이름이다
    assert calls == [
        "open HKCU Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize",
        "query AppsUseLightTheme",
    ]


@pytest.mark.parametrize("error", [FileNotFoundError("x"), OSError("x"), PermissionError("x")])
def test_the_windows_reader_is_dark_when_it_cannot_read(
    monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    fake_winreg(monkeypatch, error)
    assert appearance.WindowsAppearance().read() == "dark"


def test_the_windows_reader_is_dark_and_touches_nothing_off_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setitem(sys.modules, "winreg", types.ModuleType("winreg"))  # 열면 AttributeError
    assert appearance.WindowsAppearance().read() == "dark"
