"""네이티브 충돌(접근 위반 등)의 흔적: `logs/native-crash.log`.

파이썬 예외가 아닌 충돌은 `app.log`에도 `startup-failure.log`에도 줄을 남기지 못한다. 창이 없는
exe는 표준 오류도 없으므로, `faulthandler`가 충돌 때 모든 스레드의 파이썬 호출 자리를 이 파일에
쓰게 한다. 깨끗이 끝나면 빈 파일은 지운다. 앞 실행이 남긴 글이 있으면 켤 때 로그에 알리고 파일은
그대로 둔다(글에는 경로가 든 파이썬 호출 자리가 있을 수 있어 올리기 전에 가린다).
"""

import faulthandler
import logging
from pathlib import Path
from typing import IO, Final

FILE_NAME: Final = "native-crash.log"
log = logging.getLogger(__name__)


class CrashDump:
    """`start`로 켜고 `stop`으로 끈다. `faulthandler`가 이미 켜져 있으면(시험) 건드리지 않는다."""

    def __init__(self) -> None:
        self._file: IO[str] | None = None
        self._path: Path | None = None

    def start(self, logs_dir: Path) -> None:
        path = logs_dir / FILE_NAME
        try:
            if path.exists() and path.stat().st_size > 0:
                log.warning("앞 실행이 네이티브 충돌로 끝났습니다(%s 참고)", FILE_NAME)
            if faulthandler.is_enabled():
                return
            self._file = path.open("a", encoding="utf-8")
            self._path = path
            faulthandler.enable(self._file, all_threads=True)
        except Exception as exc:  # 흔적을 못 남겨도 켜는 것은 막지 않는다
            self._file = None
            log.warning("충돌 기록을 켜지 못했습니다: %s", type(exc).__name__)

    def stop(self) -> None:
        handle, self._file = self._file, None
        if handle is None:
            return
        try:
            faulthandler.disable()
            handle.close()
            if self._path is not None and self._path.stat().st_size == 0:
                self._path.unlink()
        except Exception as exc:
            log.warning("충돌 기록을 닫지 못했습니다: %s", type(exc).__name__)
