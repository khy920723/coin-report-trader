"""처음 설정 명세 6절 G4~G7: 단계를 기본값으로 넘기기, 최소 예산, 예산 범위, 코인마다 따로.

진짜 창과 진짜 자료 스레드(`DataWorker`)를 잇고 바깥은 가짜(시세, 실행기, 디스코드, 보관소, 시계)로
둔다. 거래소와 진짜 `claude`를 부르지 않는다. 사람이 하는 일은 창의 칸과 단추로 한다. 값은 모두
만든 값이다. 칸 아래 글의 낱낱(키마다의 글)은 `tests/ui/test_setup_window.py`가 본다. 여기서는
명세 6절의 시나리오가 말하는 것(값, 글, 단추의 켜짐)만 본다.
"""

from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.g_support import (
    AAA,
    BBB,
    DDD,
    Opened,
    go_to,
    label_text,
    line,
    pick_coins,
    settings_rows,
    windows_builder,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QWidget,
)

from coin_report_trader.core import (
    PROFILES,
    AiSlot,
    CandleUnit,
    ModelProfile,
    PauseStopLoss,
    ScreenId,
    SettingsView,
)
from coin_report_trader.core.texts import (
    SETUP_SAME_FOR_ALL_BODY,
    SETUP_SAME_FOR_ALL_TITLE,
    TEXT_BUDGET_RANGE,
    text_min_budget_error,
    text_min_budget_hint,
)
from coin_report_trader.storage.settings import FIRST_SETUP_LEVEL_COIN, FIRST_SETUP_LEVEL_STAGE3
from coin_report_trader.ui import current_screen, setup_steps, theme
from coin_report_trader.ui.dialogs import CANCEL_NAME, OK_NAME, build_confirm_box
from coin_report_trader.ui.texts import START_REASON

D = Decimal
RANGE_TEXT = "100,000원에서 100,000,000원 사이로 넣으세요."  # 명세 6절의 G6의 글 그대로
ASK_TITLE = "모든 코인에 같게 할까요?"  # 명세 3.2.2와 6절의 G7의 글 그대로
ASK_BODY = "맨 위 코인의 값이 모든 코인에 쓰입니다."


@pytest.fixture
def windows(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., Opened]]:
    yield from windows_builder(tmp_path)


def radio(parent: QWidget, name: str) -> QRadioButton:
    found = parent.findChild(QRadioButton, name)
    assert found is not None, name
    return found


def combo_data(parent: QWidget, name: str) -> Any:
    found = parent.findChild(QComboBox, name)
    assert found is not None, name
    return found.currentData()


def text_of(parent: QWidget, name: str) -> str:
    return line(parent, name).text()


# --- G4 ---------------------------------------------------------------------------------------


def check_step_defaults(first: Any, number: int) -> None:
    """그 단계의 칸이 3.2.3의 기본값으로 채워져 있다(두 코인. 코인마다 따로가 꺼진 칸 한 벌)."""
    if number == 2:
        assert text_of(first, "firstSetupBudget") == "1,000,000"
        assert text_of(first, "firstSetupPaperFunds") == "1,000,000"
    elif number == 3:
        assert radio(first, "firstSetupMethod_trend").isChecked()  # 추세추종
        assert not radio(first, "firstSetupMethod_mean_reversion").isChecked()
        assert text_of(first, "firstSetupFirstRatio") == "25"
        assert text_of(first, "firstSetupMrFirstRatio") == "25"
        assert text_of(first, "firstSetupAddRatio") == "20"
        assert text_of(first, "firstSetupTolerance") == "0.5"
    elif number == 4:
        assert text_of(first, "firstSetupStopRatio") == "5"
        assert text_of(first, "firstSetupDailyLoss") == "3,000"
        assert text_of(first, "firstSetupOrderInterval") == "60"
        assert radio(first, f"firstSetupPauseStop_{PauseStopLoss.KEEP.value}").isChecked()
    elif number == 5:
        assert radio(first, f"firstSetupUnit_{CandleUnit.MINUTE_60.value}").isChecked()  # 60분봉
        assert radio(first, "firstSetupCount_200").isChecked()  # 200개
    elif number == 6:
        assert radio(first, "firstSetupAiProfile_balanced").isChecked()  # 균형형
        balanced = PROFILES[ModelProfile.BALANCED]
        for slot in AiSlot:
            assert combo_data(first, f"firstSetupAiModel_{slot.value}") == balanced[slot].model
            assert combo_data(first, f"firstSetupAiEffort_{slot.value}") == (
                balanced[slot].effort.value
            )
    elif number == 7:
        assert radio(first, "firstSetupMrSell_no").isChecked()  # '팔지' 아니오
        assert text_of(first, "firstSetupMrLoss") == "0"
        assert radio(first, "firstSetupRetention30").isChecked()  # 알림 보관 30일
        assert combo_data(first, "firstSetupBackupDays") == 30  # DB 백업 30일


@pytest.mark.scenario("G4")
def test_g4_every_step_passes_with_only_next_and_the_summary_shows_every_value(
    windows: Callable[..., Opened],
) -> None:
    opened = windows()
    first = opened.first
    pick_coins(opened, BBB, AAA)  # 코인 둘
    flow = opened.flow
    seen = [flow.current_number()]
    while flow.current_number() < 9:
        number = flow.current_number()
        assert flow.next.isEnabled(), f"S{number}: {flow.reason_label.text()}"
        assert flow.reason_label.isHidden()  # 누를 수 없는 까닭이 없다
        check_step_defaults(first, number)
        if number == 2:  # 투자 비율은 50·50
            assert text_of(first, f"firstSetupCoinRatio_{BBB}") == "50"
            assert text_of(first, f"firstSetupCoinRatio_{AAA}") == "50"
        flow.next.click()  # 칸은 하나도 고치지 않고 "다음"만 누른다
        seen.append(flow.current_number())
    assert seen == list(range(1, 10))
    assert flow.next.text() == "모의매매 시작"
    # 요약 표: 모든 단계의 값이 한 번 보인다(3.8)
    cells = {key: label_text(first, f"setupSummaryValue_{key}") for key in (
        "coins", "budget", "ratios", "buy", "limits", "candle", "model", "other", "key"
    )}  # fmt: skip
    assert all(cells.values()), cells  # 줄마다 값이 비지 않았다
    assert cells["coins"].index("BBB") < cells["coins"].index("AAA")  # 고른 차례
    assert cells["budget"].count("1,000,000원") == 2  # 예산과 가상 자금
    assert "BBB 50%" in cells["ratios"]
    assert "AAA 50%" in cells["ratios"]
    for text in ("추세추종", "첫 매수 25%", "추가 20%", "허용 범위 0.5%"):
        assert text in cells["buy"], text
    for text in ("손절 5%", "하루 손실 한도 3,000원", "주문 간격 60초", "손절 계속"):
        assert text in cells["limits"], text
    assert tuple(t for t in ("60분봉", "200개") if t in cells["candle"]) == ("60분봉", "200개")
    for text in ("균형형", "haiku·low", "haiku·medium", "sonnet·medium", "opus·high"):
        assert text in cells["model"], text
    for text in ("'팔지' 아니오", "감내할 손해 0%", "알림 보관 30일", "DB 백업 30일"):
        assert text in cells["other"], text
    assert cells["key"] == "넣지 않음"  # 키 없이도 시작한다


@pytest.mark.scenario("G4")
def test_g4_the_start_button_needs_the_read_box_and_nothing_is_saved_before_it(
    windows: Callable[..., Opened],
) -> None:
    opened = windows()
    pick_coins(opened, BBB, AAA)
    go_to(opened.first, 9)
    flow = opened.flow
    assert not flow.next.isEnabled()  # 읽음 확인란을 고르지 않았다
    assert flow.reason_label.text() == START_REASON
    assert (
        settings_rows(opened.rig).get("first_setup_level") is None
    )  # 처음 설정 전에는 저장하지 않는다
    assert settings_rows(opened.rig).get("budget") is None
    check = opened.first.findChild(QCheckBox, "firstSetupRead")
    assert check is not None
    assert check.text() == "꼭 읽을 글을 읽었습니다"
    check.setChecked(True)
    assert flow.next.isEnabled()
    assert (
        settings_rows(opened.rig).get("first_setup_level") is None
    )  # 고르기만으로는 저장하지 않는다


@pytest.mark.scenario("G4")
def test_g4_the_start_saves_the_defaults_per_coin_and_leaves_the_first_setup(
    windows: Callable[..., Opened],
) -> None:
    opened = windows()
    pick_coins(opened, BBB, AAA)
    go_to(opened.first, 9)
    opened.first.findChild(QCheckBox, "firstSetupRead").setChecked(True)  # type: ignore[union-attr]
    opened.flow.next.click()
    opened.sync()
    rows = settings_rows(opened.rig)
    assert (
        rows["first_setup_level"] == FIRST_SETUP_LEVEL_COIN
    )  # 코인마다 값이 있는 처음 설정을 마친 기록
    assert rows["first_setup_level"] != FIRST_SETUP_LEVEL_STAGE3
    assert (D(rows["budget"]), D(rows["paper_funds"])) == (D(1_000_000), D(1_000_000))
    assert (D(rows[f"coin_ratio:{BBB}"]), D(rows[f"coin_ratio:{AAA}"])) == (D(50), D(50))
    assert D(rows["daily_loss_limit"]) == 3000
    assert rows["pause_stop_loss"] == "keep"
    assert rows["candle_unit"] == CandleUnit.MINUTE_60.value
    assert rows["retention_days"] == "30"
    assert rows["backup_days"] == "30"
    for market in (BBB, AAA):  # 코인마다 키가 둘 다에 쓰였다
        assert D(rows[f"coin_first_ratio:{market}"]) == 25
        assert D(rows[f"coin_add_ratio:{market}"]) == 20
        assert D(rows[f"coin_stop_ratio:{market}"]) == 5
        assert D(rows[f"coin_tolerance:{market}"]) == D("0.5")
        assert rows[f"coin_order_interval_s:{market}"] == "60"
        assert rows[f"coin_candle_count:{market}"] == "200"
        assert rows[f"coin_trade_method:{market}"] == "trend"
        assert rows[f"coin_ai_model:{market}:final"] == "opus"
        assert rows[f"coin_ai_effort:{market}:final"] == "high"
    ((funds, krw),) = opened.rig.rows("SELECT funds, krw FROM paper_accounts")  # 가상 계정
    assert (D(funds), D(krw)) == (D(1_000_000), D(1_000_000))
    assert opened.rig.sink.of(SettingsView)[-1].first_setup_done is True
    assert current_screen(opened.window) is not ScreenId.FIRST_SETUP


# --- G5 ---------------------------------------------------------------------------------------

MIN_FOR_80_10_10 = 275_000  # 10% 코인의 추가 한 번: 5,500 ÷ (0.10 × 0.20)(명세 6절 아래 설명)


def set_ratios(first: Any, *ratios: tuple[str, str]) -> None:
    for market, text in ratios:
        line(first, f"firstSetupCoinRatio_{market}").setText(text)


@pytest.mark.scenario("G5")
def test_g5_a_lopsided_split_shows_the_minimum_budget_and_blocks_next(
    windows: Callable[..., Opened],
) -> None:
    opened = windows()
    first = opened.first
    pick_coins(opened, BBB, DDD, AAA)  # 코인 셋
    go_to(first, 2)
    line(first, "firstSetupBudget").setText("100,000")
    set_ratios(first, (BBB, "80"), (DDD, "10"), (AAA, "10"))
    hint = label_text(first, "firstSetupMinBudgetHint")  # 예산 칸 곁의 글
    error = label_text(first, "firstSetupBudgetError")  # 칸 아래의 글
    assert hint == "이 값으로 시작하려면 예산이 275,000원 이상이어야 합니다."
    assert hint == text_min_budget_hint(D(MIN_FOR_80_10_10))
    assert error == "지금 고른 코인과 비율로는 예산이 275,000원 이상이어야 합니다."
    assert error == text_min_budget_error(D(MIN_FOR_80_10_10))
    label = first.findChild(QLabel, "firstSetupBudgetError")
    assert label is not None
    assert f"color: {theme.ERROR}" in label.styleSheet()  # `error` 토큰의 색이다
    assert not opened.flow.next.isEnabled()  # "다음"이 흐리다
    assert opened.flow.reason_label.text() == error  # 단추 곁에도 까닭이 보인다
    assert opened.flow.current_number() == 2


@pytest.mark.scenario("G5")
def test_g5_the_even_split_passes_at_100000(windows: Callable[..., Opened]) -> None:
    opened = windows()
    first = opened.first
    pick_coins(opened, BBB, DDD, AAA)
    go_to(first, 2)
    line(first, "firstSetupBudget").setText("100,000")
    set_ratios(first, (BBB, "33.34"), (DDD, "33.33"), (AAA, "33.33"))
    assert opened.flow.next.isEnabled()  # 33.34·33.33·33.33이면 100,000원에서 통과한다
    assert label_text(first, "firstSetupBudgetError") is None
    assert (
        label_text(first, "firstSetupMinBudgetHint") is None
    )  # 최소 예산보다 작지 않으면 보이지 않는다
    assert opened.flow.reason_label.isHidden()


@pytest.mark.scenario("G5")
def test_g5_the_minimum_budget_is_a_sharp_edge_at_275000_for_the_lopsided_split(
    windows: Callable[..., Opened],
) -> None:
    opened = windows()
    first = opened.first
    pick_coins(opened, BBB, DDD, AAA)
    go_to(first, 2)
    set_ratios(first, (BBB, "80"), (DDD, "10"), (AAA, "10"))
    line(first, "firstSetupBudget").setText("274,999")
    assert not opened.flow.next.isEnabled()  # 1원 모자라도 막힌다
    assert label_text(first, "firstSetupBudgetError") == text_min_budget_error(D(MIN_FOR_80_10_10))
    line(first, "firstSetupBudget").setText("275,000")
    assert opened.flow.next.isEnabled()  # 최소 예산이면 지난다
    assert label_text(first, "firstSetupBudgetError") is None
    assert label_text(first, "firstSetupMinBudgetHint") is None


@pytest.mark.scenario("G5")
def test_g5_the_minimum_budget_follows_the_buy_ratios_of_step_3(
    windows: Callable[..., Opened],
) -> None:
    """S2는 S3의 처음 값으로 셈하고, S3의 매수 비율 칸 곁에도 같은 글이 보인다(3.5.2)."""
    opened = windows()
    first = opened.first
    pick_coins(opened, BBB, DDD, AAA)
    go_to(first, 2)
    line(first, "firstSetupBudget").setText("100,000")
    go_to(first, 3)
    assert label_text(first, "firstSetupBuyMinBudgetHint") is None  # 기본 비율은 통과한다
    line(first, "firstSetupAddRatio").setText("10")  # 추가 한 번 10%: 5,500 ÷ (0.3333 × 0.10)
    assert label_text(first, "firstSetupBuyMinBudgetHint") == text_min_budget_hint(D(165_017))
    assert not opened.flow.next.isEnabled()
    line(first, "firstSetupAddRatio").setText("20")
    assert opened.flow.next.isEnabled()


@pytest.mark.scenario("G5")
def test_g5_the_first_buy_floor_also_sets_the_minimum_budget(
    windows: Callable[..., Opened],
) -> None:
    """첫 매수 금액의 하한(최소 주문 금액 ÷ (1 − 손절) × 1.1 = 5,789.47원)이 추가 항보다 클 때:
    코인 하나, 첫 매수 5%면 5,789.47 ÷ 0.05 = 115,789.47원을 올린 115,790원이다(3.5.2의 식)."""
    opened = windows()
    first = opened.first
    pick_coins(opened, BBB)
    go_to(first, 3)
    line(first, "firstSetupFirstRatio").setText("5")
    go_to(first, 2)
    line(first, "firstSetupBudget").setText("115,789")
    assert not opened.flow.next.isEnabled()  # 1원 모자라도 막힌다
    assert label_text(first, "firstSetupBudgetError") == text_min_budget_error(D(115_790))
    assert label_text(first, "firstSetupMinBudgetHint") == text_min_budget_hint(D(115_790))
    line(first, "firstSetupBudget").setText("115,790")
    assert opened.flow.next.isEnabled()
    assert label_text(first, "firstSetupBudgetError") is None


# --- G6 ---------------------------------------------------------------------------------------


@pytest.mark.scenario("G6")
@pytest.mark.parametrize(
    ("field", "error_name"),
    [
        ("firstSetupBudget", "firstSetupBudgetError"),
        ("firstSetupPaperFunds", "firstSetupPaperFundsError"),
    ],
    ids=["budget", "paper-funds"],
)
def test_g6_a_value_outside_100000_to_100000000_is_refused_and_the_edges_pass(
    windows: Callable[..., Opened], field: str, error_name: str
) -> None:
    opened = windows()
    first = opened.first
    pick_coins(opened, BBB, AAA)
    go_to(first, 2)
    assert opened.flow.next.isEnabled()
    for bad in ("99,999", "100,000,001"):
        line(first, field).setText(bad)
        assert label_text(first, error_name) == RANGE_TEXT, bad
        assert label_text(first, error_name) == TEXT_BUDGET_RANGE
        assert not opened.flow.next.isEnabled(), bad
        assert opened.flow.reason_label.text() == RANGE_TEXT
    for good in ("100,000", "100,000,000"):
        line(first, field).setText(good)
        assert label_text(first, error_name) is None, good
        assert opened.flow.next.isEnabled(), good
    line(first, field).setText("1,000,000.5")  # 정수가 아니다
    assert not opened.flow.next.isEnabled()
    assert label_text(first, error_name) is not None


# --- G7 ---------------------------------------------------------------------------------------


class Asks:
    """끄기 확인 창(`setup_steps.ask_confirm`)을 대신한다. 진짜 확인 창(`build_confirm_box`)을
    만들어 제목, 본문, 단추를 적고(띄우지 않는다) 정한 답을 준다."""

    def __init__(self, answer: bool) -> None:
        self.answer = answer
        self.shown: list[dict[str, Any]] = []

    def __call__(
        self, parent: QWidget | None, title: str, body: str, ok_text: str = "확인"
    ) -> bool:
        box = build_confirm_box(parent, title, body, ok_text)
        ok = box.findChild(QPushButton, OK_NAME)
        cancel = box.findChild(QPushButton, CANCEL_NAME)
        assert ok is not None
        assert cancel is not None
        self.shown.append(
            {
                "title": box.windowTitle(),
                "body": box.text(),
                "ok": ok.text(),
                "cancel": cancel.text(),
                "default": box.defaultButton().text(),
            }
        )
        box.deleteLater()
        return self.answer


def per_coin_box(first: Any) -> QCheckBox:
    box = first.findChild(QCheckBox, "setupPerCoin3")
    assert box is not None
    return box


@pytest.mark.scenario("G7")
def test_g7_turning_per_coin_off_with_different_values_asks_and_confirm_copies_the_top(
    windows: Callable[..., Opened], monkeypatch: pytest.MonkeyPatch
) -> None:
    asks = Asks(answer=True)
    monkeypatch.setattr(setup_steps, "ask_confirm", asks)
    opened = windows()
    first = opened.first
    pick_coins(opened, BBB, AAA)  # 맨 위 코인은 BBB
    go_to(first, 3)
    box = per_coin_box(first)
    assert box.isVisible()
    assert box.text() == "코인마다 따로 정하기"
    assert not box.isChecked()  # 기본은 꺼짐
    box.click()  # 켠다
    assert box.isChecked()
    top, second = f"firstSetupFirstRatio_{BBB}", f"firstSetupFirstRatio_{AAA}"
    assert (text_of(first, top), text_of(first, second)) == ("25", "25")  # 처음 값은 바로 앞의 값
    line(first, top).setText("30")
    line(first, second).setText("20")
    box.click()  # 끄기를 누른다
    assert len(asks.shown) == 1
    shown = asks.shown[0]
    assert shown["title"] == ASK_TITLE == SETUP_SAME_FOR_ALL_TITLE
    assert shown["body"] == ASK_BODY == SETUP_SAME_FOR_ALL_BODY
    assert (shown["ok"], shown["cancel"], shown["default"]) == ("확인", "취소", "취소")
    assert not box.isChecked()  # 확인이라 꺼진다
    assert first.findChild(QLineEdit, second) is None  # 칸 한 벌만
    assert text_of(first, "firstSetupFirstRatio") == "30"
    box.click()  # 다시 켜 보면 둘 다 30이다
    assert (text_of(first, top), text_of(first, second)) == ("30", "30")
    assert len(asks.shown) == 1  # 켜는 데는 확인 창이 없다


@pytest.mark.scenario("G7")
def test_g7_cancel_keeps_per_coin_on_and_the_values(
    windows: Callable[..., Opened], monkeypatch: pytest.MonkeyPatch
) -> None:
    asks = Asks(answer=False)
    monkeypatch.setattr(setup_steps, "ask_confirm", asks)
    opened = windows()
    first = opened.first
    pick_coins(opened, BBB, AAA)
    go_to(first, 3)
    box = per_coin_box(first)
    box.click()
    line(first, f"firstSetupFirstRatio_{BBB}").setText("30")
    line(first, f"firstSetupFirstRatio_{AAA}").setText("20")
    box.click()
    assert len(asks.shown) == 1
    assert box.isChecked()  # 취소라 켜진 채다
    assert text_of(first, f"firstSetupFirstRatio_{BBB}") == "30"
    assert text_of(first, f"firstSetupFirstRatio_{AAA}") == "20"


@pytest.mark.scenario("G7")
def test_g7_turning_it_off_with_equal_values_shows_no_confirm_window(
    windows: Callable[..., Opened], monkeypatch: pytest.MonkeyPatch
) -> None:
    asks = Asks(answer=False)  # 물으면 "취소"라 꺼지지 않는다: 꺼졌다면 물은 적이 없다
    monkeypatch.setattr(setup_steps, "ask_confirm", asks)
    opened = windows()
    first = opened.first
    pick_coins(opened, BBB, AAA)
    go_to(first, 3)
    box = per_coin_box(first)
    box.click()
    line(first, f"firstSetupFirstRatio_{BBB}").setText("30")
    line(first, f"firstSetupFirstRatio_{AAA}").setText("30")  # 값이 같다
    box.click()
    assert asks.shown == []  # 확인 창이 없다
    assert not box.isChecked()
    assert text_of(first, "firstSetupFirstRatio") == "30"
