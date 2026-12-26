"""처음 설정 개편 수용 시험 G12~G14: 칸이 잘리지 않고 겹치지 않는다(`docs/specs/setup.md` 3.9, 6절).

화면 배율(`QT_SCALE_FACTOR`)은 `QApplication`을 만들기 전에 정해야 하므로 재는 일은 자식 프로세스
(`python -I -c`)에서 한다. 배율 1, 1.25, 1.5마다 프로세스 하나가 아홉 단계를 코인 하나와 셋으로
돌며 잰다. 세 프로세스는 서로 기다리지 않으므로 한꺼번에 띄운다. 재는 상태는 네 가지다.

- 보통: 처음 값 그대로.
- 경고: 그 단계의 칸을 모두 범위 밖 값으로 바꿔 칸 아래 글을 한꺼번에 낸다(S2는 투자 비율 합 99와
  예산 1도 따로 낸다).
- 코인마다 따로(코인 셋): "코인마다 따로 정하기"를 켠다.
- 코인마다 따로 + 경고(코인 셋).

자식 프로세스는 `tests/conftest.py`의 네 장치(네트워크, keyring, `claude`, `winreg` 쓰기)와 같은
것을 스스로 걸고 시작한다. 막힌 시도가 있으면 결과에 남기고 이 시험이 실패한다. 진짜 거래소, 진짜
`claude`, 진짜 키 보관소, 레지스트리는 건드리지 않는다. 창은 자료 스레드 없이 진짜 `MainWindow`에
코인 목록과 가짜 시세 값을 직접 넣어 만든다(`UiContext`의 동작이 없다).
"""

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from coin_report_trader.ui import theme

SCALES = ("1", "1.25", "1.5")
"""화면 배율. 1은 기준이고, 1.25와 1.5는 G14가 정한 배율이다."""

COIN_COUNTS = (1, 3)
STEP_COUNT = 9

_SCRIPT = r'''
import json
import os
import socket
import subprocess
import sys
from datetime import UTC, datetime
from decimal import Decimal

# --- 막는 장치(tests/conftest.py와 같은 것) --------------------------------------------------

BLOCKED = []


def _block(what):
    BLOCKED.append(what)
    raise AssertionError("막음: " + what)


def _local(host):
    import ipaddress

    if host is None:
        return True
    if isinstance(host, (bytes, bytearray)):
        host = bytes(host).decode("ascii", "replace")
    host = str(host)
    if host == "" or host.lower().rstrip(".") == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    return address.is_loopback or address.is_unspecified


def _target(address):
    return address[0] if isinstance(address, tuple) and address else address


def _guard_sockets():
    families = (socket.AF_INET, socket.AF_INET6)

    def wrap_address(name, pick):
        original = getattr(socket.socket, name)

        def guarded(self, *args, **kwargs):
            address = pick(args, kwargs)
            if self.family in families and address is not None and not _local(_target(address)):
                _block(f"socket.{name} {address!r}")
            return original(self, *args, **kwargs)

        setattr(socket.socket, name, guarded)

    wrap_address("connect", lambda a, k: a[0] if a else None)
    wrap_address("connect_ex", lambda a, k: a[0] if a else None)
    wrap_address("sendto", lambda a, k: a[-1] if a else None)
    if hasattr(socket.socket, "sendmsg"):
        wrap_address("sendmsg", lambda a, k: k.get("address", a[2] if len(a) >= 3 else None))

    def wrap_name(name):
        original = getattr(socket, name)

        def guarded(host, *args, **kwargs):
            text = host.decode("ascii", "replace") if isinstance(host, bytes) else host
            if text is not None and str(text).lower().rstrip(".") != "localhost":
                import ipaddress

                try:
                    ipaddress.ip_address(str(text))
                except ValueError:
                    _block(f"socket.{name} {text!r}")
            return original(host, *args, **kwargs)

        setattr(socket, name, guarded)

    for name in ("getaddrinfo", "gethostbyname", "gethostbyname_ex"):
        wrap_name(name)

    def wrap_reverse(name, pick):
        original = getattr(socket, name)

        def guarded(*args, **kwargs):
            host = pick(args)
            text = str(host).lower().rstrip(".") if host else ""
            if text not in ("localhost", socket.gethostname().lower()) and not _local(host):
                _block(f"socket.{name} {host!r}")
            return original(*args, **kwargs)

        setattr(socket, name, guarded)

    wrap_reverse("gethostbyaddr", lambda a: a[0])
    wrap_reverse("getnameinfo", lambda a: _target(a[0]))

    original_create = socket.create_connection

    def create_connection(address, *args, **kwargs):
        if not _local(_target(address)):
            _block(f"socket.create_connection {address!r}")
        return original_create(address, *args, **kwargs)

    socket.create_connection = create_connection


def _guard_keyring():
    try:
        import keyring
        import keyring.backend
        import keyring.core
    except ImportError:
        return
    names = ("get_password", "set_password", "delete_password", "get_credential")

    def blocker(where, name):
        def blocked(*args, **kwargs):
            _block(f"keyring {where}.{name}")

        return blocked

    for module in (keyring, keyring.core):
        for name in names:
            setattr(module, name, blocker(module.__name__, name))
    pending = [keyring.backend.KeyringBackend]
    while pending:
        cls = pending.pop()
        for name in names:
            if name in vars(cls):
                setattr(cls, name, blocker(cls.__qualname__, name))
        pending.extend(cls.__subclasses__())


def _guard_claude():
    original = subprocess.Popen.__init__
    claude = ("claude", "claude.exe", "claude.cmd")

    def name_of(candidate):
        return os.path.basename(str(candidate).replace("\\", "/")).lower()

    def init(self, args, *rest, **kwargs):
        found = []
        if kwargs.get("executable"):
            found.append(kwargs["executable"])
        if isinstance(args, (list, tuple)):
            if args:
                found.append(args[0])
        elif isinstance(args, (str, bytes, os.PathLike)):
            text = os.fsdecode(args)
            found.append(text)
            words = text.split()
            found.extend(words if kwargs.get("shell") else words[:1])
        if any(name_of(item) in claude for item in found):
            _block(f"Popen {args!r}")
        return original(self, args, *rest, **kwargs)

    subprocess.Popen.__init__ = init


def _guard_winreg():
    try:
        import winreg
    except ImportError:
        return

    def blocker(name):
        def blocked(*args, **kwargs):
            _block(f"winreg.{name}")

        return blocked

    for name in ("SetValue", "SetValueEx", "DeleteValue", "DeleteKey", "CreateKey", "CreateKeyEx"):
        if hasattr(winreg, name):
            setattr(winreg, name, blocker(name))


_guard_sockets()
_guard_keyring()
_guard_claude()
_guard_winreg()

# --- 재기 -------------------------------------------------------------------------------------

from PySide6.QtCore import QPoint, QRect, QSize
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractScrollArea,
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QTableWidget,
)

app = QApplication([])

from coin_report_trader.core import (
    CoinQuote,
    CoinQuoteListView,
    LoadState,
    Market,
    MarketsView,
    ScreenId,
    SettingsView,
    UiContext,
)
from coin_report_trader.ui import create_main_window, screen_widget, select_screen, theme

MARKETS = tuple(Market(f"KRW-C{i:02d}", f"코인{i:02d}", False) for i in range(10))
QUOTES = tuple(
    CoinQuote(
        m.market,
        Decimal(1000 + 37 * i),
        Decimal("0.01") * (i - 5),
        Decimal(1_000_000_000) * (i + 1),
    )
    for i, m in enumerate(MARKETS)
)
STRESS_TEXT = "999999999999"
FIELD_MIN = 36  # 명세 3.9: FIELD_MIN_HEIGHT
ROW_H = 44  # 명세 3.9: TABLE_ROW_HEIGHT
MIN_W = (1024, 720)  # 명세 3.9: MIN_WINDOW

result = {
    "scale": os.environ.get("QT_SCALE_FACTOR"),
    "dpr": app.primaryScreen().devicePixelRatio(),
    "g12": {"problems": [], "inputs": 0, "steps": []},
    "g13": {
        "problems": [],
        "warnings": 0,
        "cards": 0,
        "overflow": [],
        "needless": [],
        "skipped": [],
        "pushed": 0,
        "reached": 0,
    },
    "g14": {"problems": [], "tables": []},
    "blocked": BLOCKED,
}
G12, G13, G14 = result["g12"], result["g13"], result["g14"]


def settle():
    for _ in range(5):
        app.processEvents()


def name_of(widget):
    return widget.objectName() or type(widget).__name__


def is_input(widget):
    parent = widget.parent()
    return not isinstance(parent, (QAbstractSpinBox, QComboBox, QAbstractItemView))


def inputs_of(step):
    found = []
    for kind in (QLineEdit, QComboBox, QAbstractSpinBox):
        for widget in step.findChildren(kind):
            if widget.isVisibleTo(step) and is_input(widget):
                found.append(widget)
    return found


def in_table(widget):
    parent = widget.parent()
    while parent is not None:
        if isinstance(parent, QAbstractItemView):
            return True
        parent = parent.parent()
    return False


def leaves_of(step):
    found = list(inputs_of(step))
    for kind in (QLabel, QPushButton, QCheckBox, QRadioButton, QTableWidget):
        for widget in step.findChildren(kind):
            if not widget.isVisibleTo(step) or in_table(widget) or not is_input(widget):
                continue
            if isinstance(widget, QLabel) and not widget.text():
                continue
            found.append(widget)
    return found


def rect_of(widget, content):
    return QRect(widget.mapTo(content, QPoint(0, 0)), widget.size())


def build(coins):
    window = create_main_window(UiContext("0.5.0", "X"))
    window.resize(*MIN_W)
    window.show()
    select_screen(window, ScreenId.PAPER)  # 단계 화면은 모의매매 화면 안에 있다
    window.apply(SettingsView())
    window.apply(MarketsView(LoadState.READY, MARKETS))
    window.apply(CoinQuoteListView(quotes=QUOTES, as_of=datetime(2026, 1, 1, tzinfo=UTC)))
    window.resize(*MIN_W)
    settle()
    flow = screen_widget(window, ScreenId.PAPER).setup.flow
    for market in MARKETS[:coins]:
        flow.coin_step.toggle(market.market)
    settle()
    return window, flow


def goto(flow, number, per_coin, tag, problems):
    """S`number`까지 "다음"으로 간다. 코인마다 따로를 켜는 상태면 지나는 단계마다 켠다."""
    while True:
        current = flow.current_number()
        if per_coin:
            check = flow.current.check if hasattr(flow.current, "check") else None
            if check is not None and check.isVisibleTo(flow.current) and not check.isChecked():
                check.click()
                settle()
        if current == number:
            return True
        if not flow.next.isEnabled():
            problems.append(f"{tag}: S{current}에서 '다음'을 누를 수 없다(처음 값이 막힌다)")
            return False
        flow.next.click()
        settle()


def warn_labels(step):
    found = {}
    for label in step.findChildren(QLabel):
        name = label.objectName()
        if not label.isVisibleTo(step) or not label.text():
            continue
        if name.endswith(("Error", "Hint", "NoMatch")) or "AiCustomized" in name:
            found[name] = label
    return found


def check_heights(tag, flow, number):
    """G12: 모든 입력 위젯의 실제 높이와 서로 겹치지 않음."""
    step = flow.current
    content = flow.scroll.widget()
    fields = inputs_of(step)
    G12["inputs"] += len(fields)
    for widget in fields:
        need = max(FIELD_MIN, widget.sizeHint().height())
        if widget.height() < need:
            G12["problems"].append(
                f"{tag} S{number} {name_of(widget)}: 높이 {widget.height()} < {need}"
            )
        rect = rect_of(widget, content)
        if not content.rect().contains(rect):
            G12["problems"].append(
                f"{tag} S{number} {name_of(widget)}: 가운데 밖으로 나갔다 {rect}"
            )
    check_overlap(G12, tag, step, content, number)


def check_overlap(section, tag, step, content, number):
    leaves = leaves_of(step)
    rects = [rect_of(widget, content) for widget in leaves]
    for i in range(len(leaves)):
        for j in range(i + 1, len(leaves)):
            a, b = leaves[i], leaves[j]
            if a.isAncestorOf(b) or b.isAncestorOf(a):
                continue
            if rects[i].intersects(rects[j]):
                section["problems"].append(
                    f"{tag} S{number}: {name_of(a)} {rects[i]}와 {name_of(b)} {rects[j]}가 겹친다"
                )


def check_cards_and_scroll(tag, flow, number):
    """G13: 묶음은 sizeHint 아래로 줄지 않고 안에서 넘어가지 않는다. 가운데가 넘어간다."""
    step = flow.current
    content = flow.scroll.widget()
    for card in step.findChildren(QFrame):
        if not card.property(theme.CARD_PROPERTY) or not card.isVisibleTo(step):
            continue
        G13["cards"] += 1
        layout = card.layout()
        need = (
            layout.totalHeightForWidth(card.width())
            if layout.hasHeightForWidth()
            else layout.sizeHint().height()
        )
        if card.height() < need:
            G13["problems"].append(f"{tag} S{number}: 묶음 높이 {card.height()} < 필요 {need}")
        for inner in card.findChildren(QAbstractScrollArea):
            if inner.isVisibleTo(card) and not isinstance(inner, QAbstractItemView):
                G13["problems"].append(f"{tag} S{number}: 묶음 안에 넘기는 영역 {name_of(inner)}")
            elif inner.isVisibleTo(card):
                bar = inner.verticalScrollBar()
                if bar.isVisible() or bar.maximum() > 0:
                    G13["problems"].append(f"{tag} S{number}: 묶음 안 {name_of(inner)}가 넘어간다")
    viewport = flow.scroll.viewport()
    bar = flow.scroll.verticalScrollBar()
    lay = step.layout()
    if lay.hasHeightForWidth():
        own = lay.totalHeightForWidth(step.width())
    else:
        own = lay.sizeHint().height()
    if own > viewport.height():
        G13["overflow"].append(f"{tag} S{number}")
        if bar.maximum() < own - viewport.height():
            G13["problems"].append(
                f"{tag} S{number}: 단계가 {own}px를 바라는데 가운데({viewport.height()}px)의 "
                f"스크롤 범위가 {bar.maximum()}뿐이다"
            )
    elif bar.maximum() > 0:
        G13["needless"].append(f"{tag} S{number}")  # 단계는 들어가는데 가운데가 넘어간다(관찰만)
    for widget in inputs_of(step):
        rect = rect_of(widget, content)
        bar.setValue(max(0, min(bar.maximum(), rect.bottom() + 1 - viewport.height())))
        settle()
        seen = QRect(widget.mapTo(viewport, QPoint(0, 0)), widget.size())
        if not viewport.rect().contains(seen):
            G13["problems"].append(
                f"{tag} S{number}: {name_of(widget)}를 끝까지 스크롤해도 다 보이지 않는다 {seen}"
            )
        else:
            G13["reached"] += 1
    bar.setValue(0)
    settle()


def snapshot(step, content):
    return {name_of(w): rect_of(w, content) for w in inputs_of(step)}


def stress(step, number):
    """그 단계의 입력 칸을 범위 밖 값으로 바꿔 칸 아래 글을 모두 낸다."""
    changed = 0
    if number == 1:
        search = step.findChild(QLineEdit, "setupCoinSearch")
        if search is not None and search.isVisibleTo(step):
            search.setText("없는이름없는이름")
            changed += 1
    else:
        for edit in step.findChildren(QLineEdit):
            if edit.isVisibleTo(step) and is_input(edit) and not edit.isReadOnly():
                edit.setText(STRESS_TEXT)
                changed += 1
    if number == 6:  # 모델을 구성 표와 다르게 바꾸면 "사용자 지정" 글이 생긴다
        for combo in step.findChildren(QComboBox):
            if combo.objectName().startswith("firstSetupAiModel") and combo.isVisibleTo(step):
                combo.setCurrentIndex((combo.currentIndex() + 1) % combo.count())
                changed += 1
                break
    settle()
    return changed


def check_warning(tag, flow, number):
    """G13: 경고 글이 아래 칸을 밀어내고 겹치지 않는다."""
    step = flow.current
    content = flow.scroll.widget()
    before_rects = snapshot(step, content)
    before_labels = set(warn_labels(step))
    changed = stress(step, number)
    if changed == 0:  # 글 칸이나 콤보가 없는 단계(S5는 고르기 단추뿐)는 경고를 낼 길이 없다
        G13["skipped"].append(f"{tag} S{number}")
        return
    labels = warn_labels(step)
    fresh = {name: label for name, label in labels.items() if name not in before_labels}
    if not fresh:
        G13["problems"].append(f"{tag} S{number}: 경고 글이 하나도 생기지 않았다")
        return
    G13["warnings"] += len(fresh)
    after_rects = snapshot(step, content)
    check_overlap(G13, tag + " 경고", step, content, number)
    for name, rect in before_rects.items():
        if name not in after_rects:
            continue
        shift = after_rects[name].y() - rect.y()
        if shift < 0:
            G13["problems"].append(f"{tag} S{number}: {name}가 경고 때문에 위로 {shift} 움직였다")
        pushers = [
            label.height()
            for label in fresh.values()
            if rect_of(label, content).bottom() < after_rects[name].top()
            and rect_of(label, content).top() > rect.top() - 1
        ]
        if pushers and shift < sum(pushers):
            G13["problems"].append(
                f"{tag} S{number}: {name} 위에 경고 글 {sum(pushers)}px가 생겼는데 "
                f"{shift}px만 밀렸다"
            )
        elif pushers:
            G13["pushed"] += 1
    for widget in inputs_of(step):
        need = max(FIELD_MIN, widget.sizeHint().height())
        if widget.height() < need:
            G13["problems"].append(
                f"{tag} S{number} 경고 {name_of(widget)}: 높이 {widget.height()} < {need}"
            )


def check_ratio_sum(coins, tag):
    """G13: 투자 비율 합 99(예산 칸도 같이 틀리게)에서 경고 글이 생기고 겹치지 않는다."""
    window, flow = build(coins)
    problems = G13["problems"]
    if not goto(flow, 2, False, tag, problems):
        window.close()
        return
    step = flow.current
    content = flow.scroll.widget()
    fields = [
        e
        for e in step.findChildren(QLineEdit)
        if e.objectName().startswith("firstSetupCoinRatio_")
    ]
    if len(fields) != coins:
        problems.append(f"{tag} S2: 비율 칸 {len(fields)}개(코인 {coins})")
        window.close()
        return
    fresh_total = Decimal(0)
    before = snapshot(step, content)
    card = step.findChild(QFrame, "setupCard2")
    before_need = card.layout().sizeHint().height()
    for edit in fields[1:]:
        fresh_total += Decimal(edit.text())
    fields[0].setText(str(Decimal(99) - fresh_total))
    settle()
    total = sum(Decimal(e.text()) for e in fields)
    if total != 99:
        problems.append(f"{tag} S2: 비율 합을 99로 맞추지 못했다 {total}")
    sum_error = step.findChild(QLabel, "firstSetupCoinRatioSumError")
    if sum_error is None or not sum_error.isVisibleTo(step) or not sum_error.text():
        problems.append(f"{tag} S2: 합 99인데 합의 경고 글이 없다")
        window.close()
        return
    G13["warnings"] += 1
    sum_rect = rect_of(sum_error, content)
    for name, rect in snapshot(step, content).items():
        if rect.intersects(sum_rect):
            problems.append(f"{tag} S2: 합의 경고 글이 {name}와 겹친다")
        if name.startswith("firstSetupCoinRatio_") and rect.bottom() >= sum_rect.top():
            problems.append(f"{tag} S2: 합의 경고 글이 비율 칸 {name} 위에 놓였다")
    if card.layout().sizeHint().height() < before_need + sum_error.height():
        problems.append(
            f"{tag} S2: 경고 글이 생겼는데 묶음이 바라는 높이가 {before_need}에서 "
            f"{card.layout().sizeHint().height()}"
        )
    if card.height() < card.layout().sizeHint().height():
        problems.append(f"{tag} S2: 묶음 높이 {card.height()}이 바라는 높이보다 작다")
    if not card.rect().contains(QRect(sum_error.mapTo(card, QPoint(0, 0)), sum_error.size())):
        problems.append(f"{tag} S2: 합의 경고 글이 묶음 밖으로 나갔다")
    for name, rect in snapshot(step, content).items():
        if name in before and rect.y() < before[name].y():
            problems.append(f"{tag} S2: {name}가 경고 때문에 위로 움직였다")
    check_overlap(G13, tag, step, content, 2)
    window.close()
    window.deleteLater()
    settle()


def check_window_and_table(scale_tag):
    window, flow = build(3)
    window.resize(300, 200)
    settle()
    size = window.size()
    if size.width() < MIN_W[0] or size.height() < MIN_W[1]:
        G14["problems"].append(f"{scale_tag}: 창이 {size.width()}x{size.height()}까지 줄었다")
    if window.minimumSize() != QSize(*MIN_W):
        G14["problems"].append(f"{scale_tag}: 가장 작은 크기 {window.minimumSize()}")
    window.resize(*MIN_W)
    settle()
    if window.size() != QSize(*MIN_W):
        G14["problems"].append(f"{scale_tag}: 최소 크기로 두지 못했다 {window.size()}")
    if flow.current_number() != 1:
        G14["problems"].append(f"{scale_tag}: 처음 단계가 S1이 아니다")
    table = flow.findChild(QTableWidget, "setupCoinTable")
    rows = table.rowCount()
    if rows != len(MARKETS):
        G14["problems"].append(f"{scale_tag}: 표 {rows}줄(코인 {len(MARKETS)})")
    viewport = table.viewport().rect()
    seen = 0
    for row in range(rows):
        top = table.rowViewportPosition(row)
        if table.rowHeight(row) != ROW_H:
            G14["problems"].append(f"{scale_tag}: {row}번 줄 높이 {table.rowHeight(row)}")
        if top >= 0 and top + table.rowHeight(row) <= viewport.height():
            seen += 1
        cell = table.cellWidget(row, 1)
        if cell is not None and cell.sizeHint().height() > table.rowHeight(row):
            G14["problems"].append(
                f"{scale_tag}: {row}번 줄의 이름 칸이 {cell.sizeHint().height()}px를 바란다"
            )
    G14["tables"].append(
        {"tag": scale_tag, "rows": rows, "seen": seen, "viewport": viewport.height()}
    )
    if seen < 8:
        G14["problems"].append(f"{scale_tag}: 표가 {seen}줄만 보인다(필요 8줄)")
    window.close()
    window.deleteLater()
    settle()


for coins in (1, 3):
    states = [("보통", False, False), ("경고", False, True)]
    if coins > 1:
        states += [("따로", True, False), ("따로+경고", True, True)]
    for label, per_coin, warn in states:
        tag = f"코인{coins} {label}"
        for number in range(1, 10):
            window, flow = build(coins)
            ok = goto(flow, number, per_coin, tag, G12["problems"])
            if ok:
                if warn:
                    if 1 <= number <= 7:
                        check_warning(tag, flow, number)
                else:
                    check_heights(tag, flow, number)
                    check_cards_and_scroll(tag, flow, number)
                    G12["steps"].append(f"{tag} S{number}")
            window.close()
            window.deleteLater()
            settle()
    check_ratio_sum(coins, f"코인{coins} 합99")

check_window_and_table(f"배율 {os.environ.get('QT_SCALE_FACTOR')}")

# 실행기의 표준 출력 인코딩(Windows의 cp1252 등)에 기대지 않게 ASCII로만 쓴다
print("RESULT " + json.dumps(result, ensure_ascii=True))
sys.exit(3 if BLOCKED else 0)
'''


@pytest.fixture(scope="module")
def _launched(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[dict[str, tuple[subprocess.Popen[bytes], Path]]]:
    """배율마다 재는 자식 프로세스를 한꺼번에 띄운다. 배율마다 프로세스와 자료 폴더가 따로이고
    서로 기다리지 않으므로, 차례로 돌리던 것을 겹쳐 기다리는 시간만 줄인다(재는 것은 같다).

    이 모듈에서 실제로 고른 배율만 띄운다(`-k`로 하나만 골라도 나머지를 띄우지 않는다).
    출력은 파이프가 아니라 파일로 받는다(다른 프로세스를 기다리는 동안 파이프가 차서 멈추지 않게).
    """
    wanted = {
        item.callspec.params["measured"]
        for item in request.session.items
        if item.module is request.module
        and hasattr(item, "callspec")
        and "measured" in item.callspec.params
    }
    started: dict[str, tuple[subprocess.Popen[bytes], Path]] = {}
    try:
        for scale in (scale for scale in SCALES if scale in wanted):
            home = tmp_path_factory.mktemp(f"layout-{scale}")
            env = dict(
                os.environ,
                QT_SCALE_FACTOR=scale,
                QT_QPA_PLATFORM="offscreen",
                LOCALAPPDATA=str(home),
                XDG_DATA_HOME=str(home),
            )
            with (home / "out.txt").open("wb") as out, (home / "err.txt").open("wb") as err:
                started[scale] = (
                    subprocess.Popen(
                        [sys.executable, "-I", "-c", _SCRIPT],
                        env=env,
                        stdout=out,
                        stderr=err,
                        cwd=str(home),
                    ),
                    home,
                )
        yield started
    finally:
        for process, _home in started.values():
            if process.poll() is None:
                process.kill()
                process.wait()


@pytest.fixture(scope="module", params=SCALES, ids=[f"배율{scale}" for scale in SCALES])
def measured(
    request: pytest.FixtureRequest, _launched: dict[str, tuple[subprocess.Popen[bytes], Path]]
) -> Any:
    """그 배율에서 자식 프로세스가 잰 결과(JSON). 배율마다 한 번만 돈다."""
    scale = request.param
    process, home = _launched[scale]
    try:
        returncode = process.wait(timeout=600)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
        raise
    stdout = (home / "out.txt").read_text(encoding="utf-8", errors="replace")
    stderr = (home / "err.txt").read_text(encoding="utf-8", errors="replace")
    lines = [line for line in stdout.splitlines() if line.startswith("RESULT ")]
    assert returncode == 0, stdout[-3000:] + stderr[-3000:]
    assert lines, (
        f"배율 {scale}: 재는 프로세스가 끝나지 않았다(코드 {returncode})\n"
        f"{stdout[-3000:]}\n{stderr[-3000:]}"
    )
    data = json.loads(lines[-1][len("RESULT ") :])
    data["asked"] = scale
    return data


def _all_steps(coins: int, labels: tuple[str, ...]) -> set[str]:
    return {f"코인{coins} {label} S{number}" for label in labels for number in range(1, 10)}


@pytest.mark.scenario("G12")
def test_g12_every_input_keeps_its_height_and_never_overlaps(measured: Any) -> None:
    g12 = measured["g12"]
    assert measured["blocked"] == []
    assert g12["problems"] == []
    # 아홉 단계를 코인 하나와 셋으로 모두 쟀다(재지 못한 단계가 있으면 문제 목록에 남는다)
    assert set(g12["steps"]) >= _all_steps(1, ("보통",)) | _all_steps(3, ("보통", "따로"))
    assert g12["inputs"] > 100  # 입력 칸을 실제로 많이 쟀다(빈 단계만 훑지 않았다)


@pytest.mark.scenario("G12")
def test_g12_the_tokens_are_the_spec_values() -> None:
    # 재는 프로세스는 명세의 값(36, 44, 1024 × 720)을 글자 그대로 쓴다. 토큰이 그 값인지 따로 본다.
    assert theme.FIELD_MIN_HEIGHT == 36
    assert theme.TABLE_ROW_HEIGHT == 44
    assert theme.MIN_WINDOW == (1024, 720)


@pytest.mark.scenario("G13")
def test_g13_warning_text_pushes_the_next_fields_without_overlap(measured: Any) -> None:
    g13 = measured["g13"]
    assert measured["blocked"] == []
    assert g13["problems"] == []
    assert g13["warnings"] >= 30  # 경고 글이 실제로 많이 생겼다(1~7단계, 코인 하나와 셋, 두 상태)
    assert g13["pushed"] >= 10  # 아래 칸이 실제로 밀린 칸이 있다
    # 경고를 낼 길이 없어 건너뛴 단계는 S5(고르기 단추뿐)뿐이다
    assert all(item.endswith(" S5") for item in g13["skipped"])
    assert len(g13["skipped"]) == 3  # 코인 하나, 셋, 셋+따로


@pytest.mark.scenario("G13")
def test_g13_the_middle_scrolls_and_the_cards_do_not(measured: Any) -> None:
    g13 = measured["g13"]
    assert g13["problems"] == []
    assert g13["cards"] >= 30  # 묶음을 실제로 많이 쟀다
    assert g13["reached"] > 100  # 모든 입력 칸을 스크롤로 다 볼 수 있었다
    # 코인 셋에 코인마다 따로를 켜면 가운데가 넘친다(넘친 단계가 있어야 위 확인이 뜻을 가진다)
    assert any(tag.startswith("코인3 따로") for tag in g13["overflow"])


@pytest.mark.scenario("G14")
def test_g14_the_window_never_shrinks_below_the_minimum_size(measured: Any) -> None:
    assert measured["g14"]["problems"] == []


@pytest.mark.scenario("G14")
def test_g14_the_table_shows_eight_rows_at_the_minimum_size(measured: Any) -> None:
    tables = measured["g14"]["tables"]
    assert len(tables) == 1
    assert tables[0]["rows"] == 10
    assert tables[0]["seen"] >= 8
    assert tables[0]["viewport"] >= 44 * 8


@pytest.mark.scenario("G14")
def test_g14_the_process_really_measured_at_the_asked_scale(measured: Any) -> None:
    assert measured["scale"] == measured["asked"]
    assert measured["dpr"] == float(measured["asked"])  # 화면 배율이 실제로 걸렸다
