"""프로그램 지우기의 가짜 포트(프로그램 지우기 명세 3.9). 진짜 휴지통, 프로세스, 레지스트리,
자격 증명 관리자를 부르지 않는다. 부른 것은 `calls`에 남는다.

- `FakeTrash(error=None)`: `send_to_trash`가 `trashed`에 경로를 남긴다(`error`면 그 `OSError`).
- `FakeFolderCleaner(error=None)`: `schedule_removal`이 `scheduled`에 경로를 남긴다.
- `FakeProcessWaiter(exits=True)`: `wait_exit`가 `waited`에 (pid, 시간)을 남기고 `exits`를 준다.
- `FakeInstanceProbe(running=(False,))`: `is_running`이 차례로 값을 돌려준다(마지막 값을 되풀이).
- `FakeUninstallHooks`: 앱 쪽 조립의 `UninstallHooks`에 넣는 가짜(`launched`, `quit_count`).
이 파일은 시험만 import한다. `src/`는 이 폴더를 import하지 않는다.
"""

from collections.abc import Sequence
from pathlib import Path

from coin_report_trader.app.uninstall_flow import UninstallHooks


class FakeTrash:
    def __init__(self, error: OSError | None = None) -> None:
        self.error = error
        self.trashed: list[Path] = []

    def send_to_trash(self, path: Path) -> None:
        if self.error is not None:
            raise self.error
        self.trashed.append(path)


class FakeFolderCleaner:
    def __init__(self, error: OSError | None = None) -> None:
        self.error = error
        self.scheduled: list[Path] = []

    def schedule_removal(self, path: Path) -> None:
        if self.error is not None:
            raise self.error
        self.scheduled.append(path)


class FakeProcessWaiter:
    def __init__(self, exits: bool = True) -> None:
        self.exits = exits
        self.waited: list[tuple[int, float]] = []

    def wait_exit(self, pid: int, timeout_s: float) -> bool:
        self.waited.append((pid, timeout_s))
        return self.exits


class FakeInstanceProbe:
    def __init__(self, running: Sequence[bool] = (False,)) -> None:
        self._running = list(running)
        self.calls = 0

    def is_running(self) -> bool:
        index = min(self.calls, len(self._running) - 1)
        self.calls += 1
        return self._running[index]


class FakeUninstallHooks:
    """`UninstallHooks`를 만드는 가짜. 띄운 명령과 앱 끄기를 센다."""

    def __init__(
        self,
        exe: Path | None = Path("uninstall.exe"),
        launch_error: OSError | None = None,
        pid: int = 4242,
    ) -> None:
        self.exe = exe
        self.launch_error = launch_error
        self.pid = pid
        self.launched: list[list[str]] = []
        self.quit_count = 0

    def hooks(self) -> UninstallHooks:
        return UninstallHooks(self._exe, self._launch, self._quit, lambda: self.pid)

    def _exe(self) -> Path | None:
        return self.exe

    def _launch(self, command: list[str]) -> None:
        if self.launch_error is not None:
            raise self.launch_error
        self.launched.append(command)

    def _quit(self) -> None:
        self.quit_count += 1
