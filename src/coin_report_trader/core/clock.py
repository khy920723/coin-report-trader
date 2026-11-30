"""시계와 한국 시간. 운영체제의 시간대 설정을 읽지 않는다."""

import math
import sys
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from typing import Protocol, runtime_checkable

KST = timezone(timedelta(hours=9))
"""한국 시간. Ubuntu와 Windows에서 같은 결과가 나오게 이 값으로만 바꾼다."""


@runtime_checkable
class Clock(Protocol):
    """시각을 읽고 기다리는 길. 시험은 가짜 시계로 시각을 움직인다."""

    def now(self) -> datetime:
        """지금 시각(UTC가 붙은 `datetime`)."""
        ...

    def monotonic(self) -> float:
        """줄어들지 않는 시각(초)."""
        ...

    def sleep(self, seconds: float) -> None:
        """`seconds`초 기다린다."""
        ...

    def wait(self, event: threading.Event, seconds: float) -> bool:
        """`event`가 서거나 이 시계로 `seconds`가 흐를 때까지 기다린다.

        `event`가 섰으면 참, 시간이 다 흘렀으면 거짓이다. `seconds`가 0이면 기다리지 않고
        `event`의 상태를 돌려준다. 음수, NaN, 무한대는 `ValueError`다.
        """
        ...

    def suspended_seconds(self) -> float:
        """PC가 절전과 최대 절전으로 보낸 초의 합. 줄지 않는다(M4 명세 3.6, 3.10.1)."""
        ...


def windows_suspend_gap_seconds() -> float | None:
    """Windows에서 `GetTickCount64()`(절전 시간을 포함한 밀리초)와 `QueryUnbiasedInterruptTime()`
    (절전 시간을 뺀 100나노초)의 차(초). Windows가 아니거나 읽지 못하면 `None`이다.
    `ctypes.windll`은 Windows일 때 이 함수 안에서만 쓴다(Linux에서 import가 실패하지 않게.
    M4 명세 3.6)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        kernel.GetTickCount64.restype = ctypes.c_ulonglong
        unbiased = ctypes.c_ulonglong(0)
        if not kernel.QueryUnbiasedInterruptTime(ctypes.byref(unbiased)):
            return None
        return float(kernel.GetTickCount64()) / 1000.0 - unbiased.value / 10_000_000.0
    except (OSError, AttributeError):
        return None


class SystemClock:
    """진짜 시계."""

    def __init__(self, gap_reader: Callable[[], float | None] | None = None) -> None:
        self._gap_reader = windows_suspend_gap_seconds if gap_reader is None else gap_reader
        self._gap_start: float | None = None
        self._suspended = 0.0
        self._gap_lock = threading.Lock()

    def suspended_seconds(self) -> float:
        """절전으로 흐른 초의 합: 읽은 차가 처음 잰 때부터 늘어난 양이다. Windows가 아니면 늘
        0.0이다. 줄지 않는다."""
        gap = self._gap_reader()
        if gap is None:
            return 0.0
        with self._gap_lock:
            if self._gap_start is None:
                self._gap_start = gap
            self._suspended = max(self._suspended, gap - self._gap_start)
            return self._suspended

    def now(self) -> datetime:
        return datetime.now(UTC)

    def monotonic(self) -> float:
        return time.monotonic()

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)

    def wait(self, event: threading.Event, seconds: float) -> bool:
        """실제 시간으로 기다린다. `threading.TIMEOUT_MAX`보다 큰 초도 나누어 끝까지 기다린다."""
        total = float(seconds)
        if math.isnan(total) or math.isinf(total) or total < 0:
            raise ValueError(f"wait: 0 이상의 유한한 초여야 한다: {seconds!r}")
        if total == 0:
            return event.is_set()
        deadline = time.monotonic() + total
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return event.is_set()
            if event.wait(min(remaining, threading.TIMEOUT_MAX)):
                return True
