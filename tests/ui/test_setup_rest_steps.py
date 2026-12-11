"""처음 설정의 S6~S9와 시작 묶음(처음 설정 명세 3.2.2, 3.6~3.10)의 시험.

단계 틀(`SetupFlow`)만 오프스크린으로 띄운다. 값은 모두 시험이 만든 값이고 키는 가짜 값이다.
시간(오늘)은 틀에 넣어 준 값이고 기다리는 시험은 없다.
"""

from datetime import date
from decimal import Decimal

import pytest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFrame,
    QLabel,
    QLineEdit,
    QPushButton,
    QRadioButton,
    QWidget,
)

from coin_report_trader.core import CandleUnit, Market, ModelProfile, PauseStopLoss, TradeMethod
from coin_report_trader.ui import setup_steps, theme
from coin_report_trader.ui.info_icon import InfoIcon
from coin_report_trader.ui.setup_flow import SetupFlow
from coin_report_trader.ui.setup_values import (
    ADD,
    FIRST,
    MR_LOSS,
    MR_SELL,
    KeyEntry,
    SetupResult,
)
from coin_report_trader.ui.state import PickerKind, PickerMode

AAA = Market("KRW-AAA", "코인에이", caution=False)
BBB = Market("KRW-BBB", "코인비", caution=False)
CCC = Market("KRW-CCC", "코인씨", caution=False)
MARKETS = (AAA, BBB, CCC)
A, B, C = "KRW-AAA", "KRW-BBB", "KRW-CCC"
TODAY = date(2026, 12, 4)
FAKE_ACCESS = "TESTACCESSKEY00000000000000000001"
FAKE_SECRET = "TESTSECRETKEY00000000000000000002"
START_REASON = "꼭 넣는 칸을 모두 채우고 '꼭 읽을 글을 읽었습니다'를 고르면 누를 수 있습니다."
BALANCED = {
    "session": ("haiku", "low"),
    "search": ("haiku", "medium"),
    "candle": ("sonnet", "medium"),
    "final": ("opus", "high"),
}
SAVER = {
    "session": ("haiku", "low"),
    "search": ("haiku", "medium"),
    "candle": ("haiku", "high"),
    "final": ("sonnet", "high"),
}


class Actions:
    def refresh_coin_quotes(self) -> None: ...

    def refresh_markets(self) -> None: ...


@pytest.fixture
def flow(qapp: QApplication):
    widget = SetupFlow(Actions(), today=lambda: TODAY)  # type: ignore[arg-type]
    widget.set_markets(MARKETS)
    widget.show_mode(PickerMode(PickerKind.READY))
    widget.show()
    yield widget
    widget.close()


def child[T](flow: SetupFlow, kind: type[T], name: str) -> T:
    found = flow.findChild(kind, name)
    assert found is not None, name
    return found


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
    for _ in range(3):
        QApplication.processEvents()


def error(flow: SetupFlow, name: str) -> str | None:
    label = child(flow, QLabel, name)
    return label.text() if not label.isHidden() else None


def combo_values(flow: SetupFlow, suffix: str = "") -> dict[str, tuple[str, str]]:
    return {
        slot: (
            child(flow, QComboBox, f"firstSetupAiModel_{slot}{suffix}").currentText(),
            child(flow, QComboBox, f"firstSetupAiEffort_{slot}{suffix}").currentText(),
        )
        for slot in BALANCED
    }


def set_combo(flow: SetupFlow, name: str, text: str) -> None:
    combo = child(flow, QComboBox, name)
    combo.setCurrentIndex(combo.findText(text))


def checked_profile(flow: SetupFlow, suffix: str = "") -> str | None:
    for key in ("balanced", "saver", "precise", "custom"):
        if child(flow, QRadioButton, f"firstSetupAiProfile{suffix}_{key}").isChecked():
            return key
    return None


# --- S6(3.6) ---


def test_s6_defaults_names_labels_and_texts(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 6)
    assert flow.progress.text() == "6/9 · Claude 모델 구성"
    assert child(flow, QWidget, "firstSetupAiProfile") is not None
    assert [
        child(flow, QRadioButton, f"firstSetupAiProfile_{k}").text()
        for k in ("balanced", "saver", "precise", "custom")
    ] == ["균형형", "절약형", "정밀형", "사용자 지정"]
    assert checked_profile(flow) == "balanced"
    assert combo_values(flow) == BALANCED
    for slot in BALANCED:
        assert (
            child(flow, QComboBox, f"firstSetupAiModel_{slot}").accessibleName().endswith("모델*")
        )
        assert (
            child(flow, QComboBox, f"firstSetupAiEffort_{slot}")
            .accessibleName()
            .endswith("노력 값*")
        )
    assert child(flow, QLabel, "firstSetupAiNote").text() == (
        "앱의 AI 사용은 이 PC 사용자의 Claude 구독 사용 한도에서 빠집니다."
    )
    tip = child(flow, InfoIcon, "firstSetupAiInfo").toolTip()
    for line in (
        "균형형: 코인 세션과 검색 판별은 가볍게, 최종 예측은 가장 무겁게 씁니다.",
        "절약형: 한도를 아끼는 구성입니다.",
        "정밀형: 판별에 더 무거운 모델을 씁니다.",
    ):
        assert line in tip
    assert child(flow, QLabel, "firstSetupAiTitle").text() == "Claude 모델 구성"
    assert not child(flow, QCheckBox, "setupPerCoin6").isHidden()
    assert flow.next.isEnabled()
    assert flow.reason_label.isHidden()


def test_s6_choosing_a_profile_fills_the_four_slots(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 6)
    child(flow, QRadioButton, "firstSetupAiProfile_saver").click()
    assert combo_values(flow) == SAVER
    child(flow, QRadioButton, "firstSetupAiProfile_precise").click()
    assert combo_values(flow)["search"] == ("sonnet", "medium")
    assert combo_values(flow)["candle"] == ("sonnet", "high")
    child(flow, QRadioButton, "firstSetupAiProfile_balanced").click()
    assert combo_values(flow) == BALANCED
    assert flow.values.profile(A) is ModelProfile.BALANCED


def test_s6_editing_a_slot_makes_it_custom_and_equal_values_pick_the_profile(
    flow: SetupFlow,
) -> None:
    pick(flow, A)
    go(flow, 6)
    customized = child(flow, QLabel, "firstSetupAiCustomized")
    assert customized.isHidden()
    set_combo(flow, "firstSetupAiModel_candle", "opus")
    assert checked_profile(flow) == "custom"
    assert customized.text() == "칸을 바꿔서 '사용자 지정'이 되었습니다."
    assert not customized.isHidden()
    assert flow.values.get(A, "ai_candle_model") == "opus"
    set_combo(flow, "firstSetupAiModel_candle", "sonnet")  # 네 칸이 균형형과 같아진다
    assert checked_profile(flow) == "balanced"
    assert customized.isHidden()


def test_s6_picking_custom_keeps_the_values(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 6)
    child(flow, QRadioButton, "firstSetupAiProfile_custom").click()
    assert checked_profile(flow) == "custom"
    assert combo_values(flow) == BALANCED
    set_combo(flow, "firstSetupAiEffort_final", "max")
    assert flow.values.get(A, "ai_final_effort") == "max"
    assert checked_profile(flow) == "custom"


def test_s6_per_coin_has_profile_and_four_slots_for_each_coin(
    flow: SetupFlow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(setup_steps, "ask_confirm", lambda *a: True)
    pick(flow, A, B)
    go(flow, 6)
    child(flow, QCheckBox, "setupPerCoin6").click()
    assert flow.findChild(QComboBox, "firstSetupAiModel_final") is None
    for market in (A, B):
        assert checked_profile(flow, f"_{market}") == "balanced"
        assert combo_values(flow, f"_{market}") == BALANCED
        assert child(flow, QLabel, f"setupPanelTitle_{market}").text() == market[4:]
    child(flow, QRadioButton, f"firstSetupAiProfile_{B}_saver").click()
    assert combo_values(flow, f"_{B}") == SAVER
    assert combo_values(flow, f"_{A}") == BALANCED
    child(flow, QCheckBox, "setupPerCoin6").click()  # 다르니 확인 창(확인) → 맨 위 코인의 값
    assert combo_values(flow) == BALANCED
    assert flow.values.profile(B) is ModelProfile.BALANCED


def test_s6_asks_before_turning_per_coin_off_with_different_values(
    flow: SetupFlow, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple] = []
    monkeypatch.setattr(setup_steps, "ask_confirm", lambda *a: asked.append(a) or False)
    pick(flow, A, B)
    go(flow, 6)
    box = child(flow, QCheckBox, "setupPerCoin6")
    box.click()
    box.click()  # 값이 같으니 묻지 않는다
    assert asked == []
    box.click()
    child(flow, QRadioButton, f"firstSetupAiProfile_{B}_precise").click()
    box.click()
    assert len(asked) == 1
    assert asked[0][1:3] == ("모든 코인에 같게 할까요?", "맨 위 코인의 값이 모든 코인에 쓰입니다.")
    assert box.isChecked()


def test_s6_opens_with_per_coin_on_when_values_differ(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 6)
    flow.values.apply_profile(B, ModelProfile.SAVER)
    go(flow, 5)
    go(flow, 6)
    assert child(flow, QCheckBox, "setupPerCoin6").isChecked()
    assert checked_profile(flow, f"_{B}") == "saver"


def test_s6_without_a_model_list_blanks_the_defaults_and_blocks_next(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 6)
    flow.values.set_models(())
    flow.current.on_enter()
    assert child(flow, QLabel, "firstSetupAiModelsMissing").text() == "모델 목록을 받지 못했습니다."
    assert not child(flow, QLabel, "firstSetupAiModelsMissing").isHidden()
    assert child(flow, QComboBox, "firstSetupAiModel_final").currentIndex() == -1
    assert not flow.next.isEnabled()


def test_s6_per_coin_box_is_hidden_for_one_coin(flow: SetupFlow) -> None:
    pick(flow, A)
    for number in (6, 7):
        go(flow, number)
        assert child(flow, QCheckBox, f"setupPerCoin{number}").isHidden()


# --- S7(3.2.3, 3.10) ---


def test_s7_defaults_and_names(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 7)
    assert flow.progress.text() == "7/9 · 그 밖의 값"
    assert child(flow, QRadioButton, "firstSetupMrSell_no").isChecked()
    assert [child(flow, QRadioButton, f"firstSetupMrSell_{v}").text() for v in ("yes", "no")] == [
        "예",
        "아니오",
    ]
    assert child(flow, QLineEdit, "firstSetupMrLoss").text() == "0"
    assert child(flow, QLabel, "firstSetupMrLossLabel").text() == "감내할 손해*(%)"
    assert child(flow, QLabel, "firstSetupMrSellLabel").text() == "'팔지'*"
    assert child(flow, QRadioButton, "firstSetupRetention30").isChecked()
    assert [child(flow, QRadioButton, f"firstSetupRetention{d}").text() for d in (7, 30, 90)] == [
        "7일",
        "30일",
        "90일",
    ]
    backup = child(flow, QComboBox, "firstSetupBackupDays")
    assert [backup.itemText(i) for i in range(backup.count())] == [
        "30일",
        "90일",
        "180일",
        "365일",
        "2년",
    ]
    assert backup.currentText() == "30일"
    assert child(flow, QLabel, "firstSetupSellTitle").text() == "'팔지'와 감내할 손해"
    assert "예시 값이고 투자 판단이 아닙니다." in flow.info.toolTip()
    assert flow.next.isEnabled()


@pytest.mark.parametrize(
    ("value", "ok"),
    [("0", True), ("99.99", True), ("100", False), ("-1", False), ("", False), ("1.234", False)],
)
def test_s7_tolerable_loss_range(flow: SetupFlow, value: str, ok: bool) -> None:
    pick(flow, A)
    go(flow, 7)
    type_into(flow, "firstSetupMrLoss", value)
    assert flow.next.isEnabled() is ok
    assert (error(flow, "firstSetupMrLossError") is None) is ok
    if value == "100":
        assert error(flow, "firstSetupMrLossError") == "0% 이상 100% 미만으로 넣으세요."


def test_s7_values_reach_the_model_per_coin_and_for_all(
    flow: SetupFlow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(setup_steps, "ask_confirm", lambda *a: True)
    pick(flow, A, B)
    go(flow, 7)
    child(flow, QRadioButton, "firstSetupMrSell_yes").click()
    type_into(flow, "firstSetupMrLoss", "3")
    assert [flow.values.get(m, "mr_sell") for m in (A, B)] == ["yes", "yes"]
    child(flow, QCheckBox, "setupPerCoin7").click()
    child(flow, QRadioButton, f"firstSetupMrSell_{B}_no").click()
    type_into(flow, f"firstSetupMrLoss_{B}", "7")
    assert flow.values.get(A, "mr_sell") == "yes"
    assert flow.values.get(B, "mr_sell") == "no"
    assert flow.values.get(B, "mr_loss") == "7"


def test_s7_retention_and_backup_are_global(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 7)
    child(flow, QCheckBox, "setupPerCoin7").click()
    assert flow.findChild(QRadioButton, "firstSetupRetention90") is not None
    assert flow.findChild(QComboBox, f"firstSetupBackupDays_{A}") is None
    child(flow, QRadioButton, "firstSetupRetention90").click()
    assert flow.values.retention_days == 90
    backup = child(flow, QComboBox, "firstSetupBackupDays")
    backup.setCurrentIndex(backup.findText("2년"))
    assert flow.values.backup_days == 730


def test_s7_backup_list_temporary_and_out_of_range_items(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 7)
    step = flow.current
    backup = child(flow, QComboBox, "firstSetupBackupDays")
    step.set_backup_days(100)
    assert backup.itemText(0) == "100일"
    assert backup.currentText() == "100일"
    assert backup.count() == 6
    assert flow.values.backup_days == 100
    assert flow.next.isEnabled()  # 그대로 두면 100일이다
    backup.setCurrentIndex(backup.findText("90일"))
    assert flow.values.backup_days == 90
    step.set_backup_days(730)
    assert backup.currentText() == "2년"
    assert backup.count() == 5
    step.set_backup_days(800)
    assert backup.currentText() == "800일(범위 밖)"
    assert not flow.next.isEnabled()
    step.set_backup_days(0)
    assert backup.currentText() == "0일(범위 밖)"
    assert not flow.next.isEnabled()
    step.set_backup_days(1)
    assert flow.next.isEnabled()


# --- S8(3.7) ---


def test_s8_fields_names_notes_and_buttons(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 8)
    assert flow.progress.text() == "8/9 · 업비트 키"
    secret = child(flow, QLineEdit, "firstSetupKeySecret")
    assert secret.echoMode() == QLineEdit.EchoMode.Password
    assert child(flow, QLineEdit, "firstSetupKeyAccess").echoMode() == QLineEdit.EchoMode.Password
    assert child(flow, QLabel, "firstSetupKeyAccessLabel").text() == "Access Key"
    assert child(flow, QLabel, "firstSetupKeySecretLabel").text() == "Secret Key"
    assert child(flow, QLabel, "firstSetupKeyCreatedLabel").text() == "키를 만든 날"
    assert child(flow, QDateEdit, "firstSetupKeyCreated").date().toString("yyyy-MM-dd") == (
        "2026-12-04"
    )
    assert child(flow, QPushButton, "firstSetupKeySet").text() == "키 넣기"
    assert child(flow, QLabel, "firstSetupKeyNoteStore").text() == (
        "키는 Windows 자격 증명 관리자에만 두고 화면, 파일, 로그, 알림에 쓰지 않습니다."
    )
    assert child(flow, QLabel, "firstSetupKeyNoteCheck").text() == (
        "키가 업비트에서 맞는 키인지는 이 단계에서 보지 않고 실거래를 켤 때 봅니다."
    )
    assert child(flow, QLabel, "firstSetupKeyTitle").text() == "업비트 키"
    assert child(flow, InfoIcon, "firstSetupKeyInfo").toolTip()
    assert not flow.skip.isHidden()
    assert flow.skip.text() == "건너뛰기"
    assert flow.next.isEnabled()
    assert child(flow, QLabel, "firstSetupKeyState").isHidden()


def test_s8_skip_goes_to_s9_without_a_key(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 8)
    skipped: list[int] = []
    flow.skipped.connect(skipped.append)
    flow.skip.click()
    assert skipped == [8]
    assert flow.current_number() == 9
    assert flow.skip.isHidden()
    assert flow.values.key_entry is None
    assert flow.summary.rows()["key"] == "넣지 않음"


def test_s8_wrong_shapes_and_future_date_show_errors_and_send_nothing(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 8)
    sent: list[tuple] = []
    flow.key_submitted.connect(lambda *a: sent.append(a))
    type_into(flow, "firstSetupKeyAccess", "짧음")
    type_into(flow, "firstSetupKeySecret", "x" * 101)
    child(flow, QDateEdit, "firstSetupKeyCreated").setDate(
        child(flow, QDateEdit, "firstSetupKeyCreated").date().addDays(1)
    )
    child(flow, QPushButton, "firstSetupKeySet").click()
    assert error(flow, "firstSetupKeyAccessError") == "키의 꼴이 맞지 않습니다."
    assert error(flow, "firstSetupKeySecretError") == "키의 꼴이 맞지 않습니다."
    assert error(flow, "firstSetupKeyCreatedError") == "만든 날이 오늘보다 뒤입니다."
    assert sent == []
    assert flow.values.key_entry is None


def test_s8_a_good_key_is_sent_once_and_never_shown_or_kept_in_fields(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 8)
    sent: list[tuple] = []
    flow.key_submitted.connect(lambda *a: sent.append(a))
    type_into(flow, "firstSetupKeyAccess", FAKE_ACCESS)
    type_into(flow, "firstSetupKeySecret", FAKE_SECRET)
    child(flow, QPushButton, "firstSetupKeySet").click()
    assert sent == [(FAKE_ACCESS, FAKE_SECRET, TODAY)]
    assert child(flow, QLineEdit, "firstSetupKeyAccess").text() == ""
    assert child(flow, QLineEdit, "firstSetupKeySecret").text() == ""
    state = child(flow, QLabel, "firstSetupKeyState")
    assert state.text() == "상태: 넣음 · 만든 날 2026-12-04 · 만료일 2027-12-04"
    assert not state.isHidden()
    assert not child(flow, QLineEdit, "firstSetupKeyAccess").isVisibleTo(flow)
    assert not child(flow, QLineEdit, "firstSetupKeySecret").isVisibleTo(flow)
    assert not child(flow, QPushButton, "firstSetupKeySet").isVisibleTo(flow)
    assert state.isVisibleTo(flow)
    assert FAKE_SECRET not in repr(flow.values.key_entry)
    assert FAKE_ACCESS not in repr(flow.values.key_entry)
    for label in flow.findChildren(QLabel):
        assert FAKE_SECRET not in label.text()
        assert FAKE_ACCESS not in label.text()


def test_s8_existing_key_shows_state_and_can_be_skipped(flow: SetupFlow) -> None:
    pick(flow, A)
    go(flow, 8)
    flow.set_key_state(True, "2026-12-04")
    assert child(flow, QLabel, "firstSetupKeyState").text() == (
        "상태: 넣음 · 만든 날 2026-12-04 · 만료일 2027-12-04"
    )
    assert not child(flow, QLineEdit, "firstSetupKeyAccess").isVisibleTo(flow)
    flow.skip.click()
    assert flow.current_number() == 9
    assert flow.summary.rows()["key"] == "넣음 · 만든 날 2026-12-04 · 만료일 2027-12-04"


# --- S9(3.8) ---


def finish(flow: SetupFlow, *coins: str) -> None:
    pick(flow, *coins)
    go(flow, 9)


def test_s9_summary_matches_the_earlier_steps(flow: SetupFlow) -> None:
    finish(flow, A, B, C)
    assert flow.progress.text() == "9/9 · 확인과 시작"
    rows = flow.summary.rows()
    assert rows == {
        "coins": "1. AAA 코인에이  2. BBB 코인비  3. CCC 코인씨",
        "budget": "1,000,000원 / 1,000,000원",
        "ratios": "AAA 33.34%, BBB 33.33%, CCC 33.33%",
        "buy": "추세추종, 첫 매수 25%, 추가 20%, 허용 범위 0.5%",
        "limits": "손절 5%, 하루 손실 한도 3,000원, 주문 간격 60초, '멈춤' 중 손절 계속",
        "candle": "60분봉, 200개",
        "model": "균형형(코인 세션 haiku·low, 검색 판별 haiku·medium, "
        "봉 판별 sonnet·medium, 최종 예측 opus·high)",
        "other": "'팔지' 아니오, 감내할 손해 0%, 알림 보관 30일, DB 백업 30일",
        "key": "넣지 않음",
    }
    for key, text in rows.items():
        assert child(flow, QLabel, f"setupSummaryValue_{key}").text() == text
    assert child(flow, QLabel, "setupSummaryName_budget").text() == "예산 / 가상 자금"
    assert child(flow, QPushButton, "setupSummaryEdit_buy").text() == "고치기"


def test_s9_follows_values_changed_in_earlier_steps(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 2)
    type_into(flow, "firstSetupBudget", "2,500,000")
    go(flow, 4)
    type_into(flow, "firstSetupDailyLoss", "5,000")
    child(flow, QRadioButton, "firstSetupPauseStop_stop").click()
    go(flow, 5)
    child(flow, QRadioButton, "firstSetupUnit_day").click()
    go(flow, 7)
    child(flow, QRadioButton, "firstSetupMrSell_yes").click()
    type_into(flow, "firstSetupMrLoss", "2.5")
    child(flow, QRadioButton, "firstSetupRetention7").click()
    backup = child(flow, QComboBox, "firstSetupBackupDays")
    backup.setCurrentIndex(backup.findText("2년"))
    go(flow, 9)
    rows = flow.summary.rows()
    assert rows["budget"] == "2,500,000원 / 1,000,000원"
    assert rows["limits"] == (
        "손절 5%, 하루 손실 한도 5,000원, 주문 간격 60초, '멈춤' 중 손절 중지"
    )
    assert rows["candle"] == "일봉, 200개"
    assert rows["other"] == "'팔지' 예, 감내할 손해 2.5%, 알림 보관 7일, DB 백업 2년"


def test_s9_per_coin_values_get_a_line_per_coin(
    flow: SetupFlow, monkeypatch: pytest.MonkeyPatch
) -> None:
    pick(flow, A, B)
    go(flow, 4)
    flow.values.set(B, "stop_ratio", "7")
    flow.values.apply_profile(B, ModelProfile.PRECISE)
    flow.values.set(B, "candle_count", "500")
    go(flow, 9)
    rows = flow.summary.rows()
    assert rows["limits"].splitlines()[:2] == [
        "AAA: 손절 5%, 주문 간격 60초",
        "BBB: 손절 7%, 주문 간격 60초",
    ]
    assert rows["limits"].splitlines()[2] == "하루 손실 한도 3,000원, '멈춤' 중 손절 계속"
    assert rows["candle"] == "AAA: 60분봉, 200개\\nBBB: 60분봉, 500개".replace("\\n", "\n")
    assert rows["model"].splitlines()[0].startswith("AAA: 균형형(")
    assert rows["model"].splitlines()[1].startswith("BBB: 정밀형(")


def test_s9_edit_buttons_go_to_that_step_and_keep_values(flow: SetupFlow) -> None:
    finish(flow, A, B)
    targets = {
        "coins": 1,
        "budget": 2,
        "ratios": 2,
        "buy": 3,
        "limits": 4,
        "candle": 5,
        "model": 6,
        "other": 7,
        "key": 8,
    }
    for key, number in targets.items():
        child(flow, QPushButton, f"setupSummaryEdit_{key}").click()
        assert flow.current_number() == number, key
        go(flow, 9)
    child(flow, QPushButton, "setupSummaryEdit_budget").click()
    type_into(flow, "firstSetupBudget", "3,000,000")
    go(flow, 9)
    assert flow.summary.rows()["budget"].startswith("3,000,000원")


def test_s9_start_needs_the_read_checkbox(flow: SetupFlow) -> None:
    finish(flow, A)
    read = child(flow, QCheckBox, "firstSetupRead")
    assert read.text() == "꼭 읽을 글을 읽었습니다"
    assert not read.isChecked()
    assert flow.next.text() == "모의매매 시작"
    assert not flow.next.isEnabled()
    assert flow.reason_label.text() == START_REASON
    read.click()
    assert flow.next.isEnabled()
    assert flow.reason_label.isHidden()
    read.click()
    assert not flow.next.isEnabled()
    tip = child(flow, InfoIcon, "firstSetupNoticesInfo").toolTip()
    assert tip.count("• ") == 8
    assert child(flow, QLabel, "firstSetupNoticesTitle").text() == "꼭 읽을 글"


def test_s9_start_sends_one_bundle_with_every_value(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 8)
    flow.values.apply_profile(None, ModelProfile.SAVER)
    type_into(flow, "firstSetupKeyAccess", FAKE_ACCESS)
    type_into(flow, "firstSetupKeySecret", FAKE_SECRET)
    child(flow, QPushButton, "firstSetupKeySet").click()
    go(flow, 9)
    got: list[SetupResult] = []
    flow.start_requested.connect(got.append)
    child(flow, QCheckBox, "firstSetupRead").click()
    flow.next.click()
    assert len(got) == 1
    result = got[0]
    assert result.coins == (A, B)
    assert result.retention_days == 30
    assert result.candle_unit is CandleUnit.MINUTE_60
    assert result.key == KeyEntry(FAKE_ACCESS, FAKE_SECRET, TODAY)
    assert result.key_present
    trade = result.trade
    assert trade.budget == Decimal(1000000)
    assert trade.paper_funds == Decimal(1000000)
    assert trade.coin_ratios == {A: Decimal("50.00"), B: Decimal("50.00")}
    assert trade.daily_loss_limit == Decimal(3000)
    assert trade.pause_stop_loss is PauseStopLoss.KEEP
    assert trade.backup_days == 30
    for market in (A, B):
        coin = trade.coin(market)
        assert coin.method is TradeMethod.TREND
        assert coin.first_ratio == Decimal(25)
        assert coin.add_ratio == Decimal(20)
        assert coin.tolerance == Decimal("0.5")
        assert coin.stop_ratio == Decimal(5)
        assert coin.order_interval_s == 60
        assert coin.mr_sell_unknown_fee is False
        assert coin.mr_tolerable_loss == Decimal(0)
        assert coin.candle_count == 200
        assert {s.value: (c.model, c.effort.value) for s, c in coin.ai.items()} == SAVER
    flow.next.click()
    assert len(got) == 1  # 결과가 오기 전에는 다시 눌러도 보내지 않는다
    flow.set_start_busy(False)  # 저장 결과가 왔다
    flow.next.click()
    assert len(got) == 2  # 누를 때마다 한 번이다. 값은 저장하지 않는다.


def test_s9_start_bundle_carries_changed_values_per_coin(flow: SetupFlow) -> None:
    pick(flow, A, B)
    go(flow, 3)
    flow.values.set(B, FIRST, "30")
    flow.values.set(B, ADD, "10")
    go(flow, 6)
    flow.values.apply_profile(B, ModelProfile.PRECISE)
    go(flow, 7)
    flow.values.set(A, MR_SELL, "yes")
    flow.values.set(A, MR_LOSS, "2.5")
    flow.values.set(B, MR_LOSS, "1")
    child(flow, QRadioButton, "firstSetupRetention90").click()
    backup = child(flow, QComboBox, "firstSetupBackupDays")
    backup.setCurrentIndex(backup.findText("90일"))
    go(flow, 9)
    got: list[SetupResult] = []
    flow.start_requested.connect(got.append)
    child(flow, QCheckBox, "firstSetupRead").click()
    flow.next.click()
    assert len(got) == 1
    result = got[0]
    assert result.retention_days == 90
    assert result.trade.backup_days == 90
    a, b = result.trade.coin(A), result.trade.coin(B)
    assert (a.first_ratio, a.add_ratio) == (Decimal(25), Decimal(20))
    assert (b.first_ratio, b.add_ratio) == (Decimal(30), Decimal(10))
    assert (a.mr_sell_unknown_fee, a.mr_tolerable_loss) == (True, Decimal("2.5"))
    assert (b.mr_sell_unknown_fee, b.mr_tolerable_loss) == (False, Decimal(1))
    assert {s.value: (c.model, c.effort.value) for s, c in a.ai.items()} == BALANCED
    assert {s.value: (c.model, c.effort.value) for s, c in b.ai.items()} != BALANCED


def test_s9_go_next_without_the_read_box_sends_nothing(flow: SetupFlow) -> None:
    finish(flow, A)
    got: list[SetupResult] = []
    flow.start_requested.connect(got.append)
    flow.go_next()
    assert got == []
    assert flow.current_number() == 9


def test_s9_go_next_with_a_blocked_earlier_step_sends_nothing(flow: SetupFlow) -> None:
    finish(flow, A)
    child(flow, QCheckBox, "firstSetupRead").click()
    got: list[SetupResult] = []
    flow.start_requested.connect(got.append)
    flow.values.budget = "99,999"
    flow.values.changed.emit()
    flow.go_next()
    assert got == []
    flow.values.budget = "1,000,000"
    flow.values.changed.emit()
    flow.go_next()
    assert len(got) == 1


def test_s9_start_is_blocked_when_an_earlier_step_is_invalid(flow: SetupFlow) -> None:
    finish(flow, A)
    child(flow, QCheckBox, "firstSetupRead").click()
    got: list[SetupResult] = []
    flow.start_requested.connect(got.append)
    flow.values.budget = "99,999"
    flow.values.changed.emit()
    assert not flow.next.isEnabled()
    flow.next.click()
    assert got == []
    assert flow.reason_label.text() == START_REASON
    flow.values.budget = "1,000,000"
    flow.values.changed.emit()
    assert flow.next.isEnabled()
    flow.next.click()
    assert len(got) == 1


def test_s9_start_without_a_key_has_no_key_in_the_bundle(flow: SetupFlow) -> None:
    finish(flow, A)
    got: list[SetupResult] = []
    flow.start_requested.connect(got.append)
    child(flow, QCheckBox, "firstSetupRead").click()
    flow.next.click()
    assert got[0].key is None
    assert not got[0].key_present


def test_back_from_s9_keeps_every_value(flow: SetupFlow) -> None:
    finish(flow, A, B)
    child(flow, QCheckBox, "firstSetupRead").click()
    for number in range(8, 0, -1):
        flow.back.click()
        assert flow.current_number() == number
    go(flow, 9)
    assert child(flow, QCheckBox, "firstSetupRead").isChecked()
    assert flow.summary.rows()["budget"] == "1,000,000원 / 1,000,000원"


# --- 3.9 ---


@pytest.mark.parametrize("number", [6, 7, 8, 9])
def test_inputs_keep_their_minimum_height(flow: SetupFlow, number: int) -> None:
    flow.window().resize(1024, 720)
    pick(flow, A, B, C)
    go(flow, number)
    if number in (6, 7):
        child(flow, QCheckBox, f"setupPerCoin{number}").click()
    settle()
    inputs = [
        w
        for kind in (QLineEdit, QComboBox, QDateEdit, QPushButton)
        for w in flow.findChildren(kind)
        if w.isVisibleTo(flow) and not w.objectName().startswith(("setupCoin", "qt_"))
    ]
    assert inputs
    for widget in inputs:
        assert widget.height() >= theme.FIELD_MIN_HEIGHT, widget.objectName()


def test_s6_per_coin_three_coins_scrolls_the_middle(flow: SetupFlow) -> None:
    flow.window().resize(1024, 720)
    pick(flow, A, B, C)
    go(flow, 6)
    child(flow, QCheckBox, "setupPerCoin6").click()
    settle()
    assert flow.scroll.verticalScrollBar().maximum() > 0
    assert flow.back.isVisible()
    assert flow.next.isVisible()


@pytest.mark.parametrize(
    ("number", "title", "middle"),
    [
        (6, "Claude 모델 구성", "Ai"),
        (7, "'팔지'와 감내할 손해", "Sell"),
        (8, "업비트 키", "Key"),
    ],
)
def test_inputs_sit_in_a_titled_card_with_info(
    flow: SetupFlow, number: int, title: str, middle: str
) -> None:
    pick(flow, A)
    go(flow, number)
    card = child(flow, QFrame, f"setupCard{number}")
    assert child(flow, QLabel, f"firstSetup{middle}Title").text() == title
    assert card.isAncestorOf(child(flow, InfoIcon, f"firstSetup{middle}Info"))
