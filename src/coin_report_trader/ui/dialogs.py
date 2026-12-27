"""확인 창(설계서 2.6): 제목, 본문, 버튼 둘("확인", "취소"). "취소"가 기본 버튼이다.

실거래 켜기(SCR-06-9)는 본문 아래에 값의 표(`liveConfirmTable`)가 더 있다(M5 명세 3.11).
전량 매도(판 1.3.0 S9, 화면 설계서 20.7)는 "모두 팔기"(위험 색, `sellAllOk`)와 "취소"(기본)다.
"""

from datetime import UTC, datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from coin_report_trader.core import LiveConfirmView, coin_label
from coin_report_trader.core.texts import (
    kst_when_text,
    text_uninstall_kept_line,
    text_uninstall_removed_line,
)
from coin_report_trader.ui.texts import (
    CANCEL_TEXT,
    CONFIRM_TEXT,
    LIVE_CONFIRM_BODY,
    LIVE_CONFIRM_OK,
    LIVE_CONFIRM_TITLE,
    SELL_ALL_OK_TEXT,
    UNINSTALL_ACTION,
    UNINSTALL_BLOCKED_OK,
    UNINSTALL_BLOCKED_TITLE,
    UNINSTALL_CANCEL,
    UNINSTALL_DATA_CHECK,
    UNINSTALL_DATA_EXTRA,
    UNINSTALL_NOTICE,
    UNINSTALL_TITLE,
    live_confirm_lines,
    live_read_at_text,
)
from coin_report_trader.ui.trade_band import danger_button_style
from coin_report_trader.ui.trade_fields import money_text, percent_text

BOX_NAME = "confirmBox"
OK_NAME = "confirmOk"
CANCEL_NAME = "confirmCancel"
SELL_ALL_OK_NAME = "sellAllOk"
LIVE_TABLE_NAME = "liveConfirmTable"
LIVE_READ_AT_NAME = "liveConfirmReadAt"
UNINSTALL_BOX_NAME = "uninstallBox"
UNINSTALL_REMOVED_NAME = "uninstallRemoved"
UNINSTALL_KEPT_NAME = "uninstallKept"
UNINSTALL_NOTICE_NAME = "uninstallNotice"
UNINSTALL_DATA_NAME = "uninstallDataCheck"
UNINSTALL_EXTRA_NAME = "uninstallDataExtra"
UNINSTALL_CONFIRM_NAME = "uninstallConfirm"
UNINSTALL_CANCEL_NAME = "uninstallCancel"
UNINSTALL_BLOCKED_NAME = "uninstallBlocked"
UNINSTALL_BLOCKED_OK_NAME = "uninstallBlockedOk"


def build_confirm_box(
    parent: QWidget | None,
    title: str,
    body: str,
    ok_text: str = CONFIRM_TEXT,
    ok_name: str = OK_NAME,
) -> QMessageBox:
    """확인 창을 만들어 돌려준다(띄우지 않는다). 버튼은 `confirmOk`(글은 `ok_text`. 이름은
    `ok_name`으로 바꿀 수 있다), `confirmCancel`("취소", 기본 버튼)."""
    box = QMessageBox(parent)
    box.setObjectName(BOX_NAME)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(body)
    ok = box.addButton(ok_text, QMessageBox.ButtonRole.AcceptRole)
    ok.setObjectName(ok_name)
    cancel = box.addButton(CANCEL_TEXT, QMessageBox.ButtonRole.RejectRole)
    cancel.setObjectName(CANCEL_NAME)
    box.setDefaultButton(cancel)
    box.setEscapeButton(cancel)
    return box


def _confirmed(box: QMessageBox, ok_name: str = OK_NAME) -> bool:
    box.exec()
    clicked = box.clickedButton()
    confirmed = isinstance(clicked, QPushButton) and clicked.objectName() == ok_name
    box.deleteLater()
    return confirmed


def ask_confirm(
    parent: QWidget | None,
    title: str,
    body: str,
    ok_text: str = CONFIRM_TEXT,
    ok_name: str = OK_NAME,
) -> bool:
    """확인 창을 띄워 "확인"을 눌렀을 때만 참을 돌려준다(Enter나 닫기는 "취소")."""
    return _confirmed(build_confirm_box(parent, title, body, ok_text, ok_name), ok_name)


def build_sell_all_box(parent: QWidget | None, title: str, body: str) -> QMessageBox:
    """전량 매도 확인 창을 만들어 돌려준다(띄우지 않는다). "모두 팔기"(`sellAllOk`)는 위험 색이고
    "취소"(`confirmCancel`)가 기본 버튼이자 Esc·닫기의 답이다."""
    box = build_confirm_box(parent, title, body, SELL_ALL_OK_TEXT, SELL_ALL_OK_NAME)
    box.setIcon(QMessageBox.Icon.Warning)
    ok = box.findChild(QPushButton, SELL_ALL_OK_NAME)
    if ok is not None:
        ok.setStyleSheet(danger_button_style(SELL_ALL_OK_NAME))
    return box


def ask_sell_all(parent: QWidget | None, title: str, body: str) -> bool:
    """전량 매도 확인 창을 띄워 "모두 팔기"를 눌렀을 때만 참이다(Enter, Esc, 닫기는 "취소")."""
    return _confirmed(build_sell_all_box(parent, title, body), SELL_ALL_OK_NAME)


def live_confirm_texts(view: LiveConfirmView) -> tuple[str, ...]:
    """SCR-06-9 표의 줄. 금액은 원 아래를 버려 쉼표를 붙이고, 보유가 없으면 "보유 없음"이다."""
    coins = tuple(
        (coin_label(market), percent_text(ratio), money_text(amount))
        for market, ratio, amount in view.coins
    )
    held = {market: (qty, value) for market, qty, value in view.holdings}
    holdings: list[tuple[str, str, str | None]] = []
    for market, _ratio, _amount in view.coins:
        qty, value = held.get(market, (None, None))
        if qty is None or qty == 0:
            holdings.append((coin_label(market), "", None))
        else:
            holdings.append(
                (
                    coin_label(market),
                    format(qty.normalize(), "f"),
                    money_text(value) if value is not None else None,
                )
            )
    return live_confirm_lines(
        money_text(view.budget),
        coins,
        money_text(view.krw_available),
        tuple(holdings),
        money_text(view.total),
    )


def build_live_confirm_box(
    parent: QWidget | None, view: LiveConfirmView, now: datetime | None = None
) -> QDialog:
    """SCR-06-9를 만들어 돌려준다(띄우지 않는다). 창 `confirmBox`에 본문, 그 아래 표
    `liveConfirmTable`(줄마다 한 줄 `liveConfirmTableLine_<n>`)과 "{시각}에 읽은 값"
    `liveConfirmReadAt`, 단추 "실거래 켜기"(`confirmOk`)와 "취소"(`confirmCancel`, 기본)가 있다.
    `now`는 시각 글의 날짜를 가를 지금 시각이다(없으면 실제 지금)."""
    box = QDialog(parent)
    box.setObjectName(BOX_NAME)
    box.setWindowTitle(LIVE_CONFIRM_TITLE)
    box.setModal(True)
    layout = QVBoxLayout(box)
    body = QLabel(LIVE_CONFIRM_BODY)
    body.setObjectName("confirmBody")
    body.setTextFormat(Qt.TextFormat.PlainText)
    body.setWordWrap(True)
    layout.addWidget(body)
    table = QWidget()
    table.setObjectName(LIVE_TABLE_NAME)
    rows = QVBoxLayout(table)
    rows.setContentsMargins(0, 0, 0, 0)
    for index, line in enumerate(live_confirm_texts(view)):
        label = QLabel(line)
        label.setObjectName(f"{LIVE_TABLE_NAME}Line_{index}")
        label.setTextFormat(Qt.TextFormat.PlainText)
        rows.addWidget(label)
    layout.addWidget(table)
    if view.as_of is not None:
        try:
            when = kst_when_text(view.as_of, now or datetime.now(UTC))
        except ValueError:
            when = None
        if when is not None:
            read_at = QLabel(live_read_at_text(when))
            read_at.setObjectName(LIVE_READ_AT_NAME)
            layout.addWidget(read_at)
    ok = QPushButton(LIVE_CONFIRM_OK)
    ok.setObjectName(OK_NAME)
    ok.clicked.connect(box.accept)
    cancel = QPushButton(CANCEL_TEXT)
    cancel.setObjectName(CANCEL_NAME)
    cancel.setDefault(True)
    cancel.clicked.connect(box.reject)
    buttons = QHBoxLayout()
    buttons.addStretch(1)
    buttons.addWidget(ok)
    buttons.addWidget(cancel)
    layout.addLayout(buttons)
    cancel.setFocus()
    return box


def ask_live_confirm(parent: QWidget | None, view: LiveConfirmView) -> bool:
    """SCR-06-9를 띄워 "실거래 켜기"를 눌렀을 때만 참을 돌려준다(Esc나 닫기는 "취소")."""
    box = build_live_confirm_box(parent, view)
    confirmed = box.exec() == QDialog.DialogCode.Accepted
    box.deleteLater()
    return confirmed


def build_uninstall_box(parent: QWidget | None, program_dir: str, data_dir: str) -> QDialog:
    """SCR-06-14 "프로그램을 지울까요?"(프로그램 지우기 명세 3.2)를 만들어 돌려준다(띄우지 않는다).

    창 `uninstallBox`에 "지워지는 것" 줄 `uninstallRemoved`, "남는 것" 줄 `uninstallKept`, 주의 줄
    `uninstallNotice`, 칸 `uninstallDataCheck`(처음 값은 꺼짐), 칸을 켰을 때만 보이는 줄
    `uninstallDataExtra`, 단추 "지우기"(`uninstallConfirm`)와 "취소"(`uninstallCancel`. 기본.
    Enter와 Esc도 취소)가 있다. 경로는 받은 글 그대로 보인다."""
    box = QDialog(parent)
    box.setObjectName(UNINSTALL_BOX_NAME)
    box.setWindowTitle(UNINSTALL_TITLE)
    box.setModal(True)
    layout = QVBoxLayout(box)
    lines = (
        (UNINSTALL_REMOVED_NAME, "지워지는 것: " + text_uninstall_removed_line(program_dir)),
        (UNINSTALL_KEPT_NAME, "남는 것: " + text_uninstall_kept_line(data_dir)),
        (UNINSTALL_NOTICE_NAME, UNINSTALL_NOTICE),
    )
    for name, text in lines:
        label = QLabel(text)
        label.setObjectName(name)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
    data = QCheckBox(UNINSTALL_DATA_CHECK)
    data.setObjectName(UNINSTALL_DATA_NAME)
    extra = QLabel(UNINSTALL_DATA_EXTRA)
    extra.setObjectName(UNINSTALL_EXTRA_NAME)
    extra.setWordWrap(True)
    extra.setVisible(False)
    data.toggled.connect(extra.setVisible)
    layout.addWidget(data)
    layout.addWidget(extra)
    ok = QPushButton(UNINSTALL_ACTION)
    ok.setObjectName(UNINSTALL_CONFIRM_NAME)
    ok.clicked.connect(box.accept)
    cancel = QPushButton(UNINSTALL_CANCEL)
    cancel.setObjectName(UNINSTALL_CANCEL_NAME)
    cancel.setDefault(True)
    cancel.clicked.connect(box.reject)
    buttons = QHBoxLayout()
    buttons.addStretch(1)
    buttons.addWidget(ok)
    buttons.addWidget(cancel)
    layout.addLayout(buttons)
    cancel.setFocus()
    return box


def ask_uninstall(parent: QWidget | None, program_dir: str, data_dir: str) -> bool | None:
    """SCR-06-14를 띄운다. "지우기"를 눌렀으면 자료도 지울지(칸의 값)를, 취소하거나 닫았으면
    `None`을 돌려준다."""
    box = build_uninstall_box(parent, program_dir, data_dir)
    confirmed = box.exec() == QDialog.DialogCode.Accepted
    check = box.findChild(QCheckBox, UNINSTALL_DATA_NAME)
    delete_data = bool(check is not None and check.isChecked())
    box.deleteLater()
    return delete_data if confirmed else None


def build_uninstall_blocked_box(parent: QWidget | None, reason: str) -> QMessageBox:
    """"지금은 지울 수 없습니다" 창(3.5)을 만들어 돌려준다(띄우지 않는다). 창 `uninstallBlocked`,
    본문은 막힌 까닭, 단추 "확인"(`uninstallBlockedOk`) 하나."""
    box = QMessageBox(parent)
    box.setObjectName(UNINSTALL_BLOCKED_NAME)
    box.setIcon(QMessageBox.Icon.Information)
    box.setWindowTitle(UNINSTALL_BLOCKED_TITLE)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(reason)
    ok = box.addButton(UNINSTALL_BLOCKED_OK, QMessageBox.ButtonRole.AcceptRole)
    ok.setObjectName(UNINSTALL_BLOCKED_OK_NAME)
    box.setDefaultButton(ok)
    box.setEscapeButton(ok)
    return box


def ask_uninstall_blocked(parent: QWidget | None, reason: str) -> None:
    """"지금은 지울 수 없습니다" 창을 띄운다."""
    box = build_uninstall_blocked_box(parent, reason)
    box.exec()
    box.deleteLater()
