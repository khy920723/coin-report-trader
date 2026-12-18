"""프로그램 지우기의 순수한 논리(프로그램 지우기 명세 3.3, 3.4, 3.8, 3.10).

Qt와 Windows 호출이 없다. 보관소, 시작 앱 등록, 휴지통, 폴더 지우개, 프로세스 기다리기,
앱 켜짐 확인은 모두 포트(`Protocol`)로 받는다. 진짜는 `uninstall_win.py`와 `uninstall_main.py`가
만들고, 시험은 `tests/fakes/`의 가짜를 넣는다.

지우는 대상은 명세가 정한 것뿐이다: 앱의 보관소 항목(`all_secret_names()`), 이 프로그램 폴더의
exe를 가리키는 시작 앱 등록, 프로그램 폴더, 고른 경우의 자료 폴더(휴지통). 그 밖의 경로를 지우는
길이 없다(경로를 인자로 받는 함수가 이 두 폴더만 쓴다). 업비트와 거래소는 건드리지 않는다.
"""

import os
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal, Protocol

from coin_report_trader.core import AutostartStore, SecretStore
from coin_report_trader.core.texts import (
    UNINSTALL_APP_RUNNING,
    UNINSTALL_AUTOSTART_FAILED,
    UNINSTALL_AUTOSTART_NONE,
    UNINSTALL_AUTOSTART_OTHER_FOLDER,
    UNINSTALL_AUTOSTART_REMOVED,
    UNINSTALL_DATA_FAILED,
    UNINSTALL_DATA_KEPT,
    UNINSTALL_DATA_REMOVED,
    UNINSTALL_PROGRAM_SCHEDULED,
    UNINSTALL_VAULT_FAILED,
    UNINSTALL_VAULT_REMOVED,
    UNINSTALL_WAIT_TIMEOUT,
    text_uninstall_program_refused,
)
from coin_report_trader.vault import all_secret_names

APP_EXE_NAME: Final = "coin-report-trader.exe"
UNINSTALL_EXE_NAME: Final = "uninstall.exe"
WAIT_SECONDS: Final = 30.0
WAIT_STEP_SECONDS: Final = 0.5

Status = Literal["removed", "kept", "failed", "skipped"]

ITEM_START: Final = "start"
ITEM_VAULT: Final = "vault"
ITEM_AUTOSTART: Final = "autostart"
ITEM_DATA: Final = "data"
ITEM_PROGRAM: Final = "program"


@dataclass(frozen=True)
class UninstallStep:
    item: str
    status: Status
    reason: str
    """사용자에게 보이는 글. 비밀 값과 사용자 이름을 넣지 않는다."""


@dataclass(frozen=True)
class UninstallResult:
    steps: tuple[UninstallStep, ...]

    @property
    def started(self) -> bool:
        """지우기 일이 시작됐는지(앞 점검에 걸려 일하지 않았으면 거짓)."""
        return all(step.item != ITEM_START for step in self.steps)


@dataclass(frozen=True)
class UninstallPaths:
    program_dir: Path
    """exe가 있는 폴더."""
    data_dir: Path
    """자료 폴더(`config/paths.py`의 `AppPaths.root`)."""


class TrashPort(Protocol):
    def send_to_trash(self, path: Path) -> None:
        """폴더를 휴지통으로 보낸다. 실패하거나 사용자가 거절하면 `OSError`."""
        ...


class FolderCleaner(Protocol):
    def schedule_removal(self, path: Path) -> None:
        """떼어 낸 보조 프로세스로 폴더를 지운다(끝나기를 기다리지 않는다). 못 띄우면 `OSError`."""
        ...


class ProcessWaiter(Protocol):
    def wait_exit(self, pid: int, timeout_s: float) -> bool:
        """그 프로세스가 끝나길 기다린다. 끝났거나 이미 없으면 참, 시간이 다 되면 거짓."""
        ...


class InstanceProbe(Protocol):
    def is_running(self) -> bool:
        """앱의 한 번 더 켜기 잠금(`instance.lock`)을 쥔 앱이 있는지."""
        ...


# --- 프로그램 폴더 안전 검사(3.4) ----------------------------------------------------------------


def _norm(path: Path) -> str:
    return os.path.normcase(os.path.abspath(path))


def _inside(child: Path, parent: Path) -> bool:
    """`child`가 `parent`와 같거나 그 아래인가."""
    c, p = _norm(child), _norm(parent)
    return c == p or c.startswith(p.rstrip(os.sep) + os.sep)


def check_program_folder(
    paths: UninstallPaths, protected: Iterable[Path], *, frozen: bool
) -> str | None:
    """프로그램 폴더를 지워도 되는지. 지우면 안 되면 까닭(한 줄), 괜찮으면 `None`.

    `protected`는 그 폴더이거나 그 폴더를 품은 폴더이면 안 되는 폴더들이다(사용자 폴더, 바탕
    화면·문서·다운로드, `%LOCALAPPDATA%`. 부르는 쪽이 환경에서 만든다)."""
    folder = paths.program_dir
    if not frozen:
        return "개발 중 실행"
    if not (folder / APP_EXE_NAME).is_file() or not (folder / UNINSTALL_EXE_NAME).is_file():
        return "프로그램 파일이 폴더에 없음"
    if _norm(folder) == _norm(Path(folder.anchor)):
        return "드라이브 루트"
    if any(_inside(path, folder) for path in protected):
        return "사용자 폴더"  # 보호 폴더 자체이거나 그것을 품은 폴더
    if _norm(folder) == _norm(paths.data_dir):
        return "자료 폴더"
    if _inside(paths.data_dir, folder):
        return "자료 폴더가 프로그램 폴더 안에 있음"
    if (folder / ".git").exists():
        return "개발용 폴더"
    return None


# --- 시작 앱 등록 -------------------------------------------------------------------------------


def command_exe(command: str) -> Path:
    """등록된 명령에서 exe 경로. 큰따옴표로 감싼 앞부분(없으면 글 전체)이다."""
    text = command.strip()
    if text.startswith('"'):
        end = text.find('"', 1)
        text = text[1:end] if end > 0 else text[1:]
    return Path(text)


def autostart_points_here(command: str, program_dir: Path) -> bool:
    return _inside(command_exe(command), program_dir)


# --- 계획(`--dry-run`) --------------------------------------------------------------------------


def plan(
    *,
    autostart: AutostartStore,
    paths: UninstallPaths,
    protected: Iterable[Path],
    frozen: bool,
) -> tuple[str, ...]:
    """지울 것의 목록(한 줄씩). 아무것도 지우지 않고 보관소는 이름만 쓴다(항목이 있는지도 보지
    않는다. 값은 읽지 않는다)."""
    lines = [f"vault: {name}" for name in all_secret_names()]
    try:
        command = autostart.read() if autostart.supported() else None
    except OSError:
        lines.append("autostart: unreadable")
    else:
        if command is None:
            lines.append("autostart: none")
        elif autostart_points_here(command, paths.program_dir):
            lines.append("autostart: registered here")
        else:
            lines.append("autostart: registered elsewhere (kept)")
    refused = check_program_folder(paths, protected, frozen=frozen)
    lines.append("program: ok" if refused is None else f"program: refused ({refused})")
    lines.append("data: present" if paths.data_dir.exists() else "data: absent")
    return tuple(lines)


# --- 실행 ---------------------------------------------------------------------------------------


def _wait_for_app(
    *,
    wait_pid: int | None,
    waiter: ProcessWaiter,
    probe: InstanceProbe,
    sleep: Callable[[float], None],
    monotonic: Callable[[], float],
) -> UninstallStep | None:
    """1단계: 앱이 꺼져 있는지. 일하면 안 되면 그 까닭의 단계, 괜찮으면 `None`."""
    if wait_pid is None:
        if probe.is_running():
            return UninstallStep(ITEM_START, "failed", UNINSTALL_APP_RUNNING)
        return None
    deadline = monotonic() + WAIT_SECONDS
    if not waiter.wait_exit(wait_pid, WAIT_SECONDS):
        return UninstallStep(ITEM_START, "failed", UNINSTALL_WAIT_TIMEOUT)
    while probe.is_running():
        if monotonic() >= deadline:
            return UninstallStep(ITEM_START, "failed", UNINSTALL_WAIT_TIMEOUT)
        sleep(WAIT_STEP_SECONDS)
    return None


def run(
    *,
    vault: SecretStore,
    autostart: AutostartStore,
    trash: TrashPort,
    cleaner: FolderCleaner,
    waiter: ProcessWaiter,
    probe: InstanceProbe,
    paths: UninstallPaths,
    protected: Sequence[Path],
    frozen: bool,
    delete_data: bool,
    wait_pid: int | None = None,
    sleep: Callable[[float], None] = time.sleep,
    monotonic: Callable[[], float] = time.monotonic,
) -> UninstallResult:
    """지우기 차례(3.3): 앱이 꺼졌는지 → 보관소 → 시작 앱 등록 → 자료 폴더 → 프로그램 폴더.
    단계가 실패해도 다음 단계를 한다. 프로그램 폴더는 마지막이다."""
    blocked = _wait_for_app(
        wait_pid=wait_pid, waiter=waiter, probe=probe, sleep=sleep, monotonic=monotonic
    )
    if blocked is not None:
        return UninstallResult((blocked,))
    steps = [
        _remove_vault(vault),
        _remove_autostart(autostart, paths.program_dir),
        _remove_data(trash, paths.data_dir, delete_data),
        _remove_program(cleaner, paths, protected, frozen),
    ]
    return UninstallResult(tuple(steps))


def _remove_vault(vault: SecretStore) -> UninstallStep:
    failed = False
    for name in all_secret_names():
        try:
            vault.delete(name)  # 없던 항목은 성공이다(`SecretStore.delete`의 약속)
        except Exception:  # 오류 글에 항목 이름이나 값을 싣지 않는다
            failed = True
    if failed:
        return UninstallStep(ITEM_VAULT, "failed", UNINSTALL_VAULT_FAILED)
    return UninstallStep(ITEM_VAULT, "removed", UNINSTALL_VAULT_REMOVED)


def _remove_autostart(autostart: AutostartStore, program_dir: Path) -> UninstallStep:
    try:
        command = autostart.read() if autostart.supported() else None
        if command is None:
            return UninstallStep(ITEM_AUTOSTART, "removed", UNINSTALL_AUTOSTART_NONE)
        if not autostart_points_here(command, program_dir):
            return UninstallStep(ITEM_AUTOSTART, "kept", UNINSTALL_AUTOSTART_OTHER_FOLDER)
        autostart.delete()
    except OSError:
        return UninstallStep(ITEM_AUTOSTART, "failed", UNINSTALL_AUTOSTART_FAILED)
    return UninstallStep(ITEM_AUTOSTART, "removed", UNINSTALL_AUTOSTART_REMOVED)


def _remove_data(trash: TrashPort, data_dir: Path, delete_data: bool) -> UninstallStep:
    if not delete_data:
        return UninstallStep(ITEM_DATA, "kept", UNINSTALL_DATA_KEPT)
    if not data_dir.exists():
        return UninstallStep(ITEM_DATA, "skipped", UNINSTALL_DATA_KEPT)
    try:
        trash.send_to_trash(data_dir)
    except OSError:
        return UninstallStep(ITEM_DATA, "failed", UNINSTALL_DATA_FAILED)
    return UninstallStep(ITEM_DATA, "removed", UNINSTALL_DATA_REMOVED)


def _remove_program(
    cleaner: FolderCleaner, paths: UninstallPaths, protected: Sequence[Path], frozen: bool
) -> UninstallStep:
    refused = check_program_folder(paths, protected, frozen=frozen)
    if refused is not None:
        return UninstallStep(ITEM_PROGRAM, "failed", text_uninstall_program_refused(refused))
    try:
        cleaner.schedule_removal(paths.program_dir)
    except OSError:
        return UninstallStep(
            ITEM_PROGRAM, "failed", text_uninstall_program_refused("지우기를 시작하지 못함")
        )
    return UninstallStep(ITEM_PROGRAM, "removed", UNINSTALL_PROGRAM_SCHEDULED)
