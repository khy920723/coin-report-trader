"""모의매매 화면(SCR-09. 메뉴 나누기 명세 3.6, 설정 위치 명세 3.2, 화면 설계서 18).

처음 설정 전에는 몸통이 처음 설정의 단계 화면(`paperSetup`)이다. 마친 뒤에는 모의 계좌, 멈춤(상태와
'멈춤'·'다시 돌리기'), 실거래 전 모의 회차, 모의매매 설정 묶음(`paperSet…`), 처음부터 다시 시작이다.
`TradeStatusView`(멈춤, 모드), `TodayView`(가상 원화, 오늘 요약), `CoinTradeView`(보유 평가, 전량
매도 결과), `LiveStatusView`(`counts`, `sell_all_done`), `SettingsView`(설정 값, `funds_editable`)가
오는 대로 보인다. '멈추고 전량 매도'는 상태 띠에만 있다.

객체 이름:

- 화면 `screen_paper`, 제목 옆 'ⓘ' `paperIntroInfo`, 제목 옆 글 `paperRunningNote`(실거래가 도는
  동안만), 묶음들을 담는 `paperContent`(처음 설정 뒤), 처음 설정 전의 몸통 `paperSetup`.
- 모의 계좌 `paperAccount`: 'ⓘ' `paperAccountInfo`, `paperAccountKrw`, `paperAccountHoldings`,
  `paperAccountTotal`, `paperAccountPnl`(오늘 실현 손익의 값), `paperAccountLimit`.
- 멈춤 `paperPauseCard`: `paperPauseState`(멈춤 상태 글), `paperSellAllResults`(코인마다 전량 매도
  결과), `paperSellAll`('멈추고 전량 매도'를 한 기록), 단추 `paperPause`('멈춤')와
  `paperResume`('다시 돌리기'), 실거래 중 곁의 글 `paperPauseLiveNote`.
- 설정 `paperSetCard`: 'ⓘ' `paperSetInfo`, 묶음 `paperSetForm`(`trade_form.py`).
- 처음부터 다시 시작 `paperRestartCard`: 단추 `paperRestart`, 확인 창의 단추 `paperRestartConfirm`,
  실거래 중 곁의 글 `paperRestartNote`, 결과 글 `paperRestartMessage`.
- 실거래 전 모의 회차 `paperRounds`: 'ⓘ' `paperRoundsInfo`, `paperRoundsNLabel`, 콤보
  `paperRoundsN`, 코인마다 센 수 `paperRoundsCounts`.

실거래가 도는 동안 값은 마지막 모의 값이고 묶음이 흐리다(N 고르기도 흐리다).
"""

from decimal import Decimal

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from coin_report_trader.core import (
    SCREEN_TITLES,
    CoinTradeView,
    LiveStatusView,
    ScreenId,
    TodayView,
    TradeStatusView,
    coin_label,
)
from coin_report_trader.core.ports import UiActions
from coin_report_trader.ui import theme
from coin_report_trader.ui.cards import Card, title_row
from coin_report_trader.ui.info_icon import InfoIcon, info_text
from coin_report_trader.ui.screens import TITLE_NAME, screen_object_name, title_label
from coin_report_trader.ui.setup_screen import SetupScreen
from coin_report_trader.ui.state import Message, Tone
from coin_report_trader.ui.texts import (
    ADVICE_NOTICE,
    BAND_PAUSE_BOTH,
    BAND_PAUSE_ERROR,
    BAND_PAUSE_USER,
    NO_VALUE,
    PAPER_ACCOUNT_INFO,
    PAPER_ACCOUNT_TITLE,
    PAPER_HOLDINGS_LABEL,
    PAPER_KRW_LABEL,
    PAPER_LIMIT_LABEL,
    PAPER_NO_COINS,
    PAPER_PAUSE_BUTTON,
    PAPER_PAUSE_LIVE_NOTE,
    PAPER_PAUSE_NONE,
    PAPER_PAUSE_TITLE,
    PAPER_PNL_LABEL,
    PAPER_RESTART_BUTTON,
    PAPER_RESTART_INFO,
    PAPER_RESTART_LIVE_NOTE,
    PAPER_RESTART_TITLE,
    PAPER_RESUME_BUTTON,
    PAPER_ROUNDS_INFO,
    PAPER_ROUNDS_TITLE,
    PAPER_RUNNING_LIVE_NOTE,
    PAPER_SELL_ALL_NONE,
    PAPER_SET_INFO,
    PAPER_SET_TITLE,
    PAPER_TOTAL_LABEL,
    ROUNDS_N_DEFAULT,
    ROUNDS_N_LABEL,
    ROUNDS_N_TIPS,
    ROUNDS_N_VALUES,
    live_count_line,
    sell_all_record_text,
)
from coin_report_trader.ui.trade_form import PaperSetForm
from coin_report_trader.ui.trade_status import signed_won, won
from coin_report_trader.ui.widgets import make_label, set_dim, set_role, set_trend, show_message

MESSAGE_NAME = "paperMessage"
CONTENT_NAME = "paperContent"
RUNNING_NOTE_NAME = "paperRunningNote"
INTRO_INFO_NAME = "paperIntroInfo"


def _money(value: Decimal | None) -> str:
    return f"{won(value)}원" if value is not None else NO_VALUE


def _holdings_value(coins: tuple[str, ...], views: dict[str, CoinTradeView]) -> Decimal | None:
    """고른 코인의 가상 보유 평가 금액의 합. 평가 금액을 모르는 보유가 있으면 `None`."""
    total = Decimal(0)
    for market in coins:
        view = views.get(market)
        holding = view.holding if view is not None else None
        if holding is None or holding.qty <= 0:
            continue
        if view is None or view.value is None:
            return None
        total += view.value
    return total


def pause_state_text(status: TradeStatusView | None) -> str:
    """멈춤 상태 글(설계서 2.2의 멈춤 칸과 같은 글). 멈춤이 아니면 "멈춤 상태가 아닙니다."."""
    if status is None:
        return PAPER_PAUSE_NONE
    if status.user_paused and status.error_paused:
        return BAND_PAUSE_BOTH
    if status.user_paused:
        return BAND_PAUSE_USER
    if status.error_paused:
        return BAND_PAUSE_ERROR
    return PAPER_PAUSE_NONE


class PaperAccountCard(Card):
    """모의 계좌: 가상 원화, 가상 보유 평가 합, 가상 총자산, 오늘 실현 손익, 하루 손실 한도."""

    def __init__(self) -> None:
        super().__init__("paperAccount")
        info = InfoIcon(
            PAPER_ACCOUNT_TITLE, info_text(*PAPER_ACCOUNT_INFO, ADVICE_NOTICE), "paperAccountInfo"
        )
        self.body.addLayout(title_row(PAPER_ACCOUNT_TITLE, "paperAccountTitle", info))
        self._krw = make_label("", "paperAccountKrw")
        self._holdings = make_label("", "paperAccountHoldings")
        self._total = make_label("", "paperAccountTotal")
        for label in (self._krw, self._holdings, self._total):
            self.body.addWidget(label)
        pnl_row = QHBoxLayout()
        pnl_row.setContentsMargins(0, 0, 0, 0)
        pnl_row.setSpacing(theme.ICON_GAP)
        pnl_row.addWidget(make_label(PAPER_PNL_LABEL, "paperAccountPnlName"))
        self._pnl = make_label("", "paperAccountPnl")
        pnl_row.addWidget(self._pnl)
        pnl_row.addStretch(1)
        self.body.addLayout(pnl_row)
        self._limit = make_label("", "paperAccountLimit")
        self.body.addWidget(self._limit)
        self.render(None, (), {})

    def render(
        self, today: TodayView | None, coins: tuple[str, ...], views: dict[str, CoinTradeView]
    ) -> None:
        krw = today.paper_krw if today is not None else None
        holdings = _holdings_value(coins, views) if today is not None else None
        total = krw + holdings if krw is not None and holdings is not None else None
        self._krw.setText(f"{PAPER_KRW_LABEL} {_money(krw)}")
        self._holdings.setText(f"{PAPER_HOLDINGS_LABEL} {_money(holdings)}")
        self._total.setText(f"{PAPER_TOTAL_LABEL} {_money(total)}")
        pnl = signed_won(today.realized_pnl) if today is not None else NO_VALUE
        self._pnl.setText(pnl)
        set_trend(self._pnl, pnl)
        limit = _money(today.daily_loss_limit if today is not None else None)
        self._limit.setText(f"{PAPER_LIMIT_LABEL} {limit}")


class PaperPauseCard(Card):
    """멈춤: 멈춤 상태 글, '멈춤'과 '다시 돌리기'(설정 위치 명세 3.2), 코인마다 전량 매도 결과,
    '멈추고 전량 매도'를 한 기록."""

    pause_requested = Signal()
    resume_requested = Signal()

    def __init__(self) -> None:
        super().__init__("paperPauseCard")
        self.body.addLayout(title_row(PAPER_PAUSE_TITLE, "paperPauseTitle"))
        self._state = make_label("", "paperPauseState")
        self.body.addWidget(self._state)
        self.pause = QPushButton(PAPER_PAUSE_BUTTON)
        self.pause.setObjectName("paperPause")
        self.resume = QPushButton(PAPER_RESUME_BUTTON)
        self.resume.setObjectName("paperResume")
        self.pause.clicked.connect(self.pause_requested)
        self.resume.clicked.connect(self.resume_requested)
        self._live_note = make_label(PAPER_PAUSE_LIVE_NOTE, "paperPauseLiveNote")
        set_role(self._live_note, theme.ROLE_SUB)
        self._live_note.hide()
        buttons = QHBoxLayout()
        buttons.setContentsMargins(0, 0, 0, 0)
        buttons.setSpacing(theme.FIELD_GAP)
        buttons.addWidget(self.pause)
        buttons.addWidget(self.resume)
        buttons.addWidget(self._live_note, 1)
        self.body.addLayout(buttons)
        self._status: TradeStatusView | None = None
        self._enabled = False
        self._live = False
        self._results = make_label("", "paperSellAllResults")
        self.body.addWidget(self._results)
        self._record = make_label("", "paperSellAll")
        set_role(self._record, theme.ROLE_SUB)
        self.body.addWidget(self._record)
        self.render(None, (), {}, None)

    def render(
        self,
        status: TradeStatusView | None,
        coins: tuple[str, ...],
        views: dict[str, CoinTradeView],
        live: LiveStatusView | None,
    ) -> None:
        self._state.setText(pause_state_text(status))
        self._status = status
        lines = []
        for market in coins:
            view = views.get(market)
            if view is not None and view.sell_all:
                lines.append(f"{coin_label(market)}: {view.sell_all}")
        self._results.setText("\n".join(lines) if lines else PAPER_SELL_ALL_NONE)
        self._record.setText(sell_all_record_text(live.sell_all_done) if live is not None else "")
        self._record.setVisible(live is not None)
        self.reapply()

    def set_usable(self, *, usable: bool, live: bool) -> None:
        """'멈춤'과 '다시 돌리기'는 모드가 모의매매이고 처음 설정을 마쳤을 때만 눌린다."""
        self._enabled, self._live = usable, live
        self.reapply()

    def reapply(self) -> None:
        """`set_dim`이 단추를 다시 켠 뒤 눌릴 수 있는 때를 다시 맞춘다(상태 띠와 같다)."""
        user = self._status is not None and self._status.user_paused
        usable = self._enabled and not self._live
        self.pause.setEnabled(usable and not user)
        self.resume.setEnabled(usable and user)
        self._live_note.setVisible(self._live and self._enabled)


class PaperRoundsCard(Card):
    """실거래 전 모의 회차: N 고르기와 코인마다 센 수/N."""

    rounds_n_chosen = Signal(int)

    def __init__(self) -> None:
        super().__init__("paperRounds")
        info = InfoIcon(PAPER_ROUNDS_TITLE, info_text(*PAPER_ROUNDS_INFO), "paperRoundsInfo")
        self.body.addLayout(title_row(PAPER_ROUNDS_TITLE, "paperRoundsTitle", info))
        n_label = make_label(ROUNDS_N_LABEL, "paperRoundsNLabel")
        set_role(n_label, theme.ROLE_SUB)
        self.body.addWidget(n_label)
        self._n = QComboBox()
        self._n.setObjectName("paperRoundsN")
        for value in ROUNDS_N_VALUES:
            self._n.addItem(f"{value}회", value)
            self._n.setItemData(
                self._n.count() - 1, ROUNDS_N_TIPS[value], Qt.ItemDataRole.ToolTipRole
            )
        self._n.currentIndexChanged.connect(self._tip)
        self._n.activated.connect(self._n_activated)  # 사용자가 고른 때만(채우기는 부르지 않는다)
        self.body.addWidget(self._n)
        self._counts = make_label("", "paperRoundsCounts")
        self.body.addWidget(self._counts)
        self._usable = False
        self._live = False
        self.render(None, (), usable=False, live=False)

    def _n_activated(self, index: int) -> None:
        value = self._n.itemData(index)
        if isinstance(value, int):
            self.rounds_n_chosen.emit(value)

    def _tip(self, _index: int = 0) -> None:
        self._n.setToolTip(ROUNDS_N_TIPS.get(self._n.currentData(), ""))

    def render(
        self, status: LiveStatusView | None, coins: tuple[str, ...], *, usable: bool, live: bool
    ) -> None:
        """`usable`은 설정을 고칠 수 있는 때, `live`는 실거래가 도는 중이다(N은 모의매매에서만)."""
        counts = status.counts if status is not None else ()
        lines = [live_count_line(coin_label(m), counted, needed) for m, counted, needed in counts]
        if not lines:
            lines = [PAPER_NO_COINS] if not coins else []
        self._counts.setText("\n".join(lines))
        self._counts.setVisible(bool(lines))
        needed_n = counts[0][2] if counts else ROUNDS_N_DEFAULT
        index = self._n.findData(needed_n)
        self._n.blockSignals(True)
        self._n.setCurrentIndex(index if index >= 0 else self._n.findData(ROUNDS_N_DEFAULT))
        self._n.blockSignals(False)
        self._tip()
        self._usable, self._live = usable, live
        self.reapply()

    def reapply(self) -> None:
        """`set_dim`이 칸을 다시 켠 뒤 N 고르기의 쓸 수 있음을 다시 맞춘다."""
        self._n.setEnabled(self._usable and not self._live)


class PaperRestartCard(Card):
    """처음부터 다시 시작(설정 위치 명세 3.6): 단추, 실거래 중 곁의 글, 결과 글."""

    restart_requested = Signal()

    def __init__(self) -> None:
        super().__init__("paperRestartCard")
        info = InfoIcon(PAPER_RESTART_TITLE, info_text(*PAPER_RESTART_INFO), "paperRestartInfo")
        self.body.addLayout(title_row(PAPER_RESTART_TITLE, "paperRestartTitle", info))
        self.button = QPushButton(PAPER_RESTART_BUTTON)
        self.button.setObjectName("paperRestart")
        self.button.clicked.connect(self.restart_requested)
        self._note = make_label(PAPER_RESTART_LIVE_NOTE, "paperRestartNote")
        set_role(self._note, theme.ROLE_SUB)
        self._note.hide()
        self._message = make_label("", "paperRestartMessage", Tone.WARNING)
        self._message.hide()
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(theme.FIELD_GAP)
        row.addWidget(self.button)
        row.addWidget(self._note, 1)
        self.body.addLayout(row)
        self.body.addWidget(self._message)
        self._usable = False
        self._live = False

    def set_usable(self, *, usable: bool, live: bool) -> None:
        self._usable, self._live = usable, live
        self.reapply()

    def reapply(self) -> None:
        """모드가 모의매매이고 처음 설정을 마쳤고 설정을 읽었을 때만 눌린다."""
        self.button.setEnabled(self._usable and not self._live)
        self._note.setVisible(self._live and self._usable)

    def set_message(self, message: Message | None) -> None:
        show_message(self._message, message)


class PaperScreen(QWidget):
    """모의매매 화면. 처음 설정 전(설정을 불러오는 중과 읽지 못함도)에는 몸통이 단계 화면이다."""

    rounds_n_requested = Signal(int)
    pause_requested = Signal()
    resume_requested = Signal()
    restart_requested = Signal()
    save_requested = Signal(object, int, object, object)

    def __init__(self, actions: UiActions | None = None) -> None:
        super().__init__()
        self.setObjectName(screen_object_name(ScreenId.PAPER))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.setup = SetupScreen(actions)  # 처음 설정의 단계 화면(처음 설정 전의 몸통)
        layout.addWidget(self.setup)

        self._main = QWidget()
        self._main.setObjectName(CONTENT_NAME)
        main = QVBoxLayout(self._main)
        main.setContentsMargins(*(theme.SCREEN_PADDING,) * 4)
        main.setSpacing(theme.CARD_GAP)
        title_line = QHBoxLayout()
        title_line.setContentsMargins(0, 0, 0, 0)
        title_line.setSpacing(theme.ICON_GAP)
        title_line.addWidget(title_label(SCREEN_TITLES[ScreenId.PAPER], TITLE_NAME))
        title_line.addWidget(
            InfoIcon(SCREEN_TITLES[ScreenId.PAPER], ADVICE_NOTICE, INTRO_INFO_NAME)
        )
        self._running = make_label(PAPER_RUNNING_LIVE_NOTE, RUNNING_NOTE_NAME)
        set_role(self._running, theme.ROLE_SUB)
        self._running.hide()
        title_line.addWidget(self._running, 1)
        main.addLayout(title_line)

        self._account = PaperAccountCard()
        self._pause = PaperPauseCard()
        self._rounds = PaperRoundsCard()
        self._rounds.rounds_n_chosen.connect(self.rounds_n_requested)
        self._pause.pause_requested.connect(self.pause_requested)
        self._pause.resume_requested.connect(self.resume_requested)
        for card in (self._account, self._pause, self._rounds):
            main.addWidget(card)
        self.form = PaperSetForm(actions)
        self._set_card = Card("paperSetCard")
        set_info = InfoIcon(PAPER_SET_TITLE, info_text(*PAPER_SET_INFO), "paperSetInfo")
        self._set_card.body.addLayout(title_row(PAPER_SET_TITLE, "paperSetTitle", set_info))
        self._set_card.body.addWidget(self.form)
        main.addWidget(self._set_card)
        self._restart = PaperRestartCard()
        self._restart.restart_requested.connect(self.restart_requested)
        main.addWidget(self._restart)
        main.addStretch(1)
        self.form.save_requested.connect(self.save_requested)
        layout.addWidget(self._main)
        self._main.hide()

    def render(
        self,
        *,
        done: bool,
        usable: bool,
        live_running: bool,
        coins: tuple[str, ...],
        today: TodayView | None,
        trade_views: dict[str, CoinTradeView],
        status: TradeStatusView | None,
        live_status: LiveStatusView | None,
        funds_editable: bool = False,
        funds_floor: Decimal | None = None,
    ) -> None:
        """처음 설정 전이면 단계 화면이, 마친 뒤이면 묶음들이 보인다. `live_running`이면 값은 마지막
        모의 값이고 계좌, 멈춤, 회차, 다시 시작이 흐리며 제목 옆에 글이 보인다(설정 묶음은 일부만
        흐리다). `usable`은 설정을 읽어 고를 수 있는 때다."""
        self.setup.setVisible(not done)
        self._main.setVisible(done)
        self._running.setVisible(live_running and done)
        self._account.render(today, coins, trade_views)
        self._pause.render(status, coins, trade_views, live_status)
        self._rounds.render(live_status, coins, usable=usable and done, live=live_running)
        dim = live_running or not usable
        for card in (self._account, self._pause, self._rounds, self._restart):
            set_dim(card, dim)
        self._pause.set_usable(usable=usable and done, live=live_running)
        self._restart.set_usable(usable=usable and done, live=live_running)
        self._rounds.reapply()  # 흐림이 N 고르기를 다시 켜지 못하게
        self.form.set_state(
            active=usable and done,
            live_running=live_running,
            funds_editable=funds_editable,
            funds_floor=funds_floor,
        )

    def set_restart_message(self, message: Message | None) -> None:
        self._restart.set_message(message)

    def set_form_message(self, message: Message | None) -> None:
        self.form.set_message(message)

    def rounds_widget(self) -> QWidget:
        return self._rounds


__all__ = ["PaperScreen", "pause_state_text"]
