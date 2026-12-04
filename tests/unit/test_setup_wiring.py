"""처음 설정과 코인마다 설정을 앱에 잇는 일(처음 설정 명세 3.3, 3.4.3, 3.5.3, 3.7, 4절의 11번).

자료 스레드를 Qt 없이 직접 돌린다. 가짜 시세, 가짜 보관소, 가짜 시계, 가짜 실행기만 쓴다.
값은 모두 만든 값이다.
"""

from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Any

import pytest
from fakes.live_rig import AAA, BBB, LiveRig, live_rig_builder
from fakes.quote import STATS
from fakes.stage3 import stage3_trade
from fakes.trade_rig import FOUR, HOUR

from coin_report_trader.app import data_thread
from coin_report_trader.app.coin_values import (
    ai_choices_saved,
    coin_ai_choices,
    coin_candle_count,
    coin_rows_for_legacy_save,
)
from coin_report_trader.core import (
    AiChoice,
    AiSlot,
    CoinQuoteListView,
    LiveBlock,
    LiveConfirmView,
    LiveSettings,
    LiveStatusView,
    QuoteError,
    SaveResult,
    SettingsView,
    StorageError,
    TradeMethod,
    UpbitKeyView,
)
from coin_report_trader.storage import trading as trade_store
from coin_report_trader.trading.orders import min_budget
from coin_report_trader.trading.quote import MarketStat
from coin_report_trader.vault import UPBIT_ACCESS_KEY_NAME, UPBIT_SECRET_KEY_NAME

OPUS = tuple(AiChoice(slot, "opus", "max") for slot in AiSlot)


@pytest.fixture
def build(tmp_path: Path) -> Iterator[Callable[..., LiveRig]]:
    yield from live_rig_builder(tmp_path)


def started(build: Callable[..., LiveRig], **kwargs: Any) -> LiveRig:
    rig = build(**kwargs)
    rig.start()
    return rig


def listed(build: Callable[..., LiveRig]) -> LiveRig:
    rig = started(build)
    rig.worker.refresh_markets()
    rig.settle()
    return rig


def raw(rig: LiveRig, key: str) -> str | None:
    rows = rig.query("SELECT value FROM settings WHERE key = ?", key)
    return None if not rows else str(rows[0][0])


def with_rows(trade: Any, **per_coin: Any) -> Any:
    """`per_coin`의 코인마다 값 바꿈(코인 → 바꿀 필드)을 얹은 `TradeSettings`."""
    rows = dict(trade.coin_settings)
    for market, changes in per_coin.items():
        rows[market] = replace(rows[market], **changes)
    return replace(trade, coin_settings=MappingProxyType(rows))


def rows_of(rig: LiveRig) -> Any:
    trade = rig.worker._settings.trade
    assert trade is not None
    return trade


# --- refresh_coin_quotes(3.3) --------------------------------------------------------------------


def quote_stats(*codes: str) -> tuple[MarketStat, ...]:
    return tuple(
        MarketStat(code, Decimal(1000 + i), Decimal("0.0123"), Decimal(5_000_000_000 + i))
        for i, code in enumerate(codes)
    )


def test_refresh_coin_quotes_sends_the_list_with_one_request(build: Callable[..., LiveRig]) -> None:
    rig = listed(build)
    rig.quote.set_stats(*quote_stats(AAA, BBB))
    rig.worker.refresh_coin_quotes()
    rig.settle()
    (view,) = rig.sink.of(CoinQuoteListView)
    assert view.error_name is None
    assert [q.market for q in view.quotes] == [AAA, BBB]
    assert view.quotes[0].price == Decimal(1000)
    assert view.as_of == rig.clock.now()
    assert len([r for r in rig.quote.requests if r.kind == STATS]) == 1


def test_a_failed_quote_read_shows_only_the_error_name_and_makes_no_alert(
    build: Callable[..., LiveRig],
) -> None:
    rig = listed(build)
    rig.quote.set_stats(*quote_stats(AAA, BBB))
    error = QuoteError("서버 오류")
    rig.quote.script(*[error] * 3, kind=STATS)
    before = len(rig.alerts())
    rig.worker.refresh_coin_quotes()
    rig.settle()
    (view,) = rig.sink.of(CoinQuoteListView)
    assert view.quotes == ()
    assert view.error_name == error.error_name
    assert len(rig.alerts()) == before
    assert rig.worker._pause.error is False


def test_quotes_are_not_read_before_the_market_list_is_known(build: Callable[..., LiveRig]) -> None:
    rig = started(build)
    rig.quote.set_stats(*quote_stats(AAA, BBB))
    rig.worker._markets_listed = None
    rig.worker.refresh_coin_quotes()
    rig.settle()
    assert rig.sink.of(CoinQuoteListView) == []
    assert [r for r in rig.quote.requests if r.kind == STATS] == []


# --- 코인마다 봉 개수와 모델·노력(3.4.1) ---------------------------------------------------------


def test_each_coin_uses_its_own_bar_count(build: Callable[..., LiveRig]) -> None:
    rig = started(build, coins=(AAA, BBB))
    trade = with_rows(rows_of(rig), **{AAA: {"candle_count": 100}, BBB: {"candle_count": 200}})
    rig.worker.save_settings((AAA, BBB), 30, first_setup=False, trade=trade)
    rig.settle()
    assert rig.worker._chosen(AAA) == (HOUR, 100)
    assert rig.worker._chosen(BBB) == (HOUR, 200)
    assert rig.worker._chosen() == (HOUR, 100)  # 코인을 말하지 않으면 전체 하나의 값이다


def test_coin_values_read_the_coins_own_row_and_fall_back_to_the_single_value() -> None:
    trade = stage3_trade((AAA, BBB))
    rows = {
        AAA: replace(trade.coin(AAA), candle_count=200, ai={}),
        BBB: replace(trade.coin(BBB), candle_count=500, ai={c.slot: c for c in OPUS}),
    }
    view = SettingsView(
        (AAA, BBB), 30, True, candle_unit=HOUR, candle_count=100, ai_choices=FOUR,
        trade=replace(trade, coin_settings=MappingProxyType(rows)),
    )  # fmt: skip
    assert (coin_candle_count(view, AAA), coin_candle_count(view, BBB)) == (200, 500)
    assert coin_ai_choices(view, AAA) == tuple(FOUR)  # 코인의 칸이 비어 있으면 전체 하나의 칸이다
    assert coin_ai_choices(view, BBB) == OPUS
    old = replace(view, trade=None)
    assert coin_candle_count(old, AAA) == 100
    assert ai_choices_saved(old)
    assert not ai_choices_saved(replace(old, ai_choices=()))


def test_a_round_gives_each_session_the_models_of_its_own_coin(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build, coins=(AAA, BBB), rounds=0, paused=False, sold=False)
    trade = with_rows(rows_of(rig), **{BBB: {"ai": {c.slot: c for c in OPUS}}})
    rig.worker.save_settings((AAA, BBB), 30, first_setup=False, trade=trade)
    rig.settle()
    rig.round()
    choices = {r.market: tuple(r.choices) for r in rig.runner.requests}
    assert choices[BBB] == OPUS
    assert choices[AAA] != OPUS


def test_a_round_marks_each_report_with_the_method_of_its_coin(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build, coins=(AAA, BBB), rounds=0, paused=False, sold=False)
    trade = with_rows(rows_of(rig), **{BBB: {"method": TradeMethod.MEAN_REVERSION}})
    rig.worker.save_settings((AAA, BBB), 30, first_setup=False, trade=trade)
    rig.settle()
    rig.round()
    methods = dict(rig.query("SELECT market, method FROM reports"))
    assert methods == {AAA: "trend", BBB: "mean_reversion"}


# --- 켤 때 옮기기(3.4.3) -------------------------------------------------------------------------


def test_the_start_moves_the_old_settings_to_per_coin_keys_once(
    build: Callable[..., LiveRig],
) -> None:
    rig = build(coins=(AAA, BBB))
    assert raw(rig, f"coin_candle_count:{AAA}") is None
    assert raw(rig, "first_setup_level") == "3"
    rig.start()
    assert raw(rig, f"coin_candle_count:{AAA}") == "100"
    assert raw(rig, f"coin_candle_count:{BBB}") == "100"
    assert raw(rig, "first_setup_level") == "4"
    assert raw(rig, "candle_count") == "100"  # 옛 키는 남는다
    assert rig.worker._settings.first_setup_done is True  # "4"도 처음 설정을 마친 기록이다


def test_a_failed_move_is_one_a29_and_the_read_fallback_goes_on(
    build: Callable[..., LiveRig], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(conn: Any) -> bool:
        raise StorageError("설정 저장")

    monkeypatch.setattr(data_thread, "migrate_to_coin_settings", broken)
    rig = started(build)
    assert rig.codes().count("A-29") == 1
    assert raw(rig, "first_setup_level") == "3"
    settings = rig.worker._settings
    assert settings.first_setup_done is True
    assert settings.trade is not None
    assert settings.trade.coin(AAA).candle_count == 100
    assert rig.worker._pause.error is False


# --- 저장(3.8, 3.11) -----------------------------------------------------------------------------


def test_a_per_coin_save_writes_each_coin_and_leaves_the_single_keys(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build, coins=(AAA, BBB))
    current = rows_of(rig)
    trade = with_rows(current, **{AAA: {"candle_count": 500, "method": TradeMethod.MEAN_REVERSION}})
    rig.worker.save_settings((AAA, BBB), 30, first_setup=False, trade=trade)
    rig.settle()
    assert rig.sink.of(SaveResult)[-1].ok
    assert raw(rig, f"coin_candle_count:{AAA}") == "500"
    assert raw(rig, f"coin_candle_count:{BBB}") == "100"
    assert raw(rig, "candle_count") == "100"
    assert coin_candle_count(rig.worker._settings, AAA) == 500
    assert rig.sink.of(SettingsView)[-1].candle_count == 500  # 맨 앞 코인의 값을 읽어 온 것
    events = rig.query("SELECT kind, market FROM setting_events")
    assert (trade_store.SETTING_CANDLE_COUNT_CHANGED, AAA) in events
    assert (trade_store.SETTING_CANDLE_COUNT_CHANGED, BBB) not in events
    assert (trade_store.SETTING_METHOD_CHANGED, BBB) not in events


def test_a_method_change_of_one_coin_writes_one_event(build: Callable[..., LiveRig]) -> None:
    rig = started(build, coins=(AAA, BBB), method=TradeMethod.TREND)
    trade = with_rows(rows_of(rig), **{BBB: {"method": TradeMethod.MEAN_REVERSION}})
    rig.worker.save_settings((AAA, BBB), 30, first_setup=False, trade=trade)
    rig.settle()
    events = rig.query("SELECT kind, market FROM setting_events")
    assert (trade_store.SETTING_METHOD_CHANGED, BBB) in events
    assert (trade_store.SETTING_METHOD_CHANGED, AAA) not in events


def test_an_old_style_count_save_reaches_every_coin_row(build: Callable[..., LiveRig]) -> None:
    rig = started(build, coins=(AAA, BBB))
    rig.worker.save_settings((AAA, BBB), 30, first_setup=False, candle_count=500)
    rig.settle()
    assert raw(rig, f"coin_candle_count:{AAA}") == "500"
    assert raw(rig, f"coin_candle_count:{BBB}") == "500"


def test_legacy_rows_are_none_when_there_is_nothing_to_convert() -> None:
    trade = stage3_trade((AAA,))
    plain = SettingsView((AAA,), 30, True, candle_unit=HOUR, candle_count=100, trade=trade)
    assert coin_rows_for_legacy_save(plain, None, (AAA,), 200, None) is None
    rows = MappingProxyType({AAA: replace(trade.coin(AAA), candle_count=100)})
    stored = replace(plain, trade=replace(trade, coin_settings=rows))
    assert coin_rows_for_legacy_save(stored, None, (AAA,), None, None) is None  # 바꿀 것이 없다
    assert coin_rows_for_legacy_save(stored, stored.trade, (AAA,), 200, None) is None
    converted = coin_rows_for_legacy_save(stored, None, (AAA,), 200, tuple(FOUR))
    assert converted is not None
    assert converted.coin(AAA).candle_count == 200
    assert coin_ai_choices(replace(stored, trade=converted), AAA) == tuple(FOUR)


def test_a_budget_too_small_for_the_ratios_is_refused_and_not_saved(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build, coins=(AAA, BBB))
    current = rows_of(rig)
    trade = replace(
        current,
        budget=Decimal(100_000),
        coin_ratios={AAA: Decimal(90), BBB: Decimal(10)},
    )
    rig.worker.save_settings((AAA, BBB), 30, first_setup=False, trade=trade)
    rig.settle()
    result = rig.sink.of(SaveResult)[-1]
    assert result.ok is False
    assert result.field_errors is not None
    assert "add_ratio" in result.field_errors
    assert rows_of(rig).budget == current.budget  # 저장하지 않았다
    needed = min_budget((AAA, BBB), trade.coin_ratios, trade, rig.worker._min_order)
    rig.worker.save_settings((AAA, BBB), 30, first_setup=False, trade=replace(trade, budget=needed))
    rig.settle()
    assert rig.sink.of(SaveResult)[-1].ok  # 최소 예산이면 지난다


# --- 키(3.7)와 실거래 예산의 기본값(3.5.3) --------------------------------------------------------


def clear_first_setup(conn: Any) -> None:
    conn.execute("DELETE FROM settings WHERE key = 'first_setup_level'")
    conn.commit()


def test_the_key_can_be_saved_before_the_first_setup_ends_but_not_deleted(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build, key=False, seed=clear_first_setup)
    assert rig.worker._settings.first_setup_done is False
    access, secret = "KEYA" + "0" * 30, "KEYS" + "1" * 30
    rig.worker.save_upbit_key(access, secret, date(2026, 1, 2))
    rig.settle()
    assert rig.vault.values == {UPBIT_ACCESS_KEY_NAME: access, UPBIT_SECRET_KEY_NAME: secret}
    view = rig.sink.of(UpbitKeyView)[-1]
    assert (view.present, view.created, view.can_edit) == (True, date(2026, 1, 2), True)
    rig.worker.delete_upbit_key()  # 지우기는 처음 설정에 없다
    rig.settle()
    assert rig.vault.values != {}
    assert rig.sink.of(UpbitKeyView)[-1].present is True
    assert rig.sink.of(LiveStatusView) == []  # 처음 설정 전에는 실거래 상태를 보내지 않는다


def test_a_key_already_there_shows_before_the_first_setup_ends(
    build: Callable[..., LiveRig],
) -> None:
    rig = started(build, key=True, seed=clear_first_setup)
    view = rig.sink.of(UpbitKeyView)[-1]
    assert view.present is True
    assert view.can_edit is True


def test_an_empty_live_budget_is_filled_with_the_krw_on_the_confirm(
    build: Callable[..., LiveRig],
) -> None:
    live = LiveSettings(
        budget=None, coin_ratios={AAA: Decimal(100)}, daily_loss_limit=Decimal(3000)
    )
    rig = started(build, live=live)
    rig.worker.prepare_live_on()
    rig.settle()
    (view,) = rig.sink.of(LiveConfirmView)
    assert view.budget == Decimal(200_000)  # 읽은 원화(주문 가능)
    assert view.coins == ((AAA, Decimal(100), Decimal(200_000)),)


def test_a_kept_live_budget_is_not_overwritten_by_the_krw(build: Callable[..., LiveRig]) -> None:
    rig = started(build)
    rig.worker.prepare_live_on()
    rig.settle()
    (view,) = rig.sink.of(LiveConfirmView)
    assert view.budget == Decimal(100_000)


def test_the_paper_round_count_uses_each_coins_own_method(build: Callable[..., LiveRig]) -> None:
    rig = started(build, coins=(AAA, BBB), rounds=30, method=TradeMethod.TREND)
    assert rig.sink.of(LiveStatusView)[-1].counts == ((AAA, 30, 30), (BBB, 30, 30))
    trade = with_rows(rows_of(rig), **{BBB: {"method": TradeMethod.MEAN_REVERSION}})
    live = LiveSettings(
        budget=Decimal(400_000),
        coin_ratios={AAA: Decimal(50), BBB: Decimal(50)},
        daily_loss_limit=Decimal(3000),
    )
    rig.worker.save_settings((AAA, BBB), 30, first_setup=False, trade=trade, live=live)
    rig.settle()
    assert rig.sink.of(LiveStatusView)[-1].counts == ((AAA, 30, 30), (BBB, 0, 30))


def test_a_filled_budget_that_is_too_small_blocks_with_the_settings_reason(
    build: Callable[..., LiveRig],
) -> None:
    live = LiveSettings(
        budget=None, coin_ratios={AAA: Decimal(100)}, daily_loss_limit=Decimal(3000)
    )
    rig = started(build, live=live, krw=Decimal(20_000))
    rig.worker.prepare_live_on()
    rig.settle()
    assert rig.sink.of(LiveConfirmView) == []
    assert rig.sink.of(LiveStatusView)[-1].blocks[-1] == LiveBlock.NO_SETTINGS.value
    assert rig.mode() == "paper"


def test_saving_a_coins_models_checks_claude_again(build: Callable[..., LiveRig]) -> None:
    rig = started(build, coins=(AAA, BBB))
    before = rig.runner.check_calls
    trade = with_rows(rows_of(rig), **{BBB: {"ai": {c.slot: c for c in OPUS}}})
    rig.worker.save_settings((AAA, BBB), 30, first_setup=False, trade=trade)
    rig.settle()
    assert rig.runner.check_calls == before + 1
    assert coin_ai_choices(rig.worker._settings, BBB) == OPUS
