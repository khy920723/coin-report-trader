"""처음 설정의 단계 화면이 같이 쓰는 바탕(처음 설정 명세 3.2.1).

단계 하나는 `setupStep{n}`(n은 1~9)이라는 이름의 묶음이다. 틀(`SetupFlow`)이 단계를 하나씩 보이고,
"다음"을 누를 수 있는지는 단계가 말한다(`reason`). 값은 단계 사이에 메모리에 있다.
"""

from collections.abc import Callable

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from coin_report_trader.ui import theme
from coin_report_trader.ui.cards import Card, title_row
from coin_report_trader.ui.info_icon import InfoIcon


class SetupStep(QWidget):
    """단계 하나. 사용자가 값을 바꾸면 `changed`가 난다."""

    changed = Signal()

    def __init__(
        self,
        number: int,
        info: str,
        card: tuple[str, str] | None = None,
        prefix: str = "firstSetup",
    ) -> None:
        """`card`는 (입력 묶음 제목, 객체 이름의 가운데). 있으면 단계 안이 제목과 제목 옆 'ⓘ'가
        달린 카드 하나이고(PPT 5-1 판 5), 이름은 `firstSetup{가운데}Title`, `...Info`다."""
        super().__init__()
        self.confirm_handler: Callable[[str, str, str], bool] | None = None
        """확인 창을 대신 맡을 처리(창의 확인 처리. M4 명세 3.2.2). 없으면 진짜 확인 창을 띄운다."""
        self.number = number
        self.pfx = prefix
        """칸 이름의 앞머리. 처음 설정은 `firstSetup`, 설정 화면은 `settings`다."""
        self.area = "setup" if prefix == "firstSetup" else prefix
        """단계 틀과 코인 표와 묶음의 이름의 앞머리(처음 설정은 `setup`)."""
        self.info = info
        """제목 곁 'ⓘ'의 안내 글(늘 보이는 글로 두지 않는다. M2 명세 3.12.5)."""
        self.setObjectName(f"{self.area}Step{number}")
        root = self.root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(theme.CARD_GAP)
        if card is None:
            self.body = root
            return
        title, middle = card
        frame = Card(f"{self.area}Card{number}")
        icon = InfoIcon(title, info, f"{prefix}{middle}Info")
        frame.body.addLayout(title_row(title, f"{prefix}{middle}Title", icon))
        root.addWidget(frame)
        self.body = frame.body

    def reason(self) -> str | None:
        """ "다음"을 누를 수 없는 까닭 한 줄. 누를 수 있으면 `None`(3.2.1)."""
        return None

    def blocked(self) -> bool:
        """ "다음"을 누를 수 없는지. 까닭 글이 없는 경우도 흐리게 둘 수 있다."""
        return self.reason() is not None

    def on_enter(self) -> None:
        """이 단계가 보이게 될 때(틀이 부른다)."""

    def on_leave(self) -> None:
        """이 단계가 보이지 않게 될 때(틀이 부른다)."""
