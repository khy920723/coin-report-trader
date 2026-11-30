"""시험 공통 설정(M0 명세 3.5절, 4절 5번, M1 명세 3.13, M2 명세 3.15).

- 자료 폴더: autouse 픽스처가 모든 시험에서 `LOCALAPPDATA`(Windows)와 `XDG_DATA_HOME`(Linux)를
  그 시험의 `tmp_path`로 바꾼다. 실제 사용자 폴더를 쓰는 시험은 없다. 시험이 이 값을 다시 바꿔도
  된다(같은 `monkeypatch`라 시험이 끝나면 함께 되돌아간다).
- Qt: `QT_QPA_PLATFORM`이 없으면 offscreen으로 둔다(첫 `QApplication`을 만들기 전에 정해야 한다).
- 네트워크 차단: `pytest_configure`에서 걸고 `pytest_unconfigure`에서 푼다. 수집, 모든 픽스처,
  모든 시험이 그 안에서 돈다. 끄는 마커나 옵션은 없다.
  - 막는 것: IP 소켓(`AF_INET`, `AF_INET6`)의 `connect`·`connect_ex`·`sendto`·`sendmsg`에서 대상이
    루프백이나 미지정 주소가 아닌 것, `socket.create_connection`, 이름 해석(`getaddrinfo`,
    `gethostbyname`, `gethostbyname_ex`)에서 "localhost"가 아닌 이름, 역방향 조회(`gethostbyaddr`,
    `getnameinfo`)에서 루프백과 이 PC 이름이 아닌 것, Windows의 `IocpProactor.connect`·`sendto`.
  - 프록시 설정(`*_proxy` 환경 변수, Windows 레지스트리의 프록시)을 비운다. 비우기 전에 적힌 로컬
    프록시의 포트로 가는 루프백 연결도 막는다(로컬 프록시를 거쳐 밖으로 나갈 수 있다).
  - 막으면 `RealNetworkBlocked`(AssertionError의 하위)를 낸다. `OSError`가 아니어서 앱 코드가
    "연결 실패"로 삼키지 않는다. 막을 때마다 기록하고, 시험의 정리 단계에서 기록이 남아 있으면 그
    시험을 실패로 만든다(예외가 삼켜졌어도). 일부러 막는 시험은 `network_guard.expect_blocked()`로
    감싼다.
  - 한계: 자식 프로세스, Python `socket`을 거치지 않는 확장 모듈(앱은 QtNetwork의 로컬
    소켓(이름 있는 파이프, 유닉스 소켓)만 쓰고 네트워크 소켓은 쓰지 않는다), 원래 함수를 일부러
    되돌리는 코드는 막지 못한다.
- keyring 장치(M1 명세 3.13): `pytest_configure`에서 걸고 `pytest_unconfigure`에서 푼다.
  - 막는 것: keyring 패키지의 모듈 함수 `get_password`, `set_password`, `delete_password`,
    `get_credential`(`keyring`과 `keyring.core`의 이름 모두)과, keyring 패키지에 정의된 백엔드
    클래스(`keyring.backend.KeyringBackend`와 그 하위 클래스. 장치를 건 뒤에 생기는 하위 클래스도
    포함)의 같은 네 메서드.
  - 막지 않는 것: 백엔드의 종류를 읽는 `keyring.get_keyring()`(과 `set_keyring`), keyring의 클래스를
    물려받지 않은 시험 안의 객체.
  - 부르면 `KeyringBlocked`(AssertionError의 하위)를 낸다. 네트워크 차단처럼 부를 때마다 기록하고,
    시험의 정리 단계에서 기록이 남아 있으면 그 시험을 실패로 만든다(예외가 삼켜졌어도). 일부러
    부르는 시험은 `keyring_guard.expect_blocked()`로 감싼다.
- `claude` 실행 장치(M2 명세 3.15): `pytest_configure`에서 걸고 `pytest_unconfigure`에서
  푼다. 세션과 CI는 진짜 `claude`를 부르지 않는다(네트워크 차단은 자식 프로세스를 막지 못한다).
  - 막는 것: `subprocess.Popen`이 띄우는 실행 파일의 이름이 `claude`, `claude.exe`,
    `claude.cmd`인 것(대소문자 무관, 경로째 적어도 이름만 본다). `subprocess.run`·`call`·
    `check_call`·`check_output`, `os.popen`, asyncio의 자식 프로세스처럼 `Popen`을 거치는 것은
    모두 걸린다. 보는 곳은 `executable`, 인자 목록의 첫 항목, 글 하나로 준 명령(그 글 전체와 첫
    낱말), `shell=True`이면 명령 글의 모든 낱말이다. `Popen`을 만들기 전에 막으므로 프로세스가
    뜨지 않는다.
  - 막지 않는 것: `[sys.executable, 가짜 실행 파일]`(가짜 실행기의 시험. 3.15), 이름이 다른
    실행 파일.
  - 막으면 `ClaudeBlocked`(AssertionError의 하위)를 낸다. 다른 두 장치처럼 막을 때마다 기록하고
    세며(`claude_guard.blocked_by_test`), 시험의 정리 단계에서 기록이 남아 있으면 그 시험을
    실패로 만든다(예외가 삼켜졌어도). 일부러 막는 시험은 `claude_guard.expect_blocked()`로
    감싼다.
  - 한계: `subprocess`를 거치지 않고 프로세스를 띄우는 것(`os.system`, `os.exec*`,
    `os.spawn*`, `os.posix_spawn`, `_posixsubprocess`, Qt의 `QProcess`), 다른 이름으로 바꾼
    사본, 원래 함수를 일부러 되돌리는 코드는 막지 못한다.
- `winreg` 쓰기 막기 장치(M1 명세 3.16.4): `pytest_configure`에서 걸고 `pytest_unconfigure`에서
  푼다. 시험은 실제 레지스트리를 쓰지 않는다.
  - 막는 것: 진짜 `winreg` 모듈의 쓰기 함수 `SetValue`, `SetValueEx`, `DeleteValue`, `DeleteKey`,
    `CreateKey`, `CreateKeyEx`. 원래 함수를 부르기 전에 막으므로 레지스트리에 닿지 않는다.
  - 막지 않는 것: 읽기 함수(`OpenKey`, `QueryValueEx` 등), 시험이 `sys.modules`에 넣은 가짜
    `winreg` 모듈(진짜 모듈이 아니므로 그 가짜를 쓴다).
  - Windows가 아니면 `winreg`가 없어 할 일이 없다(건 함수가 없다).
  - 막으면 `WinregBlocked`(AssertionError의 하위)를 낸다. 다른 장치처럼 막을 때마다 기록하고
    세며(`winreg_guard.blocked_by_test`), 시험의 정리 단계에서 기록이 남아 있으면 그 시험을
    실패로 만든다(예외가 삼켜졌어도). 일부러 부르는 시험은 `winreg_guard.expect_blocked()`로
    감싼다.
  - 한계: 장치를 걸기 전에 `from winreg import SetValueEx`처럼 함수를 따로 가져간 이름, `ctypes`로
    부르는 Windows API, 자식 프로세스, 원래 함수를 일부러 되돌리는 코드는 막지 못한다.
- `setQuitOnLastWindowClosed` 되돌리기(M4 명세 3.11): autouse 픽스처가 시험마다 끝에 그 값을
  `True`로 되돌린다(`QApplication`이 이미 있을 때만. 없으면 만들지 않고 Qt도 불러오지 않는다). 그
  값은 앱 전체의 값이라 트레이를 쓰는 창을 만든 시험의 `False`가 다음 시험에 남지 않게 한다.
- 수용 시나리오: `@pytest.mark.scenario("A1")`처럼 명세의 번호를 붙인다. A12(M0), B22(M1 명세 6절),
  C30(M2 명세 6절) 시험은 수집한 시험의 맨 끝으로 옮겨(`LAST_SCENARIOS`), 앞에서 돈 시나리오의 막힌
  시도 기록을 본다.

시험은 `network_guard`, `keyring_guard`, `claude_guard`, `winreg_guard` 픽스처로 네 장치를
받는다.
`pythonpath = ["tests"]`(M1 명세 3.12)로 시험 파일이 `tests/` 아래 모듈을 import할 수는 있지만, 이
파일은 pytest가 따로 읽어 들이는 설정 파일이므로 import하지 않고 픽스처로 받는다.
"""

import inspect
import ipaddress
import os
import re
import socket
import subprocess
import sys
import threading
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

DATA_DIR_VARIABLES = ("LOCALAPPDATA", "XDG_DATA_HOME")
SCENARIO_MARKER = "scenario"
LAST_SCENARIOS = ("A12", "B22", "C30")

_INET_FAMILIES = (socket.AF_INET, socket.AF_INET6)
_REPORT_LIMIT = 10
_DEFAULT_PROXY_PORTS = {"http": 80, "https": 443, "socks": 1080, "socks5": 1080, "socks5h": 1080}


class RealNetworkBlocked(AssertionError):
    """시험이 실제 네트워크로 나가려 했다."""


class KeyringBlocked(AssertionError):
    """시험이 keyring의 값 읽기·쓰기·지우기를 불렀다(M1 명세 3.13)."""


class ClaudeBlocked(AssertionError):
    """시험이 이름이 `claude`인 실행 파일을 띄우려 했다(M2 명세 3.15)."""


class WinregBlocked(AssertionError):
    """시험이 진짜 `winreg`의 쓰기 함수를 불렀다(M1 명세 3.16.4)."""


# --- 자료 폴더 -------------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _data_dir_in_tmp_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """모든 시험에서 자료 폴더의 기준(`LOCALAPPDATA`, `XDG_DATA_HOME`)을 `tmp_path`로 바꾼다."""
    for name in DATA_DIR_VARIABLES:
        monkeypatch.setenv(name, str(tmp_path))


@pytest.fixture(autouse=True)
def _restore_quit_on_last_window_closed() -> Iterator[None]:
    """시험이 끝나면 `QApplication.setQuitOnLastWindowClosed`를 `True`로 되돌린다(M4 명세 3.11).
    `QApplication`이 이미 있을 때만 한다. Qt를 불러오지 않은 시험에서는 아무것도 하지 않는다."""
    yield
    widgets = sys.modules.get("PySide6.QtWidgets")
    if widgets is None:
        return
    if widgets.QApplication.instance() is not None:
        widgets.QApplication.setQuitOnLastWindowClosed(True)


# --- 네트워크 차단 ---------------------------------------------------------------------------


def _host_text(host: object) -> str | None:
    if host is None:
        return None
    if isinstance(host, bytes | bytearray):
        return bytes(host).decode("ascii", "replace")
    return str(host)


def _ip(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


def is_local_host(host: object) -> bool:
    """루프백, 미지정 주소(바인드용), 빈 값, "localhost"면 True. 그 밖의 주소와 이름은 False."""
    text = _host_text(host)
    if text is None or text == "" or text.lower().rstrip(".") == "localhost":
        return True
    address = _ip(text)
    if address is None:
        return False  # 이름은 해석하면 밖으로 나간다
    return address.is_loopback or address.is_unspecified


def _proxy_ports(values: dict[str, str]) -> frozenset[int]:
    """`*_proxy` 값 가운데 호스트가 로컬인 것의 포트."""
    from urllib.parse import urlsplit

    ports: set[int] = set()
    for name, value in values.items():
        lower = name.lower()
        if not lower.endswith("_proxy") or lower.endswith("no_proxy"):
            continue
        text = value.strip()
        if not text:
            continue
        if "://" not in text:
            text = "http://" + text
        try:
            parts = urlsplit(text)
            host, port = parts.hostname, parts.port
        except ValueError:
            continue
        if not host or not is_local_host(host):
            continue
        port = port if port is not None else _DEFAULT_PROXY_PORTS.get(parts.scheme.lower())
        if port is not None and 0 < port < 65536:
            ports.add(port)
    return frozenset(ports)


class NetworkGuard:
    """실제 네트워크 차단 장치. 시험은 `network_guard` 픽스처로 받는다."""

    Blocked = RealNetworkBlocked

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: list[str] = []
        self._installed: dict[tuple[object, str], object] = {}
        self.proxy_ports: frozenset[int] = frozenset()
        # 시험(nodeid)마다 정리 단계에서 본 막힌 시도 수.
        self.blocked_by_test: dict[str, int] = {}
        # 수집한 시험의 시나리오 번호 → nodeid 목록.
        self.scenarios: dict[str, list[str]] = {}

    # 기록

    def _enforce(self, blocked: RealNetworkBlocked | None) -> None:
        if blocked is None:
            return
        with self._lock:
            self._attempts.append(str(blocked))
        raise blocked

    def take_attempts(self) -> list[str]:
        with self._lock:
            taken = list(self._attempts)
            self._attempts.clear()
        return taken

    @contextmanager
    def expect_blocked(self) -> Iterator[list[str]]:
        """안에서 막힌 시도를 기대한 것으로 보고 기록에서 뺀다. 하나도 없으면 AssertionError."""
        with self._lock:
            start = len(self._attempts)
        caught: list[str] = []
        try:
            yield caught
        finally:
            with self._lock:
                caught.extend(self._attempts[start:])
                del self._attempts[start:]
        if not caught:
            raise AssertionError("expect_blocked() 안에서 막힌 시도가 없었다")

    @staticmethod
    def report(attempts: list[str]) -> str:
        lines = [f"- {item}" for item in attempts[:_REPORT_LIMIT]]
        if len(attempts) > _REPORT_LIMIT:
            lines.append(f"- 외 {len(attempts) - _REPORT_LIMIT}건")
        return (
            f"실제 네트워크 시도를 {len(attempts)}번 막았다(예외가 삼켜졌어도 실패로 본다. "
            "일부러 막는 시험은 network_guard.expect_blocked()로 감싼다):\n" + "\n".join(lines)
        )

    # 판정

    def address_problem(self, family: int, address: Any, what: str) -> RealNetworkBlocked | None:
        if family not in _INET_FAMILIES:
            return None
        host = address[0] if isinstance(address, tuple) and address else address
        port = address[1] if isinstance(address, tuple) and len(address) >= 2 else None
        if isinstance(port, str) and port.strip().isdigit():
            port = int(port)
        if not is_local_host(host):
            return RealNetworkBlocked(f"실제 네트워크 {what}을 막았다: {address!r}")
        if host is not None and port in self.proxy_ports:
            return RealNetworkBlocked(f"로컬 프록시(포트 {port})로 가는 {what}을 막았다")
        return None

    def name_problem(self, host: Any, what: str = "이름 해석") -> RealNetworkBlocked | None:
        text = _host_text(host)
        if text is None or text.lower().rstrip(".") == "localhost" or _ip(text) is not None:
            return None  # 주소를 그대로 쓰는 해석은 밖으로 나가지 않는다(연결 단계가 본다)
        return RealNetworkBlocked(f"실제 네트워크 {what}을 막았다: {text!r}")

    def reverse_problem(self, host: Any) -> RealNetworkBlocked | None:
        text = _host_text(host)
        if text and text.lower().rstrip(".") in ("localhost", socket.gethostname().lower()):
            return None
        address = _ip(text) if text else None
        if address is not None and address.is_loopback:
            return None
        return RealNetworkBlocked(f"실제 네트워크 역방향 조회를 막았다: {text!r}")

    # 설치

    def is_installed(self) -> bool:
        return bool(self._installed) and all(
            getattr(owner, name, None) is wrapper
            for (owner, name), wrapper in self._installed.items()
        )

    def _set(self, patch: pytest.MonkeyPatch, owner: object, name: str, wrapper: Any) -> None:
        patch.setattr(owner, name, wrapper)
        self._installed[(owner, name)] = wrapper

    def _clear_proxies(self, patch: pytest.MonkeyPatch) -> None:
        values = dict(os.environ)
        registry = getattr(urllib.request, "getproxies_registry", None)
        if registry is not None:
            values |= {f"{key}_proxy": str(value) for key, value in registry().items()}
        self.proxy_ports = _proxy_ports(values)
        for name in list(os.environ):
            lower = name.lower()
            if lower.endswith("_proxy") and not lower.endswith("no_proxy"):
                patch.delenv(name, raising=False)
        if registry is not None:
            patch.setattr(urllib.request, "getproxies_registry", dict)

    def install(self, patch: pytest.MonkeyPatch) -> None:
        """차단을 건다. `patch.undo()`로 풀린다."""
        self._installed.clear()
        self._clear_proxies(patch)
        guard = self
        sock_cls = socket.socket
        original = {
            name: getattr(sock_cls, name)
            for name in ("connect", "connect_ex", "sendto", "sendmsg")
            if hasattr(sock_cls, name)  # Windows에는 sendmsg가 없다
        }
        lookups = {
            name: getattr(socket, name)
            for name in (
                "getaddrinfo",
                "gethostbyname",
                "gethostbyname_ex",
                "gethostbyaddr",
                "getnameinfo",
                "create_connection",
            )
        }

        def connect(sock: socket.socket, address: Any) -> Any:
            guard._enforce(guard.address_problem(sock.family, address, "연결"))
            return original["connect"](sock, address)

        def connect_ex(sock: socket.socket, address: Any) -> Any:
            guard._enforce(guard.address_problem(sock.family, address, "연결"))
            return original["connect_ex"](sock, address)

        def sendto(sock: socket.socket, data: Any, *args: Any) -> Any:
            target = args[-1] if args else None
            guard._enforce(guard.address_problem(sock.family, target, "송신"))
            return original["sendto"](sock, data, *args)

        def sendmsg(sock: socket.socket, buffers: Any, *args: Any, **kwargs: Any) -> Any:
            target = kwargs.get("address", args[2] if len(args) >= 3 else None)
            if target is not None:
                guard._enforce(guard.address_problem(sock.family, target, "송신"))
            return original["sendmsg"](sock, buffers, *args, **kwargs)

        def getaddrinfo(host: Any, *args: Any, **kwargs: Any) -> Any:
            guard._enforce(guard.name_problem(host))
            return lookups["getaddrinfo"](host, *args, **kwargs)

        def gethostbyname(host: Any) -> Any:
            guard._enforce(guard.name_problem(host))
            return lookups["gethostbyname"](host)

        def gethostbyname_ex(host: Any) -> Any:
            guard._enforce(guard.name_problem(host))
            return lookups["gethostbyname_ex"](host)

        def gethostbyaddr(host: Any) -> Any:
            guard._enforce(guard.reverse_problem(host))
            return lookups["gethostbyaddr"](host)

        def getnameinfo(sockaddr: Any, flags: int) -> Any:
            host = sockaddr[0] if isinstance(sockaddr, tuple) and sockaddr else sockaddr
            guard._enforce(guard.reverse_problem(host))
            return lookups["getnameinfo"](sockaddr, flags)

        def create_connection(address: Any, *args: Any, **kwargs: Any) -> Any:
            # 소켓을 만들기 전에 본다(이름이면 이름 해석도 밖으로 나가므로 연결로 막는다).
            guard._enforce(guard.address_problem(socket.AF_INET, address, "연결"))
            return lookups["create_connection"](address, *args, **kwargs)

        wrappers = {
            "connect": connect,
            "connect_ex": connect_ex,
            "sendto": sendto,
            "sendmsg": sendmsg,
        }
        for name in original:
            self._set(patch, sock_cls, name, wrappers[name])
        for name, wrapper in (
            ("getaddrinfo", getaddrinfo),
            ("gethostbyname", gethostbyname),
            ("gethostbyname_ex", gethostbyname_ex),
            ("gethostbyaddr", gethostbyaddr),
            ("getnameinfo", getnameinfo),
            ("create_connection", create_connection),
        ):
            self._set(patch, socket, name, wrapper)
        if sys.platform == "win32":  # Proactor 루프는 socket.connect를 거치지 않는다.
            import asyncio.windows_events as windows_events

            self._wrap_proactor(patch, windows_events.IocpProactor)

    def _wrap_proactor(self, patch: pytest.MonkeyPatch, proactor: type) -> None:
        guard = self
        original_connect = proactor.connect  # type: ignore[attr-defined]
        original_sendto = proactor.sendto  # type: ignore[attr-defined]

        def connect(self: Any, conn: socket.socket, address: Any) -> Any:
            guard._enforce(guard.address_problem(conn.family, address, "연결"))
            return original_connect(self, conn, address)

        def sendto(
            self: Any, conn: socket.socket, buf: Any, flags: int = 0, addr: Any = None
        ) -> Any:
            if addr is not None:
                guard._enforce(guard.address_problem(conn.family, addr, "송신"))
            return original_sendto(self, conn, buf, flags, addr)

        self._set(patch, proactor, "connect", connect)
        self._set(patch, proactor, "sendto", sendto)


# --- keyring 장치 ---------------------------------------------------------------------------

KEYRING_FUNCTIONS = ("get_password", "set_password", "delete_password", "get_credential")


class KeyringGuard:
    """keyring의 값 읽기·쓰기·지우기를 막는 장치. 시험은 `keyring_guard` 픽스처로 받는다."""

    Blocked = KeyringBlocked

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: list[str] = []
        self._installed: dict[tuple[object, str], object] = {}
        self.guarded_classes: set[type] = set()
        # 시험(nodeid)마다 정리 단계에서 본 막힌 호출 수.
        self.blocked_by_test: dict[str, int] = {}

    def take_attempts(self) -> list[str]:
        with self._lock:
            taken = list(self._attempts)
            self._attempts.clear()
        return taken

    @contextmanager
    def expect_blocked(self) -> Iterator[list[str]]:
        """안에서 막힌 호출을 기대한 것으로 보고 기록에서 뺀다. 하나도 없으면 AssertionError."""
        with self._lock:
            start = len(self._attempts)
        caught: list[str] = []
        try:
            yield caught
        finally:
            with self._lock:
                caught.extend(self._attempts[start:])
                del self._attempts[start:]
        if not caught:
            raise AssertionError("expect_blocked() 안에서 막힌 keyring 호출이 없었다")

    @staticmethod
    def report(attempts: list[str]) -> str:
        lines = [f"- {item}" for item in attempts[:_REPORT_LIMIT]]
        if len(attempts) > _REPORT_LIMIT:
            lines.append(f"- 외 {len(attempts) - _REPORT_LIMIT}건")
        return (
            f"keyring 호출을 {len(attempts)}번 막았다(예외가 삼켜졌어도 실패로 본다. 일부러 부르는 "
            "시험은 keyring_guard.expect_blocked()로 감싼다):\n" + "\n".join(lines)
        )

    def _blocker(self, where: str, name: str) -> Any:
        guard = self

        def blocked(*args: Any, **kwargs: Any) -> Any:
            message = f"keyring의 {where}.{name}을 막았다(시험은 가짜 SecretStore를 쓴다)"
            with guard._lock:
                guard._attempts.append(message)
            raise KeyringBlocked(message)

        blocked.__name__ = name
        blocked.__qualname__ = f"{where}.{name}"
        return blocked

    def _set(self, patch: pytest.MonkeyPatch, owner: object, name: str, wrapper: Any) -> None:
        patch.setattr(owner, name, wrapper)
        self._installed[(owner, name)] = wrapper

    def _guard_class(self, patch: pytest.MonkeyPatch, cls: type) -> None:
        """그 클래스가 스스로 정의한 네 메서드를 막는다(물려받은 것은 부모에서 막힌다)."""
        for name in KEYRING_FUNCTIONS:
            if name in vars(cls):
                self._set(patch, cls, name, self._blocker(cls.__qualname__, name))
        self.guarded_classes.add(cls)

    def is_installed(self) -> bool:
        return bool(self._installed) and all(
            getattr(owner, name, None) is wrapper
            for (owner, name), wrapper in self._installed.items()
        )

    def install(self, patch: pytest.MonkeyPatch) -> None:
        """장치를 건다. `patch.undo()`로 풀린다."""
        import keyring
        import keyring.backend
        import keyring.core

        self._installed.clear()
        self.guarded_classes.clear()
        for module in (keyring, keyring.core):
            for name in KEYRING_FUNCTIONS:
                self._set(patch, module, name, self._blocker(module.__name__, name))

        base = keyring.backend.KeyringBackend
        pending = [base]
        while pending:
            cls = pending.pop()
            self._guard_class(patch, cls)
            pending.extend(cls.__subclasses__())

        # 장치를 건 뒤에 생기는 하위 클래스(늦게 import한 백엔드 모듈이나 시험이 만든 것)도 막는다.
        # 메타클래스가 클래스마다 `set_password`를 감싸 다시 넣으므로 그 뒤에 막는다.
        meta = type(base)
        original_init = meta.__init__
        guard = self

        def init(cls: type, *args: Any, **kwargs: Any) -> None:
            original_init(cls, *args, **kwargs)
            guard._guard_class(patch, cls)

        patch.setattr(meta, "__init__", init)


# --- claude 실행 장치 ------------------------------------------------------------------------

CLAUDE_NAMES = frozenset({"claude", "claude.exe", "claude.cmd"})
# `shell=True`의 명령 글을 낱말로 나누는 자리: 빈칸, 따옴표, 셸의 이음표.
_SHELL_SPLIT = re.compile(r"[\s;&|()<>\"'`]+")


def _base_name(program: object) -> str:
    """경로째 적은 실행 파일의 이름(소문자). `/`와 `\\`를 모두 경로의 구분으로 본다."""
    text = os.fsdecode(program) if isinstance(program, str | bytes | os.PathLike) else str(program)
    return re.split(r"[\\/]", text.strip())[-1].lower()


def claude_program(args: Any, executable: Any = None, shell: bool = False) -> str | None:
    """`Popen(args, executable=…, shell=…)`이 띄울 실행 파일 가운데 이름이 `claude`인 것.

    없으면 None. 보는 곳은 모듈의 글(`claude` 실행 장치)에 적었다.
    """
    candidates: list[Any] = []
    if executable is not None:
        candidates.append(executable)
    if isinstance(args, str | bytes | os.PathLike):
        command = os.fsdecode(args)
        if shell:
            candidates.extend(_SHELL_SPLIT.split(command))
        else:
            candidates.append(command)  # POSIX에서는 글 전체가 실행 파일이다
            stripped = command.strip()
            if stripped.startswith('"'):  # Windows의 명령 줄: 따옴표로 감싼 첫 낱말
                candidates.append(stripped[1:].split('"', 1)[0])
            elif stripped:
                candidates.append(stripped.split(maxsplit=1)[0])
    else:
        items = list(args) if args is not None else []
        if items:
            if shell:
                candidates.extend(_SHELL_SPLIT.split(os.fsdecode(items[0])))
            else:
                candidates.append(items[0])
    for candidate in candidates:
        if candidate and _base_name(candidate) in CLAUDE_NAMES:
            return os.fsdecode(candidate) if not isinstance(candidate, str) else candidate
    return None


class ClaudeGuard:
    """이름이 `claude`인 실행 파일을 띄우는 `subprocess` 호출을 막고 세는 장치(M2 명세 3.15).

    시험은 `claude_guard` 픽스처로 받는다.
    """

    Blocked = ClaudeBlocked

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: list[str] = []
        self._installed: dict[tuple[object, str], object] = {}
        # 시험(nodeid)마다 정리 단계에서 본 막힌 호출 수(M2 명세 C30이 본다).
        self.blocked_by_test: dict[str, int] = {}

    def take_attempts(self) -> list[str]:
        with self._lock:
            taken = list(self._attempts)
            self._attempts.clear()
        return taken

    @contextmanager
    def expect_blocked(self) -> Iterator[list[str]]:
        """안에서 막힌 호출을 기대한 것으로 보고 기록에서 뺀다. 하나도 없으면 AssertionError."""
        with self._lock:
            start = len(self._attempts)
        caught: list[str] = []
        try:
            yield caught
        finally:
            with self._lock:
                caught.extend(self._attempts[start:])
                del self._attempts[start:]
        if not caught:
            raise AssertionError("expect_blocked() 안에서 막힌 claude 실행이 없었다")

    @staticmethod
    def report(attempts: list[str]) -> str:
        lines = [f"- {item}" for item in attempts[:_REPORT_LIMIT]]
        if len(attempts) > _REPORT_LIMIT:
            lines.append(f"- 외 {len(attempts) - _REPORT_LIMIT}건")
        return (
            f"claude 실행을 {len(attempts)}번 막았다(예외가 삼켜졌어도 실패로 본다. 시험은 가짜 "
            "실행기나 [sys.executable, 가짜 실행 파일]을 쓴다. 일부러 띄우는 시험은 "
            "claude_guard.expect_blocked()로 감싼다):\n" + "\n".join(lines)
        )

    def is_installed(self) -> bool:
        return bool(self._installed) and all(
            getattr(owner, name, None) is wrapper
            for (owner, name), wrapper in self._installed.items()
        )

    def install(self, patch: pytest.MonkeyPatch) -> None:
        """장치를 건다. `patch.undo()`로 풀린다.

        `Popen.__init__`을 감싼다. 클래스는 그대로이므로 `isinstance`와, 장치를 걸기 전에 가져간
        `Popen`의 이름도 모두 이 장치를 거친다.
        """
        self._installed.clear()
        original = subprocess.Popen.__init__
        signature = inspect.signature(original)
        guard = self

        def init(popen: Any, *args: Any, **kwargs: Any) -> None:
            try:
                bound = signature.bind(popen, *args, **kwargs)
            except TypeError:
                original(popen, *args, **kwargs)  # 인자가 틀리면 원래의 오류를 그대로 낸다
                return
            values = bound.arguments
            program = claude_program(
                values.get("args"), values.get("executable"), bool(values.get("shell", False))
            )
            if program is not None:
                message = f"이름이 claude인 실행 파일({_base_name(program)})을 띄우는 것을 막았다"
                with guard._lock:
                    guard._attempts.append(message)
                raise ClaudeBlocked(message)
            original(popen, *args, **kwargs)

        init.__name__ = "__init__"
        init.__qualname__ = "Popen.__init__"
        patch.setattr(subprocess.Popen, "__init__", init)
        self._installed[(subprocess.Popen, "__init__")] = init


# --- winreg 쓰기 막기 장치 -------------------------------------------------------------------

WINREG_WRITE_FUNCTIONS = (
    "SetValue",
    "SetValueEx",
    "DeleteValue",
    "DeleteKey",
    "CreateKey",
    "CreateKeyEx",
)


class WinregGuard:
    """진짜 `winreg`의 쓰기 함수를 막고 세는 장치(M1 명세 3.16.4).

    시험은 `winreg_guard` 픽스처로 받는다. Windows가 아니면 `winreg`가 없어 건 함수가 없다.
    """

    Blocked = WinregBlocked

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._attempts: list[str] = []
        self._installed: dict[tuple[object, str], object] = {}
        self._ready = False
        self.module: Any = None
        """장치를 건 `winreg` 모듈. 없으면(Windows가 아니면) `None`."""
        # 시험(nodeid)마다 정리 단계에서 본 막힌 호출 수.
        self.blocked_by_test: dict[str, int] = {}

    def take_attempts(self) -> list[str]:
        with self._lock:
            taken = list(self._attempts)
            self._attempts.clear()
        return taken

    @contextmanager
    def expect_blocked(self) -> Iterator[list[str]]:
        """안에서 막힌 호출을 기대한 것으로 보고 기록에서 뺀다. 하나도 없으면 AssertionError."""
        with self._lock:
            start = len(self._attempts)
        caught: list[str] = []
        try:
            yield caught
        finally:
            with self._lock:
                caught.extend(self._attempts[start:])
                del self._attempts[start:]
        if not caught:
            raise AssertionError("expect_blocked() 안에서 막힌 winreg 쓰기가 없었다")

    @staticmethod
    def report(attempts: list[str]) -> str:
        lines = [f"- {item}" for item in attempts[:_REPORT_LIMIT]]
        if len(attempts) > _REPORT_LIMIT:
            lines.append(f"- 외 {len(attempts) - _REPORT_LIMIT}건")
        return (
            f"winreg 쓰기를 {len(attempts)}번 막았다(예외가 삼켜졌어도 실패로 본다. 시험은 가짜 "
            "winreg 모듈이나 FakeAutostart를 쓴다. 일부러 부르는 시험은 "
            "winreg_guard.expect_blocked()로 감싼다):\n" + "\n".join(lines)
        )

    def _blocker(self, name: str) -> Any:
        guard = self

        def blocked(*args: Any, **kwargs: Any) -> Any:
            message = f"winreg.{name}을 막았다(실제 레지스트리를 쓰지 않는다)"
            with guard._lock:
                guard._attempts.append(message)
            raise WinregBlocked(message)

        blocked.__name__ = name
        blocked.__qualname__ = f"winreg.{name}"
        return blocked

    def is_installed(self) -> bool:
        return self._ready and all(
            getattr(owner, name, None) is wrapper
            for (owner, name), wrapper in self._installed.items()
        )

    def install(self, patch: pytest.MonkeyPatch, module: Any = None) -> None:
        """장치를 건다. `patch.undo()`로 풀린다.

        `module`을 주지 않으면 `winreg`를 import해 건다. import할 수 없으면(Windows가 아니면) 할
        일이 없다. `module`은 장치의 시험이 다른 운영체제에서도 같은 동작을 보려고 넘긴다.
        """
        self._installed.clear()
        self._ready = False
        if module is None:
            try:
                import winreg as module  # Windows에만 있다
            except ImportError:
                module = None
        self.module = module
        if module is not None:
            for name in WINREG_WRITE_FUNCTIONS:
                wrapper = self._blocker(name)
                patch.setattr(module, name, wrapper)
                self._installed[(module, name)] = wrapper
        self._ready = True


GUARD = NetworkGuard()
KEYRING_GUARD = KeyringGuard()
CLAUDE_GUARD = ClaudeGuard()
WINREG_GUARD = WinregGuard()
_PATCH = pytest.StashKey[pytest.MonkeyPatch]()


@pytest.fixture
def network_guard() -> NetworkGuard:
    """이 세션의 네트워크 차단 장치."""
    return GUARD


@pytest.fixture
def keyring_guard() -> KeyringGuard:
    """이 세션의 keyring 장치."""
    return KEYRING_GUARD


@pytest.fixture
def claude_guard() -> ClaudeGuard:
    """이 세션의 claude 실행 장치."""
    return CLAUDE_GUARD


@pytest.fixture
def winreg_guard() -> WinregGuard:
    """이 세션의 winreg 쓰기 막기 장치."""
    return WINREG_GUARD


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", f"{SCENARIO_MARKER}(id): 명세의 수용 시나리오 번호")
    patch = pytest.MonkeyPatch()
    GUARD.install(patch)
    KEYRING_GUARD.install(patch)
    CLAUDE_GUARD.install(patch)
    WINREG_GUARD.install(patch)
    config.stash[_PATCH] = patch


def pytest_unconfigure(config: pytest.Config) -> None:
    patch = config.stash.get(_PATCH, None)
    if patch is not None:
        patch.undo()
        del config.stash[_PATCH]


def pytest_collection_finish(session: pytest.Session) -> None:
    """수집 중의 막힌 시도를 보고, 시나리오를 적고, A12, B22, C30 시험을 맨 끝으로 옮긴다.

    `LAST_SCENARIOS`의 차례(A12, B22, 그다음 C30)로 옮기고, 같은 번호 안의 차례는 그대로 둔다.
    순서는 여기서 옮긴다. `pytest_collection_modifyitems`에서 옮기면 `--ff`, `--nf`처럼 그 뒤에
    순서를 바꾸는 플러그인이 이 시험들을 앞으로 되돌릴 수 있다. 이 훅은 모든 정렬과 `-k` 등의 선택이
    끝난 뒤에 불리고, 실행은 `session.items`의 순서를 따른다.
    """
    attempts = GUARD.take_attempts()
    if attempts:
        raise pytest.UsageError("수집 중 " + GUARD.report(attempts))
    keyring_attempts = KEYRING_GUARD.take_attempts()
    if keyring_attempts:
        raise pytest.UsageError("수집 중 " + KEYRING_GUARD.report(keyring_attempts))
    claude_attempts = CLAUDE_GUARD.take_attempts()
    if claude_attempts:
        raise pytest.UsageError("수집 중 " + CLAUDE_GUARD.report(claude_attempts))
    winreg_attempts = WINREG_GUARD.take_attempts()
    if winreg_attempts:
        raise pytest.UsageError("수집 중 " + WINREG_GUARD.report(winreg_attempts))
    items = session.items
    last = [item for name in LAST_SCENARIOS for item in items if _scenario(item) == name]
    if last:
        items[:] = [item for item in items if _scenario(item) not in LAST_SCENARIOS] + last
    GUARD.scenarios.clear()
    for item in items:
        scenario = _scenario(item)
        if scenario is not None:
            GUARD.scenarios.setdefault(scenario, []).append(item.nodeid)


def _scenario(item: pytest.Item) -> str | None:
    marker = item.get_closest_marker(SCENARIO_MARKER)
    return str(marker.args[0]) if marker is not None and marker.args else None


def _guard_problem() -> str | None:
    if not GUARD.is_installed():
        return "실제 네트워크 차단이 풀려 있다(socket 함수를 되돌린 코드가 있다)"
    if not KEYRING_GUARD.is_installed():
        return "keyring 장치가 풀려 있다(keyring 함수를 되돌린 코드가 있다)"
    if not CLAUDE_GUARD.is_installed():
        return "claude 실행 장치가 풀려 있다(subprocess.Popen.__init__을 되돌린 코드가 있다)"
    if not WINREG_GUARD.is_installed():
        return "winreg 쓰기 막기 장치가 풀려 있다(winreg 함수를 되돌린 코드가 있다)"
    problems = []
    attempts = GUARD.take_attempts()
    if attempts:
        problems.append(GUARD.report(attempts))
    keyring_attempts = KEYRING_GUARD.take_attempts()
    if keyring_attempts:
        problems.append(KEYRING_GUARD.report(keyring_attempts))
    claude_attempts = CLAUDE_GUARD.take_attempts()
    if claude_attempts:
        problems.append(CLAUDE_GUARD.report(claude_attempts))
    winreg_attempts = WINREG_GUARD.take_attempts()
    if winreg_attempts:
        problems.append(WINREG_GUARD.report(winreg_attempts))
    return "\n".join(problems) or None


@pytest.hookimpl(wrapper=True)
def pytest_runtest_setup(item: pytest.Item) -> Iterator[None]:
    problem = _guard_problem()  # 앞 시험이 끝난 뒤(남은 스레드 등)의 시도도 여기서 잡는다
    if problem is not None:
        pytest.fail(f"시험 준비 전: {problem}", pytrace=False)
    return (yield)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item: pytest.Item, nextitem: pytest.Item | None) -> Iterator[None]:
    try:
        return (yield)
    finally:
        # 정리 단계는 함수·모듈·세션 범위 픽스처의 정리까지 담는다.
        installed = GUARD.is_installed()
        keyring_installed = KEYRING_GUARD.is_installed()
        claude_installed = CLAUDE_GUARD.is_installed()
        winreg_installed = WINREG_GUARD.is_installed()
        attempts = GUARD.take_attempts()
        keyring_attempts = KEYRING_GUARD.take_attempts()
        claude_attempts = CLAUDE_GUARD.take_attempts()
        winreg_attempts = WINREG_GUARD.take_attempts()
        GUARD.blocked_by_test[item.nodeid] = len(attempts)
        KEYRING_GUARD.blocked_by_test[item.nodeid] = len(keyring_attempts)
        CLAUDE_GUARD.blocked_by_test[item.nodeid] = len(claude_attempts)
        WINREG_GUARD.blocked_by_test[item.nodeid] = len(winreg_attempts)
        if not installed:
            pytest.fail("실제 네트워크 차단이 풀려 있다", pytrace=False)
        if not keyring_installed:
            pytest.fail("keyring 장치가 풀려 있다", pytrace=False)
        if not claude_installed:
            pytest.fail("claude 실행 장치가 풀려 있다", pytrace=False)
        if not winreg_installed:
            pytest.fail("winreg 쓰기 막기 장치가 풀려 있다", pytrace=False)
        problems = []
        if attempts:
            problems.append(GUARD.report(attempts))
        if keyring_attempts:
            problems.append(KEYRING_GUARD.report(keyring_attempts))
        if claude_attempts:
            problems.append(CLAUDE_GUARD.report(claude_attempts))
        if winreg_attempts:
            problems.append(WINREG_GUARD.report(winreg_attempts))
        if problems:
            pytest.fail("\n".join(problems), pytrace=False)


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    for guard in (GUARD, KEYRING_GUARD, CLAUDE_GUARD, WINREG_GUARD):
        attempts = guard.take_attempts()
        if attempts:
            sys.stderr.write(f"\n세션 끝: {guard.report(attempts)}\n")
            session.exitstatus = pytest.ExitCode.TESTS_FAILED
