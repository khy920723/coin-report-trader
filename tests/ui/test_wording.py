"""판 1.3.0 S10(화면 설계서 20.4, 시나리오 M12): 앱 화면 글은 해요체이고 옛 용어가 없다.

화면 글은 `ui/`의 모든 문자열(문서 문자열, 로그 글, 예외 글 제외)과
`core/texts.py`의 화면 전용 글이다. 디스코드 알림 글과 기록 '알림' 탭의 알림 줄은 바꾸지 않는다.
"""

import ast
import re
from pathlib import Path

from coin_report_trader.core import texts as core_texts
from coin_report_trader.ui import texts

ROOT = Path(texts.__file__).parent
SCREEN_CORE = (
    "AI_MARK_TEXT",
    "REPORT_UNREADABLE",
    "SETTINGS_SAVED",
    "SETTINGS_SAVE_FAILED",
    "CANDLES_LOADING",
    "MARKETS_FAILED",
    "SETUP_BUDGET_INFO",
    "SETUP_COINS_INFO",
    "UNINSTALL_NOTICE",
    "UNINSTALL_INFO",
)
OLD_TERMS = ("판단 회차", "오름·내림", "봉 통계", "60분봉 200개")


def _not_on_screen(tree: ast.AST) -> set[int]:
    """문서 문자열, 로그 글, 개발자용 예외 글은 화면에 보이지 않는다."""
    roots: list[ast.AST] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            roots.append(node.value)
        elif isinstance(node, ast.Raise) or (
            isinstance(node, ast.Call) and ast.unparse(node.func).startswith("_LOG.")
        ):
            roots.append(node)
    return {id(child) for root in roots for child in ast.walk(root)}


def _screen_strings() -> list[str]:
    found: list[str] = []
    for path in sorted(ROOT.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        skipped = _not_on_screen(tree)
        found += [
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in skipped
        ]
    found += [getattr(core_texts, name) for name in SCREEN_CORE]
    return found


def test_no_formal_endings_are_left_on_the_screen():
    left = [s for s in _screen_strings() if re.search(r"니다|십시오", s)]
    assert left == []


def test_no_old_terms_are_left_on_the_screen():
    left = [s for s in _screen_strings() if any(term in s for term in OLD_TERMS)]
    assert left == []


def test_the_new_terms_are_used():
    assert "예측 횟수" in texts.PERFORMANCE_COLUMNS
    assert "방향 맞춘 비율" in texts.PERFORMANCE_COLUMNS
    assert "예측과 실제의 차이(평균)" in texts.PERFORMANCE_COLUMNS
    assert texts.STATS_TITLE == "시세 통계"
    assert texts.stats_header_text(200) == "시세 200개"
    assert texts.stats_summary_text(200) == "시세 200개"


def test_the_no_guarantee_and_not_advice_words_stay():
    assert "보장하지 않아요" in texts.INDICATOR_DISCLAIMER
    assert any("투자 자문이 아니에요" in s for s in _screen_strings())


def test_the_alert_words_are_not_changed():
    assert core_texts.STOP_ONLY_LEFT.endswith("남습니다.")
    assert core_texts.STAGE_STATS == "봉 통계 계산"
