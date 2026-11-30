"""4단계 공용 타입(M4 명세 3.10.1, 4절 1번). 값은 모두 만든 값이다."""

import dataclasses
import threading
from collections.abc import Callable
from datetime import UTC, datetime

from coin_report_trader.app.send_thread import _StopClock
from coin_report_trader.app.services import Services
from coin_report_trader.core import (
    STANDBY_GAP_SECONDS,
    STARTUP_ALERT_AFTER,
    STARTUP_RETRY_SECONDS,
    Clock,
    Mode,
    RoundTrigger,
    StartupStep,
    SystemClock,
    TradeStatusView,
    TrayPort,
    UiContext,
    texts,
)
from coin_report_trader.core.clock import windows_suspend_gap_seconds

NOW = datetime(2026, 1, 5, 3, tzinfo=UTC)


def test_the_round_trigger_has_missed() -> None:
    assert RoundTrigger.MISSED == "missed"
    assert [t.value for t in RoundTrigger] == ["bar_close", "missed"]


def test_the_startup_steps_and_their_status_bar_texts() -> None:
    assert [s.value for s in StartupStep] == [
        "네트워크 확인", "거래소와 맞춰 보기", "손절 점검", "놓친 회차",
    ]  # fmt: skip
    assert [texts.startup_step_text(s) for s in StartupStep] == [
        "켜는 중: 네트워크 확인",
        "켜는 중: 거래소와 맞춰 보는 중",
        "켜는 중: 손절 점검",
        "켜는 중: 놓친 회차",
    ]
    assert texts.startup_step_text(StartupStep.RECONCILE) == texts.STARTING_RECONCILE
    assert texts.startup_step_text(StartupStep.STOP_CHECK) == texts.STARTING_STOP_CHECK


def test_the_values_the_conductor_set() -> None:
    assert (STARTUP_RETRY_SECONDS, STARTUP_ALERT_AFTER, STANDBY_GAP_SECONDS) == (60, 5, 180)


def test_the_trade_status_view_gets_starting_retry_last_and_takes_a_step() -> None:
    fields = dataclasses.fields(TradeStatusView)
    assert fields[-1].name == "starting_retry"
    assert fields[-1].default is False
    assert fields[-2].name == "mode"  # 5단계가 더한 칸 뒤에 맨 뒤로 더한다
    view = TradeStatusView(False, False, None, None, False, StartupStep.NETWORK, None)
    assert (view.starting_step, view.starting_retry, view.mode) == (
        StartupStep.NETWORK, False, Mode.PAPER,
    )  # fmt: skip
    old = dataclasses.replace(view, starting_step=texts.STARTING_STOP_CHECK, starting_retry=True)
    assert (old.starting_step, old.starting_retry) == (texts.STARTING_STOP_CHECK, True)
    assert dataclasses.replace(view, starting_step=None).starting_step is None


class _Tray:
    def available(self) -> bool:
        return True

    def show_icon(self) -> None: ...

    def set_tooltip(self, text: str) -> None: ...

    def on_open(self, callback: Callable[[], None]) -> None: ...

    def on_quit(self, callback: Callable[[], None]) -> None: ...


def test_the_tray_port_is_a_protocol_of_five_methods() -> None:
    assert isinstance(_Tray(), TrayPort)

    class Missing:
        def available(self) -> bool:
            return False

    assert not isinstance(Missing(), TrayPort)
    members = sorted(
        name
        for name in vars(TrayPort)
        if not name.startswith("_") and callable(vars(TrayPort)[name])
    )
    assert members == ["available", "on_open", "on_quit", "set_tooltip", "show_icon"]


def test_the_services_and_the_ui_context_get_tray_last_and_none() -> None:
    names = [f.name for f in dataclasses.fields(Services)]
    assert names[-2:] == ["exchange_transport", "tray"]
    assert Services().tray is None
    tray = _Tray()
    assert Services(tray=tray).tray is tray
    context_names = [f.name for f in dataclasses.fields(UiContext)]
    assert context_names[-2:] == ["actions", "tray"]
    assert UiContext("0.0.1", "경로", None).tray is None
    assert UiContext("0.0.1", "경로", None, tray).tray is tray


def test_the_stages_end_with_the_four_new_ones_and_have_no_repeats() -> None:
    assert texts.STAGES[-4:] == ("네트워크 확인", "손절 점검", "놓친 회차", "예정 시각 저장")
    assert texts.STAGES[-5] == texts.STAGE_PAUSE_SAVE  # 앞은 그대로
    assert len(set(texts.STAGES)) == len(texts.STAGES)  # "거래소와 맞춰 보기"를 겹쳐 더하지 않았다
    assert StartupStep.NETWORK.value == texts.STAGE_NETWORK
    assert StartupStep.STOP_CHECK.value == texts.STAGE_STOP_CHECK
    assert StartupStep.MISSED.value == texts.STAGE_MISSED
    assert texts.STAGE_DUE_SAVE == "예정 시각 저장"


def test_the_due_save_has_an_after_text_and_every_stage_that_makes_an_a29_has_one() -> None:
    assert texts.AFTER_SAVE_FAILED[texts.STAGE_DUE_SAVE] == (
        "놓친 회차를 셀 마지막 예정 시각을 쓰지 못했습니다. 다음 예정 시각에 다시 씁니다."
    )


def test_the_a21_and_network_a24_texts() -> None:
    assert texts.CODE_STARTUP_FAILED == "A-21"
    assert texts.text_startup_failed(StartupStep.NETWORK) == (
        "켜거나 절전에서 돌아온 뒤의 점검(네트워크 확인)을 마치지 못했습니다."
        " 다시 시도하는 중입니다."
    )
    assert texts.content_startup_failed(StartupStep.NETWORK, STARTUP_ALERT_AFTER) == (
        "켜거나 절전에서 돌아온 뒤 네트워크 확인를 5번 잇달아 마치지 못했습니다."
    )
    assert texts.after_startup_failed("13:25") == "13:25에 다시 시도합니다."
    assert (
        texts.CONTENT_NETWORK_UNLISTED == "네트워크 확인에서 거래소가 목록에 없는 오류를 냈습니다."
    )
    assert texts.AFTER_NETWORK_UNLISTED == (
        "거래소가 답했으므로 네트워크는 이어진 것으로 보고 다음 단계로 갑니다."
    )


# --- `Clock.suspended_seconds`(3.6) ---------------------------------------------------------


def test_the_system_clock_has_suspended_seconds_and_is_zero_off_windows() -> None:
    clock = SystemClock()
    assert isinstance(clock, Clock)
    assert windows_suspend_gap_seconds() is None or isinstance(windows_suspend_gap_seconds(), float)
    assert clock.suspended_seconds() >= 0.0
    assert SystemClock(lambda: None).suspended_seconds() == 0.0


def test_the_system_clock_counts_the_growth_of_the_tick_gap_since_the_first_reading() -> None:
    gaps = iter([1000.0, 1000.0, 1250.5, 1250.0, 1251.0])  # 마지막 둘: 줄어도 합은 줄지 않는다
    clock = SystemClock(lambda: next(gaps))
    assert [clock.suspended_seconds() for _ in range(5)] == [0.0, 0.0, 250.5, 250.5, 251.0]


def test_the_stop_clock_gives_the_wrapped_clocks_suspended_seconds() -> None:
    from fakes.clock import FakeClock

    fake = FakeClock()
    stop = _StopClock(fake, threading.Event())
    assert isinstance(stop, Clock)
    fake.suspend(42)
    assert stop.suspended_seconds() == 42.0
    assert stop.now() == fake.now()


def test_every_clock_in_the_program_and_the_fakes_has_the_new_method() -> None:
    from fakes.clock import FakeClock

    for clock in (SystemClock(), FakeClock()):
        assert isinstance(clock, Clock)
        assert callable(clock.suspended_seconds)
