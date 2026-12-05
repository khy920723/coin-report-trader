"""처음 설정의 단계 화면 S1~S5와 틀(처음 설정 명세 3.2, 3.3, 3.5, 3.9)의 시험.

창과 `main_window`는 쓰지 않고 단계 틀(`SetupFlow`)만 오프스크린으로 띄운다. 값은 모두 시험이 만든
값이다. 가짜 `actions`는 부른 동작을 기록하고 거래소를 부르지 않는다. 시간은 `timer.timeout`을 직접
내서 기다리지 않는다.
"""

from decimal import Decimal

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QStackedWidget,
    QTableWidget,
    QWidget,
)

from coin_report_trader.core import QUOTE_REFRESH_SECONDS, CoinQuote, CoinQuoteListView, Market
from coin_report_trader.ui import setup_steps, theme
from coin_report_trader.ui.info_icon import InfoIcon
from coin_report_trader.ui.setup_flow import SetupFlow
from coin_report_trader.ui.setup_step import SetupStep
from coin_report_trader.ui.setup_values import equal_split
from coin_report_trader.ui.state import PickerKind, PickerMode

AAA = Market("KRW-AAA", "가짜에이", caution=False)
BBB = Market("KRW-BBB", "가짜비", caution=True)
CCC = Market("KRW-CCC", "가짜씨", caution=False)
DDD = Market("KRW-DDD", "가짜디", caution=False)
MARKETS = (AAA, BBB, CCC, DDD)
A, B, C = "KRW-AAA", "KRW-BBB", "KRW-CCC"


class Actions:
    def __init__(self) -> None:
        self.quotes = 0
        self.markets = 0

    def refresh_coin_quotes(self) -> None:
        self.quotes += 1

    def refresh_markets(self) -> None:
        self.markets += 1


@pytest.fixture
def actions() -> Actions:
    return Actions()


@pytest.fixture
def flow(qapp: QApplication, actions: Actions):
    widget = SetupFlow(actions)  # type: ignore[arg-type]
    widget.set_markets(MARKETS)
    widget.show_mode(PickerMode(PickerKind.READY))
    widget.show()
    yield widget
    widget.close()


def child[T](flow: SetupFlow, kind: type[T], name: str) -> T:
    found = flow.findChild(kind, name)
    assert found is not None, name
    return found


def text(flow: SetupFlow, name: str) -> str:
    return child(flow, QLineEdit, name).text()


def type_into(flow: SetupFlow, name: str, value: str) -> None:
    child(flow, QLineEdit, name).setText(value)


def pick(flow: SetupFlow, *markets: str) -> None:
    for market in markets:
        flow.coin_step.toggle(market)


def go(flow: SetupFlow, number: int) -> None:
    while flow.current_number() < number:
        assert flow.next.isEnabled(), flow.reason_label.text()
        flow.next.click()
    while flow.current_number() > number:
        flow.back.click()


def settle() -> None:
    """미뤄 둔 배치(레이아웃) 일을 끝낸다."""
    for _ in range(3):
        QApplication.processEvents()


def error(flow: SetupFlow, name: str) -> str | None:
    label = child(flow, QLabel, name)
    return label.text() if not label.isHidden() else None


# --- 틀(3.2.1) ---


def test_frame_starts_at_s1(flow: SetupFlow) -> None:
    assert flow.progress.text() == "1/9 · 코인"
    assert flow.title.text() == "처음 설정"
    assert flow.back.isHidden()
    assert flow.skip.isHidden()
    assert flow.next.text() == "다음"
    assert flow.findChild(QLabel, "setupProgress") is flow.progress
    assert not flow.findChild(SetupStep, "setupStep1").isHidden()


def test_next_is_disabled_with_reason_until_a_coin_is_picked(flow: SetupFlow) -> None:
    assert not flow.next.isEnabled()
    assert flow.reason_label.text() == ""  # 이 경우의 글은 명세에 없다
    assert flow.reason_label.isHidden()
    pick(flow, A)
    assert flow.next.isEnabled()
    assert flow.reason_label.isHidden()


def test_steps_show_one_at_a_time_with_names_and_infos(flow: SetupFlow) -> None:
    pick(flow, A)
    names = {
        2: "예산과 투자 비율",
        3: "매매 방식과 매수 비율",
        4: "손절과 한도",
        5: "봉 단위와 봉 개수",
    }
    for number in range(2, 6):
        flow.next.click()
        assert flow.current_number() == number
        assert flow.progress.text() == f"{number}/9 · {names[number]}"
        visible = [s.number for s in flow.steps if s.isVisibleTo(flow)]
        assert visible == [number]
        assert flow.info.toolTip() == flow.current.info
        assert flow.info.toolTip() != ""
        assert not flow.back.isHidden()
    assert flow.info.accessibleName().endswith("설명")


def test_back_keeps_the_values(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 2)
    type_into(flow, "firstSetupBudget", "2,500,000")
    type_into(flow, f"firstSetupCoinRatio_{A}", "70")
    type_into(flow, f"firstSetupCoinRatio_{B}", "30")
    go(flow, 1)
    assert flow.coin_step.picks() == (A, B)
    go(flow, 2)
    assert text(flow, "firstSetupBudget") == "2,500,000"
    assert text(flow, f"firstSetupCoinRatio_{A}") == "70"
    assert text(flow, f"firstSetupCoinRatio_{B}") == "30"


def test_the_last_step_gets_next_but_the_frame_does_not_go_on(flow: SetupFlow) -> None:
    pick(flow, A)
    done: list[int] = []
    flow.step_done.connect(done.append)
    go(flow, 5)
    flow.next.click()
    assert done == [5]
    assert flow.current_number() == 5


def test_a_step_can_be_added_after_s5(flow: SetupFlow) -> None:
    class Six(SetupStep):
        def __init__(self) -> None:
            super().__init__(6, "여섯")

    pick(flow, A)
    flow.add_step(Six())
    go(flow, 5)
    flow.next.click()
    assert flow.current_number() == 6
    assert flow.progress.text() == "6/9 · Claude 모델 구성"
    with pytest.raises(ValueError, match="다음 단계의 번호"):
        flow.add_step(Six())


# --- 시세 읽기(3.3) ---


def test_quotes_are_read_when_s1_opens_on_refresh_and_every_minute(
    flow: SetupFlow, actions: Actions
) -> None:
    assert flow.timer.interval() == QUOTE_REFRESH_SECONDS * 1000
    assert actions.quotes == 1  # 보이게 되었을 때 한 번
    flow.timer.timeout.emit()
    assert actions.quotes == 2
    child(flow, QPushButton, "setupCoinRefresh").click()
    assert actions.quotes == 3


def test_quotes_are_not_read_in_other_steps(flow: SetupFlow, actions: Actions) -> None:
    pick(flow, A)
    flow.next.click()
    seen = actions.quotes
    flow.timer.timeout.emit()
    flow.timer.timeout.emit()
    assert actions.quotes == seen
    flow.back.click()  # S1을 다시 열면 한 번 읽는다
    assert actions.quotes == seen + 1


def test_quotes_are_not_read_while_hidden_or_minimized(flow: SetupFlow, actions: Actions) -> None:
    seen = actions.quotes
    flow.window().setWindowState(Qt.WindowState.WindowMinimized)
    flow.timer.timeout.emit()
    child(flow, QPushButton, "setupCoinRefresh").click()
    assert actions.quotes == seen
    flow.window().setWindowState(Qt.WindowState.WindowNoState)
    seen = actions.quotes  # 다시 보이게 되면 S1을 연 것과 같다
    flow.hide()
    flow.timer.timeout.emit()
    child(flow, QPushButton, "setupCoinRefresh").click()
    assert actions.quotes == seen


def test_retry_asks_for_the_market_list(flow: SetupFlow, actions: Actions) -> None:
    flow.show_mode(PickerMode(PickerKind.FAILED, "받지 못했습니다.", retry=True))
    child(flow, QPushButton, "setupCoinsRetry").click()
    assert actions.markets == 1


def test_quotes_reach_the_table(flow: SetupFlow) -> None:
    quote = CoinQuote(A, Decimal("1234"), Decimal("0.0123"), Decimal("12345000000"))
    flow.set_quotes(CoinQuoteListView(quotes=(quote,)))
    assert table_of(flow).rowCount() == len(MARKETS)


# --- S2(3.5) ---


def test_equal_split_defaults() -> None:
    assert [str(r) for r in equal_split(1)] == ["100.00"]
    assert [str(r) for r in equal_split(2)] == ["50.00", "50.00"]
    assert [str(r) for r in equal_split(3)] == ["33.34", "33.33", "33.33"]


def test_s2_defaults_and_ratio_split(flow: SetupFlow) -> None:
    pick(flow, A, B, C)
    go(flow, 2)
    assert text(flow, "firstSetupBudget") == "1,000,000"
    assert text(flow, "firstSetupPaperFunds") == "1,000,000"
    assert [text(flow, f"firstSetupCoinRatio_{m}") for m in (A, B, C)] == [
        "33.34",
        "33.33",
        "33.33",
    ]
    assert child(flow, QLabel, "firstSetupCoinRatioSum").text().endswith("100.00%")
    assert child(flow, QLabel, f"firstSetupCoinBudget_{A}").text() == "코인 예산 333,400원"
    assert flow.next.isEnabled()
    assert "가상 자금은 모의매매를 시작한 뒤에는 고칠 수 없습니다." in (
        child(flow, QLabel, "setupBudgetNote").text()
    )
    assert "예시 값이고 투자 판단이 아닙니다." in flow.info.toolTip()


@pytest.mark.parametrize(
    ("coins", "ratios", "budget", "needed"),
    [
        ((A, B, C), None, "80,000", "82,509"),
        ((A,), None, "20,000", "27,500"),
        ((A, B), None, "50,000", "55,000"),
    ],
)
def test_min_budget_is_shown_and_blocks_next(
    flow: SetupFlow, coins, ratios, budget: str, needed: str
) -> None:
    pick(flow, *coins)
    go(flow, 2)
    type_into(flow, "firstSetupBudget", "1,000,000")
    assert child(flow, QLabel, "firstSetupMinBudgetHint").isHidden()
    flow.values.budget = budget  # 범위(10만 원) 아래라도 최소 예산 글은 셈에서 나온다
    flow.values.changed.emit()
    hint = child(flow, QLabel, "firstSetupMinBudgetHint")
    assert hint.text() == f"이 값으로 시작하려면 예산이 {needed}원 이상이어야 합니다."
    assert not flow.next.isEnabled()


def test_min_budget_error_under_the_budget_field(flow: SetupFlow) -> None:
    pick(flow, A, B, C)
    go(flow, 2)
    type_into(flow, f"firstSetupCoinRatio_{A}", "80")
    type_into(flow, f"firstSetupCoinRatio_{B}", "10")
    type_into(flow, f"firstSetupCoinRatio_{C}", "10")
    type_into(flow, "firstSetupBudget", "100,000")
    assert error(flow, "firstSetupBudgetError") == (
        "지금 고른 코인과 비율로는 예산이 275,000원 이상이어야 합니다."
    )
    assert not flow.next.isEnabled()
    assert flow.reason_label.text() == error(flow, "firstSetupBudgetError")
    assert (
        child(flow, QLabel, "firstSetupMinBudgetHint").text()
        == "이 값으로 시작하려면 예산이 275,000원 이상이어야 합니다."
    )
    type_into(flow, "firstSetupBudget", "275,000")
    assert flow.next.isEnabled()
    assert child(flow, QLabel, "firstSetupMinBudgetHint").isHidden()


def test_default_budget_floor_passes_with_equal_split_of_three(flow: SetupFlow) -> None:
    pick(flow, A, B, C)
    go(flow, 2)
    type_into(flow, "firstSetupBudget", "100000")
    assert flow.next.isEnabled()
    assert error(flow, "firstSetupBudgetError") is None


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("99,999", "100,000원에서 100,000,000원 사이로 넣으세요."),
        ("100,000,001", "100,000원에서 100,000,000원 사이로 넣으세요."),
        ("", "이 값을 넣어야 합니다."),
        ("abc", "숫자로 넣으세요."),
        ("1000.5", "정수로 넣으세요."),
    ],
)
def test_budget_and_funds_ranges(flow: SetupFlow, value: str, expected: str) -> None:
    pick(flow, A)
    go(flow, 2)
    for name in ("firstSetupBudget", "firstSetupPaperFunds"):
        type_into(flow, name, value)
        assert error(flow, f"{name}Error") == expected
        assert not flow.next.isEnabled()
        type_into(flow, name, "1,000,000")
        assert error(flow, f"{name}Error") is None
    assert flow.next.isEnabled()


def test_budget_limits_are_accepted(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 2)
    for value in ("100,000", "100,000,000"):
        type_into(flow, "firstSetupBudget", value)
        type_into(flow, "firstSetupPaperFunds", value)
        assert flow.next.isEnabled()


def test_ratio_sum_must_be_100(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 2)
    type_into(flow, f"firstSetupCoinRatio_{A}", "60")
    assert error(flow, "firstSetupCoinRatioSumError") == (
        "코인별 투자 비율의 합이 100%여야 합니다(지금 110.00%)."
    )
    assert child(flow, QLabel, "firstSetupCoinRatioSum").text().endswith("110.00%")
    assert not flow.next.isEnabled()
    type_into(flow, f"firstSetupCoinRatio_{B}", "40")
    assert error(flow, "firstSetupCoinRatioSumError") is None
    assert flow.next.isEnabled()


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0", "0보다 큰 값을 넣으세요."),
        ("12.345", "소수 둘째 자리까지 넣으세요."),
        ("", "이 값을 넣어야 합니다."),
    ],
)
def test_ratio_field_ranges(flow: SetupFlow, value: str, expected: str) -> None:
    pick(flow, A, B)
    go(flow, 2)
    type_into(flow, f"firstSetupCoinRatio_{A}", value)
    assert error(flow, f"firstSetupCoinRatio_{A}Error") == expected
    assert not flow.next.isEnabled()


def test_changing_coins_resets_ratios_to_an_equal_split(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 2)
    type_into(flow, f"firstSetupCoinRatio_{A}", "70")
    type_into(flow, f"firstSetupCoinRatio_{B}", "30")
    go(flow, 1)
    pick(flow, C)
    go(flow, 2)
    assert [text(flow, f"firstSetupCoinRatio_{m}") for m in (A, B, C)] == [
        "33.34",
        "33.33",
        "33.33",
    ]
    go(flow, 1)
    go(flow, 2)  # 코인이 같으면 넣은 값을 그대로 둔다
    type_into(flow, f"firstSetupCoinRatio_{A}", "50")
    go(flow, 1)
    go(flow, 2)
    assert text(flow, f"firstSetupCoinRatio_{A}") == "50"


# --- S3(3.2.2, 3.5.2) ---


def test_s3_defaults(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 3)
    assert child(flow, QRadioButton, "firstSetupMethod_trend").isChecked()
    assert text(flow, "firstSetupFirstRatio") == "25"
    assert text(flow, "firstSetupMrFirstRatio") == "25"
    assert text(flow, "firstSetupAddRatio") == "20"
    assert text(flow, "firstSetupTolerance") == "0.5"
    assert not child(flow, QCheckBox, "setupPerCoin3").isChecked()
    assert child(flow, QLabel, f"firstSetupCoinBuy_{A}").text() == (
        "AAA: 첫 매수 금액 125,000원, 추가 한 번 100,000원"
    )
    assert "예시 값이고 투자 판단이 아닙니다." in flow.info.toolTip()
    assert flow.next.isEnabled()


def test_per_coin_checkbox_is_hidden_for_one_coin(flow: SetupFlow) -> None:
    pick(flow, A)
    for number in (3, 4, 5):
        go(flow, number)
        assert child(flow, QCheckBox, f"setupPerCoin{number}").isHidden()
    go(flow, 1)
    pick(flow, B)
    for number in (3, 4, 5):
        go(flow, number)
        assert not child(flow, QCheckBox, f"setupPerCoin{number}").isHidden()


def test_one_set_of_fields_applies_to_every_coin(flow: SetupFlow) -> None:
    pick(flow, A, B, C)
    go(flow, 3)
    assert flow.findChild(QLineEdit, f"firstSetupAddRatio_{A}") is None
    type_into(flow, "firstSetupAddRatio", "22")
    child(flow, QRadioButton, "firstSetupMethod_mean_reversion").click()
    for market in (A, B, C):
        assert flow.values.get(market, "add_ratio") == "22"
        assert flow.values.get(market, "method") == "mean_reversion"


def test_turning_per_coin_on_stacks_a_set_per_coin_headed_by_the_symbol(flow: SetupFlow) -> None:
    pick(flow, A, B, C)
    go(flow, 3)
    type_into(flow, "firstSetupAddRatio", "22")
    child(flow, QCheckBox, "setupPerCoin3").click()
    assert flow.findChild(QLineEdit, "firstSetupAddRatio") is None
    for market in (A, B, C):
        assert text(flow, f"firstSetupAddRatio_{market}") == "22"  # 처음 값은 바로 앞의 값
        assert child(flow, QLabel, f"setupPanelTitle_{market}").text() == market[4:]
    assert [p.market for p in flow.steps[2].panels] == [A, B, C]
    type_into(flow, f"firstSetupAddRatio_{B}", "21")
    assert flow.values.get(A, "add_ratio") == "22"
    assert flow.values.get(B, "add_ratio") == "21"


def test_turning_off_with_equal_values_asks_nothing(flow: SetupFlow, monkeypatch) -> None:
    asked: list[tuple] = []
    monkeypatch.setattr(setup_steps, "ask_confirm", lambda *a: asked.append(a) or False)
    pick(flow, A, B)
    go(flow, 3)
    box = child(flow, QCheckBox, "setupPerCoin3")
    box.click()
    box.click()
    assert asked == []
    assert not box.isChecked()


def test_turning_off_with_different_values_asks_and_cancel_keeps(
    flow: SetupFlow, monkeypatch
) -> None:
    asked: list[tuple] = []
    monkeypatch.setattr(setup_steps, "ask_confirm", lambda *a: asked.append(a) or False)
    pick(flow, A, B)
    go(flow, 3)
    box = child(flow, QCheckBox, "setupPerCoin3")
    box.click()
    type_into(flow, f"firstSetupAddRatio_{A}", "22")
    type_into(flow, f"firstSetupAddRatio_{B}", "21")
    box.click()
    assert len(asked) == 1
    assert asked[0][1:] == (
        "모든 코인에 같게 할까요?",
        "맨 위 코인의 값이 모든 코인에 쓰입니다.",
        "확인",
    )
    assert box.isChecked()
    assert flow.values.get(B, "add_ratio") == "21"
    assert flow.findChild(QLineEdit, f"firstSetupAddRatio_{B}") is not None


def test_turning_off_with_different_values_and_ok_uses_the_top_coin(
    flow: SetupFlow, monkeypatch
) -> None:
    monkeypatch.setattr(setup_steps, "ask_confirm", lambda *a: True)
    pick(flow, A, B)
    go(flow, 3)
    box = child(flow, QCheckBox, "setupPerCoin3")
    box.click()
    type_into(flow, f"firstSetupAddRatio_{A}", "22")
    type_into(flow, f"firstSetupAddRatio_{B}", "21")
    box.click()
    assert not box.isChecked()
    assert text(flow, "firstSetupAddRatio") == "22"
    assert flow.values.get(B, "add_ratio") == "22"


def test_the_confirm_box_default_button_is_cancel(flow: SetupFlow) -> None:
    from coin_report_trader.ui.dialogs import build_confirm_box

    box = build_confirm_box(
        flow, "모든 코인에 같게 할까요?", "맨 위 코인의 값이 모든 코인에 쓰입니다.", "확인"
    )
    assert box.defaultButton().text() == "취소"


def test_values_that_differ_open_with_the_checkbox_on(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 4)
    flow.values.set(B, "stop_ratio", "7")
    go(flow, 3)
    go(flow, 4)
    assert child(flow, QCheckBox, "setupPerCoin4").isChecked()
    assert text(flow, f"firstSetupStopRatio_{B}") == "7"


def test_new_coin_takes_the_values_of_the_top_coin(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 3)
    type_into(flow, "firstSetupAddRatio", "22")
    go(flow, 1)
    pick(flow, B)
    assert flow.values.get(B, "add_ratio") == "22"


def test_first_buy_floor_is_checked_per_coin(flow: SetupFlow) -> None:
    pick(flow, A, B, C)
    go(flow, 3)
    type_into(flow, "firstSetupFirstRatio", "10")
    # 예산 100만 원에서 첫 매수 10%는 33,340원으로 하한(약 5,790원)을 지난다.
    assert flow.next.isEnabled()
    flow.values.budget = "100,000"
    flow.values.changed.emit()
    message = error(flow, "firstSetupFirstRatioError")
    assert message == "AAA: 첫 매수 금액(3,334원)이 하한(5,790원)보다 작습니다."
    assert not flow.next.isEnabled()
    assert flow.reason_label.text() == message


def test_add_amount_floor_and_sum_are_checked(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 3)
    flow.values.budget = "100,000"
    flow.values.changed.emit()
    type_into(flow, "firstSetupAddRatio", "5")
    assert error(flow, "firstSetupAddRatioError") == (
        "AAA: 추가 한 번의 금액(5,000원)이 최소 주문 금액의 1.1배(5,500원)보다 작습니다."
    )
    type_into(flow, "firstSetupAddRatio", "80")
    assert (
        error(flow, "firstSetupAddRatioError")
        == "첫 매수와 추가 한 번을 합친 금액이 AAA의 예산보다 큽니다."
    )
    type_into(flow, "firstSetupAddRatio", "75")  # 25 + 75 = 100은 예산 이하다
    assert error(flow, "firstSetupAddRatioError") is None
    type_into(flow, "firstSetupAddRatio", "75.01")
    assert error(flow, "firstSetupAddRatioError") is not None
    type_into(flow, "firstSetupAddRatio", "20")
    assert error(flow, "firstSetupAddRatioError") is None


@pytest.mark.parametrize(
    ("name", "value", "expected"),
    [
        ("firstSetupFirstRatio", "0", "0보다 큰 값을 넣으세요."),
        ("firstSetupAddRatio", "0", "0보다 큰 값을 넣으세요."),
        ("firstSetupTolerance", "2.01", "0%에서 2% 사이로 넣으세요."),
        ("firstSetupTolerance", "-0.01", "0%에서 2% 사이로 넣으세요."),
    ],
)
def test_s3_ranges(flow: SetupFlow, name: str, value: str, expected: str) -> None:
    pick(flow, A)
    go(flow, 3)
    type_into(flow, name, value)
    assert error(flow, f"{name}Error") == expected
    assert not flow.next.isEnabled()


def test_s3_tolerance_limits_are_accepted(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 3)
    for value in ("0", "2"):
        type_into(flow, "firstSetupTolerance", value)
        assert flow.next.isEnabled()


def test_only_the_chosen_methods_first_ratio_is_required(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 3)
    type_into(flow, "firstSetupMrFirstRatio", "")
    assert flow.next.isEnabled()  # 추세추종이라 평균회귀 칸은 보지 않는다
    child(flow, QRadioButton, "firstSetupMethod_mean_reversion").click()
    assert not flow.next.isEnabled()
    assert error(flow, "firstSetupMrFirstRatioError") == "이 값을 넣어야 합니다."


def test_s2_result_is_recomputed_from_s3(flow: SetupFlow) -> None:
    pick(flow, A, B, C)
    go(flow, 3)
    type_into(flow, "firstSetupAddRatio", "5")
    go(flow, 2)
    type_into(flow, "firstSetupBudget", "1,000,000")
    assert flow.next.isEnabled()  # 추가 5%는 33만 원이면 지난다
    type_into(flow, "firstSetupBudget", "200,000")
    assert not flow.next.isEnabled()
    assert flow.reason_label.text().startswith("지금 고른 코인과 비율로는 예산이")


def test_s3_hint_beside_the_buy_ratio_fields(flow: SetupFlow) -> None:
    pick(flow, A, B, C)
    go(flow, 3)
    hint = child(flow, QLabel, "firstSetupBuyMinBudgetHint")
    assert hint.isHidden()
    flow.values.budget = "80,000"
    flow.values.changed.emit()
    assert hint.text() == "이 값으로 시작하려면 예산이 82,509원 이상이어야 합니다."
    assert not hint.isHidden()


# --- S4, S5 ---


def test_s4_defaults_and_ranges(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 4)
    assert text(flow, "firstSetupStopRatio") == "5"
    assert text(flow, "firstSetupDailyLoss") == "3,000"
    assert text(flow, "firstSetupOrderInterval") == "60"
    assert child(flow, QRadioButton, "firstSetupPauseStop_keep").isChecked()
    assert "예시 값이고 투자 판단이 아닙니다." in flow.info.toolTip()
    cases = [
        ("firstSetupStopRatio", "0", "손절 비율은 0보다 크고 100%보다 작아야 합니다."),
        ("firstSetupStopRatio", "100", "손절 비율은 0보다 크고 100%보다 작아야 합니다."),
        ("firstSetupDailyLoss", "0", "0보다 큰 값을 넣으세요."),
        ("firstSetupOrderInterval", "0", "1초에서 3,600초 사이로 넣으세요."),
        ("firstSetupOrderInterval", "3601", "1초에서 3,600초 사이로 넣으세요."),
    ]
    for name, value, expected in cases:
        before = text(flow, name)
        type_into(flow, name, value)
        assert error(flow, f"{name}Error") == expected
        assert not flow.next.isEnabled()
        type_into(flow, name, before)
        assert flow.next.isEnabled()
    for value in ("1", "3600"):
        type_into(flow, "firstSetupOrderInterval", value)
        assert flow.next.isEnabled()
    type_into(flow, "firstSetupStopRatio", "99.99")
    assert flow.next.isEnabled()


def test_s4_pause_stop_and_global_daily_loss_have_no_per_coin_set(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 4)
    child(flow, QCheckBox, "setupPerCoin4").click()
    assert flow.findChild(QLineEdit, "firstSetupDailyLoss") is not None
    assert flow.findChild(QLineEdit, f"firstSetupDailyLoss_{A}") is None
    assert flow.findChild(QRadioButton, f"firstSetupPauseStop_{A}_keep") is None
    assert flow.findChild(QLineEdit, f"firstSetupStopRatio_{B}") is not None
    child(flow, QRadioButton, "firstSetupPauseStop_stop").click()
    assert flow.values.pause_stop == "stop"


def test_stop_ratio_changes_the_first_buy_floor_in_s3(flow: SetupFlow) -> None:
    pick(flow, A, B, C)
    go(flow, 4)
    type_into(flow, "firstSetupStopRatio", "50")
    go(flow, 3)
    flow.values.budget = "100,000"
    flow.values.changed.emit()
    assert error(flow, "firstSetupFirstRatioError") is not None


def test_s5_defaults_and_tooltips_follow_the_unit(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 5)
    assert child(flow, QRadioButton, "firstSetupUnit_minute60").isChecked()
    assert child(flow, QRadioButton, "firstSetupCount_200").isChecked()
    assert "예시 값이고 투자 판단이 아닙니다." in flow.info.toolTip()
    before = child(flow, QRadioButton, "firstSetupCount_200").toolTip()
    assert before
    child(flow, QRadioButton, "firstSetupUnit_day").click()
    after = child(flow, QRadioButton, "firstSetupCount_200").toolTip()
    assert after != before
    for count in (100, 200, 500):
        assert child(flow, QRadioButton, f"firstSetupCount_{count}").toolTip()
    assert flow.next.isEnabled()


def test_s5_count_is_per_coin(flow: SetupFlow, monkeypatch) -> None:
    monkeypatch.setattr(setup_steps, "ask_confirm", lambda *a: True)
    pick(flow, A, B)
    go(flow, 5)
    child(flow, QCheckBox, "setupPerCoin5").click()
    child(flow, QRadioButton, f"firstSetupCount_{B}_500").click()
    assert flow.values.get(A, "candle_count") == "200"
    assert flow.values.get(B, "candle_count") == "500"
    child(flow, QCheckBox, "setupPerCoin5").click()
    assert flow.values.get(B, "candle_count") == "200"
    child(flow, QRadioButton, "firstSetupCount_100").click()
    assert {flow.values.get(m, "candle_count") for m in (A, B)} == {"100"}


# --- 칸이 잘리지 않는 규칙(3.9) ---


def all_inputs(flow: SetupFlow) -> list:
    return [
        *flow.findChildren(QLineEdit),
        *flow.findChildren(QRadioButton),
        *flow.findChildren(QCheckBox),
        *flow.findChildren(QPushButton),
    ]


@pytest.mark.parametrize("number", [2, 3, 4, 5])
def test_input_heights_do_not_shrink_below_the_minimum(flow: SetupFlow, number: int) -> None:
    flow.window().resize(1024, 720)
    pick(flow, A, B, C)
    go(flow, number)
    if number in (3, 4, 5):
        child(flow, QCheckBox, f"setupPerCoin{number}").click()
    settle()
    inputs = [w for w in all_inputs(flow) if w.isVisibleTo(flow)]
    assert inputs
    for widget in inputs:
        if isinstance(widget, QPushButton) and widget.objectName().startswith("setupCoin"):
            continue
        assert widget.minimumSizeHint().height() >= 0
        assert widget.height() >= theme.FIELD_MIN_HEIGHT, widget.objectName()


def test_error_text_pushes_the_next_field_down(flow: SetupFlow) -> None:
    pick(flow, A, B, C)
    go(flow, 2)
    settle()
    field = child(flow, QLineEdit, f"firstSetupCoinRatio_{A}")
    below = child(flow, QLineEdit, f"firstSetupCoinRatio_{B}")
    top_before = below.mapTo(flow, below.rect().topLeft()).y()
    type_into(flow, f"firstSetupCoinRatio_{A}", "0")
    settle()
    err = child(flow, QLabel, f"firstSetupCoinRatio_{A}Error")
    assert not err.isHidden()
    top_after = below.mapTo(flow, below.rect().topLeft()).y()
    assert top_after > top_before
    field_bottom = field.mapTo(flow, field.rect().bottomLeft()).y()
    err_top = err.mapTo(flow, err.rect().topLeft()).y()
    assert err_top >= field_bottom


def test_middle_scrolls_when_content_overflows(flow: SetupFlow) -> None:
    flow.window().resize(1024, 720)
    pick(flow, A, B, C)
    go(flow, 3)
    child(flow, QCheckBox, "setupPerCoin3").click()
    settle()
    bar = flow.scroll.verticalScrollBar()
    assert bar.maximum() > 0
    assert flow.back.isVisible()
    assert flow.next.isVisible()


# --- S1(3.3) ---

QUOTES = CoinQuoteListView(
    quotes=(
        CoinQuote(A, Decimal("1234"), Decimal("0.0123"), Decimal("12345000000")),
        CoinQuote(B, Decimal("50"), Decimal("-0.005"), Decimal("3000000000")),
        CoinQuote(C, Decimal("999"), Decimal("0"), Decimal("8000000000")),
    )
)


def table_of(flow: SetupFlow):
    return child(flow, QTableWidget, "setupCoinTable")


def cell(flow: SetupFlow, row: int, column: int) -> str:
    return table_of(flow).item(row, column).text()


def click_header(flow: SetupFlow, column: int) -> None:
    table_of(flow).horizontalHeader().sectionClicked.emit(column)


def test_s1_columns_default_sort_and_formats(flow: SetupFlow) -> None:
    flow.set_quotes(QUOTES)
    table = table_of(flow)
    headers = [table.horizontalHeaderItem(i).text() for i in range(5)]
    assert headers == ["고름", "한글명", "현재가", "전일대비", "거래대금 ▼"]
    assert flow.coin_step.row_markets() == (
        A,
        C,
        B,
        "KRW-DDD",
    )  # 거래대금 내림차순, 값 없는 줄은 맨 아래
    assert cell(flow, 0, 2) == "1,234"
    assert cell(flow, 0, 3) == "▲ +1.23%"
    assert cell(flow, 0, 4) == "12,345백만"
    assert cell(flow, 2, 3) == "▼ -0.50%"
    assert [cell(flow, 3, c) for c in (2, 3, 4)] == ["-", "-", "-"]
    name = child(flow, QLabel, f"setupCoinName_{A}").text()
    assert "가짜에이" in name
    assert "AAA" in name
    assert "유의·주의" in child(flow, QLabel, f"setupCoinName_{B}").text()
    assert "유의·주의" not in name
    assert flow.coin_step.sort_state() is None


def test_s1_header_sorting_cycles_and_keeps_missing_rows_last(flow: SetupFlow) -> None:
    flow.set_quotes(QUOTES)
    step = flow.coin_step
    click_header(flow, 2)
    assert step.row_markets() == (B, C, A, "KRW-DDD")
    assert table_of(flow).horizontalHeaderItem(2).text() == "현재가 ▲"
    click_header(flow, 2)
    assert step.row_markets() == (A, C, B, "KRW-DDD")
    assert table_of(flow).horizontalHeaderItem(2).text() == "현재가 ▼"
    click_header(flow, 2)
    assert step.sort_state() is None
    assert step.row_markets() == (A, C, B, "KRW-DDD")
    assert table_of(flow).horizontalHeaderItem(4).text() == "거래대금 ▼"


def test_s1_name_sort_puts_ascii_names_first_then_hangul_order() -> None:
    from coin_report_trader.ui.setup_coin_step import name_sort_key

    names = ["나나", "ABC", "가가", "9코인", "다다"]
    assert sorted(names, key=name_sort_key) == ["9코인", "ABC", "가가", "나나", "다다"]


def test_s1_sorting_keeps_the_picks_and_their_order(flow: SetupFlow) -> None:
    flow.set_quotes(QUOTES)
    pick(flow, C, A)
    click_header(flow, 1)
    assert flow.coin_step.picks() == (C, A)
    click_header(flow, 3)
    assert flow.coin_step.picks() == (C, A)


def test_s1_row_click_picks_and_unpicks_up_to_three(flow: SetupFlow) -> None:
    flow.set_quotes(QUOTES)
    table = table_of(flow)
    table.cellClicked.emit(0, 2)  # 줄 아무 곳이나(A)
    table.cellClicked.emit(1, 0)  # "고름" 칸(C)
    table.cellClicked.emit(2, 1)  # B
    assert flow.coin_step.picks() == (A, C, B)
    assert cell(flow, 0, 0) == "☑"
    table.cellClicked.emit(3, 0)  # 4개째는 고를 수 없다
    assert flow.coin_step.picks() == (A, C, B)
    table.cellClicked.emit(1, 2)  # 다시 누르면 푼다
    assert flow.coin_step.picks() == (A, B)
    assert cell(flow, 1, 0) == "☐"


def test_s1_picked_list_orders_and_moves(flow: SetupFlow) -> None:
    pick(flow, A, B, C)
    step = flow.coin_step
    assert child(flow, QLabel, f"setupPickedName_{A}").text().startswith("1. AAA")
    assert not child(flow, QPushButton, f"setupPickUp_{A}").isEnabled()
    assert not child(flow, QPushButton, f"setupPickDown_{C}").isEnabled()
    child(flow, QPushButton, f"setupPickDown_{A}").click()
    assert step.picks() == (B, A, C)
    child(flow, QPushButton, f"setupPickUp_{C}").click()
    assert step.picks() == (B, C, A)
    child(flow, QPushButton, f"setupPickRemove_{C}").click()
    assert step.picks() == (B, A)
    assert flow.values.coins == (B, A)  # 이 순서가 설정 목록의 순서다


def test_s1_search_by_name_or_symbol_and_no_match(flow: SetupFlow) -> None:
    flow.set_quotes(QUOTES)
    search = child(flow, QLineEdit, "setupCoinSearch")
    search.setText("에이")
    assert flow.coin_step.row_markets() == (A,)
    search.setText("bbb")
    assert flow.coin_step.row_markets() == (B,)
    assert child(flow, QLabel, "setupCoinsNoMatch").isHidden()
    search.setText("없는코인")
    assert flow.coin_step.row_markets() == ()
    assert child(flow, QLabel, "setupCoinsNoMatch").text() == "찾는 코인이 없습니다."
    assert not child(flow, QLabel, "setupCoinsNoMatch").isHidden()
    search.setText("")
    assert len(flow.coin_step.row_markets()) == 4


def test_s1_caution_note_appears_when_a_caution_coin_is_picked(flow: SetupFlow) -> None:
    note = child(flow, QLabel, "setupCautionNote")
    assert note.isHidden()
    pick(flow, A)
    assert note.isHidden()
    pick(flow, B)
    assert note.text() == "이 코인은 유의·주의 표시가 있어 새로 사지 않습니다."
    assert not note.isHidden()
    pick(flow, B)
    assert note.isHidden()


def test_s1_quote_failure_dims_last_values_and_says_why(flow: SetupFlow) -> None:
    flow.set_quotes(QUOTES)
    error_label = child(flow, QLabel, "setupQuoteError")
    assert error_label.isHidden()
    flow.set_quotes(CoinQuoteListView(error_name="Timeout"))
    assert error_label.text() == "시세를 읽지 못했습니다(Timeout). 코인은 그대로 고를 수 있습니다."
    assert not error_label.isHidden()
    assert cell(flow, 0, 2) == "1,234"  # 마지막 값이 남는다
    color = table_of(flow).item(0, 2).foreground().color().name()
    assert color.lower() == theme.TEXT_DISABLED.lower()
    pick(flow, A)  # 시세를 못 읽어도 코인은 고를 수 있다
    assert flow.next.isEnabled()
    flow.set_quotes(QUOTES)
    assert error_label.isHidden()


def test_s1_never_read_shows_dashes_and_the_error(flow: SetupFlow) -> None:
    flow.set_quotes(CoinQuoteListView(error_name="Timeout"))
    assert [cell(flow, 0, c) for c in (2, 3, 4)] == ["-", "-", "-"]
    assert not child(flow, QLabel, "setupQuoteError").isHidden()


def test_s1_list_modes_show_a_single_message(flow: SetupFlow) -> None:
    pages = child(flow, QStackedWidget, "setupCoinPages")
    flow.show_mode(PickerMode(PickerKind.LOADING, "코인 목록을 불러오는 중입니다."))
    assert pages.currentIndex() == 0
    assert child(flow, QLabel, "setupCoinsMessage").text() == "코인 목록을 불러오는 중입니다."
    assert child(flow, QPushButton, "setupCoinsRetry").isHidden()
    flow.show_mode(PickerMode(PickerKind.FAILED, "받지 못했습니다.", retry=True))
    assert not child(flow, QPushButton, "setupCoinsRetry").isHidden()
    flow.show_mode(PickerMode(PickerKind.READY))
    assert pages.currentIndex() == 1


def test_s1_shows_eight_rows_at_the_minimum_window(flow: SetupFlow) -> None:
    flow.window().resize(1024, 720)
    flow.set_quotes(QUOTES)
    settle()
    table = table_of(flow)
    assert theme.TABLE_ROW_HEIGHT == 44
    assert table.verticalHeader().defaultSectionSize() == theme.TABLE_ROW_HEIGHT
    assert table.minimumHeight() >= theme.TABLE_ROW_HEIGHT * 8
    assert table.viewport().height() >= theme.TABLE_ROW_HEIGHT * 8 - 1


def test_labels_and_marks_follow_the_design(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 3)
    assert child(flow, QLabel, "firstSetupFirstRatioLabel").text() == "첫 매수 비율*(%)"
    assert child(flow, QLabel, "firstSetupMrFirstRatioLabel").text() == "평균회귀 첫 매수 비율*(%)"
    names = [
        b.objectName()
        for b in flow.findChildren(QRadioButton)
        if b.objectName().startswith("firstSetupMethod_")
    ]
    assert names == ["firstSetupMethod_trend", "firstSetupMethod_mean_reversion"]
    go(flow, 5)
    assert child(flow, QLabel, "firstSetupCountLabel").text() == "봉 개수*"


# --- 검토 보완: 글, 칸 순서, 금액 글의 자리, 카드 ---


def order_of(flow: SetupFlow, names: list[str]) -> list[str]:
    """그 이름의 위젯을 화면 위에서 아래 차례로 늘어놓는다."""
    found = []
    for name in names:
        widget = flow.findChild(QWidget, name)
        assert widget is not None, name
        found.append((widget.mapTo(flow, widget.rect().topLeft()).y(), name))
    return [name for _y, name in sorted(found)]


def test_no_invented_reason_texts_but_next_is_dimmed(flow: SetupFlow) -> None:
    assert not flow.next.isEnabled()
    assert flow.reason_label.isHidden()
    pick(flow, A)
    go(flow, 4)
    flow.values.pause_stop = None
    flow.values.changed.emit()
    assert not flow.next.isEnabled()
    assert flow.reason_label.text() == ""
    flow.values.pause_stop = "keep"
    flow.values.changed.emit()
    go(flow, 5)
    flow.values.candle_unit = None
    flow.values.changed.emit()
    assert not flow.next.isEnabled()
    assert flow.reason_label.text() == ""


def test_s4_field_order_follows_the_spec(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 4)
    settle()
    names = [
        "firstSetupStopRatio",
        "firstSetupDailyLoss",
        "firstSetupOrderInterval",
        "firstSetupPauseStop_keep",
    ]
    assert order_of(flow, names) == names
    child(flow, QCheckBox, "setupPerCoin4").click()
    settle()
    per_coin = [
        f"firstSetupStopRatio_{A}",
        f"firstSetupStopRatio_{B}",
        "firstSetupDailyLoss",
        f"firstSetupOrderInterval_{A}",
        f"firstSetupOrderInterval_{B}",
        "firstSetupPauseStop_keep",
    ]
    assert order_of(flow, per_coin) == per_coin


def test_s3_amount_lines_sit_in_the_coin_group_or_below_the_single_group(
    flow: SetupFlow,
) -> None:
    pick(flow, A, B)
    go(flow, 3)
    settle()
    names = ["firstSetupTolerance", f"firstSetupCoinBuy_{A}", f"firstSetupCoinBuy_{B}"]
    assert order_of(flow, names) == names
    child(flow, QCheckBox, "setupPerCoin3").click()
    settle()
    label_a = child(flow, QLabel, f"firstSetupCoinBuy_{A}")
    panel_a = child(flow, QWidget, f"setupPanel3_{A}")
    assert panel_a.isAncestorOf(label_a)
    assert label_a.text().startswith("AAA: 첫 매수 금액")
    assert child(flow, QWidget, f"setupPanel3_{B}").isAncestorOf(
        child(flow, QLabel, f"firstSetupCoinBuy_{B}")
    )
    child(flow, QCheckBox, "setupPerCoin3").click()  # 값이 같으니 확인 없이 끈다
    assert child(flow, QLabel, f"firstSetupCoinBuy_{B}").text().startswith("BBB: 첫 매수 금액")


def test_s1_has_the_search_label_in_front_of_the_search_box(flow: SetupFlow) -> None:
    assert child(flow, QLabel, "setupCoinSearchLabel").text() == "찾기:"
    assert order_of(flow, ["setupCoinSearch", "setupCoinSearchLabel"]) is not None
    label = child(flow, QLabel, "setupCoinSearchLabel")
    box = child(flow, QLineEdit, "setupCoinSearch")
    assert label.mapTo(flow, label.rect().topLeft()).x() < box.mapTo(flow, box.rect().topLeft()).x()


@pytest.mark.parametrize(
    ("number", "title", "middle"),
    [
        (2, "예산과 투자 비율", "Budget"),
        (3, "매수 비율", "Ratio"),
        (4, "손절과 한도", "Limits"),
        (5, "봉 단위와 봉 개수", "Candle"),
    ],
)
def test_inputs_sit_in_a_titled_card_with_its_own_info(
    flow: SetupFlow, number: int, title: str, middle: str
) -> None:
    pick(flow, A)
    go(flow, number)
    card = child(flow, QFrame, f"setupCard{number}")
    assert child(flow, QLabel, f"firstSetup{middle}Title").text() == title
    info = child(flow, InfoIcon, f"firstSetup{middle}Info")
    assert card.isAncestorOf(info)
    assert info.toolTip() == flow.current.info
    assert info.toolTip()
