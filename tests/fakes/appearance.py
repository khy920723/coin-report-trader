"""`AppearancePort`의 가짜: 정해 준 앱 모드를 돌려준다."""

from coin_report_trader.core import AppMode


class FakeAppearance:
    def __init__(self, mode: AppMode = "dark") -> None:
        self.mode: AppMode = mode
        self.reads = 0

    def read(self) -> AppMode:
        self.reads += 1
        return self.mode
