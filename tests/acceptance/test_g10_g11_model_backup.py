"""처음 설정 명세 6절 G10, G11: 모델 구성(S6)과 DB 백업 고르기(S7, 설정 화면).

진짜 창과 진짜 자료 스레드(`DataWorker`)를 잇고 바깥은 가짜(시세, 실행기, 디스코드, 보관소, 시계)로
둔다. 거래소와 진짜 `claude`를 부르지 않는다. 구성의 네 칸 값은 명세 3.6의 표를 글로 옮겨 쓴다(값을
`core`의 `PROFILES`에서 읽어 맞추면 그 표가 틀려도 통과하기 때문이다). 값은 모두 만든 값이다.
"""

from collections.abc import Callable, Iterator
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.g_support import (
    AAA,
    BBB,
    Opened,
    go_to,
    label_text,
    pick_coins,
    planted_rig,
    settings_rows,
    windows_builder,
)
from PySide6.QtWidgets import QCheckBox, QComboBox, QPushButton, QRadioButton, QWidget

from coin_report_trader.core import AiSlot, SaveResult, ScreenId, SettingsView
from coin_report_trader.core.texts import (
    MODEL_PROFILE_CUSTOMIZED,
    TEXT_BACKUP_DAYS_RANGE,
    backup_days_text,
)
from coin_report_trader.ui import screen_widget, select_screen

D = Decimal

# 명세 3.6의 표: 구성마다 (코인 세션, 검색 판별, 봉 판별, 최종 예측)의 (모델, 노력)
SESSION, SEARCH, CANDLE, FINAL = (AiSlot.SESSION, AiSlot.SEARCH, AiSlot.CANDLE, AiSlot.FINAL)
TABLE = {
    "balanced": {
        SESSION: ("haiku", "low"), SEARCH: ("haiku", "medium"),
        CANDLE: ("sonnet", "medium"), FINAL: ("opus", "high"),
    },
    "saver": {
        SESSION: ("haiku", "low"), SEARCH: ("haiku", "medium"),
        CANDLE: ("haiku", "high"), FINAL: ("sonnet", "high"),
    },
    "precise": {
        SESSION: ("haiku", "low"), SEARCH: ("sonnet", "medium"),
        CANDLE: ("sonnet", "high"), FINAL: ("opus", "high"),
    },
}  # fmt: skip


@pytest.fixture
def windows(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., Opened]]:
    yield from windows_builder(tmp_path)


def combo(parent: QWidget, name: str) -> QComboBox:
    found = parent.findChild(QComboBox, name)
    assert found is not None, name
    return found


def profile_button(parent: QWidget, key: str) -> QRadioButton:
    found = parent.findChild(QRadioButton, f"firstSetupAiProfile_{key}")
    assert found is not None, key
    return found


def checked_profile(parent: QWidget) -> list[str]:
    return [
        key
        for key in ("balanced", "saver", "precise", "custom")
        if profile_button(parent, key).isChecked()
    ]


def slots(parent: QWidget, prefix: str = "firstSetup") -> dict[AiSlot, tuple[str, str]]:
    return {
        slot: (
            combo(parent, f"{prefix}AiModel_{slot.value}").currentData(),
            combo(parent, f"{prefix}AiEffort_{slot.value}").currentData(),
        )
        for slot in AiSlot
    }


def choose(parent: QWidget, name: str, data: str) -> None:
    box = combo(parent, name)
    index = box.findData(data)
    assert index >= 0, (name, data)
    box.setCurrentIndex(index)


def at_s6(opened: Opened) -> Any:
    pick_coins(opened, BBB, AAA)
    go_to(opened.first, 6)
    return opened.first


# --- G10 ---------------------------------------------------------------------------------------


@pytest.mark.scenario("G10")
def test_g10_the_balanced_profile_is_picked_at_first(windows: Callable[..., Opened]) -> None:
    first = at_s6(windows())
    assert checked_profile(first) == ["balanced"]  # 균형형이 처음에 골라져 있다
    assert slots(first) == TABLE["balanced"]
    assert profile_button(first, "balanced").text() == "균형형"
    assert [profile_button(first, key).text() for key in ("saver", "precise", "custom")] == [
        "절약형",
        "정밀형",
        "사용자 지정",
    ]


@pytest.mark.scenario("G10")
@pytest.mark.parametrize("key", ["saver", "precise", "balanced"])
def test_g10_picking_a_profile_fills_the_four_slots_with_its_values(
    windows: Callable[..., Opened], key: str
) -> None:
    first = at_s6(windows())
    if key == "balanced":
        profile_button(first, "saver").click()  # 다른 구성에서 균형형으로 돌아온다
    profile_button(first, key).click()
    assert slots(first) == TABLE[key]
    assert checked_profile(first) == [key]


@pytest.mark.scenario("G10")
def test_g10_changing_a_slot_makes_it_custom_and_the_same_values_make_it_saver_again(
    windows: Callable[..., Opened],
) -> None:
    first = at_s6(windows())
    profile_button(first, "saver").click()
    assert slots(first) == TABLE["saver"]
    assert first.findChild(QWidget, "firstSetupAiCustomized").isHidden()  # type: ignore[union-attr]
    choose(first, "firstSetupAiModel_candle", "sonnet")  # 봉 판별의 모델을 sonnet으로
    assert checked_profile(first) == ["custom"]  # 사용자 지정이 된다
    assert label_text(first, "firstSetupAiCustomized") == MODEL_PROFILE_CUSTOMIZED  # 바뀔 때의 글
    assert slots(first)[CANDLE] == ("sonnet", "high")  # 바꾼 칸만 바뀌었다
    assert {s: v for s, v in slots(first).items() if s is not CANDLE} == {
        s: v for s, v in TABLE["saver"].items() if s is not CANDLE
    }
    choose(first, "firstSetupAiModel_candle", "haiku")  # haiku·high로 되돌린다
    assert slots(first) == TABLE["saver"]
    assert checked_profile(first) == ["saver"]  # 값이 같아지면 다시 절약형이다
    assert label_text(first, "firstSetupAiCustomized") is None


@pytest.mark.scenario("G10")
def test_g10_picking_custom_keeps_the_current_values(windows: Callable[..., Opened]) -> None:
    first = at_s6(windows())
    profile_button(first, "precise").click()
    profile_button(first, "custom").click()
    assert checked_profile(first) == ["custom"]
    assert slots(first) == TABLE["precise"]  # 칸은 지금 값으로 남는다


@pytest.mark.scenario("G10")
def test_g10_a_changed_effort_slot_is_custom_too_and_the_summary_and_the_save_follow(
    windows: Callable[..., Opened],
) -> None:
    opened = windows()
    first = at_s6(opened)
    profile_button(first, "saver").click()
    choose(first, "firstSetupAiEffort_final", "medium")  # 노력 칸을 바꿔도 사용자 지정이다
    assert checked_profile(first) == ["custom"]
    go_to(first, 9)
    summary = label_text(first, "setupSummaryValue_model")
    assert summary is not None
    assert summary.startswith("사용자 지정")
    first.findChild(QCheckBox, "firstSetupRead").setChecked(True)  # type: ignore[union-attr]
    opened.flow.next.click()
    opened.sync()
    rows = settings_rows(opened.rig)
    for market in (BBB, AAA):  # 구성의 이름은 저장하지 않고 네 칸의 값만 코인마다 저장한다
        assert rows[f"coin_ai_model:{market}:final"] == "sonnet"
        assert rows[f"coin_ai_effort:{market}:final"] == "medium"
        assert rows[f"coin_ai_model:{market}:candle"] == "haiku"
        assert rows[f"coin_ai_effort:{market}:candle"] == "high"
    assert not any("profile" in key for key in rows)


# --- G11 ---------------------------------------------------------------------------------------


def backup_box(parent: QWidget, prefix: str = "firstSetup") -> QComboBox:
    return combo(parent, f"{prefix}BackupDays")


def items(box: QComboBox) -> list[tuple[str, Any]]:
    return [(box.itemText(i), box.itemData(i)) for i in range(box.count())]


LIST = [("30일", 30), ("90일", 90), ("180일", 180), ("365일", 365), ("2년", 730)]


@pytest.mark.scenario("G11")
def test_g11_the_backup_combo_lists_30_90_180_365_days_and_two_years_starting_at_30(
    windows: Callable[..., Opened],
) -> None:
    opened = windows()
    pick_coins(opened, BBB, AAA)
    go_to(opened.first, 7)
    box = backup_box(opened.first)
    assert items(box) == LIST  # 30·90·180·365일·2년
    assert (box.currentText(), box.currentData()) == ("30일", 30)  # 처음 값 30일
    assert not box.isEditable()  # 직접 입력하지 않는다
    assert [backup_days_text(days) for _text, days in LIST] == [text for text, _ in LIST]


@pytest.mark.scenario("G11")
def test_g11_two_years_is_saved_as_730(windows: Callable[..., Opened]) -> None:
    opened = windows()
    pick_coins(opened, BBB, AAA)
    go_to(opened.first, 7)
    box = backup_box(opened.first)
    box.setCurrentIndex(box.findText("2년"))
    assert opened.flow.next.isEnabled()
    go_to(opened.first, 9)
    assert "DB 백업 2년" in (label_text(opened.first, "setupSummaryValue_other") or "")
    opened.first.findChild(QCheckBox, "firstSetupRead").setChecked(True)  # type: ignore[union-attr]
    opened.flow.next.click()
    opened.sync()
    assert settings_rows(opened.rig)["backup_days"] == "730"


def open_settings(windows: Callable[..., Opened], tmp_path: Path, days: str) -> Opened:
    rig = planted_rig(tmp_path / f"saved{days}", backup_days=days)
    opened = windows(rig)
    select_screen(opened.window, ScreenId.SETTINGS)
    opened.sync()
    return opened


def settings_save(opened: Opened) -> QPushButton:
    button = screen_widget(opened.window, ScreenId.SETTINGS).findChild(QPushButton, "settingsSave")
    assert button is not None
    return button


@pytest.mark.scenario("G11")
def test_g11_a_saved_100_days_is_on_top_of_the_list_and_saving_keeps_it(
    windows: Callable[..., Opened], tmp_path: Path
) -> None:
    opened = open_settings(windows, tmp_path, "100")
    settings = screen_widget(opened.window, ScreenId.SETTINGS)
    box = backup_box(settings, "settings")
    assert items(box) == [("100일", 100), *LIST]  # 목록 맨 위에 "100일"이 있고
    assert (box.currentIndex(), box.currentText(), box.currentData()) == (
        0,
        "100일",
        100,
    )  # 골라져 있다
    assert settings_save(opened).isEnabled()
    settings_save(opened).click()  # 그대로 저장한다
    opened.sync()
    assert settings_rows(opened.rig)["backup_days"] == "100"  # 값이 바뀌지 않는다
    assert opened.rig.sink.of(SettingsView)[-1].trade.backup_days == 100  # type: ignore[union-attr]


@pytest.mark.scenario("G11")
def test_g11_choosing_another_item_over_a_saved_100_days_changes_the_value(
    windows: Callable[..., Opened], tmp_path: Path
) -> None:
    opened = open_settings(windows, tmp_path, "100")
    settings = screen_widget(opened.window, ScreenId.SETTINGS)
    box = backup_box(settings, "settings")
    box.setCurrentIndex(box.findText("2년"))  # 다른 항목을 고르면 그 값이 된다
    settings_save(opened).click()
    opened.sync()
    assert settings_rows(opened.rig)["backup_days"] == "730"


@pytest.mark.scenario("G11")
def test_g11_731_days_is_shown_out_of_range_and_is_not_accepted(
    windows: Callable[..., Opened], tmp_path: Path
) -> None:
    opened = open_settings(windows, tmp_path, "731")
    settings = screen_widget(opened.window, ScreenId.SETTINGS)
    box = backup_box(settings, "settings")
    assert box.itemText(0) == "731일(범위 밖)"  # 읽을 때 오류가 아니라 맨 위에 보인다
    assert box.currentIndex() == 0
    assert label_text(settings, "settingsBackupError") == "1일에서 730일 사이로 넣으세요."
    assert label_text(settings, "settingsBackupError") == TEXT_BACKUP_DAYS_RANGE
    assert not settings_save(opened).isEnabled()  # 저장을 막는다
    # 다른 항목을 고르면 받는다
    box.setCurrentIndex(box.findText("365일"))
    assert label_text(settings, "settingsBackupError") is None
    assert settings_save(opened).isEnabled()


@pytest.mark.scenario("G11")
def test_g11_the_data_thread_refuses_to_save_731_days(
    windows: Callable[..., Opened], tmp_path: Path
) -> None:
    opened = open_settings(windows, tmp_path, "100")
    view = opened.rig.sink.of(SettingsView)[-1]
    assert view.trade is not None
    before = settings_rows(opened.rig)
    opened.rig.data.save_settings(
        view.coins, 30, first_setup=False, trade=replace(view.trade, backup_days=731)
    )
    opened.sync()
    result = opened.rig.sink.of(SaveResult)[-1]
    assert result.ok is False
    assert settings_rows(opened.rig) == before  # 아무것도 바뀌지 않았다
    assert before["backup_days"] == "100"
