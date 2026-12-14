"""줄 표 지시문의 칸 규칙(M2 명세 3.7.3): 종류마다 비울 칸과 예시 줄이 검사와 맞는다.

실제 Claude Code의 답이 `part`를 채워 A-17 형식 오류로 떨어진 일을 막는다. 값은 모두 만든 값이다.
"""

from decimal import Decimal

import pytest

from coin_report_trader.ai import agents, answers
from coin_report_trader.ai.csv_files import ROWS_COLUMNS, write_csv
from coin_report_trader.core import AiSlot, RowKind

COUNTS = {
    AiSlot.SEARCH: (answers.FIELD_SEARCH_ROWS, answers.SEARCH_ROW_COUNTS),
    AiSlot.CANDLE: (answers.FIELD_CANDLE_ROWS, answers.CANDLE_ROW_COUNTS),
    AiSlot.FINAL: (answers.FIELD_FINAL_ROWS, answers.FINAL_ROW_COUNTS),
}
CONTEXT = answers.JudgeContext(agents._EXAMPLE_MARKET, Decimal(100))


def _rows_text(counts: dict[RowKind, tuple[int, int]]) -> str:
    rows: list[list[str]] = []
    for kind, (low, _high) in counts.items():
        for seq in range(1, max(low, 1) + 1):
            cells = agents.example_row_cells(kind)
            cells[ROWS_COLUMNS.index("seq")] = str(seq)
            rows.append(cells)
    return write_csv(ROWS_COLUMNS, rows)


@pytest.mark.parametrize("slot", list(COUNTS))
def test_rows_made_from_the_prompt_examples_pass_the_check(slot: AiSlot) -> None:
    name, counts = COUNTS[slot]
    table = answers._load({name: _rows_text(counts)}, name, ROWS_COLUMNS)
    assert answers._check_rows(name, table, CONTEXT, counts) is None


@pytest.mark.parametrize("kind", list(RowKind))
def test_a_filled_blank_cell_fails_the_check_for_each_kind(kind: RowKind) -> None:
    counts = {kind: (1, 5)}
    for column in answers.ROW_BLANKS[kind]:
        cells = agents.example_row_cells(kind)
        cells[ROWS_COLUMNS.index(column)] = "채움"
        name = answers.FIELD_SEARCH_ROWS
        table = answers._load({name: write_csv(ROWS_COLUMNS, [cells])}, name, ROWS_COLUMNS)
        reason = answers._check_rows(name, table, CONTEXT, counts)
        assert reason is not None, (kind, column)


@pytest.mark.parametrize("slot", list(COUNTS))
def test_each_prompt_lists_the_blank_cells_of_every_kind(slot: AiSlot) -> None:
    prompt = agents._prompt(slot)
    _name, counts = COUNTS[slot]
    for kind in counts:
        assert f"kind가 {kind.value}인 줄" in prompt
        blanks = ", ".join(answers.ROW_BLANKS[kind])
        assert f"비워야 하는 칸(값 없이 쉼표만 둔다): {blanks}" in prompt
        example = write_csv(ROWS_COLUMNS, [agents.example_row_cells(kind)]).splitlines()[-1]
        assert f"예: {example}" in prompt
    assert "market에는 입력 파일의 market 값을 그대로 쓴다" in prompt
    assert ", ".join(kind.value for kind in counts) in prompt


def test_the_final_prompt_lists_the_allowed_values() -> None:
    prompt = agents._prompt(AiSlot.FINAL)
    for title in answers.PART_TITLES:
        assert title in prompt
    for value in ("맞음", "틀림", "가릴 수 없음", "높음", "보통", "낮음"):
        assert value in prompt
