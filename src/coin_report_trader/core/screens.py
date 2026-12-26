"""여덟 화면의 식별자와 이름. 정의 순서가 메뉴 줄의 차례이고 단축키 Ctrl+1~8의 차례다.

판 1.3.0 화면 개편(명세 2절 A, 3.3): 운영(현황, 모의매매, 매매(실거래)) / 살펴보기(보고서, 기록) /
관리(계정, 설정, 도움말). '사용 안내'(옛 `GUIDE`) 자리는 없어지고 도움말 화면 맨 위의 카드가 된다.
"""

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType


class ScreenId(StrEnum):
    STATUS = "status"
    PAPER = "paper"
    LIVE = "live"
    REPORTS = "reports"
    HISTORY = "history"
    ACCOUNT = "account"
    SETTINGS = "settings"
    HELP = "help"
    """도움말. 맨 위에 사용 안내 카드가 있고, 처음 설정 전에 켜면 이 화면이 먼저 보인다."""


SCREEN_TITLES: Mapping[ScreenId, str] = MappingProxyType(
    {
        ScreenId.STATUS: "현황",
        ScreenId.PAPER: "모의매매",
        ScreenId.LIVE: "매매(실거래)",
        ScreenId.REPORTS: "보고서",
        ScreenId.HISTORY: "기록",
        ScreenId.ACCOUNT: "계정",
        ScreenId.SETTINGS: "설정",
        ScreenId.HELP: "도움말",
    }
)
