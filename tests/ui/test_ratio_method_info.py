"""'매수 비율' 'ⓘ'의 맨 앞 두 줄이 두 매매 방식의 뜻이다(처음 설정 3단계, 설정 화면)."""

import pytest
from PySide6.QtWidgets import QApplication

from coin_report_trader.ui.info_icon import InfoIcon
from coin_report_trader.ui.settings_screen import SettingsScreen
from coin_report_trader.ui.setup_flow import SetupFlow
from coin_report_trader.ui.texts import METHOD_TIPS, RATIO_INFO

TREND = (
    "추세추종: 오를 때 사고 내릴 때 팔기. 보유 중에는 '오를 것'이고 현재가가 평균 매수가보다 "
    "높을 때만 더 삽니다."
)
MEAN_REVERSION = (
    "평균회귀: 싸게 사서 비싸게 팔기. 보유 중에 '내릴 것'이면 손실 중이어도 예산 안에서 더 삽니다."
)


def test_the_two_method_lines_come_first_and_match_the_radio_tips():
    assert RATIO_INFO[0] == TREND
    assert RATIO_INFO[1] == MEAN_REVERSION
    assert RATIO_INFO[0] == f"추세추종: {METHOD_TIPS['trend']}"  # 라디오 툴팁과 같은 글이다
    assert RATIO_INFO[1] == f"평균회귀: {METHOD_TIPS['mean_reversion']}"
    assert RATIO_INFO[2].startswith("허용 범위:")  # 나머지 글은 그대로 뒤에 온다
    assert RATIO_INFO[-1] == "모의매매 수수료율: 살 때와 팔 때 각각 0.05%"


def test_no_line_says_which_method_is_better():
    joined = "".join(RATIO_INFO)
    for word in ("더 낫", "추천", "유리", "수익이 난"):
        assert word not in joined


@pytest.mark.parametrize("name", ["firstSetupRatioInfo", "settingsRatioInfo"])
def test_both_screens_show_the_method_lines_in_the_ratio_icon(qapp: QApplication, name: str):
    widget = SetupFlow(None) if name.startswith("first") else SettingsScreen(None)  # type: ignore[arg-type]
    try:
        icon = widget.findChild(InfoIcon, name)
        assert icon is not None
        lines = icon.toolTip().split("\n")
        assert lines[0] == f"• {TREND}"
        assert lines[1] == f"• {MEAN_REVERSION}"
        assert any(line.startswith("• 허용 범위:") for line in lines)
        assert icon.accessibleDescription() == icon.toolTip()
    finally:
        widget.close()
