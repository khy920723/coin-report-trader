"""가비지 수집을 주 스레드에서만 돌린다.

화면, 다리, 람다 슬롯처럼 Qt 객체를 붙든 순환 참조는 참조 수만으로는 지워지지 않고 가비지 수집이
지운다. 파이썬의 자동 수집은 할당을 하는 어느 스레드에서나 시작하므로, 자료 스레드가 봉을
`Decimal`로 만들다가 문턱을 넘으면 그 스레드가 주 스레드의 Qt 객체를 지운다. Qt 객체를 만든
스레드가 아닌 스레드에서 지우면 Windows에서 `access violation`으로 죽는다(`native-crash.log`에
맨 위 프레임이 "Garbage-collecting"인 기록으로 남았다).

그래서 앱이 도는 동안 자동 수집을 끄고, 주 스레드의 `QTimer`가 `INTERVAL_SECONDS`마다 한 번
`gc.collect()`를 돈다. 순환 쓰레기가 쌓이는 시간은 그 간격으로 막힌다. `stop`은 타이머만
멈춘다. 자동 수집을 되돌리는 것은 `run_gui`가 남은 Qt 객체를 주 스레드에서 지운 뒤에 한다.
"""

import gc

from PySide6.QtCore import QObject, QTimer

INTERVAL_SECONDS = 20.0


class MainThreadGc:
    """주 스레드에서 `start`/`stop`을 부른다. `QApplication`이 있어야 타이머가 돈다."""

    def __init__(self, parent: QObject | None = None, interval: float = INTERVAL_SECONDS) -> None:
        self._interval = interval
        self._parent = parent
        self._timer: QTimer | None = None

    def start(self) -> None:
        if self._timer is not None:
            return
        gc.disable()
        timer = QTimer(self._parent)
        timer.setInterval(int(self._interval * 1000))
        timer.timeout.connect(gc.collect)
        timer.start()
        self._timer = timer

    def stop(self) -> None:
        timer, self._timer = self._timer, None
        if timer is None:
            return
        timer.stop()
        timer.deleteLater()
