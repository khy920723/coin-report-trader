"""일반 실행: 자료 폴더, 로그, DB를 준비하고 창을 띄운다. 창을 닫으면 끝난다(트레이는 M4).

한 번 더 켜기(3.8.1): `QApplication`을 만든 뒤 켜는 순서 1보다 앞에서 `single_instance`가 잠금을
잡거나, 먼저 켠 쪽에 알리고 창 없이 0으로 끝낸다.

켜는 순서(M1 명세 3.8): 1. 자료 폴더와 로그를 준비하고 DB를 열어 `migrate`한 뒤 닫는다. 2. 창을
만든다. 3. 창을 띄운 뒤 자료 스레드와 보내기 스레드를 시작한다. 1과 2에서 난 오류는 로그에 쓰고
`logs/startup-errors.jsonl`에 `"startup"` 줄로 남긴 뒤 다시 낸다.
"""

import contextlib
import gc
import logging
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from coin_report_trader import __version__
from coin_report_trader.app.logging_setup import configure_logging, remove_log_handler
from coin_report_trader.config.paths import (
    AppPaths,
    describe_error,
    display_path,
    resolve_app_paths,
)
from coin_report_trader.core import APP_ID, Clock, StorageError, UiContext, redact
from coin_report_trader.storage.backups import BACKUPS_FOLDER, copy_before_start
from coin_report_trader.storage.database import (
    SCHEMA_VERSION,
    migrate,
    open_database,
    schema_version,
)
from coin_report_trader.storage.live_trade import upgrade_live_trade_copy
from coin_report_trader.storage.settings import read_last_app_version, write_last_app_version

if TYPE_CHECKING:
    from .single_instance import Started
    from .uninstall_flow import UninstallHooks

from .boot_trace import trace as _boot
from .crash_dump import CrashDump
from .services import Services, resolve_clock
from .startup_errors import append_line, startup_line

log = logging.getLogger(__name__)

JOIN_SECONDS = 2.0
"""끝낼 때 각 스레드가 닫히기를 기다리는 가장 긴 실제 시간(하던 일은 기다리지 않는다)."""


def run_gui(
    argv: Sequence[str] | None = None,
    *,
    services: Services | None = None,
    app_version: str | None = None,
) -> int:
    """자료 폴더를 만들고, 로그를 열고, DB를 열어 확인하고 올린 뒤 창을 띄운다.

    `services`는 바깥과 잇는 것(시세, 디스코드, 보관소, 시계)을 넣는 자리다. 없는 것은 진짜를
    쓴다(디스코드는 `HttpWebhookSender`, 보관소는 `vault.create_secret_store()`. 둘 다 보내기
    스레드가 만들어 쓴다).

    `QApplication.instance()`가 있으면 그것을 쓰고 없을 때만 만든다. 이벤트 루프가 끝나면
    종료 코드를 돌려준다. 준비나 창 만들기에서 난 오류는 로그에 쓰고 다시 낸다.

    `app_version`은 판 비교(M4 명세 3.8.2)에 쓰는 판의 글이다. 없으면 `__version__`이다(시험이
    새 판을 처음 켜는 길을 보려고 넣는다. 명령줄 옵션과 환경 변수는 두지 않는다).
    """
    gc_was_enabled = gc.isenabled()  # 창이 도는 동안 `MainThreadGc`가 끈다
    try:
        return _run_gui(argv, services, __version__ if app_version is None else app_version)
    finally:
        _release_qt_objects()  # `_run_gui`의 지역 변수(한 번 더 켜기의 창 참조 포함)가 이미 없다
        if gc_was_enabled:
            gc.enable()


def _run_gui(argv: Sequence[str] | None, services: Services | None, app_version: str) -> int:
    _boot("켜기 시작", app_version)
    instance = _claim_instance(argv)
    if instance is None:
        _boot("한 번 더 켜기 차례를 건너뜀", app_version)
    elif instance.later:
        # 먼저 켠 쪽에 알린 켜기는 자료 폴더에 아무것도 만들지 않는다(3.8.1). 그래서 '창은 떴는데
        # 기록이 없다'로 보였다. 흔적은 임시 폴더의 켜기 흔적에만 남긴다.
        _boot("먼저 켠 쪽에 알림" if not instance.note else "먼저 켠 쪽에 붙지 못함", app_version)
        if instance.note:
            _log_ended_start(instance.note)  # 먼저 켠 쪽에 붙지 못한 때만 까닭을 남긴다
        return 0  # 먼저 켠 쪽에 알렸다. DB와 창을 만들지 않는다.
    else:
        _boot("잠금을 잡음" + (" (메모 있음)" if instance.note else ""), app_version)
    try:
        return _run(argv, services, instance, app_version)
    finally:
        if instance is not None:
            instance.close()


def _claim_instance(argv: Sequence[str] | None) -> "Started | None":
    """한 번 더 켜기의 차례(3.8.1). 자료 폴더의 경로를 정하지 못하거나 이 차례에서 예외가 나면
    건너뛰고 켜는 순서 1로 간다(그 오류는 거기서 지금처럼 다룬다)."""
    try:
        root = resolve_app_paths().root
    except Exception:
        return None
    try:
        from . import single_instance

        _ensure_application(argv)
        return single_instance.start(root)
    except Exception as exc:
        from .single_instance import Started

        return Started(note=f"한 번 더 켜기를 건너뜁니다({type(exc).__name__})")


def _ensure_application(argv: Sequence[str] | None) -> None:
    from PySide6.QtWidgets import QApplication

    if QApplication.instance() is None:
        program = sys.argv[0] if sys.argv and sys.argv[0] else APP_ID
        QApplication([program, *(argv or ())])


def _log_ended_start(note: str) -> None:
    """창을 만들지 않고 끝나는 켜기의 까닭을 `app.log`에 한 줄 남긴다(남기지 못하면 건너뛴다)."""
    try:
        paths = resolve_app_paths()
        paths.ensure()
        handler = configure_logging(paths.log_file)
    except Exception:
        return
    try:
        log.warning("시작: 버전 %s. %s", __version__, note)
    finally:
        remove_log_handler(handler)


def _note_early_failure(exc: BaseException) -> None:
    """로그를 마련하기 전에 난 오류를 자료 폴더의 `startup-failure.log`에 한 줄 남긴다.

    창이 없는 exe는 표준 오류가 없어, 이 줄이 없으면 아무 흔적 없이 끝난다. 자료 폴더의 경로를
    모르면 임시 폴더에 쓴다. 쓰지 못하면 건너뛴다.
    """
    try:
        import tempfile

        try:
            folder = resolve_app_paths().root
            folder.mkdir(parents=True, exist_ok=True)
        except Exception:
            folder = Path(tempfile.gettempdir())
        stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        text = redact(f"{stamp} 시작 준비 실패: {describe_error(exc)}")
        with (folder / "startup-failure.log").open("a", encoding="utf-8", newline="\n") as out:
            out.write(text + "\n")
    except Exception:
        return


def _run(
    argv: Sequence[str] | None,
    services: Services | None,
    instance: "Started | None",
    app_version: str,
) -> int:
    try:
        paths = resolve_app_paths()
        paths.ensure()
        handler = configure_logging(paths.log_file)
    except Exception as exc:
        _boot(f"자료 폴더·로그 열기 실패({type(exc).__name__})", app_version)
        _note_early_failure(exc)
        raise
    _boot("로그를 열었음", app_version)
    clock = resolve_clock(services)
    code = 1
    crash = CrashDump()
    try:
        log.info("시작: 버전 %s, 자료 폴더 %s", __version__, display_path(paths.root))
        crash.start(paths.logs_dir)
        if instance is not None and instance.note:
            log.warning("%s", instance.note)  # 그대로 켠다(한 번 더 켜기만 막지 못한다)
        try:
            _check_database(paths)
            _boot("DB를 열어 확인했음", app_version)
            _migrate_database(paths, clock, app_version)
            _boot("판 비교와 스키마 올리기를 마쳤음", app_version)
        except Exception as exc:
            _boot(f"DB 단계 실패({type(exc).__name__})", app_version)
            _record_startup_error(paths, clock, exc)
            raise
        log.info("자료 확인을 마쳤습니다. 창을 만듭니다")
        code = _run_window(paths, argv, services, clock, instance)
        _boot(f"종료 코드 {code}", app_version)
        return code
    except Exception as exc:
        log.error("오류: %s", describe_error(exc))
        raise
    finally:
        log.info("종료: 코드 %s", code)
        crash.stop()
        remove_log_handler(handler)


def _check_database(paths: AppPaths) -> None:
    """DB를 열어 설정과 스키마 번호를 확인하고 닫는다."""
    with contextlib.closing(open_database(paths.database_file)) as conn:
        version = schema_version(conn)
    if version > SCHEMA_VERSION:
        raise StorageError(
            f"DB 스키마 번호 {version}이 이 프로그램이 아는 번호({SCHEMA_VERSION})보다 높습니다"
        )


def _migrate_database(paths: AppPaths, clock: Clock, app_version: str) -> None:
    """판 비교와 사본, 스키마 올리기, `last_app_version` 쓰기(M4 명세 3.8.2, M3 명세 3.13).

    더 새 DB의 점검(`_check_database`) 뒤, `migrate` 앞에 사본을 만든다. 새 판을 처음 켜면
    `before-v{판}-…db` 하나이고(스키마도 올려야 하면 올리기 전의 DB를 담는다), 같은 판이면 올려야
    할 때만 `before-schema-…db`다. 사본을 만들지 못하면 올리지 않고 `StorageError`로 끝난다(창을
    띄우지 못한 오류, A-29 "켜기"). 사본이 끝나면 곧바로(`migrate` 앞) `last_app_version`을 쓴다.
    새 DB는 설정 표가 없어 `migrate` 뒤에 쓴다. 쓰지 못하면 로그에 가린 글을 남기고 그대로 켠다
    (알림도 오류 멈춤도 없다).
    """
    with contextlib.closing(open_database(paths.database_file)) as conn:
        last_version = read_last_app_version(conn) if schema_version(conn) >= 1 else None
        log.info("판 비교: 마지막으로 켠 판 %s, 지금 판 %s", last_version or "없음", app_version)
        copied = copy_before_start(
            conn, paths.root / BACKUPS_FOLDER, clock.now(), app_version, last_version
        )
        if copied is not None:
            log.info("올리기 전의 사본을 만들었습니다: %s", copied.name)
        fresh = schema_version(conn) < 1  # 새 DB는 설정 표가 없어 올린 뒤에 쓴다
        if fresh:
            migrate(conn)
        if last_version != app_version:
            # 사본이 끝나면 곧바로 쓴다. 뒤의 일이 어디서 멈추어도 새 판을 처음 켜는 길을 다시
            # 타지 않는다(스키마 올리기의 사본은 그 번호로 따로 가른다).
            try:
                write_last_app_version(conn, app_version)
                log.info("마지막으로 켠 판을 %s로 썼습니다", app_version)
            except StorageError as exc:
                log.warning("마지막으로 켠 판을 쓰지 못했습니다: %s", describe_error(exc))
        if not fresh:
            migrate(conn)
        if upgrade_live_trade_copy(conn):
            log.info("실거래 매매 설정을 모의매매 값으로 채웠습니다")
        log.info("스키마 번호를 확인했습니다")


def _record_startup_error(paths: AppPaths, clock: Clock, exc: Exception) -> None:
    """창을 띄우기 전에 난 오류를 `startup-errors.jsonl`에 남긴다(쓰지 못하면 로그에만 남는다)."""
    try:
        append_line(paths.logs_dir, startup_line(exc, clock.now()))
    except Exception as failure:
        log.warning("창을 띄우기 전의 오류를 기록하지 못했습니다: %s", type(failure).__name__)


def _release_qt_objects() -> None:
    """창이 끝난 뒤 남은 Qt 객체를 주 스레드에서 지운다.

    창, 다리, 동작이 서로를 붙든 순환 참조는 참조 수만으로는 지워지지 않고 가비지 수집이 지운다.
    그 수집이 자료 스레드 같은 다른 스레드에서 돌면 Qt 객체가 그 스레드에서 지워져 Windows에서
    `access violation`으로 죽을 수 있다. 그래서 이 함수가 주 스레드에서 미룬 지우기를 마치고
    수집을 한 번 돌린다. `run_gui`가 `_run_gui`가 돌아온 뒤에 부르므로, 창과 다리를 붙든 지역 변수는
    이미 없다.
    """
    from PySide6.QtCore import QCoreApplication, QEvent

    if QCoreApplication.instance() is not None:
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()


def _uninstall_hooks() -> "UninstallHooks":
    """프로그램 지우기의 진짜 길(프로그램 지우기 명세 3.6): exe로 돌 때만 앱 exe 옆의
    `uninstall.exe`를 쓴다. 앱을 끄는 것은 트레이의 '끝내기'와 같은 `QApplication.quit()`다."""
    from . import uninstall_win
    from .uninstall_flow import UNINSTALL_EXE_NAME, UninstallHooks

    def exe() -> Path | None:
        if not getattr(sys, "frozen", False):
            return None
        found = Path(sys.executable).parent / UNINSTALL_EXE_NAME
        return found if found.is_file() else None

    def quit_app() -> None:
        from PySide6.QtCore import QCoreApplication, QMetaObject, Qt

        app = QCoreApplication.instance()
        if app is not None:
            QMetaObject.invokeMethod(app, "quit", Qt.ConnectionType.QueuedConnection)

    return UninstallHooks(exe, uninstall_win.launch_detached, quit_app)


def _run_window(
    paths: AppPaths,
    argv: Sequence[str] | None,
    services: Services | None,
    clock: Clock,
    instance: "Started | None" = None,
) -> int:
    bridge = None
    gc_guard = None
    try:
        from PySide6.QtWidgets import QApplication

        from coin_report_trader.ui import create_main_window

        from .actions import AppActions
        from .bridge import UiBridge
        from .data_thread import DataWorker
        from .gc_guard import MainThreadGc
        from .report_round import SESSIONS_FOLDER
        from .send_thread import SendWorker

        _ensure_application(argv)
        app = QApplication.instance()
        assert isinstance(app, QApplication)
        app.setQuitOnLastWindowClosed(True)  # 창을 닫으면 프로그램이 끝난다.
        app.setApplicationName(APP_ID)
        app.setApplicationVersion(__version__)
        gc_guard = MainThreadGc(app)
        gc_guard.start()  # Qt 순환 쓰레기는 주 스레드에서만 지운다(자료 스레드의 자동 수집을 끈다)
        bridge = UiBridge()
        sender = SendWorker(
            webhook=None if services is None else services.webhook,
            vault=None if services is None else services.vault,
            clock=clock,
            sink=bridge.post,
        )
        worker = DataWorker(
            database_file=paths.database_file,
            logs_dir=paths.logs_dir,
            clock=clock,
            quote=None if services is None else services.quote,
            sink=bridge.post,
            send=sender,
            autostart=None if services is None else services.autostart,
            ai=None if services is None else services.ai,
            sessions_root=paths.root / SESSIONS_FOLDER,
            book=None if services is None else services.book,
            min_order=None if services is None else services.min_order,
            vault=None if services is None else services.vault,
            real_vault=True,
            exchange_transport=None if services is None else services.exchange_transport,
            uninstall=_uninstall_hooks(),
        )
        sender.attach(worker)
        actions = AppActions(worker, sender)
        window = create_main_window(
            UiContext(
                __version__,
                display_path(paths.root),
                actions,
                tray=None if services is None else services.tray,
            )
        )
        bridge.set_apply(window.apply)
        if instance is not None:
            instance.set_window(window)
        log.info("창을 만들었습니다")
        window.show()
        _boot("창을 띄움", __version__)
    except Exception as exc:
        if bridge is not None:
            bridge.release()
        if gc_guard is not None:
            gc_guard.stop()
        _record_startup_error(paths, clock, exc)
        raise
    log.info("자료 스레드를 시작합니다")
    assert gc_guard is not None
    worker.start()
    sender.start()
    try:
        return int(app.exec())
    finally:
        bridge.close()
        worker.stop()
        sender.stop()
        window.close()
        window.deleteLater()
        worker.join(JOIN_SECONDS)
        sender.join(JOIN_SECONDS)
        bridge.release()
        gc_guard.stop()
