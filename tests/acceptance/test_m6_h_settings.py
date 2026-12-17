"""M6 명세 6절 H7: 설정 화면에 점검 목록이 없다(점검 목록은 앱에 두지 않는다. 사용자 결정).

진짜 창과 진짜 자료 스레드, 가짜 업비트로 설정 화면을 연다(`acceptance/m5_f_support.py`). 거래소,
진짜 `claude`, 네트워크를 쓰지 않는다. 값은 모두 만든 값이다.
"""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from acceptance.m5_f_support import LiveWindow, live_window_builder, tree_texts
from PySide6.QtWidgets import QWidget

from coin_report_trader.core import ScreenId

CHECKLIST_ITEMS = (
    "손절 동작",
    "다시 켰을 때의 대조",
    "중복 주문 0건",
    "놓친 회차 처리",
    "AI 실패 때 주문 없음",
    "긴급 정지 두 버튼 동작",
    "하루 손실 한도 동작",
)
"""제품 규칙 9절의 점검 목록 7개의 이름."""


@pytest.fixture
def build(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., LiveWindow]]:
    yield from live_window_builder(tmp_path, qapp)


@pytest.mark.scenario("H7")
def test_h7_the_menus_have_no_checklist_and_no_paper_days_but_shows_the_counts(
    build: Callable[..., LiveWindow],
) -> None:
    live = build()  # 코인마다 모의 회차 N회를 채웠고 전량 매도 기록이 있고 멈춤이다
    names = [child.objectName() for child in live.window.findChildren(QWidget)]
    assert [name for name in names if name.startswith("settingsGate")] == []  # 확인란이 없다
    assert not [name for name in names if "checklist" in name.lower()]
    texts = tree_texts(live.window)
    joined = "\n".join(texts)
    assert "점검 목록" not in joined  # 점검 목록의 글이 없다
    for item in CHECKLIST_ITEMS:
        assert not [text for text in texts if item in text], item  # 7개의 글이 없다
    assert "모의 운영" not in joined  # 모의 운영 기간(일) 칸과 "모의 운영 {n}일" 글이 없다
    # 코인마다 센 수와 전량 매도 기록은 모의매매 화면에 보인다(메뉴 나누기 명세 3.4)
    live.select(ScreenId.PAPER)
    assert live.label("paperRoundsCounts") == "AAA 30/30회"
    assert live.shown("paperRoundsN")  # 고른 N
    assert live.label("paperSellAll") == "모의매매에서 '멈추고 전량 매도': 했음"
    # 점검 목록은 막힌 까닭에 들지 않는다: 조건이 다 참이면 막힌 까닭이 없고 '실거래 켜기'가 열린다
    live.select(ScreenId.LIVE)
    assert live.label("liveBlocks") is None
    assert live.button("liveOn").isEnabled()
