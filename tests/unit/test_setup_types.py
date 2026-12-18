"""처음 설정 개편의 공용 타입(처음 설정 명세 3.4, 3.5, 3.6, 3.10, 3.11, 4절의 3번).

값은 모두 만든 값이다.
"""

import dataclasses
import inspect
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from coin_report_trader.core import (
    BACKUP_DAYS_OPTIONS,
    BACKUP_DAYS_RANGE,
    BUDGET_RANGE,
    FIRST_SETUP_LEVEL_COIN_SETTINGS,
    PAPER_FUNDS_RANGE,
    PROFILES,
    QUOTE_REFRESH_SECONDS,
    AiChoice,
    AiSlot,
    CoinQuote,
    CoinQuoteListView,
    CoinQuoteSource,
    CoinTradeSettings,
    Effort,
    LoadState,
    ModelProfile,
    PauseStopLoss,
    SettingsView,
    TradeMethod,
    TradeSettings,
    UiActions,
    profile_of,
    texts,
)

D = Decimal


def coin(**overrides: object) -> CoinTradeSettings:
    values: dict[str, object] = {
        "first_ratio": D("25"),
        "mr_first_ratio": D("25"),
        "add_ratio": D("20"),
        "tolerance": D("0.5"),
        "stop_ratio": D("5"),
        "order_interval_s": 60,
        "method": TradeMethod.TREND,
        "mr_sell_unknown_fee": False,
        "mr_tolerable_loss": D("0"),
        "candle_count": 200,
        "ai": PROFILES[ModelProfile.BALANCED],
    }
    values.update(overrides)
    return CoinTradeSettings(**values)  # type: ignore[arg-type]


def trade(**overrides: object) -> TradeSettings:
    values: dict[str, object] = {
        "budget": D("1000000"),
        "coin_ratios": {"KRW-AAA": D("50"), "KRW-BBB": D("50")},
        "first_ratio": D("20"),
        "mr_first_ratio": None,
        "add_ratio": D("15"),
        "tolerance": D("1"),
        "stop_ratio": D("6"),
        "daily_loss_limit": D("3000"),
        "order_interval_s": 90,
        "method": TradeMethod.MEAN_REVERSION,
        "pause_stop_loss": PauseStopLoss.KEEP,
        "mr_sell_unknown_fee": True,
        "mr_tolerable_loss": D("2"),
        "paper_funds": D("1000000"),
        "backup_days": 30,
    }
    values.update(overrides)
    return TradeSettings(**values)  # type: ignore[arg-type]


# --- CoinTradeSettings와 나뉜 TradeSettings(3.4.1, 3.11) ----------------------------------------


def test_the_coin_trade_settings_have_the_spec_fields_in_order() -> None:
    assert [f.name for f in dataclasses.fields(CoinTradeSettings)] == [
        "first_ratio", "mr_first_ratio", "add_ratio", "tolerance", "stop_ratio",
        "order_interval_s", "method", "mr_sell_unknown_fee", "mr_tolerable_loss",
        "candle_count", "ai",
    ]  # fmt: skip
    assert dataclasses.is_dataclass(CoinTradeSettings)
    with pytest.raises(dataclasses.FrozenInstanceError):
        coin().stop_ratio = D("1")  # type: ignore[misc]


def test_each_coin_field_has_the_same_type_as_the_trade_settings_field() -> None:
    coin_types = {f.name: f.type for f in dataclasses.fields(CoinTradeSettings)}
    trade_types = {f.name: f.type for f in dataclasses.fields(TradeSettings)}
    for name, annotation in coin_types.items():
        if name in {"candle_count", "ai"}:
            continue  # 전체 하나인 값이 없던 칸이다
        assert annotation == trade_types[name], name


def test_the_trade_settings_keep_the_whole_values_and_get_the_coin_settings_last() -> None:
    names = [f.name for f in dataclasses.fields(TradeSettings)]
    assert names[-1] == "coin_settings"
    for whole in ("budget", "daily_loss_limit", "pause_stop_loss", "paper_funds", "backup_days",
                  "coin_ratios"):  # fmt: skip
        assert whole in names
    assert trade().coin_settings == {}  # 모르는 코인은 비어 있다


def test_a_coin_is_read_from_its_own_values_and_budget_is_unchanged() -> None:
    mine = coin(stop_ratio=D("8"), candle_count=500)
    settings = trade(coin_settings={"KRW-AAA": mine})
    assert settings.coin("KRW-AAA") is mine
    assert settings.coin_budget("KRW-AAA") == D("500000")
    assert settings.coin_budget("KRW-BBB") == D("500000")


def test_a_coin_without_its_own_values_reads_the_whole_one_value_as_the_fallback() -> None:
    fallback = trade().coin("KRW-BBB")
    assert fallback == CoinTradeSettings(
        first_ratio=D("20"), mr_first_ratio=None, add_ratio=D("15"), tolerance=D("1"),
        stop_ratio=D("6"), order_interval_s=90, method=TradeMethod.MEAN_REVERSION,
        mr_sell_unknown_fee=True, mr_tolerable_loss=D("2"), candle_count=None, ai={},
    )  # fmt: skip
    only_a = trade(coin_settings={"KRW-AAA": coin()})
    assert only_a.coin("KRW-BBB") == fallback  # 키가 없는 코인만 폴백이다


def test_the_live_settings_still_apply_to_the_new_trade_settings() -> None:
    from coin_report_trader.core import LiveSettings

    settings = trade(coin_settings={"KRW-AAA": coin()})
    live = LiveSettings(D("500000"), {"KRW-AAA": D("100")}, D("1000"))
    applied = live.apply(settings)
    assert applied.coin_settings == settings.coin_settings  # 코인마다 값은 그대로 따라간다
    assert applied.budget == D("500000")
    assert applied.coin_ratios == {"KRW-AAA": D("100")}
    assert applied.daily_loss_limit == D("1000")


def test_the_settings_view_gets_the_coin_settings_last_and_empty_by_default() -> None:
    names = [f.name for f in dataclasses.fields(SettingsView)]
    assert names[-4] == "coin_settings"
    assert names[-3:-1] == ["funds_editable", "funds_floor"]  # 설정 위치 명세 3.5가 뒤에 더했다
    assert names[-1] == "uninstall_block"  # 프로그램 지우기 명세 3.8이 뒤에 더했다
    assert SettingsView().coin_settings == {}
    assert SettingsView().state is LoadState.READY
    mine = {"KRW-AAA": coin()}
    assert SettingsView(coin_settings=mine).coin_settings == mine


# --- 모델 구성(3.6) ----------------------------------------------------------------------------


def _row(profile: ModelProfile) -> tuple[tuple[str, str], ...]:
    values = PROFILES[profile]
    return tuple(
        (values[slot].model, values[slot].effort.value)
        for slot in (AiSlot.SESSION, AiSlot.SEARCH, AiSlot.CANDLE, AiSlot.FINAL)
    )


def test_the_four_profiles_and_their_names() -> None:
    assert [(p.name, p.value) for p in ModelProfile] == [
        ("BALANCED", "균형형"), ("SAVER", "절약형"), ("PRECISE", "정밀형"),
        ("CUSTOM", "사용자 지정"),
    ]  # fmt: skip


def test_the_profile_table_is_the_spec_table_cell_by_cell() -> None:
    assert set(PROFILES) == {ModelProfile.BALANCED, ModelProfile.SAVER, ModelProfile.PRECISE}
    # 코인 세션, 검색 판별, 봉 판별, 최종 예측의 차례(3.6의 표)
    assert _row(ModelProfile.BALANCED) == (
        ("haiku", "low"), ("haiku", "medium"), ("sonnet", "medium"), ("opus", "high"),
    )  # fmt: skip
    assert _row(ModelProfile.SAVER) == (
        ("haiku", "low"), ("haiku", "medium"), ("haiku", "high"), ("sonnet", "high"),
    )  # fmt: skip
    assert _row(ModelProfile.PRECISE) == (
        ("haiku", "low"), ("sonnet", "medium"), ("sonnet", "high"), ("opus", "high"),
    )  # fmt: skip
    for values in PROFILES.values():
        assert set(values) == set(AiSlot)  # 네 칸이 모두 있다
        assert all(choice.slot is slot for slot, choice in values.items())


def test_profile_of_gives_the_profile_whose_four_values_all_match() -> None:
    for profile, values in PROFILES.items():
        assert profile_of(values) is profile
        assert profile_of(dict(values)) is profile


def test_profile_of_gives_custom_when_a_value_or_a_slot_differs() -> None:
    saver = dict(PROFILES[ModelProfile.SAVER])
    # 절약형에서 하나를 바꿈
    saver[AiSlot.CANDLE] = AiChoice(AiSlot.CANDLE, "sonnet", Effort.MEDIUM)
    assert profile_of(saver) is ModelProfile.CUSTOM
    saver[AiSlot.CANDLE] = AiChoice(AiSlot.CANDLE, "haiku", Effort.HIGH)  # 다시 같은 값
    assert profile_of(saver) is ModelProfile.SAVER
    only_effort = dict(PROFILES[ModelProfile.BALANCED])
    only_effort[AiSlot.FINAL] = AiChoice(AiSlot.FINAL, "opus", Effort.MAX)
    assert profile_of(only_effort) is ModelProfile.CUSTOM
    missing = dict(PROFILES[ModelProfile.BALANCED])
    del missing[AiSlot.SESSION]
    assert profile_of(missing) is ModelProfile.CUSTOM
    assert profile_of({}) is ModelProfile.CUSTOM


def test_the_default_profile_is_the_balanced_one_for_a_new_coin() -> None:
    assert profile_of(coin().ai) is ModelProfile.BALANCED


def test_the_profile_info_texts_follow_the_spec() -> None:
    assert texts.MODEL_PROFILE_INFO[ModelProfile.BALANCED] == (
        "균형형: 코인 세션과 검색 판별은 가볍게, 최종 예측은 가장 무겁게 씁니다."
    )
    assert texts.MODEL_PROFILE_INFO[ModelProfile.SAVER] == "절약형: 한도를 아끼는 구성입니다."
    assert texts.MODEL_PROFILE_INFO[ModelProfile.PRECISE] == (
        "정밀형: 판별에 더 무거운 모델을 씁니다."
    )
    assert set(texts.MODEL_PROFILE_INFO) == set(ModelProfile)
    assert "사용자 지정" in texts.MODEL_PROFILE_CUSTOMIZED


# --- 범위, 목록, 값(3.5.1, 3.10, 3.11) ---------------------------------------------------------


def test_the_ranges_options_and_values_follow_the_spec() -> None:
    assert BACKUP_DAYS_OPTIONS == (30, 90, 180, 365, 730)
    assert BACKUP_DAYS_RANGE == (1, 730)
    assert BUDGET_RANGE[0] == D("100000")
    assert BUDGET_RANGE[1] == D("100000000")
    assert PAPER_FUNDS_RANGE == BUDGET_RANGE
    assert QUOTE_REFRESH_SECONDS == 60
    assert all(BACKUP_DAYS_RANGE[0] <= n <= BACKUP_DAYS_RANGE[1] for n in BACKUP_DAYS_OPTIONS)


def test_the_new_first_setup_level_is_a_string_above_the_stage3_one() -> None:
    from coin_report_trader.storage.settings import FIRST_SETUP_LEVEL_STAGE3

    assert FIRST_SETUP_LEVEL_COIN_SETTINGS == "4"
    assert FIRST_SETUP_LEVEL_COIN_SETTINGS > FIRST_SETUP_LEVEL_STAGE3  # 3.4.4의 "이상"


# --- 코인 시세(3.3, 3.11) ----------------------------------------------------------------------


def test_the_coin_quote_and_its_list_view() -> None:
    assert [f.name for f in dataclasses.fields(CoinQuote)] == [
        "market", "price", "change_rate", "trade_value",
    ]  # fmt: skip
    quote = CoinQuote("KRW-AAA", D("1000"), D("-0.0123"), D("12345000000"))
    assert CoinQuote("KRW-BBB", None, None, None).price is None  # 값이 없는 줄
    view = CoinQuoteListView((quote,), datetime(2026, 12, 1, tzinfo=UTC))
    assert (view.quotes, view.error_name) == ((quote,), None)
    failed = CoinQuoteListView(error_name="네트워크 끊김")
    assert (failed.quotes, failed.as_of, failed.error_name) == ((), None, "네트워크 끊김")
    with pytest.raises(dataclasses.FrozenInstanceError):
        view.error_name = "x"  # type: ignore[misc]


def test_the_quote_source_boundary_is_matched_by_shape() -> None:
    class Good:
        def get_coin_quotes(self, markets: tuple[str, ...]) -> tuple[CoinQuote, ...]:
            return tuple(CoinQuote(m, None, None, None) for m in markets)

    class Other:
        def get_candles(self) -> None: ...

    assert isinstance(Good(), CoinQuoteSource)
    assert not isinstance(Other(), CoinQuoteSource)
    assert Good().get_coin_quotes(("KRW-AAA",))[0].market == "KRW-AAA"


# --- UiActions(3.11, 4절의 3번이 정한 서명) -----------------------------------------------------


def test_ui_actions_gets_the_refresh_and_keeps_the_save_settings_signature() -> None:
    assert "refresh_coin_quotes" in dir(UiActions)
    assert list(inspect.signature(UiActions.refresh_coin_quotes).parameters) == ["self"]
    save = inspect.signature(UiActions.save_settings).parameters
    # 서명은 그대로다. 코인마다 값은 `trade.coin_settings`로 넘긴다(3번이 정한 것)
    assert list(save) == [
        "self", "coins", "retention_days", "first_setup", "candle_unit", "candle_count",
        "ai_choices", "autostart", "trade", "accept_below_stop", "live",
    ]  # fmt: skip
    assert "coin_settings" not in save


def test_the_per_coin_values_travel_in_the_trade_settings_argument() -> None:
    sent: list[TradeSettings] = []

    class Spy:
        def save_settings(self, coins, retention_days, *, first_setup, trade=None, **_):
            sent.append(trade)

    mine = trade(coin_settings={"KRW-AAA": coin(candle_count=500), "KRW-BBB": coin()})
    Spy().save_settings(("KRW-AAA", "KRW-BBB"), 30, first_setup=True, trade=mine)
    assert sent[0].coin("KRW-AAA").candle_count == 500
    assert sent[0].coin("KRW-BBB").ai == PROFILES[ModelProfile.BALANCED]


# --- 글(3.2, 3.5, 3.6, 3.10) -------------------------------------------------------------------


def test_the_setup_texts_follow_the_spec() -> None:
    assert texts.SETUP_PER_COIN_LABEL == "코인마다 따로 정하기"
    assert texts.SETUP_SAME_FOR_ALL_TITLE == "모든 코인에 같게 할까요?"
    assert texts.SETUP_SAME_FOR_ALL_BODY == "맨 위 코인의 값이 모든 코인에 쓰입니다."
    assert texts.SETUP_EXAMPLE_NOTICE == "예시 값이고 투자 판단이 아닙니다."
    assert texts.SETUP_COINS_INFO == (
        "코인은 1개에서 3개까지 고릅니다. 표를 누르면 고르고 다시 누르면 풉니다. 현재가, 전일대비,"
        " 거래대금은 거래소 공개 시세에서 읽은 값입니다."
    )
    assert texts.SETUP_BUDGET_INFO == (
        "예산은 고른 코인 전체의 매수 상한이고, 코인 예산은 예산 × 투자 비율입니다."
        " 모의매매 가상 자금은 모의매매의 가상 원화이고 시작한 뒤에는 고칠 수 없습니다."
        " 값은 예시 값이고 투자 판단이 아닙니다."
    )
    assert texts.TEXT_BUDGET_RANGE == "100,000원에서 100,000,000원 사이로 넣으세요."
    assert texts.TEXT_BACKUP_DAYS_RANGE == "1일에서 730일 사이로 넣으세요."


def test_the_min_budget_texts_round_up_and_put_commas() -> None:
    assert texts.text_min_budget_hint(D("82509")) == (
        "이 값으로 시작하려면 예산이 82,509원 이상이어야 합니다."
    )
    assert texts.text_min_budget_error(D("275000")) == (
        "지금 고른 코인과 비율로는 예산이 275,000원 이상이어야 합니다."
    )
    assert "82,510원" in texts.text_min_budget_error(D("82509.01"))  # 원 아래는 올린다
    assert "1,000,000원" in texts.text_min_budget_hint(D("1000000"))


def test_the_backup_days_texts() -> None:
    assert [texts.backup_days_text(n) for n in BACKUP_DAYS_OPTIONS] == [
        "30일", "90일", "180일", "365일", "2년",
    ]  # fmt: skip
    assert texts.backup_days_text(100) == "100일"  # 목록에 없는 저장된 값의 임시 항목
    assert texts.backup_days_out_of_range_text(731) == "731일(범위 밖)"


def test_the_stored_mapping_types_are_read_only_views_not_shared_defaults() -> None:
    first, second = SettingsView(), SettingsView()
    assert isinstance(first.coin_settings, Mapping)
    with pytest.raises(TypeError):
        first.coin_settings["KRW-AAA"] = coin()  # type: ignore[index]
    assert second.coin_settings == {}
    with pytest.raises(TypeError):
        trade().coin_settings["KRW-AAA"] = coin()  # type: ignore[index]
