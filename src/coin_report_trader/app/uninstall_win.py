"""프로그램 지우기의 Windows 호출(프로그램 지우기 명세 3.3, 3.4, 3.8).

`ctypes`와 `subprocess`는 모두 함수 안에서만 import하고 부른다(`--self-test`의 import 점검이
Linux에서도 이 모듈을 import한다). 단위 시험은 이 모듈의 함수를 부르지 않는다. 지우는 대상은 부르는
쪽이 넘긴 폴더 하나뿐이고, 거래소와 `claude`는 부르지 않는다.
"""

import os
import sys
import tempfile
from pathlib import Path
from typing import Final

SYNCHRONIZE: Final = 0x00100000
WAIT_OBJECT_0: Final = 0
FO_DELETE: Final = 0x0003
FOF_ALLOWUNDO: Final = 0x0040
"""`FOF_NOCONFIRMATION`은 쓰지 않는다. 휴지통을 쓸 수 없어 영구 삭제가 될 처지이면 Windows가
직접 묻는다."""
CREATE_NO_WINDOW: Final = 0x08000000
DETACHED_PROCESS: Final = 0x00000008
RETRIES: Final = 15
_UNSAFE_PATH_CHARS: Final = ("%", '"', "!", "^", "&", "|", "<", ">")


class WindowsTrash:
    """`TrashPort`의 진짜: `SHFileOperationW`로 휴지통으로 보낸다."""

    def send_to_trash(self, path: Path) -> None:
        if sys.platform != "win32":
            raise OSError("Windows가 아닙니다")
        import ctypes
        from ctypes import wintypes

        class ShFileOp(ctypes.Structure):
            _fields_ = (
                ("hwnd", wintypes.HWND),
                ("wFunc", wintypes.UINT),
                ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR),
                ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wintypes.LPCWSTR),
            )

        source = ctypes.create_unicode_buffer(str(path) + "\0")  # 끝이 널 둘이어야 한다
        op = ShFileOp(None, FO_DELETE, ctypes.cast(source, wintypes.LPCWSTR), None, FOF_ALLOWUNDO)
        code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))  # type: ignore[attr-defined]
        if code != 0 or op.fAnyOperationsAborted:
            raise OSError("휴지통으로 보내지 못했습니다")


class CmdFolderCleaner:
    """`FolderCleaner`의 진짜: 떼어 낸 숨은 `cmd.exe /c`가 폴더가 지워질 때까지 1초 간격으로
    최대 15번 `rmdir /s /q`를 다시 한다. 끝나기를 기다리지 않는다."""

    def schedule_removal(self, path: Path) -> None:
        if sys.platform != "win32":
            raise OSError("Windows가 아닙니다")
        text = str(path)
        if any(char in text for char in _UNSAFE_PATH_CHARS):
            raise OSError("폴더 경로에 쓸 수 없는 글자가 있습니다")
        import subprocess

        script = (
            f"for /l %i in (1,1,{RETRIES}) do ("
            f'if exist "{text}" (rmdir /s /q "{text}" & ping -n 2 127.0.0.1 >nul))'
        )
        subprocess.Popen(
            [
                os.path.join(os.environ.get("SYSTEMROOT", r"C:\Windows"), "System32", "cmd.exe"),
                "/c",
                script,
            ],
            cwd=tempfile.gettempdir(),  # 지울 폴더 안에서 돌면 폴더가 잠긴다
            creationflags=CREATE_NO_WINDOW | DETACHED_PROCESS,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            close_fds=True,
        )


class WindowsProcessWaiter:
    """`ProcessWaiter`의 진짜: `OpenProcess`와 `WaitForSingleObject`."""

    def wait_exit(self, pid: int, timeout_s: float) -> bool:
        if sys.platform != "win32":
            return True
        import ctypes

        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
        if not handle:
            return True  # 이미 없다
        try:
            return bool(
                kernel32.WaitForSingleObject(handle, int(timeout_s * 1000)) == WAIT_OBJECT_0
            )
        finally:
            kernel32.CloseHandle(handle)


def launch_detached(command: list[str]) -> None:
    """지우기 파일을 앱에서 떼어 낸 프로세스로 띄운다(앱이 끝나도 계속 돈다). 못 띄우면 `OSError`.
    """
    import subprocess

    flags = 0
    if sys.platform == "win32":
        flags = CREATE_NO_WINDOW | DETACHED_PROCESS
    subprocess.Popen(
        command,
        cwd=tempfile.gettempdir(),
        creationflags=flags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
    )
