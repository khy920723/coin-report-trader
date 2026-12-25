"""Qt 순환 쓰레기는 주 스레드만 지운다(`native-crash.log`의 "Garbage-collecting" 충돌).

만든 것은 `QObject`를 붙든 순환 참조이고, 지워지는 때의 스레드는 `__del__`이 적는다.
"""

import gc
import threading
import time
from typing import ClassVar

import pytest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QApplication

from coin_report_trader.app.gc_guard import MainThreadGc

MAIN = threading.get_ident()


class Junk(QObject):
    """자기 자신을 붙든 `QObject`(화면, 다리, 람다 슬롯이 만드는 모양)."""

    deleted_in: ClassVar[list[int]] = []

    def __init__(self) -> None:
        super().__init__()
        self.me = self
        self.slot = lambda: self  # 람다가 자기를 붙든다

    def __del__(self) -> None:
        Junk.deleted_in.append(threading.get_ident())


def make_junk(count: int = 20) -> None:
    for _ in range(count):
        Junk()


def in_other_thread(work: object) -> None:
    thread = threading.Thread(target=work)  # type: ignore[arg-type]
    thread.start()
    thread.join(10)
    assert not thread.is_alive()


def churn() -> None:
    """자료 스레드가 하는 일: 순환이 있는 작은 객체를 많이 만든다(자동 수집의 문턱을 넘는다)."""
    for _ in range(60):
        batch = []
        for _ in range(2000):
            cell: list[object] = []
            cell.append(cell)
            batch.append(cell)


@pytest.fixture
def clean(qapp: QApplication) -> None:
    gc.collect()
    Junk.deleted_in.clear()


def test_without_the_guard_another_thread_deletes_the_qt_garbage(clean: None) -> None:
    """재현: 주 스레드가 만든 순환 쓰레기를 다른 스레드의 수집이 지운다(충돌의 까닭)."""
    assert gc.isenabled()
    make_junk()
    in_other_thread(gc.collect)
    assert Junk.deleted_in
    assert set(Junk.deleted_in) == {Junk.deleted_in[0]} != {MAIN}


def test_with_the_guard_the_other_thread_never_collects_and_the_main_thread_does(
    clean: None, qapp: QApplication
) -> None:
    guard = MainThreadGc(qapp, interval=0.05)
    was_enabled = gc.isenabled()
    guard.start()
    try:
        assert not gc.isenabled()
        make_junk()
        in_other_thread(churn)  # 자동 수집이 켜져 있으면 여기서 쓰레기가 지워진다
        assert Junk.deleted_in == []
        deadline = time.monotonic() + 5
        while not Junk.deleted_in and time.monotonic() < deadline:
            qapp.processEvents()
            time.sleep(0.01)
        assert Junk.deleted_in  # 주 스레드의 타이머가 지웠다
        assert set(Junk.deleted_in) == {MAIN}
    finally:
        guard.stop()
        if was_enabled:
            gc.enable()


def test_the_memory_does_not_grow_while_the_automatic_collection_is_off(
    clean: None, qapp: QApplication
) -> None:
    """자동 수집을 꺼도 순환 쓰레기가 계속 쌓이지 않는다: 타이머가 간격마다 지운다."""
    guard = MainThreadGc(qapp, interval=0.02)
    was_enabled = gc.isenabled()
    guard.start()
    try:
        peak = 0
        for _ in range(30):
            make_junk(50)
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                qapp.processEvents()
                time.sleep(0.005)
                if gc.get_count()[0] < 50:  # 한 번 돌았다
                    break
            peak = max(peak, len(gc.get_objects(generation=0)))
        assert len(Junk.deleted_in) >= 30 * 50 - 100  # 거의 모두 지워졌다
        assert peak < 20_000  # 쌓이기만 했다면 1500개 Junk와 그 딸린 것으로 이보다 크다
    finally:
        guard.stop()
        if was_enabled:
            gc.enable()


def test_stop_halts_the_timer_and_leaves_the_automatic_collection_to_the_caller(
    qapp: QApplication,
) -> None:
    guard = MainThreadGc(qapp, interval=0.02)
    was_enabled = gc.isenabled()
    guard.start()
    guard.start()  # 두 번 불러도 한 번이다
    guard.stop()
    guard.stop()
    assert not gc.isenabled()
    if was_enabled:
        gc.enable()
