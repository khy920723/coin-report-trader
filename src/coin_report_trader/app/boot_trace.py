"""켤 때의 앞단계를 임시 폴더의 파일 한 곳에 남기는 최소 진단.

창 없는 exe는 표준 오류가 없고, 로그 파일은 자료 폴더와 로그를 연 뒤에야 생긴다. 그 앞에서
멈추거나 먼저 켠 쪽에 알리고 끝나는 켜기는 흔적이 없었다. 이 파일은 단계의 이름, 프로세스 번호,
판, 시각(UTC)만 쓰고 경로, 사용자 이름, 글 내용은 쓰지 않는다. 쓰지 못하면 조용히 건너뛴다.
크기가 `MAX_BYTES`를 넘으면 지우고 새로 쓴다.
"""

import contextlib
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

TRACE_NAME = "coin-report-trader-boot.log"
MAX_BYTES = 64 * 1024


def trace_path() -> Path:
    return Path(tempfile.gettempdir()) / TRACE_NAME


def trace(stage: str, version: str) -> None:
    """한 줄을 덧붙인다. 어떤 오류도 밖으로 내지 않는다."""
    with contextlib.suppress(Exception):
        path = trace_path()
        if path.exists() and path.stat().st_size > MAX_BYTES:
            path.unlink()
        stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        with path.open("a", encoding="utf-8", newline="\n") as out:
            out.write(f"{stamp} pid={os.getpid()} v{version} {stage}\n")
