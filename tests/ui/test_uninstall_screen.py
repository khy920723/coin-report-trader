"""설정 화면의 "프로그램 지우기" 묶음, 확인 창 SCR-06-14, "지금은 지울 수 없습니다" 창(프로그램
지우기 명세 3.2, 3.5, 3.6).

가짜 `UiActions`가 받은 인자만 본다. 창은 모달이므로 `ask_uninstall`과 `ask_uninstall_blocked`를
바꿔 건다. 값은 모두 만든 값이다.
"""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton, QWidget

from coin_report_trader.core import (
    LoadState,
    Market,
    MarketsView,
    SaveResult,
    ScreenId,
    SettingsView,
    UiContext,
    UninstallBlock,
)
from coin_report_trader.core import texts as core_texts
from coin_report_trader.ui import create_main_window, screen_widget, select_screen
from coin_report_trader.ui import main_window as ui_main_window
from coin_report_trader.ui.dialogs import build_uninstall_blocked_box, build_uninstall_box
from coin_report_trader.ui.texts import UNINSTALL_BLOCK_TEXTS

A = "KRW-AAA"
PROGRAM = r"C:\Apps\coin-report-trader"
DATA = r"%LOCALAPPDATA%\coin-report-trader"


class Actions:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    def __getattr__(self, name: str) -> Any:
        def call(*args: Any, **kwargs: Any) -> None:
            self.calls.append((name, *args))

        return call


@pytest.fixture
def actions() -> Actions:
    return Actions()


@pytest.fixture
def window(qapp: QApplication, actions: Actions):
    made = create_main_window(UiContext("0.0.1", DATA, actions))
    made.resize(1280, 1400)
    made.show()
    yield made
    made.close()
    made.deleteLater()


class Asked:
    """띄운 창을 대신한다: 정한 답을 주고 받은 글을 적는다."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, answer: bool | None) -> None:
        self.confirms: list[tuple[str, str]] = []
        self.blocked: list[str] = []
        monkeypatch.setattr(ui_main_window, "ask_uninstall", self._confirm)
        monkeypatch.setattr(ui_main_window, "ask_uninstall_blocked", self._blocked)
        self.answer = answer

    def _confirm(self, _parent: object, program_dir: str, data_dir: str) -> bool | None:
        self.confirms.append((program_dir, data_dir))
        return self.answer

    def _blocked(self, _parent: object, reason: str) -> None:
        self.blocked.append(reason)


def _find(parent: QWidget, kind: type, name: str):
    found = parent.findChild(kind, name)
    assert found is not None, name
    return found


def _settings(window, **changes: Any) -> QWidget:
    window.apply(SettingsView((A,), 30, True, **changes))
    window.apply(MarketsView(LoadState.READY, (Market(A, "AAA", False),)))
    select_screen(window, ScreenId.SETTINGS)
    return screen_widget(window, ScreenId.SETTINGS)


def _button(screen: QWidget) -> QPushButton:
    return _find(screen, QPushButton, "settingsUninstallButton")


def _reason(screen: QWidget) -> QLabel:
    return _find(screen, QLabel, "settingsUninstallReason")


def test_the_group_shows_the_info_and_an_enabled_button_when_nothing_blocks(window):
    screen = _settings(window)
    assert _find(screen, QLabel, "settingsUninstallInfo").text() == core_texts.UNINSTALL_INFO
    assert _button(screen).text() == "프로그램 지우기…"
    assert _button(screen).isEnabled()
    assert _reason(screen).isHidden()


def test_the_button_is_enabled_before_the_first_setup_when_the_settings_are_read(window):
    window.apply(SettingsView())
    select_screen(window, ScreenId.SETTINGS)
    screen = screen_widget(window, ScreenId.SETTINGS)
    assert _button(screen).isEnabled()


def test_the_button_is_dim_before_the_first_settings_arrive(window):
    select_screen(window, ScreenId.SETTINGS)
    assert not _button(screen_widget(window, ScreenId.SETTINGS)).isEnabled()


def test_the_button_is_dim_with_a_reason_when_the_settings_cannot_be_read(window):
    window.apply(SettingsView(state=LoadState.FAILED))
    select_screen(window, ScreenId.SETTINGS)
    screen = screen_widget(window, ScreenId.SETTINGS)
    assert not _button(screen).isEnabled()
    assert _reason(screen).text() == "설정을 읽지 못했습니다."
    assert not _reason(screen).isHidden()


def test_the_button_is_dim_with_a_reason_when_the_uninstaller_is_missing(window):
    screen = _settings(window, uninstall_block=UninstallBlock.NO_UNINSTALLER)
    assert not _button(screen).isEnabled()
    assert _reason(screen).text() == "지우기 파일을 찾지 못했습니다."


@pytest.mark.parametrize(
    "block", [UninstallBlock.LIVE_ON, UninstallBlock.LIVE_ORDERS_OPEN], ids=lambda b: b.value
)
def test_a_live_block_keeps_the_button_on_shows_the_reason_and_opens_the_blocked_window(
    window, actions, monkeypatch, block
):
    asked = Asked(monkeypatch, answer=False)
    screen = _settings(window, uninstall_block=block)
    assert _button(screen).isEnabled()
    assert _reason(screen).text() == UNINSTALL_BLOCK_TEXTS[block]
    _button(screen).click()
    assert asked.blocked == [UNINSTALL_BLOCK_TEXTS[block]]
    assert asked.confirms == []
    assert "start_uninstall" not in [call[0] for call in actions.calls]


def test_the_block_texts_are_the_ones_of_the_spec():
    assert UNINSTALL_BLOCK_TEXTS[UninstallBlock.LIVE_ON] == (
        "실거래가 켜져 있습니다. 실거래를 끈 뒤(멈춤 상태에서 매매(실거래) 메뉴) 지울 수 있습니다."
    )
    assert UNINSTALL_BLOCK_TEXTS[UninstallBlock.LIVE_ORDERS_OPEN] == (
        "걸린 실거래 주문이 있습니다. 업비트에서 확인하거나 앱에서 처리한 뒤 지울 수 있습니다."
    )


def test_the_reason_goes_away_when_the_block_is_gone(window):
    screen = _settings(window, uninstall_block=UninstallBlock.LIVE_ON)
    assert not _reason(screen).isHidden()
    window.apply(SettingsView((A,), 30, True))
    assert _reason(screen).isHidden()


def test_confirming_with_the_data_box_off_keeps_the_data(window, actions, monkeypatch):
    asked = Asked(monkeypatch, answer=False)
    screen = _settings(window)
    _button(screen).click()
    assert len(asked.confirms) == 1
    assert asked.confirms[0][1] == DATA
    assert [c for c in actions.calls if c[0] == "start_uninstall"] == [("start_uninstall", False)]


def test_confirming_with_the_data_box_on_deletes_the_data(window, actions, monkeypatch):
    Asked(monkeypatch, answer=True)
    _button(_settings(window)).click()
    assert [c for c in actions.calls if c[0] == "start_uninstall"] == [("start_uninstall", True)]


def test_cancelling_the_confirm_window_does_nothing(window, actions, monkeypatch):
    Asked(monkeypatch, answer=None)
    _button(_settings(window)).click()
    assert "start_uninstall" not in [call[0] for call in actions.calls]


def test_the_save_and_revert_buttons_do_not_call_the_uninstall(window, actions, monkeypatch):
    Asked(monkeypatch, answer=True)
    screen = _settings(window)
    _find(screen, QPushButton, "settingsRevert").click()
    assert "start_uninstall" not in [call[0] for call in actions.calls]


def test_a_blocked_result_opens_the_blocked_window_and_a_failure_shows_under_the_button(
    window, monkeypatch
):
    asked = Asked(monkeypatch, answer=None)
    screen = _settings(window)
    blocked = core_texts.UNINSTALL_BLOCK_LIVE_ON
    window.apply(SaveResult("uninstall", False, blocked))
    assert asked.blocked == [blocked]
    assert _find(screen, QLabel, "settingsUninstallMessage").isHidden()
    failed = core_texts.UNINSTALL_START_FAILED.format("권한")
    window.apply(SaveResult("uninstall", False, failed))
    label = _find(screen, QLabel, "settingsUninstallMessage")
    assert label.text() == failed
    assert not label.isHidden()
    _button(screen).click()  # 다시 누르면 지난 글은 걷힌다
    assert label.isHidden()


def test_the_uninstall_result_does_not_touch_the_settings_message(window):
    screen = _settings(window)
    window.apply(SaveResult("uninstall", False, core_texts.UNINSTALL_START_FAILED.format("x")))
    assert _find(screen, QLabel, "settingsMessage").isHidden()


# --- 확인 창 SCR-06-14 ---


def test_the_confirm_window_shows_what_goes_and_what_stays(qapp):
    box = build_uninstall_box(None, PROGRAM, DATA)
    assert box.windowTitle() == "프로그램을 지울까요?"
    removed = _find(box, QLabel, "uninstallRemoved").text()
    kept = _find(box, QLabel, "uninstallKept").text()
    assert removed == "지워지는 것: " + core_texts.text_uninstall_removed_line(PROGRAM)
    assert kept == "남는 것: " + core_texts.text_uninstall_kept_line(DATA)
    assert PROGRAM in removed
    assert DATA in kept
    assert "업비트 계정의 실제 잔고, 보유, 걸린 주문" in kept
    assert "업비트 사이트에 만든 API 키" in kept
    assert _find(box, QLabel, "uninstallNotice").text() == core_texts.UNINSTALL_NOTICE
    box.deleteLater()


def test_the_data_box_is_off_at_first_and_shows_the_extra_line_only_when_on(qapp):
    box = build_uninstall_box(None, PROGRAM, DATA)
    box.show()
    check = _find(box, QCheckBox, "uninstallDataCheck")
    extra = _find(box, QLabel, "uninstallDataExtra")
    assert not check.isChecked()
    assert check.text() == core_texts.UNINSTALL_DATA_CHECK
    assert not extra.isVisible()
    check.setChecked(True)
    assert extra.isVisible()
    assert extra.text() == core_texts.UNINSTALL_DATA_EXTRA
    check.setChecked(False)
    assert not extra.isVisible()
    box.close()
    box.deleteLater()


def test_the_confirm_window_has_a_default_cancel_and_a_delete_button(qapp):
    box = build_uninstall_box(None, PROGRAM, DATA)
    ok = _find(box, QPushButton, "uninstallConfirm")
    cancel = _find(box, QPushButton, "uninstallCancel")
    assert (ok.text(), cancel.text()) == ("지우기", "취소")
    assert cancel.isDefault()
    assert not ok.isDefault()
    box.deleteLater()


def test_the_confirm_window_has_no_advice_or_return_promise(qapp):
    box = build_uninstall_box(None, PROGRAM, DATA)
    text = " ".join(label.text() for label in box.findChildren(QLabel))
    assert "투자 자문이 아닙니다" in text
    assert "손절이 동작하지 않습니다" in text
    for word in ("수익을 보장", "사세요", "파세요"):
        assert word not in text
    box.deleteLater()


def test_the_blocked_window_has_one_ok_button_and_the_reason(qapp):
    box = build_uninstall_blocked_box(None, core_texts.UNINSTALL_BLOCK_LIVE_ORDERS)
    assert box.windowTitle() == "지금은 지울 수 없습니다"
    assert box.text() == core_texts.UNINSTALL_BLOCK_LIVE_ORDERS
    buttons = box.findChildren(QPushButton)
    assert [b.text() for b in buttons] == ["확인"]
    assert buttons[0].objectName() == "uninstallBlockedOk"
    box.deleteLater()
