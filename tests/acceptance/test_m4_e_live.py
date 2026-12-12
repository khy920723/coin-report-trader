"""M4 명세 6절 E20: 실거래 모드로 켜면 키 읽기 → 네트워크 확인 → 대조 → 손절 점검 → 놓친 회차의
차례로 선다. 4단계는 실거래의 동작을 바꾸지 않는다(5단계 명세 그대로의 동작이 네 단계 사이에서
어디에 서는지만 본다).

진짜 자료 스레드(`DataWorker`)에 가짜 업비트(`FakeUpbitTransport`), 가짜 시세, 가짜 실행기, 가짜
보관소, 가짜 시계를 잇는다. 업비트, 진짜 `claude`, 진짜 `keyring`, 네트워크를 쓰지 않는다. 값은
모두 만든 값이다. 코인은 `KRW-AAA`와 `KRW-BBB`이고 예산은 둘이 200,000원, 50%씩 나눠 쓴다(M5 수용
시험 F14와 같다).

단계를 알아보는 법: 상태 띠(`TradeStatusView.starting_step`)가 바뀌는 순간마다 가짜 업비트가 받은
요청 수와 가짜 시세가 받은 현재가 요청 수를 적는다(`SnapSink`). 그 사이에 나간 요청을 보면 어느
단계가 무엇을 불렀는지 알 수 있다.
"""

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes.ai import answered, good_answers
from fakes.live_rig import AAA, BBB, LiveRig, SqlLiveFills, live_rig_builder
from fakes.trade_rig import PARTS, SAFETY, Sink
from fakes.upbit import Reply
from fakes.vault import FakeVault

from coin_report_trader.app.data_thread import DataWorker
from coin_report_trader.core import (
    LiveSettings,
    Mode,
    OrderKind,
    OrderPlan,
    OrderReason,
    OrderSide,
    StartupStep,
    TradeStatusView,
)
from coin_report_trader.storage import trading as trade_store
from coin_report_trader.storage.database import open_database

D = Decimal
ORDERS = ("POST", "/v1/orders")
ORDER = ("GET", "/v1/order")
OPEN_LIST = ("GET", "/v1/orders/open")
ACCOUNTS = ("GET", "/v1/accounts")
TWO_COINS = LiveSettings(
    budget=D(200_000),
    coin_ratios={AAA: D(50), BBB: D(50)},
    daily_loss_limit=D(3000),
)
SENT_ZERO_UID = "e20-sent-zero"
"""보내지 않은 줄(`sent` 0)의 식별값."""

@pytest.fixture(autouse=True)
def no_registry_writes(winreg_guard: Any) -> Iterator[None]:
    """모든 E 시나리오에서 `winreg`의 쓰기 수는 0이다(명세 6절. 3.11)."""
    yield
    assert winreg_guard.take_attempts() == []



@pytest.fixture
def build(tmp_path: Path) -> Iterator[Callable[..., LiveRig]]:
    yield from live_rig_builder(tmp_path)


@dataclass
class SnapSink(Sink):
    """상태 띠의 켜는 중 단계가 처음 보일 때마다 (가짜 업비트 요청 수, 현재가 요청 수)를 적는다."""

    upbit: Any = None
    quote: Any = None
    marks: dict[Any, tuple[int, int]] = field(default_factory=dict)

    def __call__(self, update: Any) -> None:
        if isinstance(update, TradeStatusView) and update.starting_step is not None:
            self.marks.setdefault(
                update.starting_step,
                (len(self.upbit.requests), len(self.quote.price_requests())),
            )
        super().__call__(update)


def plan_up(rig: LiveRig, market: str, *, previous: bool = False) -> None:
    """그 코인의 답: 오를 것, 매수 제안가 990(주문이 나간다). 같은 코인의 앞 회차가 있으면
    (`previous`) 지난 결과와 근거 줄도 함께 답한다(M5 수용 시험의 `plan`과 같다)."""
    extra: dict[str, Any] = {"result_text": "지난 결과", "compared": PARTS} if previous else {}
    rig.runner.plan(
        market,
        lambda req: answered(
            good_answers(market, direction="오를 것", predicted="1010", buy_price="990", **extra)
        ),
    )


def seed_two_open_orders(build: Callable[..., LiveRig]) -> LiveRig:
    """코인 둘에 프로그램 주문이 하나씩 걸린 틀(켜기와 확인은 F3이 본다)."""
    rig = build(
        mode=Mode.LIVE, coins=(AAA, BBB), live=TWO_COINS, holdings={"AAA": (D(5), D(900))}
    )
    rig.start()
    rig.worker.resume_user()
    rig.settle()
    plan_up(rig, AAA)
    plan_up(rig, BBB)
    rig.round()
    assert [row[3] for row in rig.live_orders()] == ["open", "open"]
    return rig


def add_sent_zero_line(rig: LiveRig) -> None:
    """`sent` 0인 줄 하나(보내려다 죽은 꼴)를 DB에 바로 쓴다."""
    conn = open_database(rig.db)
    try:
        order = OrderPlan(
            AAA, OrderSide.BUY, OrderKind.LIMIT, OrderReason.JUDGMENT, D(980), D(1), D(980)
        )
        trade_store.insert_order(
            conn,
            order,
            mode=Mode.LIVE,
            uid=SENT_ZERO_UID,
            round_id=None,
            created_at=rig.clock.now(),
            judged_until=rig.clock.now(),
        )
        conn.commit()
    finally:
        conn.close()


def restart_later(rig: LiveRig, request: pytest.FixtureRequest, *, minutes: int) -> LiveRig:
    """앱을 끄고 `minutes`분 뒤에 다시 켠다(같은 DB, 가짜 업비트, 시세, 시계). 켜는 중 단계마다
    요청 수를 적는 `SnapSink`를 쓴다."""
    rig.worker.stop()
    rig.worker.join(SAFETY)
    rig.clock.advance(minutes * 60)
    sink = SnapSink(upbit=rig.upbit, quote=rig.quote)
    worker = DataWorker(
        database_file=rig.db,
        logs_dir=rig.db.parent / "logs",
        clock=rig.clock,
        quote=rig.quote,
        sink=sink,
        ai=rig.runner,
        sessions_root=rig.db.parent / "ai-sessions",
        vault=FakeVault(rig.vault.values),
        exchange_transport=rig.upbit,
    )
    worker._live_fill_store = SqlLiveFills()
    again = LiveRig(
        worker, sink, rig.clock, rig.quote, rig.runner, rig.db, upbit=rig.upbit, vault=rig.vault
    )
    request.addfinalizer(lambda: (worker.stop(), worker.join(SAFETY)))
    plan_up(again, AAA, previous=True)
    plan_up(again, BBB, previous=True)
    again.start()
    wait_sessions(again)
    return again


def wait_sessions(rig: LiveRig) -> None:
    """띄운 세션이 모두 끝나 자료 스레드가 처리할 때까지."""
    deadline = time.monotonic() + SAFETY
    while rig.worker._pending and time.monotonic() < deadline:
        time.sleep(0.005)
    assert not rig.worker._pending, "세션이 끝나지 않았다"
    rig.settle()


def names(calls: list[Any]) -> list[tuple[str, str]]:
    return [(c.method, c.path) for c in calls]


@pytest.mark.scenario("E20")
def test_e20_a_live_start_goes_key_network_reconcile_stop_check_missed_round_in_that_order(
    build: Callable[..., LiveRig], request: pytest.FixtureRequest
) -> None:
    rig = seed_two_open_orders(build)
    uids = {str(r[0]) for r in rig.query("SELECT uid FROM orders WHERE mode = 'live'")}
    rig.worker.stop()
    rig.worker.join(SAFETY)
    add_sent_zero_line(rig)
    before = len(rig.upbit.requests)
    rounds_before = rig.query("SELECT count(*) FROM rounds WHERE mode = 'live'")
    again = restart_later(rig, request, minutes=80)  # 05:20. 마지막 예정 시각은 04:00
    sink: SnapSink = again.sink  # type: ignore[assignment]
    marks = sink.marks
    assert list(marks) == [
        StartupStep.NETWORK,
        StartupStep.RECONCILE,
        StartupStep.STOP_CHECK,
        StartupStep.MISSED,
    ]
    calls = again.upbit.requests[before:]
    cut = {step: upbit - before for step, (upbit, _) in marks.items()}
    network, reconcile, stop_check, missed = (
        cut[StartupStep.NETWORK],
        cut[StartupStep.RECONCILE],
        cut[StartupStep.STOP_CHECK],
        cut[StartupStep.MISSED],
    )
    # 0. 키 읽기와 `sent` 0 줄의 조회: 네트워크 확인보다 앞
    first = calls[:network]
    assert (
        "GET",
        "/v1/order",
    ) in names(first)
    assert any(c.query == f"identifier={SENT_ZERO_UID}" for c in first)
    # 1. 네트워크 확인: 공개 시세의 현재가만. 가짜 업비트에 그 요청이 가지 않는다
    assert calls[network:reconcile] == []
    assert marks[StartupStep.RECONCILE][1] > marks[StartupStep.NETWORK][1]
    # 2. 대조: 걸린 주문 목록과 주문 조회
    during = calls[reconcile:stop_check]
    assert OPEN_LIST in names(during)
    queried = {c.query.removeprefix("identifier=") for c in during if (c.method, c.path) == ORDER}
    assert queried >= uids
    # 3. 손절 점검: 계정 읽기
    assert ACCOUNTS in names(calls[stop_check:missed])
    # 4. 놓친 회차: 주문 전에 계정을 읽는다
    last = names(calls[missed:])
    assert ORDERS in last
    assert ACCOUNTS in last[: last.index(ORDERS)]
    assert again.query('SELECT "trigger" FROM rounds WHERE mode = \'live\' ORDER BY id') == [
        *[("bar_close",)] * (rounds_before[0][0]),
        ("missed",),
    ]
    assert again.status().starting_step is None


@pytest.mark.scenario("E20")
def test_e20_a_failed_open_list_does_not_hold_the_stop_check_and_the_reconcile_runs_again(
    build: Callable[..., LiveRig], request: pytest.FixtureRequest
) -> None:
    rig = seed_two_open_orders(build)
    rig.worker.stop()
    rig.worker.join(SAFETY)
    rig.upbit.script(*[Reply(500)] * 40, method="GET", path="/v1/orders/open")
    before = len(rig.upbit.requests)
    again = restart_later(rig, request, minutes=80)
    sink: SnapSink = again.sink  # type: ignore[assignment]
    calls = again.upbit.requests[before:]
    marks = sink.marks
    assert StartupStep.STOP_CHECK in marks  # 대조가 실패해도 손절 점검으로 간다
    assert StartupStep.MISSED in marks
    stop_check = marks[StartupStep.STOP_CHECK][0] - before
    missed = marks[StartupStep.MISSED][0] - before
    assert ACCOUNTS in names(calls[stop_check:missed])  # 3의 계정 읽기(4의 것이 아니다)
    assert again.status().starting_step is None  # 차례는 막히지 않고 끝났다
    assert again.upbit_calls(*OPEN_LIST)  # 대조는 목록을 읽으려 했다
    queries = len(again.upbit_calls(*ORDER))
    again.advance(60)  # 다음 1분 점검에서 걸린 주문을 다시 조회한다(M5 명세 3.6.5)
    assert len(again.upbit_calls(*ORDER)) > queries
    assert again.status().error_paused is False


@pytest.mark.scenario("E20")
def test_e20_a_live_database_without_a_key_is_an_error_pause_and_the_four_steps_do_not_run(
    build: Callable[..., LiveRig],
) -> None:
    rig = build(mode=Mode.LIVE, key=False)
    rig.start()
    assert rig.status().error_paused is True
    assert "A-23" in rig.codes()
    steps = [v.starting_step for v in rig.sink.of(TradeStatusView)]
    assert not any(step is not None for step in steps)  # 네 단계가 돌지 않았다
    assert rig.upbit.requests == []
