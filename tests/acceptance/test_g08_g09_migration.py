"""처음 설정 명세 6절 G8, G9: v0.4.0이 저장한 설정(전체 하나인 값)을 이 판이 코인마다 값으로 옮긴다.

v0.4.0의 저장 꼴은 손으로 심고(`g_support.plant_v040`. 값은 만든 값이다), 진짜 창과 진짜 자료
스레드(`DataWorker`)로 켠다. 거래소와 진짜 `claude`를 부르지 않는다.
"""

import sqlite3
from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.g_support import (
    AAA,
    BBB,
    V040,
    Opened,
    coin_keys,
    global_keys,
    line,
    plant_v040,
    planted_rig,
    sqlite_rows,
    windows_builder,
)
from acceptance.m2_support import restart
from acceptance.m3_d_support import (
    account,
    advance,
    answer,
    holding_seed,
    orders,
)
from PySide6.QtWidgets import QCheckBox, QRadioButton

from coin_report_trader.app import data_thread
from coin_report_trader.core import (
    AiChoice,
    AiSlot,
    Effort,
    ScreenId,
    SettingsView,
    StorageError,
    TradeMethod,
)
from coin_report_trader.storage.database import open_database
from coin_report_trader.storage.settings import (
    FIRST_SETUP_LEVEL_COIN,
    FIRST_SETUP_LEVEL_STAGE3,
    read_settings,
)
from coin_report_trader.ui import current_screen, screen_widget, select_screen

D = Decimal
OLD_AI = {
    AiSlot.SESSION: AiChoice(AiSlot.SESSION, "haiku", Effort.LOW),
    AiSlot.SEARCH: AiChoice(AiSlot.SEARCH, "haiku", Effort.MEDIUM),
    AiSlot.CANDLE: AiChoice(AiSlot.CANDLE, "sonnet", Effort.MEDIUM),
    AiSlot.FINAL: AiChoice(AiSlot.FINAL, "opus", Effort.HIGH),
}


@pytest.fixture
def windows(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., Opened]]:
    yield from windows_builder(tmp_path)


def assert_old_values(view: SettingsView) -> None:
    """고른 코인 둘의 코인마다 값이 모두 v0.4.0의 전체 하나 값과 같다."""
    assert view.coins == (AAA, BBB)
    assert view.trade is not None
    for market in (AAA, BBB):
        coin = view.trade.coin(market)
        assert coin.first_ratio == 20
        assert coin.mr_first_ratio == 25
        assert coin.add_ratio == 10
        assert coin.tolerance == 1
        assert coin.stop_ratio == 6
        assert coin.order_interval_s == 90
        assert coin.method is TradeMethod.TREND
        assert coin.mr_sell_unknown_fee is False
        assert coin.mr_tolerable_loss == 4
        assert coin.candle_count == 200
        assert dict(coin.ai) == OLD_AI
    assert (view.trade.budget, view.trade.daily_loss_limit) == (D(400_000), D(3000))


# --- G8 ---------------------------------------------------------------------------------------


@pytest.mark.scenario("G8")
def test_g8_the_first_setup_is_not_shown_again_and_the_settings_screen_has_the_old_values(
    windows: Callable[..., Opened], tmp_path: Path
) -> None:
    opened = windows(planted_rig(tmp_path / "old"))
    view = opened.rig.sink.of(SettingsView)[-1]
    assert view.first_setup_done is True
    assert (
        current_screen(opened.window) is not ScreenId.FIRST_SETUP
    )  # 처음 설정이 다시 보이지 않는다
    first = screen_widget(opened.window, ScreenId.PAPER).setup
    assert first.flow.isHidden()  # 단계 화면은 숨고 끝 글만 있다
    assert_old_values(view)
    select_screen(opened.window, ScreenId.SETTINGS)
    opened.sync()
    select_screen(opened.window, ScreenId.PAPER)
    settings = screen_widget(opened.window, ScreenId.PAPER).form  # 매매 값은 모의매매 화면이다
    for number in (3, 4, 5, 6, 7):  # "코인마다 따로 정하기"는 모든 단계에서 꺼져 있다
        box = settings.findChild(QCheckBox, f"paperSetPerCoin{number}")
        assert box is not None
        assert not box.isChecked(), number
    assert line(settings, "paperSetFirstRatio").text() == "20"
    assert line(settings, "paperSetMrFirstRatio").text() == "25"
    assert line(settings, "paperSetAddRatio").text() == "10"
    assert line(settings, "paperSetTolerance").text() == "1"
    assert line(settings, "paperSetStopRatio").text() == "6"
    assert line(settings, "paperSetOrderInterval").text() == "90"
    assert line(settings, "paperSetMrLoss").text() == "4"
    assert line(settings, "paperSetBudget").text() == "400,000"
    assert line(settings, "paperSetCoinRatio_KRW-AAA").text() == "50"
    # 옛 네 칸이 균형형과 같아 균형형이 골라진 채 열린다(값에서 구성을 정한다)
    balanced = settings.findChild(QRadioButton, "paperSetAiProfile_balanced")
    assert balanced is not None
    assert balanced.isChecked()


@pytest.mark.scenario("G8")
def test_g8_the_old_values_are_copied_to_the_coin_keys_and_the_global_keys_stay(
    windows: Callable[..., Opened], tmp_path: Path
) -> None:
    rig = planted_rig(tmp_path / "old")
    db = rig.db
    before = global_keys(db)
    assert coin_keys(db) == {}  # 심은 것에는 코인마다 키가 없다
    windows(rig)
    rows = coin_keys(db)
    for market in (AAA, BBB):
        assert D(rows[f"coin_first_ratio:{market}"]) == 20
        assert D(rows[f"coin_mr_first_ratio:{market}"]) == 25
        assert D(rows[f"coin_add_ratio:{market}"]) == 10
        assert D(rows[f"coin_tolerance:{market}"]) == 1
        assert D(rows[f"coin_stop_ratio:{market}"]) == 6
        assert D(rows[f"coin_mr_tolerable_loss:{market}"]) == 4
        assert rows[f"coin_order_interval_s:{market}"] == "90"
        assert rows[f"coin_candle_count:{market}"] == "200"
        assert rows[f"coin_trade_method:{market}"] == "trend"
        assert rows[f"coin_mr_sell_unknown_fee:{market}"] == "no"
        for slot, choice in OLD_AI.items():
            assert rows[f"coin_ai_model:{market}:{slot.value}"] == choice.model
            assert rows[f"coin_ai_effort:{market}:{slot.value}"] == choice.effort.value
    names = [  # 명세 3.4.2의 코인마다 키: 값 열 개와 AI 여덟 개
        *(f"coin_{name}" for name in (
            "first_ratio", "mr_first_ratio", "add_ratio", "tolerance", "stop_ratio",
            "mr_tolerable_loss", "order_interval_s", "candle_count", "trade_method",
            "mr_sell_unknown_fee",
        )),
        *(
            f"coin_ai_{part}:{{market}}:{slot.value}"
            for part in ("model", "effort")
            for slot in AiSlot
        ),
    ]  # fmt: skip
    expected = {
        name.format(market=market) if "{market}" in name else f"{name}:{market}"
        for market in (AAA, BBB)
        for name in names
    }
    assert set(rows) == expected  # 코인마다 열여덟 키, 둘 다 있고 그 밖의 키는 없다
    assert global_keys(db) == before  # 전체 하나 키는 그대로다(지우지도 바꾸지도 않는다)
    level = sqlite_rows(db, "SELECT value FROM settings WHERE key = 'first_setup_level'")
    assert level == [(FIRST_SETUP_LEVEL_COIN,)]  # 새 값으로 올린다(처음 설정이 다시 보이지 않는다)
    assert level != [(FIRST_SETUP_LEVEL_STAGE3,)]


@pytest.mark.scenario("G8")
def test_g8_the_same_quotes_place_the_same_buy_as_before(
    windows: Callable[..., Opened], tmp_path: Path
) -> None:
    """옮긴 값으로 한 회차가 돌아 v0.4.0과 같은 주문이 난다. 코인 예산 200,000원의 첫 매수 20%
    (40,000원)를 AI의 제안가 990원에 옛 허용 범위 1%를 넓혀 999원(990 × 1.01 = 999.9의 호가 단위
    맞춤)에 건다(제품 규칙 5.1절)."""
    rig = planted_rig(tmp_path / "old")
    windows(rig)
    for market in (AAA, BBB):
        answer(rig, market, direction="오를 것", buy_price="990")
    rig.round()
    placed = orders(rig)
    assert [(row[0], row[1], row[2], row[3], row[4]) for row in placed] == [
        (AAA, "buy", "limit", "judgment", "open"),
        (BBB, "buy", "limit", "judgment", "open"),
    ]
    for row in placed:
        assert (D(row[5]), D(row[6])) == (D(999), D("40.04004004"))  # 40,000 ÷ 999


@pytest.mark.scenario("G8")
def test_g8_the_old_stop_ratio_of_6_percent_decides_the_stop_loss(
    windows: Callable[..., Opened], tmp_path: Path
) -> None:
    """평균 매수가 980, 옛 손절 6%이면 손절선은 921.2다(기본 5%의 931이 아니다)."""
    rig = planted_rig(tmp_path / "old", seed=holding_seed(AAA, "10", "980"))
    rig.quote.set_book(AAA, D(922), D(920))
    windows(rig)
    rig.quote.set_prices({AAA: D(925)})  # 931 아래이지만 921.2 위
    advance(rig, 60)
    assert orders(rig) == []
    rig.quote.set_prices({AAA: D(921)})
    advance(rig, 60)
    ((market, side, kind, reason, state, _price, qty),) = orders(rig)
    assert (market, side, kind, reason, state, D(qty)) == (
        AAA, "sell", "market", "stop_loss", "filled", D(10)
    )  # fmt: skip
    assert account(rig).holdings[0].qty == 0


# --- G9 ---------------------------------------------------------------------------------------


def delete_coin_keys(db: Path) -> int:
    conn = sqlite3.connect(db)
    try:
        cursor = conn.execute(
            "DELETE FROM settings WHERE key LIKE 'coin\\_%' ESCAPE '\\'"
            " AND key NOT LIKE 'coin\\_ratio:%' ESCAPE '\\'"
        )
        conn.commit()
        return cursor.rowcount
    finally:
        conn.close()


@pytest.mark.scenario("G9")
def test_g9_without_coin_keys_the_old_global_values_are_read_as_they_are(
    windows: Callable[..., Opened], tmp_path: Path
) -> None:
    rig = planted_rig(tmp_path / "old")
    opened = windows(rig)  # G8: 켜서 옮긴다
    db = rig.db
    before = global_keys(db)
    opened.rig.stop()
    assert delete_coin_keys(db) == 2 * 18  # 옮긴 코인마다 키를 지운다
    assert coin_keys(db) == {}
    # 켜기 전에 읽기만 해 본다: 코인마다 키가 없으니 읽기 폴백으로 옛 값이 나온다
    conn = open_database(db)
    try:
        assert_old_values(read_settings(conn))
    finally:
        conn.close()
    assert coin_keys(db) == {}  # 읽기는 쓰지 않는다
    assert global_keys(db) == before  # 전체 하나 키는 지워지지 않았다


@pytest.mark.scenario("G9")
def test_g9_the_app_turned_on_without_coin_keys_uses_the_old_values(
    windows: Callable[..., Opened], tmp_path: Path
) -> None:
    rig = planted_rig(tmp_path / "old")
    windows(rig)
    db = rig.db
    before = global_keys(db)
    moved = coin_keys(db)
    assert len(moved) == 2 * 18
    rig.stop()
    delete_coin_keys(db)
    again = restart(rig)  # 같은 자료 폴더로 다시 켠다
    opened = windows(again)
    view = opened.rig.sink.of(SettingsView)[-1]
    assert view.first_setup_done is True
    assert current_screen(opened.window) is not ScreenId.FIRST_SETUP
    assert_old_values(view)  # 옛 값이 그대로 쓰인다
    assert global_keys(db) == before  # 전체 하나 키는 지워지지 않았다
    assert coin_keys(db) == moved  # 켤 때 옛 값으로 다시 옮겼다(개수와 값이 처음 옮긴 것과 같다)
    # 같은 시세에서 옛 값(손절 6%, 코인 예산의 20%)으로 주문이 난다
    answer(again, AAA, direction="오를 것", buy_price="990")
    answer(again, BBB, direction="오를 것", buy_price="990")
    again.round()
    assert [(row[0], D(row[5]), D(row[6])) for row in orders(again)] == [
        (AAA, D(999), D("40.04004004")),
        (BBB, D(999), D("40.04004004")),
    ]  # 옛 허용 범위 1%와 코인 예산의 20%


def _cannot_write(conn: Any) -> bool:
    raise StorageError("설정 저장")


def _does_nothing(conn: Any) -> bool:
    return False


@pytest.mark.scenario("G9")
@pytest.mark.parametrize("mover", [_cannot_write, _does_nothing], ids=["쓰지 못함", "옮기지 않음"])
def test_g9_the_app_continues_with_the_read_fallback_when_the_move_cannot_write(
    windows: Callable[..., Opened],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mover: Callable[[Any], bool],
) -> None:
    """3.4.3: 옮기기가 쓰지 못하면 읽기 폴백으로 계속한다(코인마다 키는 없는 채 옛 값이 쓰인다)."""
    rig = planted_rig(tmp_path / "old")
    windows(rig)
    db = rig.db
    before = global_keys(db)
    rig.stop()
    delete_coin_keys(db)
    monkeypatch.setattr(
        data_thread, "migrate_to_coin_settings", mover
    )  # 읽기 폴백은 가로채지 않는다
    again = restart(rig)
    opened = windows(again)
    view = opened.rig.sink.of(SettingsView)[-1]
    assert coin_keys(db) == {}  # 다시 옮기지 못했다
    assert view.first_setup_done is True
    assert current_screen(opened.window) is not ScreenId.FIRST_SETUP
    assert_old_values(view)  # 그래도 옛 값이 그대로 쓰인다
    assert global_keys(db) == before
    answer(again, AAA, direction="오를 것", buy_price="990")
    answer(again, BBB, direction="오를 것", buy_price="990")
    again.round()
    assert [(row[0], D(row[5]), D(row[6])) for row in orders(again)] == [
        (AAA, D(999), D("40.04004004")),
        (BBB, D(999), D("40.04004004")),
    ]  # 옛 허용 범위 1%와 코인 예산의 20%


@pytest.mark.scenario("G9")
def test_g9_a_planted_record_without_any_coin_key_is_read_the_same_before_the_move(
    tmp_path: Path,
) -> None:
    """심은 기록(옮기기 전)을 읽어도 옛 값이 나온다: 읽기 폴백이 옮기기의 바탕이다."""
    db = plant_v040(tmp_path / "old")
    conn = open_database(db)
    try:
        assert_old_values(read_settings(conn))
    finally:
        conn.close()
    assert coin_keys(db) == {}
    assert (
        dict(sqlite_rows(db, "SELECT key, value FROM settings"))["first_ratio"]
        == V040["first_ratio"]
    )
