"""도움말 화면과 안내 문서 전문(M2 명세 3.16, 판 1.3.0 화면 개편 명세 2절 A·F8, S8).

판 1.3.0부터 따로 뜨는 도움말 창은 없다. 도움말은 여덟째 화면(`screen_help`)이고, 맨 위에 사용 안내
카드, 그 아래 '전체 안내 보기'와 안내 문서 전문의 글 칸(`GuideText`)이 있다. F1과 Ctrl+8이 연다.

안내 문서는 시험이 `tmp_path`에 만든 가짜 글이다. 저장소의 `docs/guide.md`는 자리만 확인한다.
"""

import logging
import sys
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QDesktopServices, QKeySequence, QShortcut, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QTextBrowser, QWidget

from coin_report_trader.core import ScreenId, UiContext
from coin_report_trader.ui import create_main_window, screen_widget, select_screen
from coin_report_trader.ui.help import GuideText, guide_path
from coin_report_trader.ui.main_window import current_screen

GUIDE = """# 가짜 안내

첫 글줄입니다. [누르는 주소](https://example.com/x) 와 `코드 글`.

## 꼭 읽을 것

1. 이 프로그램은 투자 자문이 아닙니다.

### 작은 제목

- 목록 하나
"""


@pytest.fixture
def guide(tmp_path: Path) -> Path:
    path = tmp_path / "guide.md"
    path.write_text(GUIDE, encoding="utf-8")
    return path


@pytest.fixture
def guide_text(qapp: QApplication, guide: Path):
    made = GuideText(guide)
    made.resize(720, 600)
    made.show()
    yield made
    made.close()
    made.deleteLater()


def _text(widget: QWidget) -> QTextBrowser:
    box = widget.findChild(QTextBrowser, "helpText")
    assert box is not None
    return box


def _message(widget: QWidget) -> QLabel:
    label = widget.findChild(QLabel, "helpMessage")
    assert label is not None
    return label


# --- 글 칸의 모습 ---


def test_the_text_box_has_the_spec_names_and_is_read_only(guide_text):
    assert guide_text.objectName() == "helpGuide"
    box = _text(guide_text)
    assert box.isReadOnly()
    assert box.frameShape() == QTextBrowser.Shape.NoFrame
    assert box.document().documentMargin() == 24


def test_nothing_is_read_before_the_text_is_asked_for(qapp, guide, monkeypatch):
    reads: list[Path] = []
    original = Path.read_text

    def spy(self, *args, **kwargs):
        reads.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", spy)
    made = GuideText(guide)
    assert reads == []
    made.reload()
    assert reads == [guide]
    made.deleteLater()


# --- 글 ---


def test_the_guide_text_is_shown_with_the_heading_sizes(guide_text):
    guide_text.reload()
    box = _text(guide_text)
    assert not box.isHidden()
    assert _message(guide_text).isHidden()
    plain = box.toPlainText()
    for expected in (
        "가짜 안내",
        "첫 글줄입니다.",
        "꼭 읽을 것",
        "이 프로그램은 투자 자문이 아닙니다.",
    ):
        assert expected in plain
    sizes = {}
    block = box.document().begin()
    while block.isValid():
        fragment = block.begin().fragment()
        sizes[block.text()] = (
            fragment.charFormat().font().pixelSize(),
            fragment.charFormat().font().bold(),
        )
        block = block.next()
    assert sizes["가짜 안내"] == (20, True)
    assert sizes["꼭 읽을 것"] == (14, True)
    assert sizes["작은 제목"] == (14, True)
    assert sizes["목록 하나"] == (14, False)


def test_the_second_level_heading_has_a_24px_space_above(guide_text):
    guide_text.reload()
    block = _text(guide_text).document().begin()
    margins = {}
    while block.isValid():
        margins[block.text()] = block.blockFormat().topMargin()
        block = block.next()
    assert margins["꼭 읽을 것"] == 24
    assert margins["작은 제목"] != 24


def test_the_reading_happens_every_time_the_text_is_asked_for(guide_text, guide):
    guide_text.reload()
    assert "첫 글줄입니다." in _text(guide_text).toPlainText()
    guide.write_text("# 바뀐 안내\n\n새 글입니다.\n", encoding="utf-8")
    guide_text.reload()
    plain = _text(guide_text).toPlainText()
    assert "새 글입니다." in plain
    assert "첫 글줄입니다." not in plain


# --- 주소와 바깥 자원 ---


def test_a_click_on_an_address_in_the_text_opens_nothing(guide_text, monkeypatch):
    opened: list[object] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)
    guide_text.reload()
    QApplication.processEvents()
    box = _text(guide_text)
    assert not box.openLinks()
    assert not box.openExternalLinks()
    cursor = QTextCursor(box.document())
    cursor.setPosition(box.toPlainText().index("누르는 주소") + 2)
    point = box.cursorRect(cursor).center()
    assert box.anchorAt(point) == "https://example.com/x"
    before = box.toPlainText()
    QTest.mouseClick(box.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(point))
    QApplication.processEvents()
    assert opened == []
    assert box.source().isEmpty()
    assert box.toPlainText() == before


def test_an_address_is_drawn_in_the_text_color_without_an_underline(guide_text):
    guide_text.reload()
    block = _text(guide_text).document().begin().next()
    seen = []
    iterator = block.begin()
    while not iterator.atEnd():
        fmt = iterator.fragment().charFormat()
        if fmt.isAnchor():
            seen.append((fmt.foreground().color().name(), fmt.fontUnderline()))
        iterator += 1
    assert seen == [("#eef5f1", False)]


def test_pictures_and_outside_files_are_not_loaded(guide_text, tmp_path):
    picture = tmp_path / "x.png"
    picture.write_bytes(b"\x89PNG not really")
    box = _text(guide_text)
    assert box.loadResource(2, picture.as_uri()) is None


# --- 못 읽음 ---


def test_a_missing_file_shows_the_unreadable_text_and_logs_without_the_path(qapp, tmp_path, caplog):
    missing = tmp_path / "nowhere" / "guide.md"
    made = GuideText(missing)
    with caplog.at_level(logging.WARNING):
        made.reload()
    message = _message(made)
    assert not message.isHidden()
    assert message.text() == "안내 문서를 읽지 못했습니다."
    assert message.property("tone") == "warning"
    assert _text(made).isHidden()
    assert _text(made).toPlainText() == ""
    assert [record.levelno for record in caplog.records] == [logging.WARNING]
    assert str(tmp_path) not in caplog.text or "~" in caplog.text
    made.close()
    made.deleteLater()


def test_a_file_that_is_not_utf8_shows_the_unreadable_text(qapp, tmp_path):
    bad = tmp_path / "guide.md"
    bad.write_bytes(b"\xff\xfe\x00 not utf-8 \xc3\x28")
    made = GuideText(bad)
    made.reload()
    assert _message(made).text() == "안내 문서를 읽지 못했습니다."
    assert _text(made).isHidden()
    made.close()
    made.deleteLater()


def test_the_text_comes_back_when_the_file_is_there_the_next_time(qapp, tmp_path):
    path = tmp_path / "guide.md"
    made = GuideText(path)
    made.reload()
    assert not _message(made).isHidden()
    path.write_text("# 돌아온 안내\n", encoding="utf-8")
    made.reload()
    assert _message(made).isHidden()
    assert "돌아온 안내" in _text(made).toPlainText()
    made.close()
    made.deleteLater()


# --- 키보드 ---


def test_the_text_takes_the_focus_and_page_down_scrolls_it(qapp, tmp_path):
    long = tmp_path / "guide.md"
    body = "\n\n".join(f"{n}번째 글줄입니다." for n in range(200))
    long.write_text("# 긴 안내\n\n" + body, encoding="utf-8")
    made = GuideText(long)
    made.resize(720, 600)
    made.show()
    made.reload()
    QApplication.processEvents()
    box = _text(made)
    bar = box.verticalScrollBar()
    assert bar.value() == 0
    box.setFocus()
    QTest.keyClick(box, Qt.Key.Key_PageDown)
    assert bar.value() > 0
    QTest.keyClick(box, Qt.Key.Key_End, Qt.KeyboardModifier.ControlModifier)
    QApplication.processEvents()
    assert bar.value() == bar.maximum()
    QTest.keyClick(box, Qt.Key.Key_Home, Qt.KeyboardModifier.ControlModifier)
    QApplication.processEvents()
    assert bar.value() == 0
    made.close()
    made.deleteLater()


# --- 안내 문서의 자리 ---


def test_the_guide_path_is_the_repository_guide_when_not_frozen():
    path = guide_path()
    assert path.parts[-2:] == ("docs", "guide.md")
    assert path.is_file()


def test_the_guide_path_is_next_to_the_exe_when_frozen(monkeypatch, tmp_path):
    exe = tmp_path / "coin-report-trader.exe"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(exe))
    assert guide_path() == tmp_path / "guide.md"


# --- 도움말 화면, F1, Ctrl+8 ---


@pytest.fixture
def window(qapp, guide: Path, monkeypatch):
    monkeypatch.setattr("coin_report_trader.ui.main_window.guide_path", lambda: guide)
    made = create_main_window(UiContext("0.0.1", "X"))
    made.resize(1100, 800)
    made.show()
    yield made
    made.close()
    made.deleteLater()


def _help(window) -> QWidget:
    return screen_widget(window, ScreenId.HELP)


def test_there_is_no_separate_help_window_button_or_sidebar(window):
    assert window.findChild(QPushButton, "helpButton") is None
    assert window.findChild(QWidget, "helpWindow") is None
    assert window.findChild(QWidget, "screenLeft") is None
    assert window.findChild(QWidget, "screenNav") is None


def test_the_help_screen_has_the_guide_card_on_top_and_the_full_text_below(window):
    screen = _help(window)
    assert screen.objectName() == "screen_help"
    assert screen.findChild(QLabel, "screenTitle").text() == "도움말"
    card = screen.findChild(QWidget, "guideCard")
    show_all = screen.findChild(QPushButton, "helpShowAll")
    text = screen.findChild(QWidget, "helpGuide")
    assert card is not None
    assert show_all is not None
    assert text is not None
    assert show_all.text() == "전체 안내 보기"
    layout = screen.layout()
    assert layout.indexOf(card) < layout.indexOf(show_all) < layout.indexOf(text)
    assert text.isHidden()  # 누르기 전에는 글 칸이 숨어 있다


def test_show_all_reads_the_guide_and_shows_it_every_time(window, guide):
    screen = _help(window)
    select_screen(window, ScreenId.HELP)
    screen.findChild(QPushButton, "helpShowAll").click()
    assert not screen.findChild(QWidget, "helpGuide").isHidden()
    assert "첫 글줄입니다." in _text(screen).toPlainText()
    guide.write_text("# 바뀐 안내\n\n새 글입니다.\n", encoding="utf-8")
    screen.findChild(QPushButton, "helpShowAll").click()
    assert "새 글입니다." in _text(screen).toPlainText()


def test_f1_opens_the_help_screen(window):
    shortcuts = [s for s in window.findChildren(QShortcut) if s.key() == QKeySequence("F1")]
    assert len(shortcuts) == 1
    select_screen(window, ScreenId.STATUS)
    shortcuts[0].activated.emit()
    assert current_screen(window) is ScreenId.HELP
    assert window.findChild(QPushButton, "menu_help").isChecked()


def test_the_help_screen_opens_before_the_first_setup_too(window):
    # 설정을 보내기 전(처음 설정 전)에 켜면 도움말 화면(사용 안내 1단계)이 먼저 보인다.
    assert current_screen(window) is ScreenId.HELP
    assert window.findChild(QLabel, "guideProgress").text().startswith("1/9")
    _help(window).findChild(QPushButton, "helpShowAll").click()
    assert _message(_help(window)).isHidden()


def test_the_help_screen_shows_the_unreadable_text_when_the_guide_is_gone(
    qapp, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "coin_report_trader.ui.main_window.guide_path", lambda: tmp_path / "none" / "guide.md"
    )
    made = create_main_window(UiContext("0.0.1", "X"))
    made.show()
    screen = screen_widget(made, ScreenId.HELP)
    screen.findChild(QPushButton, "helpShowAll").click()
    assert _message(screen).text() == "안내 문서를 읽지 못했습니다."
    made.close()
    made.deleteLater()


def test_ctrl_number_shortcuts_open_the_eight_screens_and_f1(window):
    keys = sorted(s.key().toString() for s in window.findChildren(QShortcut))
    assert keys == [*(f"Ctrl+{n}" for n in range(1, 9)), "F1"]
