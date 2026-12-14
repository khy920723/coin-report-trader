"""답의 줄 칸 수 읽기 관용과 코인 세션 지시(M2 명세 3.8.1, 3.7.2). 값은 모두 만든 값이다."""

from decimal import Decimal

from coin_report_trader.ai import agents, answers
from coin_report_trader.ai.csv_files import ROWS_COLUMNS
from coin_report_trader.core import RowKind

MARKET = "KRW-XXX"
NAME = answers.FIELD_CANDLE_ROWS
COUNTS = answers.CANDLE_ROW_COUNTS
CONTEXT = answers.JudgeContext(MARKET, Decimal(100))
HEADER = ",".join(ROWS_COLUMNS)
GOOD = f"{MARKET},근거,1,,,글,,,,,"  # 11칸


def check(text: str) -> str | None:
    table = answers._load({NAME: text}, NAME, ROWS_COLUMNS)
    return answers._check_rows(NAME, table, CONTEXT, COUNTS)


def test_a_line_with_one_more_blank_cell_is_accepted() -> None:
    assert check(f"{HEADER}\r\n{GOOD},\r\n") is None


def test_a_line_with_one_blank_cell_less_is_accepted() -> None:
    assert check(f"{HEADER}\r\n{GOOD[:-1]}\r\n") is None


def test_a_line_that_ends_early_is_filled_with_blanks() -> None:
    assert check(f"{HEADER}\r\n{MARKET},근거,1,,,글\r\n") is None


def test_a_filled_cell_beyond_the_header_is_not_accepted() -> None:
    reason = check(f"{HEADER}\r\n{GOOD},넘침\r\n")
    assert reason is not None
    assert "정한 꼴이 아닙니다" in reason or "줄" in reason


def test_a_shifted_line_is_not_accepted() -> None:
    assert check(f"{HEADER}\r\n{MARKET},근거,1,,,글,,,,,,x\r\n") is not None


def test_a_code_fence_and_bom_are_read() -> None:
    text = f"﻿```csv\n{HEADER}\n{GOOD}\n```"
    assert check(text) is None
    assert check(f"\n\n﻿{HEADER}\n{GOOD}\n") is None


def test_header_names_in_quotes_and_with_trailing_blank_cells_are_read() -> None:
    quoted = ",".join(f'"{column}"' for column in ROWS_COLUMNS)
    assert check(f"{quoted}\n{GOOD}\n") is None
    assert check(f"{HEADER},\n{GOOD}\n") is None


def test_other_checks_are_unchanged() -> None:
    wrong_blank = f"{MARKET},근거,1,검색 판별,,글,,,,,"
    assert check(f"{HEADER}\n{wrong_blank}\n") is not None
    assert check(f"{HEADER}\n") is not None  # 줄 수


def test_the_coin_session_prompt_does_not_judge_the_format() -> None:
    prompt = agents.coin_session_prompt()
    assert "정한 머리줄과 줄 수, 값을 지키지 않으면" not in prompt
    assert "search_status가 실패이거나 출처가 없으면" in prompt
    assert "앱이 검사한다" in prompt


def test_the_judges_are_told_to_keep_every_cell_in_place() -> None:
    for slot in agents.AGENT_NAMES:
        prompt = agents._prompt(slot)
        assert f"({len(ROWS_COLUMNS)}칸)" in prompt
        assert "빈 칸도 쉼표로 자리를 지켜" in prompt
    assert RowKind.EVIDENCE.value  # 종류 값은 core의 것
