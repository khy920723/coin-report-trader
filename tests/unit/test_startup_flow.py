"""4단계 잇기(M4 명세 4절 9번): 켜는 차례(3.4), 놓친 회차와 예정 시각(3.5), 절전에서 돌아옴(3.6).

자료 스레드, 가짜 실행기, 가짜 시세, 가짜 시계로 본다(진짜 `claude`와 거래소는 부르지 않는다).
값은 모두 만든 값이다(코인 `KRW-AAA`, `KRW-BBB`, 현재가 100, 60분봉). 시계는 `advance`와
`suspend`로만 옮긴다.
"""

import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes.clock import DEFAULT_START, FakeClock
from fakes.quote import PRICE as PRICE_KIND
from fakes.trade_rig import (
    AAA,
    BBB,
    HOUR,
    SAFETY,
    THIS_HOUR,
    Rig,
    holding_seed,
    rig_builder,
    rounds,
)

from coin_report_trader.core import (
    ErrorPauseCause,
    Mode,
    PauseKind,
    QuoteError,
    StartupStep,
    TradeStatusView,
)
from coin_report_trader.core.texts import (
    ERROR_BLOCKED,
    ERROR_NETWORK,
    ERROR_TIMEOUT,
    STAGE_DUE_SAVE,
    error_unknown_exchange,
)
from coin_report_trader.storage import trading as trade_store
from coin_report_trader.storage.database import open_database
from coin_report_trader.storage.settings import read_round_last_due, write_round_last_due


@pytest.fixture
def build(tmp_path: Path) -> Iterator[Callable[..., Rig]]:
    yield from rig_builder(tmp_path)


ALL_STEPS = [
    StartupStep.NETWORK,
    StartupStep.RECONCILE,
    StartupStep.STOP_CHECK,
    StartupStep.MISSED,
]


def at_twenty() -> FakeClock:
    """봉 마감(UTC 03:00)에서 20분 지난 때: 03:00의 봉은 끝났고 04:00은 아직이다."""
    return FakeClock(DEFAULT_START + timedelta(minutes=20))


def steps(rig: Rig) -> list[tuple[Any, bool]]:
    return [(s.starting_step, s.starting_retry) for s in rig.sink.of(TradeStatusView)]


def distinct(items: list[Any]) -> list[Any]:
    out: list[Any] = []
    for item in items:
        if not out or out[-1] != item:
            out.append(item)
    return out


def wait_pending(rig: Rig) -> None:
    deadline = time.monotonic() + SAFETY
    while rig.worker._pending and time.monotonic() < deadline:
        time.sleep(0.005)
    assert not rig.worker._pending
    rig.settle()


def last_due(rig: Rig) -> datetime | None:
    conn = open_database(rig.db)
    try:
        return read_round_last_due(conn)
    finally:
        conn.close()


def seed_last_due(moment: datetime) -> Callable[[Any], None]:
    def seed(conn: Any) -> None:
        write_round_last_due(conn, moment)

    return seed


def network_fail(rig: Rig, count: int, error: str = ERROR_NETWORK) -> None:
    rig.quote.script(*[QuoteError(error)] * count, kind=PRICE_KIND, market=AAA)



# --- 3.4 켠 직후의 차례 ------------------------------------------------------------------------


def test_the_startup_sequence_goes_network_reconcile_stop_check_and_ends(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    rig.start()
    order = distinct([step for step, _ in steps(rig) if step is not None])
    assert order == ALL_STEPS
    assert [r for _, r in steps(rig)].count(True) == 0
    assert rig.status().starting_step is None


def test_the_network_check_reads_one_price_and_stops_at_the_first_success(
    build: Callable[..., Rig],
) -> None:
    rig = build(coins=(AAA, BBB))
    rig.start()
    markets = [r.market for r in rig.quote.price_requests()]
    # 네트워크 확인은 첫 코인 하나만 읽고, 이어 손절 점검이 코인마다 읽는다
    assert markets[:3] == [AAA, AAA, BBB]


def test_the_network_check_goes_on_to_the_next_coin_after_a_failure(
    build: Callable[..., Rig],
) -> None:
    rig = build(coins=(AAA, BBB))
    network_fail(rig, 1)
    rig.start()
    markets = [r.market for r in rig.quote.price_requests()]
    assert markets[:2] == [AAA, BBB]
    assert rig.status().starting_step is None  # 둘째 코인을 읽어 성공했다


def test_a_failed_network_check_retries_after_60_seconds_in_the_error_color(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    network_fail(rig, 2)
    rig.start()
    status = rig.status()
    assert (status.starting_step, status.starting_retry) == (StartupStep.NETWORK, True)
    assert rig.orders() == []
    rig.advance(59)
    assert rig.status().starting_step is StartupStep.NETWORK
    rig.advance(1)  # 60초 뒤 다시 한다(둘째 실패)
    assert (rig.status().starting_step, rig.status().starting_retry) == (StartupStep.NETWORK, True)
    rig.advance(60)  # 셋째에 성공해 끝난다
    assert rig.status().starting_step is None
    assert rig.status().starting_retry is False


def test_five_failures_in_a_row_make_one_a21_and_the_retries_go_on(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    network_fail(rig, 7, ERROR_TIMEOUT)
    rig.start()
    for _ in range(3):
        rig.advance(60)
    assert "A-21" not in rig.codes()  # 네 번째 실패까지는 없다
    rig.advance(60)  # 다섯 번째 실패
    assert rig.codes().count("A-21") == 1
    alert = next(a for a in rig.alerts() if a.code == "A-21")
    assert alert.detail.stage == "네트워크 확인"
    assert alert.detail.error_name == ERROR_TIMEOUT
    assert "5번" in alert.detail.content
    assert alert.coin is None
    rig.advance(60)
    rig.advance(60)  # 여섯째와 일곱째 실패도 A-21을 더하지 않는다
    assert rig.codes().count("A-21") == 1
    assert rig.status().starting_step is StartupStep.NETWORK
    rig.advance(60)  # 여덟째는 성공한다
    assert rig.status().starting_step is None


def test_a_blocked_error_in_the_network_check_is_an_error_pause_with_a23(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    rig.quote.script(QuoteError(ERROR_BLOCKED, 120.0), kind=PRICE_KIND, market=AAA)
    rig.start()
    status = rig.status()
    assert status.error_paused is True
    assert status.error_cause is ErrorPauseCause.EXCHANGE
    assert status.starting_step is None
    alert = next(a for a in rig.alerts() if a.code == "A-23")
    assert alert.detail.stage == "네트워크 확인"
    rig.advance(3600)
    assert rounds(rig) == []  # 오류 멈춤이라 차례도 회차도 없다
    assert len(rig.quote.price_requests()) == 1


def test_an_unlisted_exchange_error_is_an_a24_and_the_sequence_goes_on(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    name = error_unknown_exchange(418)
    rig.quote.script(QuoteError(name), kind=PRICE_KIND, market=AAA)
    rig.start()
    alert = next(a for a in rig.alerts() if a.code == "A-24")
    detail = alert.detail
    assert (detail.stage, detail.error_name, alert.coin) == ("네트워크 확인", name, AAA)
    assert detail.content == "네트워크 확인에서 거래소가 목록에 없는 오류를 냈습니다."
    assert detail.after == "거래소가 답했으므로 네트워크는 이어진 것으로 보고 다음 단계로 갑니다."
    order = distinct([step for step, _ in steps(rig) if step is not None])
    assert order == ALL_STEPS
    assert rig.status().error_paused is False


def test_the_stop_check_waits_for_the_network_check(build: Callable[..., Rig]) -> None:
    rig = build(seed=holding_seed(AAA, "100", "100"))
    network_fail(rig, 1)
    rig.quote.set_prices({AAA: Decimal(90)})  # 손절선 95 아래
    rig.start()
    assert rig.orders() == []  # 네트워크 확인이 끝나기 전에는 주문하지 않는다
    rig.advance(60)
    assert [o[3] for o in rig.orders()] == ["stop_loss"]


def test_a_live_reconcile_that_fails_does_not_hold_the_sequence(
    build: Callable[..., Rig], monkeypatch: pytest.MonkeyPatch
) -> None:
    """실거래의 대조가 실패하면 다음 1분 점검에서 다시 하고(M5 명세 3.6.5) 차례는 막지 않는다."""
    rig = build()
    monkeypatch.setattr(rig.worker, "_mode_is_live", lambda: True)
    monkeypatch.setattr(rig.worker, "_reconcile", lambda: False)
    rig.start()
    order = distinct([step for step, _ in steps(rig) if step is not None])
    assert order == ALL_STEPS  # 손절 점검과 놓친 회차 단계까지 간다
    assert [r for _, r in steps(rig)].count(True) == 0  # 다시 하는 칸이 없다
    assert rig.status().starting_step is None
    assert rig.worker._seq is None


def test_the_minute_check_waits_while_the_network_check_of_a_standby_return_fails(
    build: Callable[..., Rig],
) -> None:
    rig = build(seed=holding_seed(AAA, "100", "100"))
    rig.start()
    rig.round()  # 1분 점검의 때가 정해져 있다
    rig.quote.set_prices({AAA: Decimal(90)})  # 손절선 95 아래
    network_fail(rig, 1)
    rig.clock.suspend(200)  # 절전에서 돌아옴: 1분 점검의 때가 이미 지났다
    rig.settle()
    assert rig.status().starting_step is StartupStep.NETWORK
    assert rig.orders() == []  # 네트워크 확인이 끝나기 전에는 1분 점검의 주문이 없다
    rig.advance(60)  # 다시 한 네트워크 확인이 성공하고 손절 점검이 돈다
    assert [o[3] for o in rig.orders()] == ["stop_loss"]


def test_a_failed_reconcile_still_runs_the_stop_check_and_retries_the_reconcile(
    build: Callable[..., Rig], monkeypatch: pytest.MonkeyPatch
) -> None:
    rig = build(seed=holding_seed(AAA, "100", "100"))
    rig.quote.set_prices({AAA: Decimal(90)})  # 손절선 95 아래
    results = [False, False, True]
    monkeypatch.setattr(rig.worker, "_reconcile", lambda: results.pop(0))
    rig.start()
    assert [o[3] for o in rig.orders()] == ["stop_loss"]  # 대조가 실패해도 손절 점검은 한다
    status = rig.status()
    assert (status.starting_step, status.starting_retry) == (StartupStep.RECONCILE, True)
    rig.advance(60)
    assert rig.status().starting_step is StartupStep.RECONCILE  # 다시 실패
    rig.advance(60)
    assert results == []
    assert rig.status().starting_step is None  # 셋째에 성공해 끝났다


# --- 3.5 마지막 예정 시각과 놓친 회차 ------------------------------------------------------------


def test_every_round_time_writes_the_last_due_time(build: Callable[..., Rig]) -> None:
    rig = build()
    rig.start()
    assert last_due(rig) is None  # 켠 직후에는 쓰지 않는다
    rig.round()
    assert last_due(rig) == THIS_HOUR + timedelta(hours=1)
    rig.round()
    assert last_due(rig) == THIS_HOUR + timedelta(hours=2)


def test_the_last_due_time_is_written_during_a_user_pause_and_a_round_is_not_run(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    rig.start()
    rig.worker.pause()
    rig.settle()
    rig.round()
    assert rounds(rig) == []
    assert last_due(rig) == THIS_HOUR + timedelta(hours=1)


def test_the_last_due_time_is_written_during_a_blocked_error_pause(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    rig.quote.script(QuoteError(ERROR_BLOCKED, 120.0), kind=PRICE_KIND, market=AAA)
    rig.start()
    assert rig.status().error_paused is True
    before = len(rig.quote.requests)
    rig.advance(3610)  # 04:00의 (라)
    assert last_due(rig) == THIS_HOUR + timedelta(hours=1)
    rig.advance(3600)  # 05:00의 (라)
    assert last_due(rig) == THIS_HOUR + timedelta(hours=2)
    assert len(rig.quote.requests) == before  # 공개 시세 요청은 하나도 내지 않는다


def test_a_missed_round_runs_once_with_the_latest_close_and_the_missed_trigger(
    build: Callable[..., Rig],
) -> None:
    ten = THIS_HOUR - timedelta(hours=1)  # 마지막 예정 시각: 02:00
    rig = build(clock=at_twenty(), seed=seed_last_due(ten))
    rig.start()
    assert rounds(rig) == [(1, "done")]
    assert rig.query('SELECT "trigger", close_utc FROM rounds') == [
        ("missed", "2026-01-05T03:00:00Z")
    ]
    assert last_due(rig) == THIS_HOUR


def test_many_missed_bars_run_one_round(build: Callable[..., Rig]) -> None:
    rig = build(clock=at_twenty(), seed=seed_last_due(THIS_HOUR - timedelta(hours=5)))
    rig.start()
    assert rounds(rig) == [(1, "done")]
    assert [t for (t,) in rig.query('SELECT "trigger" FROM rounds')] == ["missed"]


def test_no_missed_round_when_the_last_due_time_is_the_latest_close(
    build: Callable[..., Rig],
) -> None:
    rig = build(clock=at_twenty(), seed=seed_last_due(THIS_HOUR))
    rig.start()
    assert rounds(rig) == []
    assert last_due(rig) == THIS_HOUR


def test_no_missed_round_when_there_is_no_last_due_time(build: Callable[..., Rig]) -> None:
    rig = build()
    rig.start()
    assert rounds(rig) == []


def test_a_user_pause_does_not_run_a_missed_round_but_writes_the_last_due_time(
    build: Callable[..., Rig],
) -> None:
    def seed(conn: Any) -> None:
        write_round_last_due(conn, THIS_HOUR - timedelta(hours=3))
        trade_store.insert_pause(
            conn,
            mode=Mode.PAPER,
            kind=PauseKind.USER,
            cause=None,
            detail=None,
            sell_all=False,
            started_at=THIS_HOUR - timedelta(hours=4),
        )

    rig = build(clock=at_twenty(), seed=seed)
    rig.start()
    assert rig.status().user_paused is True
    assert rounds(rig) == []  # 멈춘 채 켜면 놓친 회차를 돌리지 않는다
    assert last_due(rig) == THIS_HOUR  # 그래도 마지막 예정 시각은 쓴다
    order = distinct([step for step, _ in steps(rig) if step is not None])
    assert order == [
        StartupStep.NETWORK,
        StartupStep.RECONCILE,
        StartupStep.STOP_CHECK,
        StartupStep.MISSED,
    ]


def test_the_daily_limit_of_48_rounds_stops_a_missed_round(build: Callable[..., Rig]) -> None:
    rig = build(clock=at_twenty(), seed=seed_last_due(THIS_HOUR - timedelta(hours=2)))
    day_start = datetime(2026, 1, 5, 0, tzinfo=UTC)  # 한국 09:00(그날의 시작)
    for i in range(48):
        started = day_start + timedelta(minutes=i)
        rig.execute(
            "INSERT INTO rounds (mode, number, \"trigger\", unit, close_utc, next_utc, started_utc,"
            f" state) VALUES ('paper', {i + 1}, 'bar_close', '60m', '2026-01-04T23:00:00Z',"
            f" '2026-01-05T00:00:00Z', '{started.strftime('%Y-%m-%dT%H:%M:%SZ')}', 'done')"
        )
    rig.start()
    assert len(rounds(rig)) == 48  # 놓친 회차를 더하지 않는다
    assert last_due(rig) == THIS_HOUR  # 그래도 마지막 예정 시각은 쓴다


def test_a_round_time_during_the_sequence_is_taken_by_the_missed_round(
    build: Callable[..., Rig], monkeypatch: pytest.MonkeyPatch
) -> None:
    """대조가 실패해 다시 하는 동안은 손절 점검을 마쳐 회차를 돌릴 수 있는 상태다. 그래도 차례가
    도는 동안 온 (라)는 회차를 시작하지 않고 그 T를 쓰지 않는다. 4가 놓친 회차로 거둔다."""
    seeded = THIS_HOUR - timedelta(hours=1)
    rig = build(clock=at_twenty(), seed=seed_last_due(seeded))
    reconcile_ok = [False]
    monkeypatch.setattr(rig.worker, "_reconcile", lambda: reconcile_ok[0])
    rig.start()
    status = rig.status()
    assert (status.starting_step, status.starting_retry) == (StartupStep.RECONCILE, True)
    due = rig.worker._next_due
    assert due is not None
    rig.clock.advance((due - rig.clock.now()).total_seconds())  # 차례가 도는 동안 (라)가 온다
    rig.settle()
    wait_pending(rig)  # 회차가 시작됐다면 끝날 때까지 기다린다
    assert rounds(rig) == []  # 차례가 도는 동안은 새 회차를 시작하지 않는다
    assert last_due(rig) == seeded  # 그 T는 쓰지 않는다
    reconcile_ok[0] = True
    rig.advance(60)
    wait_pending(rig)
    assert [t for (t,) in rig.query('SELECT "trigger" FROM rounds')] == ["missed"]
    assert last_due(rig) == THIS_HOUR + timedelta(hours=1)  # 4가 그 T를 거뒀다


def test_a_failed_last_due_write_is_an_a29_and_an_error_pause(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    rig.start()
    rig.execute(
        "CREATE TRIGGER no_due BEFORE UPDATE ON settings WHEN new.key = 'round_last_due_utc'"
        " BEGIN SELECT RAISE(ABORT, 'x'); END"
    )
    rig.execute(
        "CREATE TRIGGER no_due_i BEFORE INSERT ON settings WHEN new.key = 'round_last_due_utc'"
        " BEGIN SELECT RAISE(ABORT, 'x'); END"
    )
    rig.round()
    status = rig.status()
    assert status.error_paused is True
    assert status.error_cause is ErrorPauseCause.SAVE
    alert = [a for a in rig.alerts() if a.code == "A-29"][-1]
    assert alert.detail.stage == STAGE_DUE_SAVE


# --- 3.6 절전에서 돌아옴 -------------------------------------------------------------------


def test_advancing_the_clock_without_a_suspend_is_not_a_standby_return(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    rig.start()
    rig.sink.items.clear()
    rig.clock.advance(155 * 60)
    rig.settle()
    wait_pending(rig)
    assert StartupStep.NETWORK not in [step for step, _ in steps(rig)]
    assert "missed" not in [t for (t,) in rig.query('SELECT "trigger" FROM rounds')]


def test_a_standby_return_runs_the_sequence_and_a_missed_round(build: Callable[..., Rig]) -> None:
    rig = build()
    rig.start()
    rig.round()
    assert rounds(rig) == [(1, "done")]
    rig.sink.items.clear()
    rig.clock.suspend(9300)  # 155분
    rig.settle()
    wait_pending(rig)
    order = distinct([step for step, _ in steps(rig) if step is not None])
    assert order == [
        StartupStep.NETWORK,
        StartupStep.RECONCILE,
        StartupStep.STOP_CHECK,
        StartupStep.MISSED,
    ]
    triggers = [t for (t,) in rig.query('SELECT "trigger" FROM rounds ORDER BY id')]
    assert triggers == ["bar_close", "missed"]
    assert last_due(rig) == THIS_HOUR + timedelta(hours=3)


def test_a_standby_return_receives_the_bars_once(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    rig.start()
    rig.round()
    before = len(rig.quote.candle_requests(AAA, HOUR))
    rig.clock.suspend(200)  # 새 봉이 끝나지 않을 만큼만 잔다(놓친 회차의 받기가 섞이지 않는다)
    rig.settle()
    wait_pending(rig)
    assert len(rig.quote.candle_requests(AAA, HOUR)) - before == 1  # (가) 받기와 같은 봉 받기


def test_a_standby_return_interrupts_the_running_round_and_stops_the_sessions(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    rig.start()
    hold = threading.Event()
    started = rig.runner.plan(AAA, wait=hold)
    due = rig.worker._next_due
    assert due is not None
    rig.clock.advance((due - rig.clock.now()).total_seconds())
    assert started.wait(SAFETY)
    stops = rig.runner.stop_calls
    rig.clock.suspend(9300)
    rig.settle()
    assert rig.runner.stop_calls > stops
    first = rig.query("SELECT state FROM rounds ORDER BY id")[0]
    assert first == ("interrupted",)
    assert rig.query("SELECT state FROM reports ORDER BY id")[0] == ("interrupted",)
    hold.set()
    rig.settle()
    assert rig.orders() == []  # 늦게 온 결과는 버린다


def test_a_short_suspend_is_not_a_standby_return(build: Callable[..., Rig]) -> None:
    rig = build()
    rig.start()
    rig.round()
    before = len(rig.query("SELECT id FROM rounds"))
    rig.clock.suspend(60)
    rig.settle()
    assert len(rig.query("SELECT id FROM rounds")) == before


def test_a_standby_return_in_an_error_pause_does_not_run_the_sequence(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    rig.quote.script(QuoteError(ERROR_BLOCKED, 120.0), kind=PRICE_KIND, market=AAA)
    rig.start()
    assert rig.status().error_paused is True
    count = len(rig.quote.requests)
    rig.clock.suspend(9300)
    rig.settle()
    assert len(rig.quote.requests) == count
    assert rig.status().starting_step is None


# --- 놓친 회차의 기록 ---------------------------------------------------------------------------


def test_the_history_row_of_a_missed_round_says_so_and_a_normal_round_does_not(
    build: Callable[..., Rig],
) -> None:
    from datetime import date

    from coin_report_trader.core import HistoryTab, HistoryView

    rig = build(clock=at_twenty(), seed=seed_last_due(THIS_HOUR - timedelta(hours=1)))
    rig.start()
    wait_pending(rig)
    rig.round()  # 04:00의 (라): 계기가 `bar_close`인 회차
    rig.sink.items.clear()
    rig.worker.load_history(HistoryTab.ROUNDS, None, date(2026, 1, 5))
    rig.settle()
    view = rig.sink.of(HistoryView)[-1]
    results = [row.cells[3] for row in view.rows]  # 새것이 앞이다
    assert results == ["끝남", "놓친 회차로 돔"]
    assert dict(view.rows[1].detail)["결과"] == "놓친 회차로 돔"


def test_the_history_shows_a_missed_round_as_such_and_the_csv_has_the_trigger_column() -> None:
    from coin_report_trader.app.records import HISTORY_COLUMNS, MISSED_RESULT
    from coin_report_trader.core import HistoryTab

    assert MISSED_RESULT == "놓친 회차로 돔"
    assert HISTORY_COLUMNS[HistoryTab.ROUNDS] == (
        "number", "started_utc", "stage", "state", "trigger", "close_utc", "ended_utc",
    )  # fmt: skip

