"""처음 설정 명세 6절 G1~G3: 코인 표(S1)를 처음 켠 모습, 정렬, 고르기.

진짜 창과 진짜 자료 스레드(`DataWorker`)를 잇고 바깥은 가짜(시세, 실행기, 디스코드, 보관소, 시계)로
둔다. 거래소와 진짜 `claude`를 부르지 않는다. 사람이 하는 일은 창의 표와 단추를 마우스로 눌러 한다.
시세는 모두 만든 값이다.
"""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from acceptance.g_support import (
    AAA,
    BBB,
    CCC,
    COL_CHANGE,
    COL_NAME,
    COL_PRICE,
    COL_VALUE,
    DDD,
    EEE,
    FIVE,
    NAMES,
    Opened,
    click_header,
    click_row,
    picked,
    press_refresh,
    row_markets,
    settings_rows,
    table_rows,
    windows_builder,
)
from PySide6.QtWidgets import QLabel, QPushButton

from coin_report_trader.core import ScreenId
from coin_report_trader.ui import current_screen
from coin_report_trader.ui.texts import SETUP_STEP_NAMES, setup_progress_text


@pytest.fixture
def windows(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., Opened]]:
    yield from windows_builder(tmp_path)


# --- G1 ---------------------------------------------------------------------------------------


@pytest.mark.scenario("G1")
def test_g1_the_first_run_shows_the_largest_trade_value_on_the_first_row(
    windows: Callable[..., Opened],
) -> None:
    """처음 켠 그대로(아무것도 누르지 않고) 표의 첫 줄이 거래대금이 가장 큰 코인이다(순서도 Q8)."""
    opened = windows()
    # 거래대금(만든 값, 큰 것부터): BBB 24,000백만, DDD 15,000백만, AAA 9,000백만, EEE, CCC
    assert row_markets(opened.first) == [BBB, DDD, AAA, EEE, CCC]


@pytest.mark.scenario("G1")
def test_g1_the_table_is_sorted_by_trade_value_when_the_quotes_are_refreshed(
    windows: Callable[..., Opened],
) -> None:
    opened = windows()
    press_refresh(
        opened
    )  # 첫 시세 읽기가 코인 목록보다 먼저 가 버려져도 사용자가 누를 수 있는 단추
    assert row_markets(opened.first) == [BBB, DDD, AAA, EEE, CCC]
    assert opened.rig.quote.stats_requests()[-1].market == ",".join(FIVE)  # 요청 한 번에 다섯 코인


@pytest.mark.scenario("G1")
def test_g1_step_1_of_9_is_shown_with_five_rows_and_no_pick_and_next_is_dim(
    windows: Callable[..., Opened],
) -> None:
    opened = windows()
    first = opened.first
    assert current_screen(opened.window) is ScreenId.FIRST_SETUP
    progress = first.findChild(QLabel, "setupProgress")
    assert progress is not None
    assert progress.text() == "1/9 · 코인"  # 명세의 글 그대로
    assert progress.text() == setup_progress_text(1, SETUP_STEP_NAMES[0])
    assert opened.flow.current_number() == 1
    assert sorted(row_markets(first)) == sorted(FIVE)  # 코인 다섯이 표에 있다
    assert picked(first) == ()  # 어떤 코인도 골라져 있지 않다
    assert [row[1] for row in table_rows(first)] == ["☐"] * 5
    assert not opened.flow.next.isEnabled()  # "다음"은 흐리다
    assert opened.flow.next.text() == "다음"
    assert opened.flow.back.isHidden()  # S1에는 "이전"이 없다
    assert settings_rows(opened.rig).get("first_setup_level") is None  # 아무것도 저장하지 않는다


@pytest.mark.scenario("G1")
def test_g1_each_row_shows_the_name_the_symbol_and_the_three_values(
    windows: Callable[..., Opened],
) -> None:
    opened = windows()
    press_refresh(opened)
    rows = {row[0]: row for row in table_rows(opened.first)}
    # 만든 값 그대로: 현재가는 쉼표, 전일대비는 ▲▼와 부호, 거래대금은 백만 원 단위
    assert rows[BBB][3:] == ("85,000", "▼ -1.20%", "24,000백만")
    assert rows[AAA][3:] == ("1,200", "▲ +3.50%", "9,000백만")
    assert rows[CCC][3:] == ("430", "▲ +0.10%", "3,000백만")
    for code in FIVE:  # 한글명 칸에는 한글 이름(위 줄)과 코드명(아래 줄)이 든다
        assert NAMES[code] in rows[code][2]
        assert code.removeprefix("KRW-") in rows[code][2]


# --- G2 ---------------------------------------------------------------------------------------

# 값이 없는 줄이 든 시세(DDD의 전일대비, EEE의 현재가와 거래대금이 없다). 머리글 열마다 (오름차순,
# 내림차순)의 줄 차례. 값이 없는 줄은 방향과 상관없이 맨 아래이고, 한글명은 영문 이름이 앞인
# 가나다순이다.
DEFAULT_ORDER = [BBB, DDD, AAA, CCC, EEE]
SORTS = {
    COL_VALUE: ([CCC, AAA, DDD, BBB, EEE], [BBB, DDD, AAA, CCC, EEE]),
    COL_PRICE: ([CCC, AAA, DDD, BBB, EEE], [BBB, DDD, AAA, CCC, EEE]),
    COL_CHANGE: ([EEE, BBB, CCC, AAA, DDD], [AAA, CCC, BBB, EEE, DDD]),
    COL_NAME: ([CCC, BBB, DDD, AAA, EEE], [EEE, AAA, DDD, BBB, CCC]),
}
COLUMN_TITLES = {
    COL_VALUE: "거래대금",
    COL_PRICE: "현재가",
    COL_CHANGE: "전일대비",
    COL_NAME: "한글명",
}


@pytest.mark.scenario("G2")
@pytest.mark.parametrize("column", list(SORTS), ids=[COLUMN_TITLES[c] for c in SORTS])
def test_g2_the_header_sorts_up_then_down_then_back_to_the_default(
    windows: Callable[..., Opened], column: int
) -> None:
    opened = windows(missing=True)
    press_refresh(opened)
    first = opened.first
    click_row(first, CCC)  # 고른 코인과 순서(CCC, AAA)는 정렬해도 그대로다
    click_row(first, AAA)
    assert picked(first) == (CCC, AAA)
    assert row_markets(first) == DEFAULT_ORDER  # 기본 정렬: 거래대금 내림차순, 값 없는 줄은 맨 아래
    up, down = SORTS[column]
    for expected in (up, down, DEFAULT_ORDER):  # 오름차순, 내림차순, 기본 정렬
        click_header(first, column)
        assert row_markets(first) == expected, COLUMN_TITLES[column]
        assert picked(first) == (CCC, AAA)
        marks = {row[0]: row[1] for row in table_rows(first)}
        assert [code for code, mark in marks.items() if mark == "☑"] == [
            code for code in row_markets(first) if code in (CCC, AAA)
        ]


@pytest.mark.scenario("G2")
def test_g2_a_row_without_a_value_stays_at_the_bottom_in_both_directions(
    windows: Callable[..., Opened],
) -> None:
    opened = windows(missing=True)
    press_refresh(opened)
    first = opened.first
    cells = {row[0]: row for row in table_rows(first)}
    assert cells[EEE][3] == "-"  # 없는 값은 "-"로 보인다
    assert cells[EEE][5] == "-"
    assert cells[DDD][4] == "-"
    click_header(first, COL_PRICE)  # 오름차순
    assert row_markets(first)[-1] == EEE
    click_header(first, COL_PRICE)  # 내림차순
    assert row_markets(first)[-1] == EEE
    click_header(first, COL_PRICE)  # 기본 정렬
    click_header(first, COL_CHANGE)  # 다른 열의 오름차순: 이번에는 전일대비가 없는 DDD가 맨 아래다
    assert row_markets(first)[-1] == DDD


@pytest.mark.scenario("G2")
def test_g2_sorting_does_not_pick_or_unpick_a_coin(windows: Callable[..., Opened]) -> None:
    opened = windows()
    press_refresh(opened)
    first = opened.first
    assert picked(first) == ()
    for column in (COL_VALUE, COL_PRICE, COL_CHANGE, COL_NAME):
        click_header(first, column)
    assert picked(first) == ()
    assert not opened.flow.next.isEnabled()


# --- G3 ---------------------------------------------------------------------------------------


@pytest.mark.scenario("G3")
def test_g3_three_coins_can_be_picked_and_the_fourth_cannot(
    windows: Callable[..., Opened],
) -> None:
    opened = windows()
    press_refresh(opened)
    first = opened.first
    for code in (BBB, DDD, AAA):  # 줄을 차례로 누른다
        click_row(first, code)
    assert picked(first) == (BBB, DDD, AAA)
    assert opened.flow.next.isEnabled()  # 하나 이상 골랐으니 "다음"이 켜진다
    click_row(first, CCC)  # 넷째
    assert picked(first) == (BBB, DDD, AAA)  # 골라지지 않는다
    marks = {row[0]: row[1] for row in table_rows(first)}
    assert marks[CCC] == "☐"
    assert [marks[code] for code in (BBB, DDD, AAA)] == ["☑"] * 3
    assert first.findChild(QLabel, f"setupPickedName_{CCC}") is None  # 고른 자리에도 없다
    click_row(first, DDD)  # 다시 누르면 푼다
    assert picked(first) == (BBB, AAA)
    click_row(first, CCC)  # 자리가 생겼으니 이제 골라진다
    assert picked(first) == (BBB, AAA, CCC)


def picked_names(first: Any, codes: tuple[str, ...]) -> list[str]:
    texts = []
    for code in codes:
        label = first.findChild(QLabel, f"setupPickedName_{code}")
        assert label is not None, code
        texts.append(label.text())
    return texts


PICK_BUTTON_TEXT = {"Up": "위로", "Down": "아래로", "Remove": "빼기"}


def pick_button(first: Any, kind: str, code: str) -> QPushButton:
    button = first.findChild(QPushButton, f"setupPick{kind}_{code}")
    assert button is not None, (kind, code)
    assert button.text() == PICK_BUTTON_TEXT[kind], (kind, button.text())  # 명세 6절 G3의 글자
    return button


@pytest.mark.scenario("G3")
def test_g3_up_down_and_remove_change_the_order(windows: Callable[..., Opened]) -> None:
    opened = windows()
    press_refresh(opened)
    first = opened.first
    for code in (BBB, DDD, AAA):
        click_row(first, code)
    names = picked_names(first, (BBB, DDD, AAA))  # 고른 코인 자리: 번호 붙은 차례
    assert [text[:2] for text in names] == ["1.", "2.", "3."]
    assert not pick_button(first, "Up", BBB).isEnabled()  # 맨 위는 더 올릴 수 없다
    assert not pick_button(first, "Down", AAA).isEnabled()  # 맨 아래는 더 내릴 수 없다
    pick_button(first, "Up", AAA).click()  # 위로
    assert picked(first) == (BBB, AAA, DDD)
    pick_button(first, "Down", BBB).click()  # 아래로
    assert picked(first) == (AAA, BBB, DDD)
    assert [text[:2] for text in picked_names(first, (AAA, BBB, DDD))] == ["1.", "2.", "3."]
    assert "AAA" in picked_names(first, (AAA, BBB, DDD))[0]  # 첫째는 AAA
    assert row_markets(first) == [BBB, DDD, AAA, EEE, CCC]  # 표의 줄 차례는 바뀌지 않는다
    pick_button(first, "Remove", BBB).click()  # 빼기
    assert picked(first) == (AAA, DDD)
    pick_button(first, "Remove", AAA).click()
    pick_button(first, "Remove", DDD).click()
    assert picked(first) == ()
    assert not opened.flow.next.isEnabled()  # 다 빼면 "다음"이 다시 흐리다
