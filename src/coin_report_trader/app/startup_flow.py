"""4단계 잇기: 켠 직후와 절전에서 돌아온 직후의 차례, 놓친 회차, 마지막 예정 시각(M4 명세 3.4~3.6).

자료 스레드(`DataWorker`)가 상속한다. 이 모듈의 메서드는 모두 자료 스레드에서만 부른다.

- 차례: 네트워크 확인 → 거래소와 맞춰 보기(대조) → 손절 점검 → 놓친 회차. 처음 설정을 마치고
  오류 멈춤이 아닐 때만 한다. 1과 2가 실패하면 `STARTUP_RETRY_SECONDS` 뒤에 그 단계부터 다시 하고,
  같은 단계가 `STARTUP_ALERT_AFTER`번 잇달아 실패하면 A-21을 한 번 만든다(차례가 끝날 때까지).
- 마지막 예정 시각: (라)의 때가 올 때마다 설정 키 `round_last_due_utc`에 쓴다. 차례가 도는 동안
  온 (라)는 쓰지 않는다(4가 놓친 회차로 거둔다).
- 절전에서 돌아옴: 깰 때마다 `Clock.suspended_seconds()`가 `STANDBY_GAP_SECONDS`를 넘게 늘었는지
  본다. 늘었으면 도는 회차를 끊긴 회차로 두고, 세션을 끝내고, 봉을 받고, 다음 (라)를 다시 세고,
  차례를 한다(앞 준비는 켤 때만 한다).
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from coin_report_trader.core import (
    CANDLE_UNIT_LENGTHS,
    STANDBY_GAP_SECONDS,
    STARTUP_ALERT_AFTER,
    STARTUP_RETRY_SECONDS,
    CandleUnit,
    Mode,
    QuoteError,
    RoundTrigger,
    StartupStep,
    StorageError,
)
from coin_report_trader.core.texts import (
    ERROR_NETWORK,
    STAGE_DUE_SAVE,
    STAGE_NETWORK,
    STAGE_RECONCILE,
    kst_when_text,
)
from coin_report_trader.storage import reports as report_store
from coin_report_trader.storage.backups import backup_day
from coin_report_trader.storage.settings import read_round_last_due, write_round_last_due
from coin_report_trader.trading.orders import error_branch
from coin_report_trader.trading.upbit.errors import ErrorBranch

from . import alert_rules

log = logging.getLogger(__name__)

_MODULE: Final = __name__.removeprefix("coin_report_trader.")
FETCH_MARGIN: Final = timedelta(seconds=10)
"""2의 1의 (라): 봉이 끝난 때에서 이만큼 뒤에 받는다(3.5.3)."""
MAX_ROUNDS_PER_DAY: Final = 48
"""하루(한국 09:00 경계)에 놓친 회차를 돌릴 수 있는 회차 수의 한계(M4 명세 3.5, REQ-TRADE-024)."""
_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)


@dataclass
class _Sequence:
    """도는 차례의 상태(3.4)."""

    resume: bool
    """절전에서 돌아온 차례다(앞 준비가 없다)."""
    step: StartupStep = StartupStep.NETWORK
    fails: dict[StartupStep, int] = field(default_factory=dict)
    """단계마다 잇달아 실패한 수."""
    alerted: bool = False
    """A-21을 이 차례에서 이미 만들었다."""
    stop_checked: bool = False
    """대조가 실패해 손절 점검을 먼저 한 번 했다(3.4의 예외)."""
    last_error: str = ""
    """마지막 실패의 오류 이름."""


def latest_close(now: datetime, unit: CandleUnit) -> datetime:
    """`now` 앞이나 같은 때의 가장 늦은 봉 마감 시각(UTC 1970-01-01 00:00부터 센 경계)."""
    length = CANDLE_UNIT_LENGTHS[unit]
    return _EPOCH + length * ((now - _EPOCH) // length)


class StartupMixin:
    """켜는 차례, 놓친 회차, 마지막 예정 시각, 절전에서 돌아옴. `DataWorker`의 일부다."""

    _conn: Any
    _clock: Any
    _client: Any
    _settings: Any
    _stop: Any
    _pause: Any
    _rules: Any
    _stage_now: str
    _trade_ready: bool
    _next_due: Any
    _next_round_mono: Any
    _stop_check_mono: Any
    _starting_step: Any
    _starting_retry: bool
    _active_round: Any
    _pending: Any
    _emit_alert: Callable[..., bool]
    _emit_save_failed: Callable[..., None]
    _trade_active: Callable[[], bool]
    _set_block: Callable[..., None]
    _is_blocked: Callable[[], bool]
    _chosen: Callable[..., Any]
    _fetch_round: Callable[..., None]
    _schedule_next: Callable[[], Any]
    _minute_check: Callable[[], None]
    _reconcile: Callable[[], bool]
    _set_starting: Callable[..., None]
    _post_pause_views: Callable[[], None]
    _post_trade_views: Callable[[], None]
    _post_trade_status: Callable[[], None]
    _post_round_now: Callable[[], None]
    _post_report_list: Callable[..., None]
    _round_finished: Callable[[], None]
    stop_ai: Callable[[], None]
    _last_failure_name: str
    _guard: Callable[..., None]

    def _init_startup(self) -> None:
        self._seq: _Sequence | None = None
        self._seq_due_mono: float | None = None
        """실패한 단계를 다시 할 때(단조 시각)."""
        self._suspended_seen: float = 0.0
        """지난번에 읽은 `Clock.suspended_seconds()`."""
        self._round_trigger = RoundTrigger.BAR_CLOSE
        """지금 시작하는 회차의 계기(놓친 회차의 받기가 도는 동안만 `MISSED`)."""
        self._last_failure_name = ""
        """대조(소급 판정)가 마지막으로 실패한 까닭의 오류 이름(A-21)."""

    # --- 묻기 ---------------------------------------------------------------------------------

    def _sequence_running(self) -> bool:
        return self._seq is not None

    def _sequence_blocks_minute(self) -> bool:
        """네트워크 확인이 끝나기 전에는 1분 점검을 하지 않는다(3.4의 막는 것)."""
        seq = self._seq
        return seq is not None and seq.step is StartupStep.NETWORK

    def _sequence_due(self, now_mono: float) -> bool:
        due = self._seq_due_mono
        return self._seq is not None and due is not None and now_mono >= due

    # --- 차례(3.4) ----------------------------------------------------------------------------

    def _begin_sequence(self, *, resume: bool = False) -> None:
        """차례를 처음부터 한다. 처음 설정을 마치지 않았거나 오류 멈춤이면 하지 않는다(오류 멈춤은
        사용자가 풀 때 대조부터 한다. M3 명세 3.10.2)."""
        if not self._trade_active() or self._pause.error or self._conn is None:
            return
        self._seq = _Sequence(resume)
        self._seq_due_mono = None
        self._trade_ready = False
        self._schedule_next()
        self._run_sequence()

    def _sequence_tick(self) -> None:
        """실패한 단계를 다시 할 때가 왔다."""
        seq = self._seq
        if seq is None:
            self._seq_due_mono = None
            return
        if self._pause.error or self._conn is None:
            self._end_sequence(error=True)
            return
        self._run_sequence()

    def _run_sequence(self) -> None:
        seq = self._seq
        if seq is None:
            return
        self._seq_due_mono = None
        try:
            self._advance(seq)
        except BaseException:
            if self._seq is seq:
                self._end_sequence(error=True)
            raise

    def _advance(self, seq: _Sequence) -> None:
        while self._seq is seq:
            if self._stop.is_set():
                return
            if self._pause.error or self._conn is None:
                self._end_sequence(error=True)  # 차례 중의 오류 멈춤: 그 차례는 끝난 것이다
                return
            step = seq.step
            self._set_starting(step, retry=seq.fails.get(step, 0) > 0)
            if step is StartupStep.NETWORK:
                ok = self._step_network(seq)
            elif step is StartupStep.RECONCILE:
                ok = self._step_reconcile(seq)
            elif step is StartupStep.STOP_CHECK:
                self._minute_check()
                ok = True
            else:
                self._step_missed()
                ok = True
            if self._seq is not seq:
                return
            if self._pause.error:
                self._end_sequence(error=True)
                return
            if not ok:
                self._step_failed(seq, step)
                return
            seq.fails.pop(step, None)
            if step is StartupStep.MISSED:
                self._end_sequence(error=False)
                return
            seq.step = _NEXT[step]

    def _end_sequence(self, *, error: bool) -> None:
        """차례가 끝났다(켜는 중 칸이 사라진다). 오류 멈춤으로 끝났으면 (라)를 다시 세지 않는다."""
        self._seq = None
        self._seq_due_mono = None
        self._starting_step = None
        self._starting_retry = False
        if error:
            self._post_trade_status()
            return
        self._schedule_next()
        self._post_pause_views()
        self._post_trade_views()

    def _step_failed(self, seq: _Sequence, step: StartupStep) -> None:
        count = seq.fails.get(step, 0) + 1
        seq.fails[step] = count
        now = self._clock.now()
        due = now + timedelta(seconds=STARTUP_RETRY_SECONDS)
        self._seq_due_mono = self._clock.monotonic() + STARTUP_RETRY_SECONDS
        if count >= STARTUP_ALERT_AFTER and not seq.alerted:
            seq.alerted = True
            spec = alert_rules.startup_failed(
                step, seq.last_error or ERROR_NETWORK, count, kst_when_text(due, now)
            )
            self._emit_alert(spec, True, module=_MODULE)
        if step is StartupStep.RECONCILE and not seq.stop_checked:
            seq.stop_checked = True  # 손절 점검은 대조가 실패해도 한다(3.4, 7절의 5)
            self._set_starting(StartupStep.STOP_CHECK, retry=True)
            self._minute_check()
        if self._seq is seq and not self._pause.error:
            self._set_starting(step, retry=True)

    def _step_network(self, seq: _Sequence) -> bool:
        """1. 고른 코인의 현재가를 설정 목록의 차례로 읽는다. 하나를 읽으면 나머지는 읽지 않는다."""
        settings = self._settings
        coins = () if settings is None else tuple(settings.coins)
        if not coins or self._client is None:
            return True
        self._stage_now = STAGE_NETWORK
        transient = False
        for market in coins:
            if self._stop.is_set():
                return False
            try:
                self._client.read_price(market)
            except QuoteError as exc:
                name = str(exc.error_name)
                branch = error_branch(name)
                if branch is ErrorBranch.BLOCKING:
                    self._set_block(exc.retry_after)  # 오류 멈춤과 A-23(단계는 "네트워크 확인")
                    return False
                if branch is ErrorBranch.UNLISTED:  # 거래소가 답했으므로 네트워크는 이어져 있다
                    wanted = self._rules.want_a24(market, name, self._clock.monotonic())
                    self._emit_alert(
                        alert_rules.network_unlisted(market, name), wanted, exc=exc, module=_MODULE
                    )
                    continue
                transient = True
                seq.last_error = name
                continue
            return True
        return not transient

    def _step_reconcile(self, seq: _Sequence) -> bool:
        """2. 걸린 주문의 소급 판정. 실거래의 대조가 실패하면 다음 1분 점검에서 다시 하고(M5 명세
        3.6.5) 차례는 막지 않는다."""
        self._last_failure_name = ""
        ok = bool(self._reconcile())
        if ok or self._mode_is_live():
            return True
        seq.last_error = self._last_failure_name or ERROR_NETWORK
        return False

    def _mode_is_live(self) -> bool:
        return bool(getattr(self, "_mode", Mode.PAPER) is Mode.LIVE)

    # --- 놓친 회차(3.5) -------------------------------------------------------------------------

    def _step_missed(self) -> None:
        """4. `round_last_due_utc` 뒤에 끝난 봉이 있으면 한 번 돈다. 실패가 없다."""
        settings = self._settings
        chosen = self._chosen()
        if self._conn is None or settings is None or chosen is None or not settings.coins:
            return
        last = read_round_last_due(self._conn)
        if last is None:
            return
        close = latest_close(self._clock.now() - FETCH_MARGIN, chosen[0])
        if close <= last:
            return
        if self._missed_blocked():
            self._write_last_due(close)
            return
        self._round_trigger = RoundTrigger.MISSED
        try:
            self._fetch_round(close)
        finally:
            self._round_trigger = RoundTrigger.BAR_CLOSE
        self._write_last_due(close)

    def _missed_blocked(self) -> bool:
        """놓친 회차를 돌리지 않을 까닭: 사용자 멈춤, 오류 멈춤, 하루 48회(3.5)."""
        if self._pause.user or self._pause.error or self._is_blocked():
            return True
        day = backup_day(self._clock.now())
        return bool(report_store.count_rounds_on_day(self._conn, day) >= MAX_ROUNDS_PER_DAY)

    # --- 마지막 예정 시각(3.5) ------------------------------------------------------------------

    def _write_last_due(self, moment: datetime) -> None:
        """`round_last_due_utc`를 쓴다. 쓰지 못하면 A-29(단계 "예정 시각 저장")와 오류 멈춤이다."""
        if self._conn is None or not self._trade_active():
            return
        try:
            write_round_last_due(self._conn, moment)
        except StorageError as exc:
            self._emit_save_failed(STAGE_DUE_SAVE, None, exc, module=_MODULE)
            return
        self._rules.a29_succeeded(STAGE_DUE_SAVE, None)

    def _record_due_tick(self) -> datetime | None:
        """(라)의 때가 왔다: 그 T를 쓴다. 차례가 도는 동안은 쓰지 않는다. (라)의 T를 돌려준다."""
        due = self._next_due
        if due is None:
            return None
        close: datetime = due - FETCH_MARGIN
        if self._seq is None:
            self._write_last_due(close)
        return close

    def _suppressed_tick_due(self, now_mono: float) -> bool:
        """공개 시세를 요청하지 못하는 동안(일시 차단의 오류 멈춤)에도 (라)의 때는 센다."""
        due = self._next_round_mono
        return self._trade_active() and due is not None and now_mono >= due

    def _suppressed_tick(self) -> None:
        self._record_due_tick()
        self._schedule_next()

    # --- 절전에서 돌아옴(3.6) -------------------------------------------------------------------

    def _check_standby(self) -> None:
        """깰 때마다: 절전으로 흐른 초가 `STANDBY_GAP_SECONDS`를 넘게 늘었으면 돌아온 것이다."""
        seen = self._suspended_seen
        now = float(self._clock.suspended_seconds())
        self._suspended_seen = now
        if now - seen <= STANDBY_GAP_SECONDS:
            return
        if self._conn is None or self._settings is None or not self._trade_active():
            return
        self._guard(self._standby_return, STAGE_RECONCILE)

    def _standby_return(self) -> None:
        self._interrupt_running_round()
        if not self._is_blocked():
            self._fetch_round()  # (가) 받기와 같은 봉 받기
        self._schedule_next()
        if self._pause.error:
            self._post_pause_views()
            return
        self._begin_sequence(resume=True)

    def _interrupt_running_round(self) -> None:
        """도는 회차를 끊긴 회차로 두고 세션을 끝낸다. 늦게 온 결과는 버린다(주문하지 않는다)."""
        self._pending.clear()
        self.stop_ai()
        if self._conn is None:
            return
        try:
            report_store.interrupt_unfinished(self._conn, now=self._clock.now())
        except StorageError as exc:
            log.warning("끊긴 회차를 정리하지 못했습니다: %s", exc)
        self._active_round = None
        self._round_finished()
        settings = self._settings
        for market in () if settings is None else settings.coins:
            self._post_report_list(market)


_NEXT: Final = {
    StartupStep.NETWORK: StartupStep.RECONCILE,
    StartupStep.RECONCILE: StartupStep.STOP_CHECK,
    StartupStep.STOP_CHECK: StartupStep.MISSED,
}
