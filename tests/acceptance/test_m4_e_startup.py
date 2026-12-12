"""M4 명세 6절 E9~E14, E16~E19: 켠 직후의 차례, 놓친 회차, 마지막 예정 시각, 절전에서 돌아옴.

진짜 자료 스레드(`DataWorker`)에 가짜 시세, 가짜 실행기, 가짜 시계를 잇는다(`m4_support`).
시각은 가짜 시계의 처음(UTC 03:00)을 기준으로 옮겨 쓴다(`m4_support`의 설명). 거래소, 진짜 `claude`,
레지스트리, 네트워크를 쓰지 않는다. 값은 모두 만든 값이다.
"""

import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.m2_support import FOUR, Rig
from acceptance.m3_d_support import (
    advance,
    all_codes,
    d_rig,
    d_trade,
    holding_seed,
    order_seed,
    orders,
    seeds,
    status,
)
from acceptance.m4_support import (
    AAA,
    ALL_STEPS,
    BBB,
    HOUR,
    SAFETY,
    THIS_HOUR,
    at_twenty,
    last_due,
    network_fail,
    round_rows,
    seed_last_due,
    seed_user_pause,
    step_order,
)
from fakes.ai import answered, good_answers
from fakes.quote import PRICE as PRICE_KIND

from coin_report_trader.app.ai_threads import AI_THREAD_PREFIX
from coin_report_trader.core import (
    ErrorPauseCause,
    HistoryTab,
    HistoryView,
    MinuteCandle,
    OrderKind,
    OrderSide,
    PauseStopLoss,
    QuoteError,
    StartupStep,
)
from coin_report_trader.core.texts import (
    ERROR_BLOCKED,
    ERROR_NETWORK,
    error_unknown_exchange,
)

THREE_HOURS_AGO = THIS_HOUR - timedelta(hours=3)
"""명세의 "`round_last_due_utc` 10:00"(지금 13:20, 다음 봉 마감 13:00보다 세 시간 앞)."""
NEXT_BAR = "2026-01-05T04:00:00Z"
THIS_BAR = "2026-01-05T03:00:00Z"

@pytest.fixture(autouse=True)
def no_registry_writes(winreg_guard: Any) -> Iterator[None]:
    """모든 E 시나리오에서 `winreg`의 쓰기 수는 0이다(명세 6절. 3.11)."""
    yield
    assert winreg_guard.take_attempts() == []



@pytest.fixture
def build(tmp_path: Path) -> Iterator[Callable[..., Rig]]:
    rigs: list[Rig] = []

    def factory(**kwargs: Any) -> Rig:
        rig = d_rig(tmp_path / f"r{len(rigs)}", **kwargs)
        rigs.append(rig)
        return rig

    yield factory
    for rig in rigs:
        rig.stop()


def execute(rig: Rig, sql: str) -> None:
    """돌고 있는 앱 밖에서 DB에 바로 쓴다."""
    conn = sqlite3.connect(rig.db)
    try:
        conn.execute(sql)
        conn.commit()
    finally:
        conn.close()


def go(rig: Rig) -> None:
    """켜고, 켜는 차례와 놓친 회차의 세션이 끝날 때까지 기다린다."""
    rig.start()
    rig.drain()


def wait_sessions_gone(rig: Rig) -> None:
    """띄운 AI 세션 스레드가 모두 끝나 그 결과가 처리될 때까지(끊긴 회차의 세션도 센다)."""
    deadline = time.monotonic() + SAFETY
    while time.monotonic() < deadline:
        if not any(t.name.startswith(AI_THREAD_PREFIX) for t in threading.enumerate()):
            break
        time.sleep(0.005)
    assert not any(t.name.startswith(AI_THREAD_PREFIX) for t in threading.enumerate())
    rig.settle()
    rig.settle()


def history_results(rig: Rig) -> list[str]:
    """회차 탭의 결과 칸(새것이 앞)."""
    rig.sink.items.clear()
    rig.data.load_history(HistoryTab.ROUNDS, None, date(2026, 1, 5))
    rig.settle()
    view = rig.sink.of(HistoryView)[-1]
    return [row.cells[3] for row in view.rows]


def hold_first(rig: Rig, market: str = AAA, *, first: str = "내릴 것") -> tuple[Any, Any]:
    """그 코인의 첫 세션은 `hold`가 설 때까지 붙잡고, 그 뒤의 세션은 곧바로 답한다.

    `started`는 첫 세션이 시작되면 선다. 첫 세션의 답은 `first`('오를 것'이면 매수 제안가가 있어
    처리되면 주문이 나간다)이고, 그 뒤의 세션은 주문이 없는 '내릴 것'이다(가상 보유가 없다).
    """
    hold, started, calls = threading.Event(), threading.Event(), []

    def run(request: Any) -> Any:
        calls.append(request)
        direction = first if len(calls) == 1 else "내릴 것"
        if len(calls) == 1:
            started.set()
            hold.wait(SAFETY)
        up = direction == "오를 것"
        return answered(
            good_answers(
                market,
                direction=direction,
                predicted="1010" if up else "990",
                buy_price="990",
            )
        )

    rig.runner.plan(market, run)
    return hold, started


# --- E9: 놓친 회차 ------------------------------------------------------------------------------


@pytest.mark.scenario("E9")
def test_e9_a_missed_round_runs_once_after_the_four_steps_and_the_next_bar_runs_normally(
    build: Callable[..., Rig],
) -> None:
    control = build(clock=at_twenty())  # 마지막 예정 시각이 없는 같은 틀(받기 수를 견준다)
    go(control)
    rig = build(clock=at_twenty(), seed=seed_last_due(THREE_HOURS_AGO))
    go(rig)
    assert step_order(rig) == ALL_STEPS  # 네트워크 확인, 대조, 손절 점검, 놓친 회차
    # 4에서 (라)와 같은 봉 받기가 한 번 나간다
    own, base = rig.quote.candle_requests(AAA, HOUR), control.quote.candle_requests(AAA, HOUR)
    assert len(own) - len(base) == 1
    assert round_rows(rig) == [(1, "missed", THIS_BAR, "done")]  # T 13:00 하나만
    assert last_due(rig) == THIS_HOUR
    rig.round()  # `advance`는 절전이 아니므로 다음 (라)에 평소의 회차가 돈다
    assert round_rows(rig) == [
        (1, "missed", THIS_BAR, "done"),
        (2, "bar_close", NEXT_BAR, "done"),
    ]
    assert history_results(rig) == ["끝남", "놓친 회차로 돔"]  # 새것이 앞


# --- E10: 켤 때 회차가 없는 경우 ------------------------------------------------------------------


@pytest.mark.scenario("E10")
@pytest.mark.parametrize("seeded", [None, THIS_HOUR], ids=["no-last-due", "last-due-is-latest-bar"])
def test_e10_no_round_runs_at_start_without_a_gap(
    build: Callable[..., Rig], seeded: Any
) -> None:
    rig = build(clock=at_twenty(), seed=None if seeded is None else seed_last_due(seeded))
    go(rig)
    assert round_rows(rig) == []
    assert rig.runner.requests == []  # 세션도 뜨지 않는다
    assert step_order(rig) == ALL_STEPS  # 차례는 돈다


# --- E11: 멈춘 채 켜기 ---------------------------------------------------------------------------


@pytest.mark.scenario("E11")
def test_e11_started_in_a_user_pause_it_keeps_the_last_due_time_and_does_not_run_a_missed_round(
    build: Callable[..., Rig],
) -> None:
    trade = d_trade((AAA,), pause_stop_loss=PauseStopLoss.STOP)  # '손절 중지'
    holding = holding_seed(AAA, "10", "1100")  # 손절 기준(5%) 아래의 가상 보유
    rig = build(
        clock=at_twenty(),
        trade=trade,
        seed=seeds(seed_last_due(THREE_HOURS_AGO), seed_user_pause(), holding),
    )
    go(rig)
    assert status(rig).user_paused is True
    assert orders(rig) == []  # 켤 때 손절 점검이 없다('손절 중지')
    assert round_rows(rig) == []  # 놓친 회차가 없다
    assert last_due(rig) == THIS_HOUR  # 그래도 마지막 예정 시각은 쓴다
    rig.to_next_due()  # 멈춤 동안의 (라)
    assert last_due(rig) == THIS_HOUR + timedelta(hours=1)
    rig.to_next_due()
    assert last_due(rig) == THIS_HOUR + timedelta(hours=2)
    assert round_rows(rig) == []
    assert rig.runner.requests == []
    rig.data.resume_user()  # 멈춤 풀기
    rig.settle()
    rig.drain()
    assert status(rig).user_paused is False
    assert round_rows(rig) == []  # 풀었을 때 놓친 회차가 돌지 않는다(11절)
    assert rig.runner.requests == []


# --- E12, E13: 절전에서 돌아옴 --------------------------------------------------------------------


@pytest.mark.scenario("E12")
def test_e12_a_155_minute_standby_interrupts_the_round_and_runs_a_missed_round(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    hold, started = hold_first(rig, first="오를 것")  # 늦게 온 답은 주문이 되는 답이다
    rig.start()
    due = rig.data._next_due
    assert due is not None
    rig.clock.advance((due - rig.clock.now()).total_seconds() + 300)  # 회차 1(T 04:00)이 도는 중
    assert started.wait(SAFETY)
    assert round_rows(rig) == [(1, "bar_close", NEXT_BAR, "running")]
    stops = rig.runner.stop_calls
    rig.clock.suspend(9300)  # 절전 155분
    rig.settle()
    rig.drain()
    assert rig.runner.stop_calls > stops  # `stop_all`이 불렸다
    assert round_rows(rig) == [
        (1, "bar_close", NEXT_BAR, "interrupted"),
        (2, "missed", "2026-01-05T06:00:00Z", "done"),  # 차례의 4: 절전 동안의 마지막 봉
    ]
    assert rig.rows("SELECT state FROM reports ORDER BY id")[0] == ("interrupted",)
    assert step_order(rig)[-4:] == ALL_STEPS
    hold.set()  # 늦게 온 첫 세션의 답(오를 것, 매수 제안가 990)
    wait_sessions_gone(rig)  # 그 세션이 끝나 결과가 자료 스레드에 닿을 때까지
    assert orders(rig) == []  # 늦게 온 결과로 주문하지 않는다
    assert round_rows(rig)[0][3] == "interrupted"


@pytest.mark.scenario("E13")
def test_e13_advancing_three_hours_is_not_a_standby_return(build: Callable[..., Rig]) -> None:
    rig = build()
    hold, started = hold_first(rig)
    rig.start()
    due = rig.data._next_due
    assert due is not None
    rig.clock.advance((due - rig.clock.now()).total_seconds() + 5)
    assert started.wait(SAFETY)
    stops = rig.runner.stop_calls
    rig.sink.items.clear()
    advance(rig, 3 * 3600)  # `advance`는 절전이 아니다
    assert rig.runner.stop_calls == stops
    assert round_rows(rig)[0][3] == "running"  # 돌던 회차가 끊기지 않았다
    assert StartupStep.NETWORK not in step_order(rig)
    assert "missed" not in [row[1] for row in round_rows(rig)]
    hold.set()
    rig.drain()
    assert round_rows(rig)[0][3] == "done"


@pytest.mark.scenario("E13")
def test_e13_a_120_second_suspend_then_the_minute_check_is_not_a_standby_return(
    build: Callable[..., Rig],
) -> None:
    rig = build()
    hold, started = hold_first(rig)
    rig.start()
    due = rig.data._next_due
    assert due is not None
    rig.clock.advance((due - rig.clock.now()).total_seconds() + 5)
    assert started.wait(SAFETY)
    stops = rig.runner.stop_calls
    rig.sink.items.clear()
    rig.clock.suspend(120)  # 180초 이하의 절전
    rig.settle()
    advance(rig, 60)  # 그 뒤 1분 점검
    assert rig.runner.stop_calls == stops
    assert round_rows(rig)[0][3] == "running"
    assert StartupStep.NETWORK not in step_order(rig)
    hold.set()
    rig.drain()
    assert round_rows(rig)[0][3] == "done"


# --- E14: 네트워크 확인의 다시 시도 ---------------------------------------------------------------


@pytest.mark.scenario("E14")
def test_e14_five_network_failures_make_one_a21_and_the_sequence_goes_on_at_the_sixth(
    build: Callable[..., Rig],
) -> None:
    rig = build(seed=holding_seed(AAA, "10", "1100"))  # 손절 기준 아래: 손절 점검이 돌면 판다
    network_fail(rig, 5)
    rig.start()
    for _ in range(4):
        view = status(rig)
        assert (view.starting_step, view.starting_retry) == (StartupStep.NETWORK, True)
        assert "A-21" not in all_codes(rig)  # 다섯 번째 전에는 없다
        advance(rig, 60)
    assert all_codes(rig).count("A-21") == 1  # 다섯 번째에 하나
    (a21,) = [a for a in rig.alerts() if a.code == "A-21"]
    assert a21.coin is None
    assert a21.detail.stage == "네트워크 확인"
    assert a21.detail.error_name == ERROR_NETWORK
    assert "5번" in a21.detail.content
    view = status(rig)
    assert (view.starting_step, view.starting_retry) == (StartupStep.NETWORK, True)
    assert orders(rig) == []  # 그동안 손절이 없다
    assert round_rows(rig) == []  # 회차도 없다
    advance(rig, 60)  # 여섯 번째는 성공해 대조로 간다
    rig.drain()
    assert status(rig).starting_step is None
    assert [s for s in step_order(rig) if s is not StartupStep.NETWORK][:2] == [
        StartupStep.RECONCILE,
        StartupStep.STOP_CHECK,
    ]
    assert [o[3] for o in orders(rig)] == ["stop_loss"]  # 손절 점검이 돌았다
    assert all_codes(rig).count("A-21") == 1


# --- E16: 죽은 뒤 켜기 ---------------------------------------------------------------------------


def seed_dead_process(conn: Any) -> None:
    """걸린 매수(지정가 990)와 `running`인 회차 3(프로세스가 죽은 꼴)."""
    order_seed(AAA, OrderSide.BUY, OrderKind.LIMIT, Decimal(990), "10")(conn)
    conn.execute(
        'INSERT INTO rounds (mode, number, "trigger", unit, close_utc, next_utc, started_utc,'
        " state) VALUES ('paper', 3, 'bar_close', '60m', '2026-01-05T01:00:00Z',"
        " '2026-01-05T02:00:00Z', '2026-01-05T02:00:10Z', 'running')"
    )
    conn.commit()


def passed_low() -> MinuteCandle:
    """꺼져 있던 동안(02:30)의 1분봉: 저가 985가 지정가 990을 지나쳤다."""
    return MinuteCandle(AAA, datetime(2026, 1, 5, 2, 30, tzinfo=UTC), Decimal(995), Decimal(985),
                        Decimal(990))  # fmt: skip


@pytest.mark.scenario("E16")
def test_e16_a_start_after_a_crash_interrupts_the_round_fills_the_order_then_runs_rounds(
    build: Callable[..., Rig],
) -> None:
    rig = build(clock=at_twenty(), seed=seeds(seed_dead_process, seed_last_due(THREE_HOURS_AGO)))
    rig.quote.put_minutes(passed_low())
    seen: list[list[tuple[Any, ...]]] = []

    def at_round(request: Any) -> Any:
        """세션이 시작되는 때 DB의 그 주문의 상태(대조가 먼저 끝났는지 본다)."""
        seen.append(rig.rows("SELECT state FROM orders ORDER BY id"))
        return answered(good_answers(request.market, direction="내릴 것", predicted="990"))

    rig.runner.plan(AAA, at_round)
    go(rig)
    assert [row[3] for row in round_rows(rig) if row[0] == 3] == ["interrupted"]  # 회차 3
    assert orders(rig)[0][4] == "filled"  # 대조에서 체결됐다
    assert rig.rows("SELECT count(*) FROM fills") == [(1,)]
    assert seen  # 놓친 회차의 세션이 떴고
    assert all(rows == [("filled",)] for rows in seen)  # 대조가 끝난 뒤에 돈다
    assert [row[1] for row in round_rows(rig) if row[0] != 3] == ["missed"]
    assert step_order(rig) == ALL_STEPS


# --- E17: 놓친 회차가 시작되지 못할 때 ------------------------------------------------------------


@pytest.mark.scenario("E17")
def test_e17_a_missed_round_that_cannot_start_still_ends_the_sequence_and_the_stop_loss_sells(
    build: Callable[..., Rig],
) -> None:
    rig = build(
        clock=at_twenty(),
        choices=FOUR[:3],  # 네 칸 가운데 하나의 모델이 저장되지 않았다
        seed=seeds(seed_last_due(THREE_HOURS_AGO), holding_seed(AAA, "10", "1100")),
    )
    go(rig)
    assert round_rows(rig) == []  # 놓친 회차가 시작되지 않는다(M2 명세 3.5.2의 1)
    assert "A-21" not in all_codes(rig)
    assert last_due(rig) == THIS_HOUR
    assert status(rig).starting_step is None  # 켜는 중 칸이 사라진다
    assert step_order(rig) == ALL_STEPS
    assert [(o[1], o[3]) for o in orders(rig)] == [("sell", "stop_loss")]  # 3의 손절 점검
    before = len(rig.quote.price_requests(AAA))
    advance(rig, 60)
    advance(rig, 60)  # 그 뒤 1분 점검이 평소대로 돈다
    assert len(rig.quote.price_requests(AAA)) > before
    assert len(orders(rig)) == 1  # 이미 판 보유라 더 팔지 않는다
    assert status(rig).error_paused is False


# --- E18: 네트워크 확인의 성공 조건 --------------------------------------------------------------


@pytest.mark.scenario("E18")
def test_e18_a_failed_first_coin_does_not_fail_the_check_if_the_next_coin_is_read(
    build: Callable[..., Rig],
) -> None:
    rig = build(coins=(AAA, BBB))
    network_fail(rig, 1, ERROR_NETWORK, AAA)  # KRW-AAA는 끊김, KRW-BBB는 읽힘
    go(rig)
    assert step_order(rig) == ALL_STEPS  # 대조로 갔다
    assert all_codes(rig) == []  # A-21도 A-2도 없다(잠깐의 문제)


@pytest.mark.scenario("E18")
def test_e18_an_unlisted_exchange_error_means_the_network_is_up_and_makes_one_a24_per_coin(
    build: Callable[..., Rig],
) -> None:
    rig = build(coins=(AAA, BBB))
    name = error_unknown_exchange(404)
    assert name == "알 수 없는 거래소 오류(404)"
    rig.quote.script(QuoteError(name), kind=PRICE_KIND, market=AAA)
    rig.quote.script(QuoteError(name), kind=PRICE_KIND, market=BBB)
    go(rig)
    assert step_order(rig) == ALL_STEPS  # 거래소가 답했으므로 대조로 갔다
    codes = all_codes(rig)
    assert "A-21" not in codes
    assert "A-2" not in codes
    a24 = [a for a in rig.alerts() if a.code == "A-24"]
    assert sorted(a.coin for a in a24) == [AAA, BBB]  # 코인마다 하나씩
    for alert in a24:
        assert (alert.detail.stage, alert.detail.error_name) == ("네트워크 확인", name)


# --- E19: 일시 차단과 저장 실패의 오류 멈춤 -------------------------------------------------------


def blocked_start(rig: Rig) -> None:
    rig.start()
    rig.settle()
    view = status(rig)
    assert view.error_paused is True
    assert view.starting_step is None  # 켜는 중 칸이 사라진다
    assert round_rows(rig) == []  # 놓친 회차가 돌지 않는다
    assert last_due(rig) == THREE_HOURS_AGO  # 켤 때는 쓰지 않는다


def ticks_and_release(rig: Rig, *, before_release: Callable[[], None] | None = None) -> None:
    """(라)마다 `round_last_due_utc`가 바뀌고, 풀면 대조 뒤 다음 (라)부터 돈다."""
    advance(rig, 2410)  # 14:00:10
    assert last_due(rig) == THIS_HOUR + timedelta(hours=1)
    assert round_rows(rig) == []
    advance(rig, 3600)  # 15:00:10
    assert last_due(rig) == THIS_HOUR + timedelta(hours=2)
    assert round_rows(rig) == []
    advance(rig, 1200)  # 15:20
    if before_release is not None:
        before_release()
    rig.sink.items.clear()
    rig.data.resume_error()  # 오류 멈춤 풀기
    rig.settle()
    rig.drain()
    assert status(rig).error_paused is False
    assert StartupStep.RECONCILE in step_order(rig)
    assert round_rows(rig) == []  # 풀었을 때 놓친 회차가 없다(11절)
    rig.round()  # 16:00의 (라)부터 돈다
    assert [(row[1], row[2]) for row in round_rows(rig)] == [
        ("bar_close", "2026-01-05T06:00:00Z")
    ]


@pytest.mark.scenario("E19")
def test_e19_a_blocked_error_in_the_network_check_pauses_and_keeps_counting_the_round_times(
    build: Callable[..., Rig],
) -> None:
    rig = build(clock=at_twenty(), seed=seed_last_due(THREE_HOURS_AGO))
    rig.quote.script(QuoteError(ERROR_BLOCKED, 60.0), kind=PRICE_KIND, market=AAA)
    blocked_start(rig)
    assert status(rig).error_cause is ErrorPauseCause.EXCHANGE
    (a23,) = [a for a in rig.alerts() if a.code == "A-23"]
    assert a23.detail.stage == "네트워크 확인"
    ticks_and_release(rig)


@pytest.mark.scenario("E19")
def test_e19_a_failed_order_save_in_the_reconcile_pauses_the_same_way(
    build: Callable[..., Rig],
) -> None:
    rig = build(
        clock=at_twenty(),
        seed=seeds(seed_last_due(THREE_HOURS_AGO), order_seed(
            AAA, OrderSide.BUY, OrderKind.LIMIT, Decimal(990), "10")),
    )  # fmt: skip
    rig.quote.put_minutes(passed_low())
    execute(
        rig,
        "CREATE TRIGGER no_fills BEFORE INSERT ON fills BEGIN SELECT RAISE(ABORT, 'x'); END",
    )
    blocked_start(rig)
    assert status(rig).error_cause is ErrorPauseCause.SAVE
    assert "A-29" in all_codes(rig)
    ticks_and_release(rig, before_release=lambda: execute(rig, "DROP TRIGGER no_fills"))
