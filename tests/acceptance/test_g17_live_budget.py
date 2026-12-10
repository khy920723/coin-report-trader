"""처음 설정 명세 6절 G17: 실거래 켜기의 예산(실거래 예산이 비었을 때, 줄일 때, 너무 클 때).

진짜 창과 진짜 자료 스레드(`DataWorker`)를 잇고 바깥은 가짜(업비트, 시세, 실행기, 보관소, 시계)로
둔다. 업비트, 진짜 `claude`, 진짜 `keyring`, 네트워크를 쓰지 않는다. 확인 창(SCR-06-9)은 보인
글만 적는 `LiveConfirmProbe`가 대신한다. 값은 모두 만든 값이다. 가짜 업비트의 원화는 200,000원이다.
"""

from collections.abc import Callable, Iterator
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from acceptance.m5_f_support import LiveConfirmProbe, LiveWindow, live_window_builder
from fakes.live_rig import AAA

from coin_report_trader.core import LiveConfirmView, LiveSettings, TradeStatusView

D = Decimal
KRW = 200_000
EMPTY_BUDGET = LiveSettings(budget=None, coin_ratios={AAA: D(100)}, daily_loss_limit=D(3000))


def with_budget(amount: int) -> LiveSettings:
    return LiveSettings(budget=D(amount), coin_ratios={AAA: D(100)}, daily_loss_limit=D(3000))


@pytest.fixture
def build(tmp_path: Path, qapp: Any) -> Iterator[Callable[..., LiveWindow]]:
    yield from live_window_builder(tmp_path, qapp)


def blocks(live: LiveWindow) -> list[str]:
    text = live.label("settingsLiveBlocks")
    return text.splitlines() if text else []


def live_rows(live: LiveWindow) -> dict[str, str]:
    return dict(live.rig.query("SELECT key, value FROM settings WHERE key LIKE 'live_%'"))


@pytest.mark.scenario("G17")
def test_g17_an_empty_budget_shows_the_read_krw_as_the_budget_in_scr_06_9(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = LiveConfirmProbe(answer=False).install(monkeypatch)
    live = build(live=EMPTY_BUDGET, krw=D(KRW))
    assert live.line("settingsLiveBudget").text() == ""  # 실거래 예산이 비어 있다
    assert live_rows(live).get("live_budget") is None
    live.click("settingsLiveOn")
    (shown,) = probe.shown
    assert shown.lines[0] == "실거래 예산 200,000원"  # 읽은 원화가 예산으로 보인다
    assert shown.view.budget == D(200_000)
    assert shown.view.krw_available == D(200_000)
    assert "읽은 원화 잔고(주문 가능) 200,000원" in shown.lines
    assert shown.view.coins == ((AAA, D(100), D(200_000)),)  # 코인 하나에 비율 100%
    assert shown.cancel_is_default  # "취소"가 기본이다
    assert live.rig.mode() == "paper"  # 취소했으니 켜지지 않았다
    assert live_rows(live).get("live_budget") is None  # 채운 값을 저장하지도 않았다
    assert live.rig.sink.of(TradeStatusView)[-1].error_paused is False


@pytest.mark.scenario("G17")
def test_g17_the_data_thread_fills_an_empty_budget_with_the_read_krw(
    build: Callable[..., LiveWindow],
) -> None:
    """위 시험과 같은 일을 자료 스레드의 `prepare_live_on`으로 곧바로 부른다(단추를 거치지 않는다).
    위 시험이 단추가 흐려서 실패하는지, 채우는 일 자체가 틀린지를 가른다."""
    live = build(live=EMPTY_BUDGET, krw=D(KRW))
    live.rig.worker.prepare_live_on()
    live.settle()
    view = live.rig.sink.of(LiveConfirmView)[
        -1
    ]  # 창은 단추를 누르지 않았으니 확인 창을 띄우지 않는다
    assert view.budget == D(200_000)
    assert view.krw_available == D(200_000)
    assert view.coins == ((AAA, D(100), D(200_000)),)
    assert live.rig.mode() == "paper"


@pytest.mark.scenario("G17")
def test_g17_the_user_can_lower_the_budget_to_150000(
    build: Callable[..., LiveWindow], monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = LiveConfirmProbe(answer=False).install(monkeypatch)
    live = build(live=EMPTY_BUDGET, krw=D(KRW))
    live.line("settingsLiveBudget").setText("150,000")  # 읽은 200,000원보다 줄인다
    live.click("settingsSave")
    assert live_rows(live)["live_budget"] == "150000"
    live.click("settingsLiveOn")
    (shown,) = probe.shown
    assert shown.lines[0] == "실거래 예산 150,000원"
    assert shown.view.budget == D(150_000)
    assert shown.view.coins == ((AAA, D(100), D(150_000)),)
    assert "읽은 원화 잔고(주문 가능) 200,000원" in shown.lines  # 읽은 잔고는 그대로 보인다
    assert live.rig.mode() == "paper"


@pytest.mark.scenario("G17")
@pytest.mark.parametrize(
    ("budget", "holdings", "total"),
    [
        (200_001, None, 200_000),  # 원화만 있을 때: 1원 많다
        (
            250_001,
            {"AAA": (D(50), D(900))},
            250_000,
        ),  # 보유 50개의 평가 50,000원을 더한 합보다 1원 많다
        (1_000_000, None, 200_000),
    ],
)
def test_g17_a_budget_above_the_krw_and_the_holdings_is_not_turned_on_and_the_reason_shows(
    build: Callable[..., LiveWindow],
    monkeypatch: pytest.MonkeyPatch,
    budget: int,
    holdings: dict[str, tuple[Decimal, Decimal]] | None,
    total: int,
) -> None:
    probe = LiveConfirmProbe(answer=True).install(monkeypatch)
    live = build(live=with_budget(budget), krw=D(KRW), holdings=holdings)
    live.click("settingsLiveOn")
    assert probe.shown == []  # SCR-06-9 없이
    assert live.rig.mode() == "paper"
    assert blocks(live)[-1] == (
        "실거래 예산이 원화 잔고와 보유 평가 금액의 합보다 큽니다"
        f"(예산 {budget:,}원, 합 {total:,}원)"
    )
    assert live.label("settingsModeState") == "지금 모드: 모의매매"
    assert live.rig.upbit_calls("POST", "/v1/orders") == []  # 주문도 없다


@pytest.mark.scenario("G17")
@pytest.mark.parametrize(
    ("budget", "holdings", "total"),
    [
        (200_000, None, 200_000),  # 합과 같은 값은 켜진다(확인 창이 뜬다)
        (250_000, {"AAA": (D(50), D(900))}, 250_000),
    ],
)
def test_g17_a_budget_equal_to_the_sum_still_shows_scr_06_9(
    build: Callable[..., LiveWindow],
    monkeypatch: pytest.MonkeyPatch,
    budget: int,
    holdings: dict[str, tuple[Decimal, Decimal]] | None,
    total: int,
) -> None:
    probe = LiveConfirmProbe(answer=False).install(monkeypatch)
    live = build(live=with_budget(budget), krw=D(KRW), holdings=holdings)
    live.click("settingsLiveOn")
    (shown,) = probe.shown
    assert shown.lines[0] == f"실거래 예산 {budget:,}원"
    assert shown.view.total == D(total)
