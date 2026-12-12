"""M4 4단계 수용 시험(명세 6절의 E1~E20)이 함께 쓰는 도구.

3단계의 틀(`m3_d_support.d_rig`: 자료 스레드, 보내기 스레드, 가짜 실행기, 가짜 시세, 가짜 시계)에
4단계의 값을 더한다. 거래소, 진짜 `claude`, 레지스트리, 네트워크, 트레이를 쓰지 않는다. 숫자는 모두
만든 값이다.

시각: 명세 6절의 "10:00, 13:20, 14:00:10" 같은 때는 가짜 시계의 처음(UTC 03:00 = `THIS_HOUR`)을
기준으로 옮겨 쓴다. 명세의 13:00이 `THIS_HOUR`(03:00), 10:00이 그 세 시간 앞(00:00), 13:20이
03:20이다. 시계 이름만 다르고 간격(세 시간, 20분, 10초)은 같다.

이 파일은 시험을 담지 않는다(`test_`로 시작하지 않아 모으지 않는다).
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from acceptance.m2_support import AAA, BBB, HOUR, Rig
from acceptance.m3_d_support import answer, d_rig
from fakes.clock import DEFAULT_START, FakeClock
from fakes.quote import PRICE as PRICE_KIND
from fakes.trade_rig import SAFETY, THIS_HOUR

from coin_report_trader.core import (
    Mode,
    PauseKind,
    QuoteError,
    StartupStep,
    TradeStatusView,
)
from coin_report_trader.core.texts import ERROR_NETWORK
from coin_report_trader.storage import trading as trade_store
from coin_report_trader.storage.database import open_database
from coin_report_trader.storage.settings import read_round_last_due, write_round_last_due

__all__ = [
    "AAA",
    "ALL_STEPS",
    "BBB",
    "HOUR",
    "SAFETY",
    "THIS_HOUR",
    "at_twenty",
    "distinct",
    "e_rig",
    "last_due",
    "network_fail",
    "round_rows",
    "seed_last_due",
    "seed_user_pause",
    "step_order",
    "wait_pending",
]

ALL_STEPS = [
    StartupStep.NETWORK,
    StartupStep.RECONCILE,
    StartupStep.STOP_CHECK,
    StartupStep.MISSED,
]
"""켜는 차례의 네 단계(M4 명세 3.4)."""


def at_twenty() -> FakeClock:
    """명세의 "지금 13:20": 봉 마감(`THIS_HOUR`)에서 20분 지난 때(그 봉은 끝났고 다음은 아직)."""
    return FakeClock(DEFAULT_START + timedelta(minutes=20))


def seed_last_due(moment: datetime) -> Callable[[Any], None]:
    """`round_last_due_utc`를 심는다."""

    def seed(conn: Any) -> None:
        write_round_last_due(conn, moment)

    return seed


def seed_user_pause() -> Callable[[Any], None]:
    """사용자 멈춤 하나를 심는다(멈춘 채 켠 모습)."""

    def seed(conn: Any) -> None:
        trade_store.insert_pause(
            conn,
            mode=Mode.PAPER,
            kind=PauseKind.USER,
            cause=None,
            detail=None,
            sell_all=False,
            started_at=THIS_HOUR - timedelta(hours=4),
        )

    return seed


def last_due(rig: Rig) -> datetime | None:
    """DB의 `round_last_due_utc`."""
    conn = open_database(rig.db)
    try:
        return read_round_last_due(conn)
    finally:
        conn.close()


def round_rows(rig: Rig) -> list[tuple[Any, ...]]:
    """회차 줄: (번호, 계기, 마감 시각, 상태). 오래된 것이 앞."""
    return rig.rows('SELECT number, "trigger", close_utc, state FROM rounds ORDER BY id')


def step_order(rig: Rig) -> list[Any]:
    """상태 띠가 보인 켜는 중 단계(같은 것이 이어지면 하나로)."""
    return distinct(
        [v.starting_step for v in rig.sink.of(TradeStatusView) if v.starting_step is not None]
    )


def distinct(items: list[Any]) -> list[Any]:
    out: list[Any] = []
    for item in items:
        if not out or out[-1] != item:
            out.append(item)
    return out


def network_fail(rig: Rig, count: int, error: str = ERROR_NETWORK, market: str = AAA) -> None:
    """그 코인의 현재가 읽기가 `count`번 그 오류를 낸다."""
    rig.quote.script(*[QuoteError(error)] * count, kind=PRICE_KIND, market=market)


def wait_pending(rig: Rig) -> None:
    """띄운 세션이 모두 끝나 자료 스레드가 처리할 때까지."""
    rig.drain()


def e_rig(tmp_path: Path, **kwargs: Any) -> Rig:
    """3단계로 마친 DB와 틀(`KRW-AAA`, 60분봉, 현재가 1,000). 가짜 실행기는 정상 답을 낸다."""
    rig = d_rig(tmp_path, **kwargs)
    answer(rig, AAA)
    return rig

