"""처음 설정의 3단계 칸을 채우는 시험 도구(`tests/acceptance/m3_support.py`. M3 명세 4절 15번).

3.17.5의 객체 이름으로 만든 흉내 낸 화면에서, 칸을 만든 값으로 채우고 단추를 고르며, 칸이 없으면
아무것도 하지 않고, 일부만 있으면 실패하는지 본다. 값은 모두 만든 값이다.
"""

from acceptance.m3_support import (
    BUTTONS,
    LINE_VALUES,
    fill_trade_fields,
    trade_fields_exist,
)
from PySide6.QtWidgets import QApplication, QCheckBox, QLineEdit, QRadioButton, QWidget

MARKETS = ("KRW-AAA", "KRW-BBB", "KRW-CCC")
# M3 명세 3.17.5의 객체 이름(앞머리 `firstSetup` 뒤). 도구의 이름과 따로 글로 적는다.
SPEC_LINES = ("Budget", "FirstRatio", "MrFirstRatio", "AddRatio", "Tolerance", "StopRatio",
              "DailyLoss", "OrderInterval", "MrLoss", "PaperFunds", "BackupDays")  # fmt: skip
SPEC_BUTTONS = ("Method_trend", "PauseStop_keep", "MrSell_no")


def screen(*, coins: tuple[str, ...] = MARKETS, skip: tuple[str, ...] = ()) -> QWidget:
    """3.17.5의 이름을 가진 칸을 둔 흉내 낸 처음 설정 화면(`skip`의 이름은 두지 않는다)."""
    root = QWidget()
    for name in SPEC_LINES:
        if name not in skip:
            QLineEdit(root).setObjectName(f"firstSetup{name}")
    for market in coins:
        QLineEdit(root).setObjectName(f"firstSetupCoinRatio_{market}")
    for name in SPEC_BUTTONS:
        button = QRadioButton(root)
        button.setObjectName(f"firstSetup{name}")
        button.setAutoExclusive(False)  # 진짜 화면은 묶음마다 따로다. 흉내 낸 화면은 한 부모 아래다
    check = QCheckBox(root)
    check.setObjectName("firstSetupRead")
    return root


def text(root: QWidget, name: str) -> str:
    box = root.findChild(QLineEdit, name)
    assert box is not None, name
    return box.text()


def test_the_names_of_the_tool_are_the_object_names_of_the_spec() -> None:
    assert tuple(name for name, _ in LINE_VALUES) == SPEC_LINES
    assert BUTTONS == SPEC_BUTTONS


def test_without_the_trade_fields_nothing_is_done_and_zero_is_returned(qapp: QApplication) -> None:
    root = QWidget()
    QLineEdit(root).setObjectName("firstSetupCoinSearch")  # 17번 앞의 화면에 있는 칸
    assert not trade_fields_exist(root)
    assert fill_trade_fields(root) == 0
    assert root.findChild(QLineEdit, "firstSetupCoinSearch").text() == ""  # 아무것도 쓰지 않는다


def test_the_read_box_is_left_alone_when_asked(qapp: QApplication) -> None:
    root = screen()
    fill_trade_fields(root, read=False)
    assert not root.findChild(QCheckBox, "firstSetupRead").isChecked()


def test_fill_trade_fields_walks_s1_to_s9_of_the_step_screen_and_reads(qapp: QApplication) -> None:
    from coin_report_trader.core import Market
    from coin_report_trader.ui.setup_screen import SetupScreen

    screen = SetupScreen()
    screen.flow.set_markets((Market("KRW-AAA", "가짜", False),))
    screen.flow.coin_step.toggle("KRW-AAA")
    assert fill_trade_fields(screen, read=False) == 8  # S1에서 S9까지 여덟 번 "다음"
    assert not screen.flow.next.isEnabled()  # 읽음을 고르지 않았다
    screen.findChild(QCheckBox, "firstSetupRead").setChecked(True)
    assert screen.flow.next.isEnabled()
    assert fill_trade_fields(screen) == 0  # 이미 S9다
    screen.deleteLater()
