"""처음 설정 명세 6절 G15, G16: S8의 업비트 키(넣고 닫기, 건너뛰고 시작).

진짜 창과 진짜 자료 스레드(`DataWorker`)를 잇고 바깥은 가짜(업비트, 시세, 실행기, 보관소, 시계)로
둔다. 업비트, 진짜 `claude`, 진짜 `keyring`, 네트워크를 쓰지 않는다. 키는 시험이 실행할 때 만든
글이다(꼴만 맞다). 사람이 하는 일은 창의 칸과 단추로 한다.
"""

import logging
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from acceptance.g_support import (
    AAA,
    BBB,
    LiveOpened,
    go_to,
    label_text,
    line,
    live_first_builder,
    pick_coins,
    restart_live,
)
from acceptance.m5_f_support import where_found
from PySide6.QtCore import QDate
from PySide6.QtWidgets import QCheckBox, QDateEdit, QPushButton

from coin_report_trader.core import LiveBlock, ScreenId
from coin_report_trader.storage.settings import FIRST_SETUP_LEVEL_COIN
from coin_report_trader.ui import current_screen, select_screen
from coin_report_trader.ui.texts import setup_key_state_text
from coin_report_trader.vault import UPBIT_ACCESS_KEY_NAME, UPBIT_SECRET_KEY_NAME

# 키의 꼴은 공백 없는 ASCII 20~100자다(M5 명세 3.8). 값은 이 시험이 실행할 때 조립한다.
ACCESS = "G15ACCESS" + "ab12" * 6
SECRET = "G15SECRET" + "cd34" * 6
CREATED = QDate(2026, 1, 2)
CREATED_TEXT = "2026-01-02"
EXPIRES_TEXT = "2027-01-02"  # 만든 날 + 365일(3.7)
NO_KEY_REASON = "업비트 키가 없습니다"  # 명세 6절의 G16의 글 그대로


@pytest.fixture
def live_first(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., LiveOpened]]:
    yield from live_first_builder(tmp_path)


def to_key_step(opened: LiveOpened) -> None:
    pick_coins(opened, AAA, BBB)
    go_to(opened.first, 8)


def enter_key(opened: LiveOpened, *, access: str = ACCESS, secret: str = SECRET) -> None:
    """S8의 칸에 키와 만든 날을 넣고 "키 넣기"를 누른다."""
    first = opened.first
    line(first, "firstSetupKeyAccess").setText(access)
    line(first, "firstSetupKeySecret").setText(secret)
    date_edit = first.findChild(QDateEdit, "firstSetupKeyCreated")
    assert date_edit is not None
    date_edit.setDate(CREATED)
    button = first.findChild(QPushButton, "firstSetupKeySet")
    assert button is not None
    assert button.text() == "키 넣기"
    button.click()
    opened.settle()


def key_rows(opened: LiveOpened) -> list[tuple[Any, ...]]:
    return opened.rig.query("SELECT value FROM settings WHERE key = 'upbit_key_created'")


def leaked(opened: LiveOpened, log_text: str) -> list[str]:
    """키 값이 든 자리(화면, 로그, 알림, 창에 보낸 값, DB, 문제 보고 표)."""
    return where_found(opened, [ACCESS, SECRET], log_text=log_text)


# --- G15 ----------------------------------------------------------------------------------------


@pytest.mark.scenario("G15")
def test_g15_the_key_goes_to_the_vault_at_once_and_s8_shows_it(
    live_first: Callable[..., LiveOpened],
) -> None:
    opened = live_first()
    to_key_step(opened)
    assert opened.flow.current_number() == 8
    first = opened.first
    assert line(first, "firstSetupKeySecret").echoMode().name == "Password"  # 가려진 칸
    assert line(first, "firstSetupKeyAccess").echoMode().name == "Password"
    assert key_rows(opened) == []  # 넣기 전에는 아무것도 없다
    enter_key(opened)
    vault = opened.rig.vault
    assert vault.values == {UPBIT_ACCESS_KEY_NAME: ACCESS, UPBIT_SECRET_KEY_NAME: SECRET}
    assert key_rows(opened) == [(CREATED_TEXT,)]  # 만든 날은 처음 설정을 마치기 전에도 쓴다
    state = label_text(first, "firstSetupKeyState")
    assert state == f"상태: {setup_key_state_text(CREATED_TEXT, EXPIRES_TEXT)}"
    assert state == f"상태: 넣음 · 만든 날 {CREATED_TEXT} · 만료일 {EXPIRES_TEXT}"
    assert not line(first, "firstSetupKeyAccess").isVisibleTo(first)  # 칸은 숨고 글은 지워졌다
    assert line(first, "firstSetupKeyAccess").text() == ""
    assert line(first, "firstSetupKeySecret").text() == ""
    # 처음 설정은 아직 마치지 않았다: 다른 설정은 하나도 저장되지 않았다
    rows = dict(opened.rig.query("SELECT key, value FROM settings"))
    assert set(rows) == {"upbit_key_created"}
    assert opened.rig.upbit.requests == []  # 키가 맞는지는 이 단계에서 보지 않는다


@pytest.mark.scenario("G15")
def test_g15_closing_before_the_end_keeps_the_key_and_the_first_setup_starts_over(
    live_first: Callable[..., LiveOpened],
) -> None:
    opened = live_first()
    to_key_step(opened)
    enter_key(opened)
    rig = opened.rig
    opened.close()  # 처음 설정을 마치지 않은 채 창을 닫는다
    again = live_first(restart_live(rig))
    # 키와 만든 날이 남아 있다
    assert again.rig.vault.values == {UPBIT_ACCESS_KEY_NAME: ACCESS, UPBIT_SECRET_KEY_NAME: SECRET}
    assert key_rows(again) == [(CREATED_TEXT,)]
    assert current_screen(again.window) is ScreenId.FIRST_SETUP
    flow = again.flow
    assert flow.current_number() == 1  # 처음 설정은 처음부터다
    assert flow.coin_step.picks() == ()
    assert flow.progress.text().startswith("1/9")
    rows = dict(again.rig.query("SELECT key, value FROM settings"))
    assert "coins" not in rows
    assert "first_setup_level" not in rows
    pick_coins(again, BBB)
    go_to(again.first, 8)
    state = label_text(again.first, "firstSetupKeyState")  # 다시 켠 S8은 "넣음"과 만든 날을 보인다
    assert state == f"상태: 넣음 · 만든 날 {CREATED_TEXT} · 만료일 {EXPIRES_TEXT}"
    assert not line(again.first, "firstSetupKeyAccess").isVisibleTo(again.first)
    assert flow.skip.isEnabled()
    flow.skip.click()  # "건너뛰기"로 지나간다
    assert flow.current_number() == 9
    assert label_text(again.first, "setupSummaryValue_key") == setup_key_state_text(
        CREATED_TEXT, EXPIRES_TEXT
    )


@pytest.mark.scenario("G15")
def test_g15_the_live_screen_shows_the_key_as_put_in_after_the_restart(
    live_first: Callable[..., LiveOpened],
) -> None:
    opened = live_first()
    to_key_step(opened)
    enter_key(opened)
    go_to(opened.first, 9)
    start_paper(opened)  # 처음 설정을 마쳐야 매매(실거래) 화면이 키 묶음을 보인다(화면 설계서 19.3)
    rig = opened.rig
    opened.close()
    again = live_first(restart_live(rig))
    select_screen(again.window, ScreenId.LIVE)
    again.settle()
    assert again.label("liveUpbitKeyState") == "넣음"
    assert again.label("liveUpbitKeyCreated") == f"만든 날: {CREATED_TEXT}"
    assert again.label("liveUpbitKeyExpires") == f"만료일: {EXPIRES_TEXT}"


@pytest.mark.scenario("G15")
def test_g15_the_key_value_is_nowhere_but_the_vault(
    live_first: Callable[..., LiveOpened], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    opened = live_first()
    to_key_step(opened)
    enter_key(opened)
    assert leaked(opened, caplog.text) == []
    rig = opened.rig
    opened.close()
    again = live_first(restart_live(rig))
    pick_coins(again, AAA)
    go_to(again.first, 9)
    select_screen(again.window, ScreenId.LIVE)
    again.settle()
    assert leaked(again, caplog.text) == []
    # 훑는 길이 값을 실제로 찾아내는지(글이 로그에 있으면 찾는다)
    assert where_found(again, [ACCESS], log_text="로그 " + ACCESS) == ["로그(시험이 모은 글)"]
    assert where_found(again, [SECRET], log_text="로그 " + SECRET) == ["로그(시험이 모은 글)"]
    assert again.rig.vault.values[UPBIT_ACCESS_KEY_NAME] == ACCESS  # 값은 보관소에만 있다
    assert again.rig.upbit.requests == []


# --- G16 ----------------------------------------------------------------------------------------


def skip_key_and_start(opened: LiveOpened) -> None:
    to_key_step(opened)
    flow = opened.flow
    assert flow.skip.isEnabled()
    flow.skip.click()  # 키를 넣지 않고 "건너뛰기"
    start_paper(opened)


def start_paper(opened: LiveOpened) -> None:
    """S9에서 "읽었습니다"를 고르고 "모의매매 시작"을 누른다."""
    flow = opened.flow
    assert flow.current_number() == 9
    read = opened.first.findChild(QCheckBox, "firstSetupRead")
    assert read is not None
    read.setChecked(True)
    flow.next.click()  # "모의매매 시작"
    opened.settle()


@pytest.mark.scenario("G16")
def test_g16_skipping_the_key_goes_to_s9_and_the_summary_says_no_key(
    live_first: Callable[..., LiveOpened],
) -> None:
    opened = live_first()
    to_key_step(opened)
    flow = opened.flow
    assert flow.skip.isVisible()
    assert flow.skip.text() == "건너뛰기"
    flow.skip.click()
    assert flow.current_number() == 9
    assert label_text(opened.first, "setupSummaryValue_key") == "넣지 않음"
    assert opened.rig.vault.values == {}
    assert key_rows(opened) == []


@pytest.mark.scenario("G16")
def test_g16_it_starts_without_a_key_and_the_mode_is_paper(
    live_first: Callable[..., LiveOpened],
) -> None:
    opened = live_first()
    skip_key_and_start(opened)
    rig = opened.rig
    rows = dict(rig.query("SELECT key, value FROM settings"))
    assert rows["first_setup_level"] == FIRST_SETUP_LEVEL_COIN  # 처음 설정을 마쳤다
    assert rows.get("trade_mode", "paper") == "paper"  # 모드는 모의매매다
    assert rig.mode() == "paper"
    assert "upbit_key_created" not in rows
    assert rig.vault.values == {}
    assert rig.upbit.requests == []
    assert current_screen(opened.window) is not ScreenId.FIRST_SETUP


@pytest.mark.scenario("G16")
def test_g16_the_live_screen_says_live_cannot_be_turned_on_for_lack_of_a_key(
    live_first: Callable[..., LiveOpened],
) -> None:
    opened = live_first()
    skip_key_and_start(opened)
    select_screen(opened.window, ScreenId.LIVE)
    opened.settle()
    assert opened.label("liveUpbitKeyState") == "넣지 않음"
    assert opened.label("liveModeState") == "지금 모드: 모의매매"
    shown = opened.label("liveBlocks")
    assert shown is not None
    reasons = shown.splitlines()
    assert NO_KEY_REASON in reasons  # 명세 6절의 글 그대로
    assert LiveBlock.NO_KEY.value in reasons
    assert not opened.button("liveOn").isEnabled()  # 실거래를 켤 수 없다
    opened.button("liveOn").click()  # 흐린 단추를 눌러도 아무 일도 없다
    opened.settle()
    assert opened.rig.mode() == "paper"
    assert opened.rig.upbit.requests == []
