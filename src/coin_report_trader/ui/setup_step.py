"""처음 설정의 단계 화면이 같이 쓰는 바탕(처음 설정 명세 3.2.1).

단계 하나는 `setupStep{n}`(n은 1~9)이라는 이름의 묶음이다. 틀(`SetupFlow`)이 단계를 하나씩 보이고,
"다음"을 누를 수 있는지는 단계가 말한다(`reason`). 값은 단계 사이에 메모리에 있다.
"""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from coin_report_trader.ui import theme


class SetupStep(QWidget):
    """단계 하나. 사용자가 값을 바꾸면 `changed`가 난다."""

    changed = Signal()

    def __init__(self, number: int, info: str) -> None:
        super().__init__()
        self.number = number
        self.info = info
        """제목 곁 'ⓘ'의 안내 글(늘 보이는 글로 두지 않는다. M2 명세 3.12.5)."""
        self.setObjectName(f"setupStep{number}")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(theme.CARD_GAP)

    def reason(self) -> str | None:
        """ "다음"을 누를 수 없는 까닭 한 줄. 누를 수 있으면 `None`(3.2.1)."""
        return None

    def on_enter(self) -> None:
        """이 단계가 보이게 될 때(틀이 부른다)."""

    def on_leave(self) -> None:
        """이 단계가 보이지 않게 될 때(틀이 부른다)."""
