"""실거래 설정 저장, 모의매매 처음부터 다시 시작, 편집 가능 셈(설정 위치 명세 3.5~3.8, 3.11).

`DataWorker`의 일부다. 거래 쪽 함수가 필요한 부분(실거래 중 값 바꾸기의 N 규칙, 설정 바뀜의
종류별 회차 세기)은 아직 잇지 않았다.
"""

import logging
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from typing import Any, Final

from coin_report_trader.core import (
    SAVE_TARGET_SETTINGS,
    Mode,
    SaveResult,
    SettingsView,
    StorageError,
)
from coin_report_trader.core.exchange import (
    ExchangeAccount,
    LiveTradeSettings,
    live_block_budget_too_big,
    live_block_not_enough_rounds,
)
from coin_report_trader.core.texts import (
    SETTINGS_SAVE_FAILED,
    SETTINGS_SAVED,
    STAGE_SETTINGS_SAVE,
    TEXT_BUDGET_RANGE,
)
from coin_report_trader.core.trade import BUDGET_RANGE
from coin_report_trader.storage import trading as trade_store
from coin_report_trader.storage.live_trade import (
    change_paper_funds,
    paper_funds_floor,
    read_live_trade,
    write_live_trade,
)
from coin_report_trader.storage.live_trade import (
    restart_paper_setup as store_restart_paper_setup,
)
from coin_report_trader.storage.settings import read_settings
from coin_report_trader.trading.live import (
    SettingEvent,
    last_paper_reset,
    live_edit_blocks,
    pause_paper_for_live,
)
from coin_report_trader.trading.paper import (
    FundsError,
    FundsErrorKind,
    paper_funds_change,
)
from coin_report_trader.trading.risk.pause import release_user

from .live_flow import (
    LIVE_KEY_BUDGET,
    TEXT_CONNECT_FAILED,
    TEXT_PRICE_UNREAD,
    live_ratio_key,
)

log = logging.getLogger(__name__)

SAVE_TARGET_PAPER_RESTART: Final = "paper_restart"
"""처음부터 다시 시작이 실패했을 때의 `SaveResult.target`."""
FUNDS_FIELD: Final = "paper_funds"
"""가상 자금 칸의 이름(`SaveResult.field_errors`의 열쇠)."""

TEXT_RESTART_OPEN_ORDERS: Final = (
    "취소하지 못한 모의 주문이 있어 다시 시작하지 못했습니다. 잠시 뒤 다시 누르세요."
)
TEXT_RESTART_FAILED: Final = "다시 시작하지 못했습니다."
TEXT_LIVE_BUDGET_RUNNING: Final = (
    "실거래가 도는 동안은 예산을 바꿀 수 없습니다. 멈춘 뒤에 바꾸세요."
)
TEXT_LIVE_RATIO_RUNNING: Final = (
    "실거래가 도는 동안은 투자 비율을 바꿀 수 없습니다. 멈춘 뒤에 바꾸세요."
)
TEXT_LIVE_SAVE_LOCKED: Final = "처음 설정을 마친 뒤에 저장할 수 있습니다."


def text_funds_too_low(floor: Decimal) -> str:
    return (
        "가상 자금을 줄이면 쓸 수 있는 가상 원화가 모자랍니다. "
        f"줄일 수 있는 가장 작은 값은 {int(floor):,}원입니다."
    )


@dataclass(frozen=True)
class SaveLiveTask:
    settings: LiveTradeSettings
    accept_below_stop: tuple[str, ...] = ()


@dataclass(frozen=True)
class RestartPaperTask:
    pass


class PaperSetupMixin:
    """`DataWorker`의 일부. 속성은 `DataWorker`와 다른 mixin이 채운다."""

    _conn: Any
    _clock: Any
    _settings: Any
    _pause: Any
    _mode: Any

    # --- 편집 가능 셈(3.8, 3.5) ----------------------------------------------------------------

    def _live_edit_flags(self) -> tuple[bool, bool]:
        """(실거래 값을 고칠 수 있는가, 실거래 예산을 고칠 수 있는가). 처음 설정 전에는 둘 다 거짓.

        모의매매이거나 멈춰 있으면 둘 다 참이고, 실거래가 돌고 있으면 값만 참이다."""
        settings = self._settings
        if settings is None or not settings.first_setup_done:
            return False, False
        if self._mode is Mode.PAPER or self._pause.user:
            return True, True
        return True, False

    def _funds_flags(self) -> tuple[bool, Decimal | None]:
        """(가상 자금을 고칠 수 있는가, 줄일 수 있는 가장 작은 값). 모의매매이고 멈춰 있을 때만."""
        settings = self._settings
        editable = bool(
            settings is not None
            and settings.first_setup_done
            and self._mode is Mode.PAPER
            and self._pause.user
        )
        if not editable or self._conn is None:
            return False, None
        try:
            return True, paper_funds_floor(self._conn)
        except StorageError as exc:
            log.warning("가상 자금의 하한을 읽지 못했습니다: %s", exc)
            return True, None

    def _live_saved(self) -> bool:
        if self._conn is None:
            return False
        try:
            return read_live_trade(self._conn).saved
        except StorageError:
            return False

    def _post_live_trade_view(self) -> None:
        """저장한 뒤의 `LiveTradeView`. 처음에는 보내지 않는다(화면이 `SettingsView`로 채운다)."""
        if self._conn is None:
            return
        try:
            self._post(read_live_trade(self._conn, self._clock.now()))  # type: ignore[attr-defined]
        except StorageError as exc:
            log.warning("실거래 매매 설정을 읽지 못했습니다: %s", exc)

    def _repost_funds_flags(self) -> None:
        """멈춤과 풂으로 가상 자금 칸의 편집 가능 상태가 바뀌었으면 `SettingsView`를 다시 보낸다."""
        if self._settings is None:
            return
        if (
            self._funds_flags() != getattr(self, "_funds_flags_posted", None)
            or self._uninstall_block_changed()
        ):  # type: ignore[attr-defined]
            self._post(self._settings)  # type: ignore[attr-defined]

    def _with_funds_flags(self, view: SettingsView) -> SettingsView:
        editable, floor = self._funds_flags()
        self._funds_flags_posted = (editable, floor)
        return replace(view, funds_editable=editable, funds_floor=floor)

    def _check_funds_change(self, current: SettingsView, new_funds: Decimal | None) -> bool:
        """가상 자금이 바뀌면 거래 쪽 경계 함수(`paper_funds_change`)로 미리 본다. 안 되면 칸의
        글로 결과를 보내고 거짓이다."""
        if new_funds is None or current.trade is None:
            return True
        if new_funds == current.trade.paper_funds or not self._funds_flags()[0]:
            return True
        account = trade_store.read_paper_account(self._conn, Mode.PAPER)
        if account is None:
            return True
        outcome = paper_funds_change(
            current.trade.paper_funds, new_funds, account.krw, account.locked_krw
        )
        if isinstance(outcome, FundsError):
            if outcome.kind is FundsErrorKind.TOO_LOW and outcome.floor is not None:
                text = text_funds_too_low(outcome.floor)
            else:
                text = TEXT_BUDGET_RANGE
            self._post_result(False, None, {FUNDS_FIELD: text})
            return False
        return True

    def _apply_funds_change(self, current: SettingsView, new_funds: Decimal | None) -> None:
        """가상 자금이 바뀌었고 고칠 수 있는 때 가상 원화에 차액을 반영한다(3.5)."""
        if new_funds is None or current.trade is None or new_funds == current.trade.paper_funds:
            return
        if not self._funds_flags()[0]:
            return
        change_paper_funds(self._conn, new_funds)

    # --- 실거래 설정 저장(3.11) ----------------------------------------------------------------

    def _post_result(
        self,
        ok: bool,
        message: str | None,
        errors: dict[str, str] | None = None,
        target: str = SAVE_TARGET_SETTINGS,
    ) -> None:
        self._post(SaveResult(target, ok, message, errors or {}))  # type: ignore[attr-defined]

    def _do_save_live(self, task: SaveLiveTask) -> None:
        current = self._settings
        settings = task.settings
        if current is None or self._conn is None or not current.first_setup_done:
            self._post_result(False, TEXT_LIVE_SAVE_LOCKED)
            return
        trade = settings.trade if settings.trade is not None else current.trade
        errors = self._live_field_errors(  # type: ignore[attr-defined]
            settings.live, trade, settings.coins
        )
        budget = settings.live.budget
        if budget is not None and not BUDGET_RANGE[0] <= budget <= BUDGET_RANGE[1]:
            errors = {**errors, LIVE_KEY_BUDGET: TEXT_BUDGET_RANGE}
        if errors:
            self._post_result(False, None, errors)
            return
        try:
            saved = read_live_trade(self._conn, self._clock.now()).settings
        except StorageError as exc:
            self._save_failed(exc)
            return
        if self._mode is Mode.LIVE and not self._pause.user:
            refused = self._live_running_refusal(saved, settings)
            if refused is not None:
                self._post_result(False, None, refused)
                return
        elif self._mode is Mode.LIVE and not self._check_budget_raise(saved, settings):
            return
        try:
            write_live_trade(self._conn, settings)
            stored = read_settings(self._conn)
        except StorageError as exc:
            self._save_failed(exc)
            return
        except ValueError as exc:
            self._post_result(False, SETTINGS_SAVE_FAILED)
            self._emit_unexpected(STAGE_SETTINGS_SAVE, None, exc)  # type: ignore[attr-defined]
            return
        self._settings = replace(current, live=stored.live)
        self._live_run_cache = None
        self._rules.a29_succeeded(STAGE_SETTINGS_SAVE, None)  # type: ignore[attr-defined]
        self._post_result(True, SETTINGS_SAVED)
        self._post(self._settings)  # type: ignore[attr-defined]
        self._post_live_trade_view()
        self._post_live_views()  # type: ignore[attr-defined]

    def _live_running_refusal(
        self, saved: LiveTradeSettings, new: LiveTradeSettings
    ) -> dict[str, str] | None:
        """실거래가 돌고 있을 때 받지 않는 바뀜(설정 위치 명세 3.8): 예산과 코인별 투자 비율의
        바뀜(코인 묶음이 같을 때. 코인을 더하거나 빼면 비율이 새로 정해진다), 그리고 더하거나
        방식을 바꾼 코인의 센 모의 회차가 N 미만인 것(거래 쪽 `live_edit_blocks`). 칸 이름으로
        글을 돌려주고, 받아도 되면 `None`."""
        errors: dict[str, str] = {}
        if new.live.budget != saved.live.budget:
            errors[LIVE_KEY_BUDGET] = TEXT_LIVE_BUDGET_RUNNING
        if tuple(new.coins) == tuple(saved.coins):
            for coin in new.coins:
                if new.live.coin_ratios.get(coin) != saved.live.coin_ratios.get(coin):
                    errors[live_ratio_key(coin)] = TEXT_LIVE_RATIO_RUNNING
        if errors:
            return errors
        if new.trade is None:
            return None
        counts, rounds_n = self._live_counts(  # type: ignore[attr-defined]
            new.trade, tuple(new.coins)
        )
        short = live_edit_blocks(saved, new, counts, rounds_n, running=True)
        if not short:
            return None
        return {
            live_ratio_key(coin): live_block_not_enough_rounds(coin, counts.get(coin, 0), rounds_n)
            for coin in short
        }

    def _check_budget_raise(self, saved: LiveTradeSettings, new: LiveTradeSettings) -> bool:
        """실거래가 멈춰 있을 때 예산을 올리면 계정 합과 견준다(3.8). 낮추거나 같으면 계정을
        읽지 않는다."""
        budget = new.live.budget
        old = saved.live.budget
        if budget is None or (old is not None and budget <= old):
            return True
        read = self._read_live_on()  # type: ignore[attr-defined]
        if isinstance(read, str):
            self._post_result(False, None, {LIVE_KEY_BUDGET: read or TEXT_CONNECT_FAILED})
            return False
        account, prices = read
        return self._budget_fits_account(budget, account, prices)

    def _budget_fits_account(
        self, budget: Decimal, account: ExchangeAccount, prices: dict[str, Decimal | None]
    ) -> bool:
        from coin_report_trader.trading.live import live_budget_fits

        fits, total = live_budget_fits(budget, account, prices)
        if total is None:
            self._post_result(False, None, {LIVE_KEY_BUDGET: TEXT_PRICE_UNREAD})
            return False
        if not fits:
            text = live_block_budget_too_big(budget, total)
            self._post_result(False, None, {LIVE_KEY_BUDGET: text})
            return False
        return True

    def _save_failed(self, exc: Exception) -> None:
        self._post_result(False, SETTINGS_SAVE_FAILED)
        self._emit_save_failed(STAGE_SETTINGS_SAVE, None, exc)  # type: ignore[attr-defined]

    # --- 모드별 매매 설정(3.11의 `settings_for`)과 다시 시작 뒤의 셈 ---------------------------

    def _live_run_settings(self) -> LiveTradeSettings | None:
        """실거래가 도는 동안 쓰는 실거래 매매 설정. 저장된 것이 있고 다 있으며 고른 코인이
        모의매매의 코인 안에 들 때만 값이 있다(아니면 `None`이고 예전처럼 모의 값에 실거래의
        예산·비율·한도를 얹는다). 저장·다시 시작에서 비운다."""
        cache = getattr(self, "_live_run_cache", None)
        if cache is not None:
            return cache[0]
        found: LiveTradeSettings | None = None
        if self._conn is not None and self._settings is not None:
            try:
                view = read_live_trade(self._conn)
            except StorageError as exc:
                log.warning("실거래 매매 설정을 읽지 못했습니다: %s", exc)
                return None
            chosen = view.settings
            if (
                view.saved
                and chosen.trade is not None
                and chosen.complete()
                and set(chosen.coins) <= set(self._settings.coins)
            ):
                found = chosen
        self._live_run_cache = (found,)
        return found

    def _last_paper_reset(self) -> datetime | None:
        """마지막 `paper_reset`의 때(모의매매 줄만). 없으면 `None`."""
        if self._conn is None:
            return None
        try:
            events = trade_store.list_setting_events(self._conn, Mode.PAPER)
        except StorageError:
            return None
        return last_paper_reset(
            SettingEvent(kind=e.kind, market=e.market, utc=e.utc, mode=e.mode) for e in events
        )

    def _release_restart_pause(self) -> None:
        """처음 설정을 다시 마칠 때 다시 시작이 건 사용자 멈춤을 푼다(모의매매 설정 명세 3.6,
        K7). 처음 설정 전에는 멈춤을 걸 길이 다시 시작뿐이다."""
        if not self._pause.user:
            return
        self._pause = release_user(self._pause)
        self._release_pause("user")  # type: ignore[attr-defined]

    # --- 처음부터 다시 시작(3.6) ---------------------------------------------------------------

    def _do_restart_paper(self) -> None:
        current = self._settings
        if (
            current is None
            or self._conn is None
            or self._mode is not Mode.PAPER
            or not current.first_setup_done
        ):
            return
        user_paused_before = self._pause.user  # 앞서 사용자가 건 멈춤은 건드리지 않는다
        self._do_pause(sell_all=False)  # type: ignore[attr-defined]
        try:
            stopped = pause_paper_for_live(  # 거래 쪽의 모의 정지: 남은 주문을 다시 취소해 본다
                self._pause,
                trade_store.list_open_orders(self._conn, Mode.PAPER),
                self._cancel_order,  # type: ignore[attr-defined]
                cancel_when_paused=True,
            )
        except StorageError as exc:
            self._restart_failed(exc)
            return
        if stopped.uncanceled:
            if not user_paused_before:
                self._release_restart_pause()  # 이 다시 시작이 건 멈춤만 푼다(K8)
                self._post_pause_views()  # type: ignore[attr-defined]
            self._post_result(False, TEXT_RESTART_OPEN_ORDERS, target=SAVE_TARGET_PAPER_RESTART)
            return
        try:
            store_restart_paper_setup(self._conn, self._clock.now())
            stored = read_settings(self._conn)
        except StorageError as exc:
            self._restart_failed(exc)
            return
        self._settings = stored
        self._live_run_cache = None
        self._rules.a29_succeeded(STAGE_SETTINGS_SAVE, None)  # type: ignore[attr-defined]
        self._post(self._settings)  # type: ignore[attr-defined]
        self._post_pause_views()  # type: ignore[attr-defined]
        self._post_live_status(after_restart=True)  # type: ignore[attr-defined]  # 단계 화면 전에도 새 잠금 모습(K7)

    def _restart_failed(self, exc: Exception) -> None:
        self._post_result(False, TEXT_RESTART_FAILED, target=SAVE_TARGET_PAPER_RESTART)
        self._emit_save_failed(STAGE_SETTINGS_SAVE, None, exc)  # type: ignore[attr-defined]
