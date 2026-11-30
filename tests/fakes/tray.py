"""가짜 트레이(M4 명세 3.11). `core.TrayPort`(3.10.1)의 약속을 진짜 `TrayIcon`(`ui/tray.py`)과
같게 지킨다.

- `FakeTray(available=True)`:
  - `available()`은 `is_available`을 돌려준다. 시험이 `is_available`을 바꿀 수 있다.
  - `show_icon()`은 아이콘을 보인 수(`shown`)를 하나 늘린다.
  - `set_tooltip(text)`는 받은 글을 `tooltip`에 두고 `tooltips`에 차례로 남긴다.
  - `on_open(callback)`과 `on_quit(callback)`은 받은 함수를 둔다(다시 받으면 바꾼다).
- 시험이 부르는 것: `open()`은 "열기"(메뉴나 두 번 누름)의 함수를, `quit()`은 "끝내기"의 함수를
  부른다. 함수를 아직 받지 않았으면 아무것도 하지 않는다.
- 여러 스레드가 함께 써도 된다(잠금 하나. 부르는 함수는 잠금 밖에서 부른다).
- 이 파일은 시험만 import한다. `src/`는 이 폴더를 import하지 않는다.
"""

import threading
from collections.abc import Callable


class FakeTray:
    def __init__(self, *, available: bool = True) -> None:
        self._lock = threading.Lock()
        self.is_available = available
        self.shown = 0
        self.tooltip: str | None = None
        self.tooltips: list[str] = []
        self._open: Callable[[], None] | None = None
        self._quit: Callable[[], None] | None = None

    def available(self) -> bool:
        with self._lock:
            return self.is_available

    def show_icon(self) -> None:
        with self._lock:
            self.shown += 1

    def set_tooltip(self, text: str) -> None:
        with self._lock:
            self.tooltip = text
            self.tooltips.append(text)

    def on_open(self, callback: Callable[[], None]) -> None:
        with self._lock:
            self._open = callback

    def on_quit(self, callback: Callable[[], None]) -> None:
        with self._lock:
            self._quit = callback

    def open(self) -> None:
        """시험이 "열기"를 누른다."""
        with self._lock:
            callback = self._open
        if callback is not None:
            callback()

    def quit(self) -> None:
        """시험이 "끝내기"를 누른다."""
        with self._lock:
            callback = self._quit
        if callback is not None:
            callback()

    def __repr__(self) -> str:
        return "FakeTray()"
