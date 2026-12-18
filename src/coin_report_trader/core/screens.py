"""여섯 화면의 식별자와 이름. 정의 순서가 화면 순서다(현황 다음이 계정. M5 명세 3.15.1)."""

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType


class ScreenId(StrEnum):
    GUIDE = "guide"
    """사용 안내(온보딩 설명서). 사이드바 맨 앞 자리다(설정 위치 명세 7절의 1을 지휘가 바꿈)."""
    FIRST_SETUP = "guide"
    """`GUIDE`의 옛 이름(같은 화면). `ui/`가 새 이름으로 옮겨 갈 때까지 남긴다."""
    STATUS = "status"
    PAPER = "paper"
    LIVE = "live"
    ACCOUNT = "account"
    REPORTS = "reports"
    HISTORY = "history"
    SETTINGS = "settings"


SCREEN_TITLES: Mapping[ScreenId, str] = MappingProxyType(
    {
        ScreenId.GUIDE: "사용 안내",
        ScreenId.STATUS: "현황",
        ScreenId.PAPER: "모의매매",
        ScreenId.LIVE: "매매(실거래)",
        ScreenId.ACCOUNT: "계정",
        ScreenId.REPORTS: "보고서",
        ScreenId.HISTORY: "기록",
        ScreenId.SETTINGS: "설정",
    }
)
