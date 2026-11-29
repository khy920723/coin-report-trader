"""M5 5단계 수용 시험(명세 6절의 F1~F34)이 함께 쓰는 도구.

`fakes/live_rig.py`의 틀(자료 스레드, 가짜 업비트, 가짜 보관소, 가짜 시세, 가짜 시계)에 진짜
창을 더한다. 거래소, 진짜 `claude`, 진짜 `keyring`, 네트워크를 쓰지 않는다. 값은 모두 만든 값이다.

- `LiveWindow`: 자료 스레드(`rig.worker`)를 동작으로 하는 진짜 창. 자료 스레드가 보낸 값은 새로 온
  것만 차례대로 창에 넣는다(`apply_all`처럼 처음부터 다시 넣으면 지난 SCR-06-9를 다시 띄운다).
- `live_window_builder`: 시험 파일마다 `@pytest.fixture`로 감싸는 틀(`build(**kwargs)`는
  `make_live_rig`의 인자를 받는다).
- `LiveConfirmProbe`: SCR-06-9(`build_live_confirm_box`가 만든 진짜 창)를 모달로 띄우지 않고 보인
  글만 적은 뒤 정한 답을 준다.
- `where_found`: 글이 화면, 로그, 알림, DB, 문제 보고 표 어디에 있는지 훑는다(F18, F33).

이 파일은 시험을 담지 않는다(`test_`로 시작하지 않아 모으지 않는다).
"""

import sqlite3
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fakes.live_rig import LiveRig, make_live_rig
from fakes.trade_rig import SAFETY
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QComboBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

from coin_report_trader.core import LiveConfirmView, ScreenId, UiContext
from coin_report_trader.ui import create_main_window, select_screen
from coin_report_trader.ui import dialogs as ui_dialogs
from coin_report_trader.ui import main_window as ui_main_window

__all__ = [
    "ACCOUNTS",
    "CHANCE",
    "CONNECT",
    "ORDERS",
    "PLACES",
    "LiveConfirmProbe",
    "LiveWindow",
    "db_cells",
    "live_window_builder",
    "open_live_window",
    "tree_texts",
    "where_found",
]

ACCOUNTS = ("GET", "/v1/accounts")
CHANCE = ("GET", "/v1/orders/chance")
ORDERS = ("POST", "/v1/orders")
CONNECT = "업비트에 연결하지 못했습니다({}). 키, 허용 IP, 권한을 확인하세요."


@dataclass
class LiveWindow:
    """진짜 창과 그 자료 스레드의 틀."""

    rig: LiveRig
    window: Any
    cursor: int = 0

    def pump(self) -> int:
        """자료 스레드가 새로 보낸 값을 차례대로 창에 넣는다(주 스레드에서 부른다). 넣은 수."""
        with self.rig.sink.lock:
            fresh = list(self.rig.sink.items[self.cursor :])
            self.cursor += len(fresh)
        for item in fresh:
            self.window.apply(item)
        QApplication.processEvents()
        return len(fresh)

    def settle(self) -> None:
        """자료 스레드가 쉬고 창이 새 값을 다 넣어 더는 일이 오가지 않을 때까지."""
        for _ in range(20):
            self.rig.settle()
            if self.pump() == 0:
                return
        raise AssertionError("창과 자료 스레드의 일이 끝내 끝나지 않는다")

    def select(self, screen: ScreenId) -> None:
        select_screen(self.window, screen)
        QApplication.processEvents()

    def find(self, kind: type, name: str) -> Any:
        found = self.window.findChild(kind, name)
        assert found is not None, name
        return found

    def button(self, name: str) -> QPushButton:
        return self.find(QPushButton, name)  # type: ignore[no-any-return]

    def line(self, name: str) -> QLineEdit:
        return self.find(QLineEdit, name)  # type: ignore[no-any-return]

    def click(self, name: str) -> None:
        """그 단추가 눌릴 수 있는지 보고 누른 뒤 두 쪽의 일이 끝나기를 기다린다."""
        button = self.button(name)
        assert button.isEnabled(), f"{name}이 흐리다"
        assert button.isVisibleTo(self.window), f"{name}이 보이지 않는다"
        button.click()
        self.settle()

    def label(self, name: str) -> str | None:
        """그 글 칸의 글. 숨겨져 있으면 `None`."""
        found = self.find(QLabel, name)
        return found.text() if found.isVisibleTo(self.window) else None

    def shown(self, name: str) -> bool:
        found = self.window.findChild(QWidget, name)
        return found is not None and found.isVisibleTo(self.window)

    def close(self) -> None:
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        QApplication.processEvents()


def open_live_window(rig: LiveRig, *, screen: ScreenId | None = ScreenId.SETTINGS) -> LiveWindow:
    """`rig`의 자료 스레드를 동작으로 하는 진짜 창을 띄우고 지금까지의 값을 넣는다."""
    window = create_main_window(UiContext("0.0.1", "X", rig.worker))
    window.resize(1100, 800)
    window.show()
    live = LiveWindow(rig, window)
    live.pump()
    if screen is not None:
        live.select(screen)
    return live


def live_window_builder(
    tmp_path: Path, qapp: object, *, screen: ScreenId | None = ScreenId.SETTINGS
) -> Iterator[Callable[..., LiveWindow]]:
    """`build` 픽스처의 몸(시험 파일마다 `@pytest.fixture`로 감싼다). `build(**kwargs)`는
    `make_live_rig(tmp_path, **kwargs)`로 틀을 만들어 자료 스레드를 켜고 창을 띄워 준다."""
    made: list[LiveWindow] = []

    def factory(**kwargs: Any) -> LiveWindow:
        root = tmp_path / f"r{len(made)}"
        root.mkdir()
        rig = make_live_rig(root, **kwargs)
        rig.start()
        live = open_live_window(rig, screen=screen)
        live.settle()
        made.append(live)
        return live

    yield factory
    for live in made:
        live.close()
        live.rig.worker.stop()
        live.rig.worker.join(SAFETY)


# --- SCR-06-9 ---------------------------------------------------------------------------------


@dataclass
class ShownConfirm:
    """창이 띄운 SCR-06-9에 보인 글."""

    title: str
    body: str
    lines: tuple[str, ...]
    """표 `liveConfirmTable`의 줄(위에서부터)."""
    read_at: str | None
    """"{시각}에 읽은 값"(`liveConfirmReadAt`). 없으면 `None`."""
    ok_text: str
    cancel_text: str
    cancel_is_default: bool
    view: LiveConfirmView


@dataclass
class LiveConfirmProbe:
    """`ui/main_window.py`가 SCR-06-9를 띄우는 자리(`ask_live_confirm`)를 대신한다.

    진짜 창(`build_live_confirm_box`)을 만들어 보인 글을 적고, 정한 답(`answer`)을 준다.
    `before_answer`가 있으면 답하기 직전에 부른다(확인 창이 떠 있는 사이에 가짜 업비트가 바뀌는
    모습을 만든다).
    """

    answer: bool
    now: Any = None
    """시각 글의 날짜를 가를 지금(가짜 시계)."""
    before_answer: Callable[[], None] | None = None
    shown: list[ShownConfirm] = field(default_factory=list)

    def install(self, monkeypatch: pytest.MonkeyPatch) -> "LiveConfirmProbe":
        monkeypatch.setattr(ui_main_window, "ask_live_confirm", self._ask)
        return self

    def _ask(self, parent: QWidget | None, view: LiveConfirmView) -> bool:
        box = ui_dialogs.build_live_confirm_box(parent, view, self.now)
        table_lines = _numbered_lines(box)
        read_at = box.findChild(QLabel, ui_dialogs.LIVE_READ_AT_NAME)
        body = box.findChild(QLabel, "confirmBody")
        ok = box.findChild(QPushButton, ui_dialogs.OK_NAME)
        cancel = box.findChild(QPushButton, ui_dialogs.CANCEL_NAME)
        assert body is not None
        assert ok is not None
        assert cancel is not None
        self.shown.append(
            ShownConfirm(
                title=box.windowTitle(),
                body=body.text(),
                lines=table_lines,
                read_at=read_at.text() if read_at is not None else None,
                ok_text=ok.text(),
                cancel_text=cancel.text(),
                cancel_is_default=cancel.isDefault() and not ok.isDefault(),
                view=view,
            )
        )
        box.deleteLater()
        if self.before_answer is not None:
            self.before_answer()
        return self.answer


def _numbered_lines(box: QWidget) -> tuple[str, ...]:
    found: list[str] = []
    index = 0
    while True:
        label = box.findChild(QLabel, f"{ui_dialogs.LIVE_TABLE_NAME}Line_{index}")
        if label is None:
            return tuple(found)
        found.append(label.text())
        index += 1


# --- 글이 어디에 있는가(F18, F33) --------------------------------------------------------------


def tree_texts(widget: QWidget) -> list[str]:
    """그 창과 안의 모든 칸이 가진 글(보이든 숨었든): 글 칸, 입력 칸, 단추, 고르기, 툴팁, 제목."""
    texts: list[str] = []
    for child in [widget, *widget.findChildren(QWidget)]:
        texts.append(child.windowTitle())
        texts.append(child.toolTip())
        texts.append(child.statusTip())
        texts.append(child.accessibleName())
        if isinstance(child, QLabel):
            texts.append(child.text())
        elif isinstance(child, QLineEdit):
            texts.append(child.text())
            texts.append(child.placeholderText())
        elif isinstance(child, QAbstractButton):
            texts.append(child.text())
        elif isinstance(child, QComboBox):
            texts.extend(child.itemText(i) for i in range(child.count()))
    return [text for text in texts if text]


def db_cells(db: Path) -> dict[str, str]:
    """DB의 모든 표(이름과 모든 줄의 글). 두 번 읽어 다른지 보면 DB가 바뀌었는지 안다."""
    conn = sqlite3.connect(db)
    try:
        names = [
            row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        ]
        return {name: repr(conn.execute(f'SELECT * FROM "{name}"').fetchall()) for name in names}
    finally:
        conn.close()


PLACES = ("screen", "log", "alerts", "sink", "db", "problems")
"""`where_found`이 훑는 곳의 묶음 이름."""


def where_found(
    live: LiveWindow,
    needles: Iterable[str],
    *,
    log_text: str = "",
    places: Iterable[str] = PLACES,
) -> list[str]:
    """`needles` 가운데 하나라도 든 자리의 이름(없으면 빈 목록).

    훑는 곳(`places`로 줄인다): `screen` 창의 모든 칸의 글, `log` 로그 폴더의 모든 파일과
    `log_text`(시험이 모은 로그), `alerts` 알림(글과 자세한 글), `sink` 자료 스레드가 창에 보낸 모든
    값, `db` DB의 모든 표와 DB 파일의 바이트(`-wal` 포함), `problems` 문제 보고 표(`problems`
    폴더의 모든 파일).
    """
    wanted = [text for text in needles if text]
    chosen = set(places)
    rig = live.rig
    root = rig.db.parent
    hay: dict[str, str] = {}
    if "screen" in chosen:
        hay["화면"] = "\n".join(tree_texts(live.window))
    if "log" in chosen:
        hay["로그(시험이 모은 글)"] = log_text
        for path in sorted((root / "logs").rglob("*")):
            if path.is_file():
                hay[f"로그 파일 {path.name}"] = path.read_bytes().decode("utf-8", errors="replace")
    if "alerts" in chosen:
        hay["알림"] = "\n".join(repr(alert) for alert in rig.alerts())
    if "sink" in chosen:
        hay["창에 보낸 값"] = repr(rig.sink.items)
    if "db" in chosen:
        for path in sorted(root.glob("app.db*")):
            hay[f"DB 파일 {path.name}"] = path.read_bytes().decode("latin-1")
        for table, cells in db_cells(rig.db).items():
            hay[f"DB 표 {table}"] = cells
    if "problems" in chosen:
        for path in sorted((root / "problems").rglob("*")):
            if path.is_file():
                hay[f"문제 보고 표 {path.name}"] = path.read_bytes().decode(
                    "utf-8", errors="replace"
                )
    return [place for place, text in hay.items() if any(needle in text for needle in wanted)]


# --- 계정 화면(F26~F33) -------------------------------------------------------------------------


def set_krw_locked(rig: LiveRig, amount: int) -> None:
    """가짜 업비트 계정의 '원화 주문에 묶임'을 정한다(`set_account`는 묶인 것을 풀기만 한다)."""
    upbit = rig.upbit
    with upbit._lock:
        upbit._krw_locked = Decimal(amount)


__all__ += ["set_krw_locked"]
