"""상태 머리와 긴급 정지 두 단추(판 1.3.0 화면 개편 명세 2절 A, S1. M3 명세 3.17.1을 잇는다).

창 위쪽 첫 줄이고 화면 자리와 함께 넘기지 않는다. 칸은 왼쪽부터 모드 칩, 상태 칩("● 돌고 있어요" /
"‖ 멈춰 있어요"), 다음 회차("다음 회차 18:00 · 23분 뒤", 멈춤이면 "다음 회차 -"), 그 곁 글(어느
멈춤인지, 오류 멈춤 풀기, 손절 동작 안 함, 켜는 중, 알림)이고 해당하지 않는 칸은 보이지 않는다.
오른쪽 끝에 "멈춤"(사용자 멈춤 중에는 그 자리에 "멈춤 풀기")과 "멈추고 전량 매도"가 있다. 이 모듈은
동작을 직접 부르지 않고 신호만 낸다(창이 부른다).

남은 분은 값을 만든 때가 아니라 화면의 지금 시각으로 센다. 머리가 보이는 동안
`NEXT_REFRESH_MS`마다 다음 회차 글을 다시 그리고, 숨으면 타이머를 멈춘다. 시계는 `set_clock`으로
바꾼다(시험).

객체 이름: 머리 `tradeBand`, 칸 `tradeBandMode`, `tradeBandState`, `tradeBandNext`,
`tradeBandPause`, `tradeBandStopOff`, `tradeBandStarting`, `tradeBandAlerts`(누르는 칸), 단추
`pauseButton`, `resumeUserButton`(사용자 멈춤 중에만 보이고 `pauseButton` 자리에 놓인다),
`sellAllButton`, `resumeErrorButton`, 곁의 글 `tradeBandResumeNote`
("{시각} 뒤에 풀 수 있습니다.")와 `tradeBandSellAllNote`("오류 멈춤을 푼 뒤 누를 수 있습니다.").
"""

import math
from collections.abc import Callable
from datetime import UTC, datetime

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from coin_report_trader.core import (
    ErrorPauseCause,
    Mode,
    RoundNowView,
    StartupStep,
    TradeStatusView,
)
from coin_report_trader.core.texts import kst_when_text, startup_step_text
from coin_report_trader.ui import theme
from coin_report_trader.ui.texts import (
    BAND_MODE_LIVE,
    BAND_MODE_PAPER,
    BAND_PAUSE_BOTH,
    BAND_PAUSE_ERROR,
    BAND_PAUSE_USER,
    BAND_STOP_OFF,
    HEAD_PAUSED,
    HEAD_RUNNING,
    PAUSE_TEXT,
    RESUME_ERROR_TEXT,
    RESUME_USER_TEXT,
    SELL_ALL_BLOCKED_NOTE,
    SELL_ALL_TEXT,
    band_alerts_text,
    head_next_round_text,
    resume_wait_text,
)
from coin_report_trader.ui.widgets import live_border_style

BAND_NAME = "tradeBand"
NEXT_REFRESH_MS = 5_000  # 남은 분이 바뀌는 것을 늦어도 이만큼 안에 보인다


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _tag_style(color: str, *, bold: bool = False) -> str:
    """띠 칸의 꼬리표: '고른 칸' 바탕, 모서리 12px(M3 명세 3.17.1)."""
    weight = "bold" if bold else "normal"
    return (
        f"background: {theme.SELECTED}; color: {color}; font-weight: {weight};"
        f" border-radius: {theme.TAG_RADIUS}px; padding: 2px {theme.FIELD_GAP}px;"
        f" font-size: {theme.FONT_SUB}px;"
    )


def danger_button_style(name: str) -> str:
    """위험한 동작의 단추 꼴: 채움 없이 `error` 2px 테두리와 `error` 굵은 글, 마우스를 올리거나
    누르면 `error` 채움에 `bg` 색 글, 누를 수 없으면 `text-disabled`(M3 명세 3.17.1)."""
    width = theme.DANGER_BORDER
    return (
        f"QPushButton#{name} {{ background: transparent; color: {theme.ERROR};"
        f" border: {width}px solid {theme.ERROR}; font-weight: bold; }}"
        f"QPushButton#{name}:hover, QPushButton#{name}:pressed {{"
        f" background: {theme.ERROR}; color: {theme.BG}; }}"
        f"QPushButton#{name}:focus {{ border: {width}px solid {theme.FOCUS}; }}"
        f"QPushButton#{name}:disabled {{ background: transparent;"
        f" color: {theme.TEXT_DISABLED}; border: {width}px solid {theme.TEXT_DISABLED}; }}"
    )


class TradeBand(QFrame):
    pause_requested = Signal()
    sell_all_requested = Signal()
    resume_user_requested = Signal()
    resume_error_requested = Signal()
    alerts_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._now: Callable[[], datetime] = _utc_now
        self._next_args: tuple[TradeStatusView | None, RoundNowView | None, bool] = (
            None,
            None,
            False,
        )
        self._next_timer = QTimer(self)
        self._next_timer.setInterval(NEXT_REFRESH_MS)
        self._next_timer.timeout.connect(self._draw_next)
        self.setObjectName(BAND_NAME)
        self.setProperty(theme.CARD_PROPERTY, True)
        row = QHBoxLayout(self)
        row.setContentsMargins(theme.FIELD_GAP, theme.UNIT, theme.FIELD_GAP, theme.UNIT)
        row.setSpacing(theme.FIELD_GAP)

        self._mode = self._tag("tradeBandMode", BAND_MODE_PAPER, theme.TEXT)
        self._state = self._tag("tradeBandState", HEAD_RUNNING, theme.OK, bold=True)
        self._next = QLabel(head_next_round_text(None, None))
        self._next.setObjectName("tradeBandNext")
        self._pause = self._tag("tradeBandPause", "", theme.CAUTION, bold=True)
        self._resume_user = QPushButton(RESUME_USER_TEXT)
        self._resume_user.setObjectName("resumeUserButton")
        self._resume_user.clicked.connect(self.resume_user_requested)
        self._resume_error = QPushButton(RESUME_ERROR_TEXT)
        self._resume_error.setObjectName("resumeErrorButton")
        self._resume_error.clicked.connect(self.resume_error_requested)
        self._resume_note = QLabel("")
        self._resume_note.setObjectName("tradeBandResumeNote")
        self._stop_off = self._tag("tradeBandStopOff", BAND_STOP_OFF, theme.ERROR, bold=True)
        self._starting = self._tag("tradeBandStarting", "", theme.TEXT)
        self._alerts = QPushButton("")
        self._alerts.setObjectName("tradeBandAlerts")
        self._alerts.setFlat(True)
        self._alerts.setStyleSheet(f"color: {theme.ACCENT_TEXT}; font-size: {theme.FONT_SUB}px;")
        self._alerts.clicked.connect(self.alerts_requested)
        for widget in (
            self._mode,
            self._state,
            self._next,
            self._pause,
            self._resume_error,
            self._resume_note,
            self._stop_off,
            self._starting,
            self._alerts,
        ):
            row.addWidget(widget)
        row.addStretch(1)

        self._sell_all_note = QLabel(SELL_ALL_BLOCKED_NOTE)
        self._sell_all_note.setObjectName("tradeBandSellAllNote")
        self._sell_all_note.setStyleSheet(f"color: {theme.TEXT_SUB};")
        row.addWidget(self._sell_all_note)
        self._pause_button = QPushButton(PAUSE_TEXT)
        self._pause_button.setObjectName("pauseButton")
        self._pause_button.clicked.connect(self.pause_requested)
        self._sell_all_button = QPushButton(SELL_ALL_TEXT)
        self._sell_all_button.setObjectName("sellAllButton")
        self._sell_all_button.setStyleSheet(danger_button_style("sellAllButton"))
        self._sell_all_button.clicked.connect(self.sell_all_requested)
        row.addWidget(self._pause_button)
        row.addWidget(self._resume_user)  # 사용자 멈춤 중에는 "멈춤" 자리에 "멈춤 풀기"
        row.addWidget(self._sell_all_button)
        self.render(None, setup_done=False, unseen=0)

    @staticmethod
    def _tag(name: str, text: str, color: str, *, bold: bool = False) -> QLabel:
        label = QLabel(text)
        label.setObjectName(name)
        label.setStyleSheet(_tag_style(color, bold=bold))
        return label

    def render(
        self,
        status: TradeStatusView | None,
        *,
        setup_done: bool,
        unseen: int,
        round_now: RoundNowView | None = None,
    ) -> None:
        """값을 그린다. `status`가 `None`이면(값이 오기 전) 모드 칸과 "다음 회차 -"만 보인다.

        다음 회차는 현황 카드의 "다음 회차"와 같은 값(`RoundNowView`)이 있으면 그것을 쓴다(회차가
        끝날 때마다 바뀐다. `TradeStatusView`의 값은 멈춤이 바뀔 때만 와서 옛 값이 남는다).
        """
        user = status is not None and status.user_paused
        error = status is not None and status.error_paused
        mode = status.mode if status is not None else Mode.PAPER
        live = mode is Mode.LIVE
        self._mode.setText(BAND_MODE_LIVE if live else BAND_MODE_PAPER)
        # 실거래이면 띠 전체에 `error` 2px 테두리, 모드 글은 `error` 굵게(M5 명세 3.11).
        self._mode.setStyleSheet(_tag_style(theme.ERROR if live else theme.TEXT, bold=live))
        self.setStyleSheet(live_border_style(BAND_NAME) if live else "")
        pause_text = (
            BAND_PAUSE_BOTH
            if user and error
            else BAND_PAUSE_USER
            if user
            else (BAND_PAUSE_ERROR if error else "")
        )
        self._pause.setText(pause_text)
        self._pause.setVisible(bool(pause_text))
        paused = user or error
        self._state.setText(HEAD_PAUSED if paused else HEAD_RUNNING)
        self._state.setStyleSheet(_tag_style(theme.CAUTION if paused else theme.OK, bold=True))
        self._state.setVisible(setup_done and status is not None)
        self._next_args = (status, round_now, setup_done)
        self._draw_next()
        self._resume_user.setVisible(user)
        self._resume_error.setVisible(error)
        blocked = self._blocked_text(status) if error and status is not None else None
        self._resume_error.setEnabled(blocked is None)
        self._resume_note.setText(blocked or "")
        self._resume_note.setVisible(blocked is not None)
        self._stop_off.setVisible(status is not None and status.stop_loss_off)
        step = status.starting_step if status is not None else None
        # `StartupStep`이면 단계의 글, 그냥 글(3단계의 꼴)이면 그대로 보인다(`StartupStep`이
        # `StrEnum`이므로 먼저 본다). 다시 시도하는 동안은 `error` 색, 아니면 기본 글 색이다
        # (M4 명세 3.9.3).
        text = startup_step_text(step) if isinstance(step, StartupStep) else (step or "")
        retry = status is not None and status.starting_retry
        self._starting.setText(text)
        self._starting.setStyleSheet(_tag_style(theme.ERROR if retry else theme.TEXT, bold=False))
        self._starting.setVisible(bool(text))
        self._alerts.setText(band_alerts_text(unseen))
        self._alerts.setVisible(unseen > 0)
        # 처음 설정 전에는 두 단추 모두 누를 수 없다. 사용자 멈춤 동안 "멈춤"은 달라지지 않으므로
        # 흐리고, 오류 멈춤 동안 "멈추고 전량 매도"는 흐리며 곁에 까닭이 보인다(설계서 2.3, 3.10.3).
        self._pause_button.setEnabled(setup_done and not user)
        self._pause_button.setVisible(not user)
        self._sell_all_button.setEnabled(setup_done and not error)
        self._sell_all_note.setVisible(setup_done and error)

    def set_clock(self, now: Callable[[], datetime]) -> None:
        """남은 분을 세는 지금 시각을 바꾸고 다시 그린다(시험)."""
        self._now = now
        self._draw_next()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._draw_next()
        self._next_timer.start()

    def hideEvent(self, event) -> None:
        self._next_timer.stop()
        super().hideEvent(event)

    def _draw_next(self) -> None:
        status, round_now, setup_done = self._next_args
        self._next.setText(
            self._next_text(status, round_now, setup_done=setup_done, now=self._now())
        )

    @staticmethod
    def _next_text(
        status: TradeStatusView | None,
        round_now: RoundNowView | None,
        *,
        setup_done: bool,
        now: datetime,
    ) -> str:
        """ "다음 회차 18:00 · 23분 뒤". 처음 설정 전, 멈춤, 값이 없으면 "다음 회차 -"다."""
        if not setup_done or (status is not None and (status.user_paused or status.error_paused)):
            return head_next_round_text(None, None)
        source = round_now if round_now is not None else status
        if source is None or source.next_round_utc is None:
            return head_next_round_text(None, None)
        try:
            when = kst_when_text(source.next_round_utc, now)
        except ValueError:
            return head_next_round_text(None, None)
        minutes = math.ceil((source.next_round_utc - now).total_seconds() / 60)
        return head_next_round_text(when, minutes)

    @staticmethod
    def _blocked_text(status: TradeStatusView) -> str | None:
        """원인이 일시 차단이고 풀리는 때가 아직이면 "{시각} 뒤에 풀 수 있습니다."(3.10.2)."""
        until = status.blocked_until
        if status.error_cause is not ErrorPauseCause.EXCHANGE or until is None:
            return None
        now = status.as_of or datetime.now(UTC)
        if until <= now:
            return None
        return resume_wait_text(kst_when_text(until, status.as_of))

    def buttons(self) -> tuple[QWidget, ...]:
        """시험이 쓰는 두 긴급 정지 단추("멈춤"과 "멈추고 전량 매도")."""
        return (self._pause_button, self._sell_all_button)
