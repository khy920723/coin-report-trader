"""창 하나와 여덟 화면의 자리, 그리고 조립(`app`)과의 연결점(`MainWindow.apply`).

판 1.3.0 화면 개편(명세 2절 A, S1·S8, 3.3): 왼쪽 사이드바 대신 창 위쪽에 상태 머리(`tradeBand`)와
메뉴 줄(`screenMenu`)의 두 줄이 있다. 도움말은 따로 뜨는 창이 아니라 여덟째 화면(`screen_help`)이다.
"""

import dataclasses
import os
import sys
from collections.abc import Callable
from datetime import date, datetime

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QFileDialog,
    QLabel,
    QMainWindow,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from coin_report_trader.core import (
    ALERT_CATEGORY_TITLES,
    KST,
    SAVE_TARGET_ALERT_DELETE,
    SAVE_TARGET_EXPORT,
    SAVE_TARGET_REPORT,
    SAVE_TARGET_SETTINGS,
    SAVE_TARGET_UNINSTALL,
    WINDOW_TITLE,
    AccountState,
    AccountView,
    AiStatusView,
    AlertCategory,
    AlertsView,
    AlertView,
    BelowStopView,
    CandleUnit,
    CoinQuoteListView,
    CoinTradeView,
    CoinView,
    HistoryTab,
    HistoryView,
    LiveConfirmView,
    LiveSettings,
    LiveStatusView,
    LiveTradeSettings,
    LiveTradeView,
    LoadState,
    MarketsView,
    Mode,
    PerformanceView,
    ReportListView,
    ReportView,
    RoundNowView,
    SaveResult,
    ScreenId,
    SettingsView,
    TodayView,
    TradeSettings,
    TradeStatusView,
    TrayPort,
    UiActions,
    UiContext,
    UiUpdate,
    UpbitKeyView,
    WebhookView,
    coin_label,
)
from coin_report_trader.core.texts import (
    CODE_KEY_EXPIRY,
    CODE_STARTUP_FAILED,
    ERROR_BLOCKED,
    MARKETS_FAILED,
    MARKETS_LOADING,
    REPORT_UNREADABLE,
    SETTINGS_UNREADABLE,
    STAGE_DUE_SAVE,
    STAGE_SETTINGS_SAVE,
    STAGE_WEBHOOK_DELETE,
    STAGE_WEBHOOK_SAVE,
    blocked_markets_text,
    kst_when_text,
)
from coin_report_trader.ui import theme
from coin_report_trader.ui.account_screen import AccountScreen
from coin_report_trader.ui.account_screen import qty_text as account_qty_text
from coin_report_trader.ui.dialogs import (
    ask_confirm,
    ask_live_confirm,
    ask_sell_all,
    ask_uninstall,
    ask_uninstall_blocked,
)
from coin_report_trader.ui.help import guide_path
from coin_report_trader.ui.help_screen import HelpScreen
from coin_report_trader.ui.history_screen import HistoryScreen, history_day_of
from coin_report_trader.ui.icons import app_icon
from coin_report_trader.ui.live_cards import UpbitKeyDialog
from coin_report_trader.ui.live_screen import LiveScreen
from coin_report_trader.ui.menu_bar import MENU_NAME, MenuBar
from coin_report_trader.ui.paper_screen import PaperScreen
from coin_report_trader.ui.report_screen import ReportScreen
from coin_report_trader.ui.screens import build_screen, screen_object_name
from coin_report_trader.ui.settings_screen import SettingsScreen
from coin_report_trader.ui.setup_values import SetupResult
from coin_report_trader.ui.state import Message, Phase, PickerKind, PickerMode, Tone
from coin_report_trader.ui.status_screen import StatusScreen
from coin_report_trader.ui.texts import (
    ALERT_CLEAR_TITLE,
    ALERT_DELETE_BODY,
    ALERT_DELETE_TITLE,
    BAND_MODE_LIVE,
    BAND_MODE_PAPER,
    BAND_PAUSE_BOTH,
    BAND_PAUSE_ERROR,
    BAND_PAUSE_USER,
    BELOW_STOP_TITLE,
    GO_PAPER_TEXT,
    HISTORY_EXPORT_FILTER,
    HISTORY_EXPORT_TEXT,
    HISTORY_NONE,
    HOLDING_REMOVE_TITLE,
    KEY_DELETE_CONFIRM_BODY,
    KEY_DELETE_CONFIRM_OK,
    KEY_DELETE_CONFIRM_TITLE,
    LIVE_BEFORE_FIRST_SETUP,
    LIVE_CONFIRM_BODY,
    LIVE_CONFIRM_TITLE,
    LIVE_OFF_CONFIRM_BODY,
    LIVE_OFF_CONFIRM_OK,
    LIVE_OFF_CONFIRM_TITLE,
    LOADING_TEXT,
    PAPER_RESTART_FAILED,
    QUIT_BODY,
    QUIT_TITLE,
    REPORT_BEFORE_FIRST_SETUP,
    REPORT_NONE,
    RESTART_CONFIRM_BODY,
    RESTART_CONFIRM_OK,
    RESTART_CONFIRM_TITLE,
    RETENTION_SHRINK_TITLE,
    SELL_ALL_TITLE,
    SETTINGS_BEFORE_FIRST_SETUP,
    STATUS_BEFORE_FIRST_SETUP,
    TRAY_TOOLTIP_NAME,
    UNINSTALL_BLOCK_TEXTS,
    WEBHOOK_DELETE_TITLE,
    alert_clear_body,
    below_stop_body,
    calc_price_text,
    holding_remove_body,
    price_text,
    retention_shrink_body,
    sell_all_body,
    sell_all_coin_line,
    status_line,
    webhook_delete_body,
)
from coin_report_trader.ui.trade_band import TradeBand
from coin_report_trader.ui.trade_fields import money_text
from coin_report_trader.ui.tray import TrayIcon

WINDOW_NAME = "mainWindow"
HEAD_NAME = "windowHead"
"""상태 머리와 메뉴 줄을 담은 창 위쪽 두 줄."""
HELP_KEY = "F1"
STACK_NAME = "screenStack"
STATUS_LINE_NAME = "statusLine"

COIN_CARD_CODES = (
    "A-1", "A-2", "A-3", "A-4", "A-8", "A-9", "A-10", "A-11", "A-13", "A-17", "A-24", "A-25",
    "A-30",
)  # fmt: skip
"""누르면 현황 화면의 그 코인 칸으로 가는 알림(M2 명세 3.12.6, M3 명세 3.17.6)."""
SAVED_MESSAGE_MS = 3000
"""설정 화면의 "저장했습니다."가 보이는 시간(밀리초). 시험은 이 값을 줄여 쓴다."""

ConfirmHandler = Callable[[str, str], bool]
"""확인 창을 대신하는 함수. `(제목, 본문)`을 받아 "확인"이면 참, "취소"면 거짓을 돌려준다."""
SAVE_TARGET_UPBIT_KEY = "upbit_key"
"""업비트 키 넣기와 지우기의 결과(`SaveResult.target`. M5 명세 3.4)."""
SAVE_TARGET_LIVE_ON = "live_on"
"""실거래 켜기의 결과(`SaveResult.target`. M5 명세 3.4)."""
SAVE_TARGET_PAPER_RESTART = "paper_restart"
"""처음부터 다시 시작이 끝나지 않은 결과(`SaveResult.target`. 설정 위치 명세 3.6). 성공은 상태
갱신으로 온다."""
ORIGIN_START = "start"
"""저장을 부른 자리가 모의매매 화면의 단계 화면(처음 설정)이다. 그 밖의 자리는 `ScreenId`다."""
SaveDialogHandler = Callable[[str], str]
"""파일 저장 창을 대신하는 함수. 처음 이름을 받아 고른 경로(고르지 않으면 빈 글)를 돌려준다."""


SCROLL_PREFIX = "screenScroll_"
INITIAL_SIZE = (1280, 800)
"""창의 처음 크기(M2 명세 3.12.5). 쓸 수 있는 영역이 더 작으면 그 영역의 90%다."""
SMALL_SCREEN_RATIO = 0.9


def initial_size(
    available_width: int, available_height: int, frame_width: int = 0, frame_height: int = 0
) -> tuple[int, int]:
    """쓸 수 있는 영역의 크기로 창 안쪽(틀을 뺀)의 처음 크기를 정한다.

    틀(제목 줄과 테두리)의 크기를 넣은 창이 영역에 들어갈 때만 1280 × 800이고, 아니면 영역의 90%다.
    어느 쪽이든 틀을 넣은 창이 영역 안에 든다.
    """
    width, height = INITIAL_SIZE
    if available_width < width + frame_width or available_height < height + frame_height:
        width = min(int(available_width * SMALL_SCREEN_RATIO), available_width - frame_width)
        height = min(int(available_height * SMALL_SCREEN_RATIO), available_height - frame_height)
    return max(width, 1), max(height, 1)


def _scroll_page(screen_id: ScreenId, screen: QWidget) -> QScrollArea:
    """화면 하나를 세로로 스크롤되는 자리에 담는다. 내용은 제 높이보다 작게 눌리지 않는다."""
    page = QScrollArea()
    page.setObjectName(SCROLL_PREFIX + screen_id.value)
    page.setFrameShape(QScrollArea.Shape.NoFrame)
    page.setWidgetResizable(True)
    page.setWidget(screen)
    return page


def status_line_text(context: UiContext) -> str:
    """아래 상태 줄: "판 v{판} · 자료 폴더 {경로}". 판 1.3.0부터 다음 예정 시각과 멈춤·처음 설정 전
    글은 상태 머리(`tradeBand`)에만 있다(화면 개편 명세 2절 A)."""
    return status_line(context.version, context.data_dir_display)


class MainWindow(QMainWindow):
    """창. 조립이 만든 값은 `apply`로 받고, 사용자의 동작은 `context.actions`로만 부른다.

    `actions`가 `None`이면 어느 동작도 부르지 않는다. `apply`는 Qt의 주 스레드에서만 부른다.
    """

    def __init__(self, context: UiContext) -> None:
        super().__init__()
        self._actions: UiActions | None = context.actions
        self._confirm: ConfirmHandler | None = None
        self._save_dialog: SaveDialogHandler | None = None

        # 조립이 보낸 것을 모아 둔 값. 화면은 이 값에서 매번 새로 그린다.
        self._phase = Phase.READY if self._actions is None else Phase.WAITING
        self._saved: SettingsView | None = None
        self._uninstall_message: Message | None = None
        self._first_settings_handled = False
        self._markets: MarketsView | None = None
        self._coin_views: dict[str, CoinView] = {}
        self._alerts: AlertsView | None = None
        self._webhooks: dict[AlertCategory, WebhookView] = {}
        self._delete_message: Message | None = None
        self._status_was_active = False
        self._hold_seen = False
        self._opening_status = False  # 사용자가 현황을 여는 중(열 탭을 정하기 전)
        self._markets_loading = False
        self._pending_saves: list[str] = []
        self._messages: dict[str, Message] = {}
        self._saved_message: Message | None = None
        """타이머가 지울 "저장했습니다." 글. 1 자리의 글이 이것일 때만 지운다."""
        self._showing: ScreenId | None = None
        self._ai_status: AiStatusView | None = None
        self._report_lists: dict[str, ReportListView] = {}
        self._report_views: dict[int, ReportView] = {}
        self._report_unreadable = False
        self._report_selected: int | None = None
        self._report_wanted: int | None = None
        """다른 화면에서 열 때 고를 `report_id`. 받은 목록에 있을 때만 쓴다."""
        self._trade_views: dict[str, CoinTradeView] = {}
        self._trade_status: TradeStatusView | None = None
        self._today: TodayView | None = None
        self._paper_today: TodayView | None = None
        """마지막 모의매매의 오늘 요약. 실거래가 도는 동안 모의매매 화면이 흐리게 보인다."""
        self._paper_trade_views: dict[str, CoinTradeView] = {}
        """마지막 모의매매의 코인 칸 값(같은 까닭)."""
        self._round_now: RoundNowView | None = None
        self._performance: PerformanceView | None = None
        self._last_save: dict[str, object] | None = None
        """마지막으로 부른 `save_settings`의 인자. 손절선 아래 확인 뒤 다시 저장할 때 쓴다."""
        self._accepted_below_stop: tuple[str, ...] = ()
        self._report_coins: tuple[str, ...] | None = None
        self._report_rounds_key: object = None
        self._account_view: AccountView | None = None
        self._account_visible = False
        """마지막으로 `account_visible`로 알린 값(M5 명세 3.15.4)."""
        self._live_status: LiveStatusView | None = None
        self._live_trade: LiveTradeView | None = None
        self._last_live_save: LiveTradeSettings | None = None
        self._restarting = False
        """처음부터 다시 시작을 누른 뒤 처음 설정을 다시 마칠 때까지(단계 화면이 공통 값을 숨김)."""
        self._restart_arrived = False
        self._restart_message: Message | None = None
        self._key_view: UpbitKeyView | None = None
        self._key_message: Message | None = None
        self._mode_message: Message | None = None
        self._live_asked = False
        """"실거래 켜기"를 눌러 `prepare_live_on`을 불렀고 `LiveConfirmView`를 기다린다."""
        self._live_turning = False
        """SCR-06-9를 확인해 `turn_live_on`을 불렀다(그 사이 `BelowStopView`가 올 수 있다)."""
        self._key_dialog: UpbitKeyDialog | None = None
        self._history_view: HistoryView | None = None
        self._history_pending = False
        """기록을 부르려 했는데 아직 부를 수 없었다(처음 설정 전이거나 설정을 읽기 전)."""

        self.setObjectName(WINDOW_NAME)
        self.setWindowTitle(WINDOW_TITLE)
        self.setWindowIcon(app_icon())  # 창과 트레이가 같은 그림이다(M4 명세 3.2.1)
        self.setStyleSheet(theme.app_stylesheet())

        stack = QStackedWidget()
        stack.setObjectName(STACK_NAME)
        self._help_screen = HelpScreen(guide_path())
        self._guide = self._help_screen.guide
        self._paper = PaperScreen(self._actions)
        self._first_setup = self._paper.setup  # 처음 설정의 단계 화면은 모의매매 화면 안에 있다
        self._settings = SettingsScreen()
        self._status = StatusScreen()
        self._live = LiveScreen(self._actions)
        self._reports = ReportScreen()
        self._history = HistoryScreen()
        self._account_screen = AccountScreen()
        screens: dict[ScreenId, QWidget] = {
            ScreenId.STATUS: self._status,
            ScreenId.PAPER: self._paper,
            ScreenId.LIVE: self._live,
            ScreenId.REPORTS: self._reports,
            ScreenId.HISTORY: self._history,
            ScreenId.ACCOUNT: self._account_screen,
            ScreenId.SETTINGS: self._settings,
            ScreenId.HELP: self._help_screen,
        }
        for screen_id in ScreenId:
            screen = screens.get(screen_id) or build_screen(screen_id)
            stack.addWidget(_scroll_page(screen_id, screen))
        self._stack = stack

        # 위쪽 두 줄(명세 2절 A): 1줄 상태 머리(화면 자리와 함께 넘기지 않고 늘 보인다), 2줄
        # 메뉴 줄.
        self._band = TradeBand()
        self._menu = MenuBar()
        self._menu.chosen.connect(self._on_menu_chosen)
        # 켰을 때는 도움말(맨 위가 사용 안내 1단계)이다. 처음 설정을 마쳤으면 설정을 읽은 뒤
        # 현황으로 간다.
        stack.setCurrentIndex(list(ScreenId).index(ScreenId.HELP))
        self._menu.set_current(ScreenId.HELP)
        head = QWidget()
        head.setObjectName(HEAD_NAME)
        head_layout = QVBoxLayout(head)
        head_layout.setContentsMargins(0, 0, 0, 0)
        head_layout.setSpacing(theme.FIELD_GAP)
        head_layout.addWidget(self._band)
        head_layout.addWidget(self._menu)

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(theme.FIELD_GAP, theme.FIELD_GAP, theme.FIELD_GAP, 0)
        layout.setSpacing(theme.FIELD_GAP)
        layout.addWidget(head)
        layout.addWidget(stack, 1)
        self.setCentralWidget(central)

        self._context = context
        status = QLabel(status_line_text(context))
        status.setObjectName(STATUS_LINE_NAME)
        status.setTextFormat(Qt.TextFormat.PlainText)
        self.statusBar().addWidget(status, 1)
        self._status_label = status

        self.setMinimumSize(*theme.MIN_WINDOW)  # 3.9: 1024 × 720보다 작게 줄지 않는다
        self._auto_size = QSize()
        self._fit_to_screen()
        self._frame_fitted = False

        self._tray: TrayPort | None = None
        self._tray_shown = False
        self._quitting = False
        self._setup_tray(context.tray)

        self._saved_timer = QTimer(self)
        self._saved_timer.setSingleShot(True)
        self._saved_timer.timeout.connect(self._clear_saved_message)

        self._first_setup.start_requested.connect(self._on_start)
        self._first_setup.key_submitted.connect(self._on_setup_key)
        self._first_setup.retry_requested.connect(self._retry_markets)
        self._first_setup.open_settings_requested.connect(
            lambda: select_screen(self, ScreenId.SETTINGS)
        )
        self._settings.save_requested.connect(self._on_settings_save)
        self._settings.uninstall_requested.connect(self._on_uninstall)
        self._paper.form.retry_requested.connect(self._retry_markets)
        self._live.set_form.retry_requested.connect(self._retry_markets)
        self._paper.save_requested.connect(self._on_paper_save)
        self._paper.pause_requested.connect(self._on_pause)
        self._paper.resume_requested.connect(self._on_resume_user)
        self._paper.restart_requested.connect(self._on_restart)
        self._live.pause_requested.connect(self._on_pause)
        self._live.resume_requested.connect(self._on_resume_user)
        self._help_screen.guide.start_requested.connect(lambda: self._open_screen(ScreenId.PAPER))
        self._guide.close_requested.connect(lambda: self._open_screen(ScreenId.STATUS))
        self._guide.go_requested.connect(self._on_guide_go)
        self._status.retry_requested.connect(self._retry_candles)
        self._status.report_requested.connect(self._open_report)
        self._reports.coin_chosen.connect(self._on_report_coin)
        self._reports.round_chosen.connect(self._on_report_round)
        self._live.key_set_requested.connect(self._on_key_set)
        self._live.key_delete_requested.connect(self._on_key_delete)
        self._live.live_on_requested.connect(self._on_live_on)
        self._live.live_off_requested.connect(self._on_live_off)
        self._live.save_requested.connect(self._on_live_save)
        self._paper.rounds_n_requested.connect(self._on_rounds_n)
        self._reports.mode_chosen.connect(self._on_report_mode)
        self._account_screen.refresh_requested.connect(self._on_account_refresh)
        self._account_screen.go_key_requested.connect(self._go_account_key)
        self._history.selection_changed.connect(self._on_history_selection)
        self._history.report_requested.connect(self._open_report)
        self._history.export_requested.connect(self._on_history_export)
        center = self._status.alert_center
        center.seen_requested.connect(self._on_seen)
        center.delete_alert_requested.connect(self._on_alert_delete)
        center.clear_requested.connect(self._on_alert_clear)
        center.save_webhook_requested.connect(self._on_webhook_save)
        center.delete_webhook_requested.connect(self._on_webhook_delete)
        center.send_test_requested.connect(self._on_send_test)
        center.go_requested.connect(self._go_alert)
        self._band.pause_requested.connect(self._on_pause)
        self._band.sell_all_requested.connect(self._on_sell_all)
        self._band.resume_user_requested.connect(self._on_resume_user)
        self._band.resume_error_requested.connect(self._on_resume_error)
        self._band.alerts_requested.connect(lambda: self._open_screen(ScreenId.STATUS))
        stack.currentChanged.connect(self._on_screen_changed)
        for index, screen_id in enumerate(ScreenId):
            shortcut = QShortcut(QKeySequence(f"Ctrl+{index + 1}"), self)
            shortcut.activated.connect(lambda sid=screen_id: self._open_screen(sid))
        f1 = QShortcut(QKeySequence(HELP_KEY), self)
        f1.activated.connect(self._open_help)

        self._install_go_paper()
        self._update()

    def _fit_to_screen(self, frame: QSize | None = None) -> None:
        """처음 크기와 자리를 화면의 쓸 수 있는 영역 안에 둔다(M2 명세 3.12.5의 처음 크기).

        `frame`은 제목 줄과 테두리가 더하는 크기다. 창이 보이기 전에는 모르므로 비워 두고, 처음 보일
        때 다시 맞춘다. 자리(`move`)는 틀을 넣은 창의 왼쪽 위다.
        """
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        frame = frame if frame is not None else QSize(0, 0)
        area = screen.availableGeometry()
        width, height = initial_size(area.width(), area.height(), frame.width(), frame.height())
        self.resize(width, height)
        self._auto_size = QSize(width, height)
        self.move(
            area.x() + (area.width() - width - frame.width()) // 2,
            area.y() + (area.height() - height - frame.height()) // 2,
        )

    def showEvent(self, event) -> None:
        """처음 보일 때 틀의 크기를 읽어 처음 크기를 다시 맞춘다(사용자가 바꾼 크기는 두고)."""
        super().showEvent(event)
        if self._tray is not None and not self._tray_shown:
            self._tray_shown = True  # 처음 설정을 마치기 전에도 창이 뜨면 아이콘이 생긴다
            self._tray.show_icon()
        self._notify_account_visible()
        if self._frame_fitted:
            return
        self._frame_fitted = True
        frame = self.frameGeometry().size() - self.geometry().size()
        if (frame.width() > 0 or frame.height() > 0) and self.size() == self._auto_size:
            self._fit_to_screen(frame)

    # --- 트레이(SCR-07. M4 명세 3.2) ---

    def _setup_tray(self, given: TrayPort | None) -> None:
        """`UiContext.tray`가 있으면 그것을, 없으면 시스템 트레이가 있을 때만 `TrayIcon`을 쓴다.
        트레이가 없으면 창을 닫을 때 프로그램이 끝난다(트레이 없이 숨으면 다시 열 길이 없다)."""
        tray = given
        if tray is None and QSystemTrayIcon.isSystemTrayAvailable():
            tray = TrayIcon()
        if tray is None or not tray.available():
            return
        self._tray = tray
        tray.on_open(self.bring_to_front)
        tray.on_quit(self._on_tray_quit)
        # 창이 숨은 채 다른 창을 닫아도 앱이 끝나지 않게 한다(앱 전체의 값)
        QApplication.setQuitOnLastWindowClosed(False)
        # Windows가 끝날 때는 확인 창 없이 끝난다(닫기가 숨기로 막히지 않게만 한다)
        app = QGuiApplication.instance()
        if app is not None:
            app.commitDataRequest.connect(self._on_session_end)
        self._refresh_tray_tooltip()

    def _on_session_end(self, _manager: object = None) -> None:
        self._quitting = True

    def _refresh_tray_tooltip(self) -> None:
        """ "Coin Report Trader · {모드} · {멈춤 상태}". 멈춤이 없으면 멈춤 상태를 뺀다."""
        if self._tray is None:
            return
        status = self._trade_status
        user = status is not None and status.user_paused
        error = status is not None and status.error_paused
        live = status is not None and status.mode is Mode.LIVE
        parts = [TRAY_TOOLTIP_NAME, BAND_MODE_LIVE if live else BAND_MODE_PAPER]
        if user and error:
            parts.append(BAND_PAUSE_BOTH)
        elif user:
            parts.append(BAND_PAUSE_USER)
        elif error:
            parts.append(BAND_PAUSE_ERROR)
        self._tray.set_tooltip(" · ".join(parts))

    def bring_to_front(self) -> None:
        """창을 앞으로 낸다. 숨었거나 최소화되어 있으면 `showNormal()`부터 한다(M4 명세 3.2.3).
        트레이의 "열기", 아이콘 두 번 누름, 한 번 더 켬이 모두 이 길이다."""
        if not self.isVisible() or self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_tray_quit(self) -> None:
        """메뉴의 "끝내기": 창이 숨어 있어도 SCR-06-8을 띄우고(창을 부모로 둔다), "확인"이면 끝낸다.
        걸어 둔 주문을 취소하거나 보유를 팔지 않는다. "취소"면 아무 일도 없다."""
        if self._ask_confirm(QUIT_TITLE, QUIT_BODY):
            self._quitting = True
            QApplication.quit()

    def closeEvent(self, event: QCloseEvent) -> None:
        """트레이가 있으면 닫기는 숨기다(풍선 알림 없이). 끝내는 길은 트레이의 "끝내기"와 Windows가
        끝날 때(`commitDataRequest`)뿐이다. 트레이가 없으면 지금처럼 끝난다."""
        if self._tray is not None and not self._quitting:
            event.ignore()
            self.hide()
            return
        super().closeEvent(event)

    def hideEvent(self, event) -> None:
        """트레이로 숨으면 계정 화면은 보이지 않는 것이다(M5 명세 3.15.4)."""
        super().hideEvent(event)
        self._notify_account_visible()

    def changeEvent(self, event) -> None:
        """창을 최소화하거나 되돌릴 때 계정 화면의 보임을 다시 알린다."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._notify_account_visible()

    def _notify_account_visible(self) -> None:
        """계정 화면이 골라져 있고 창이 최소화되거나 숨지 않았을 때만 '보인다'. 바뀔 때마다 한 번
        `account_visible`로 알린다(보이게 되면 읽기 한 번, 보이지 않으면 읽지 않는다)."""
        visible = (
            self._actions is not None
            and self.isVisible()
            and not self.isMinimized()
            and current_screen(self) is ScreenId.ACCOUNT
        )
        if visible == self._account_visible:
            return
        self._account_visible = visible
        if self._actions is not None:
            self._actions.account_visible(visible)

    # --- 바깥에서 쓰는 것 ---

    def apply(self, update: UiUpdate) -> None:
        """조립이 보낸 값을 받는다. 이 화면이 다루지 않는 값은 아무 일도 하지 않는다."""
        if isinstance(update, SettingsView):
            self._on_settings_view(update)
        elif isinstance(update, MarketsView):
            self._on_markets_view(update)
        elif isinstance(update, CoinView):
            self._on_coin_view(update)
        elif isinstance(update, AlertsView):
            self._alerts = update
            self._update()
        elif isinstance(update, WebhookView):
            self._webhooks[update.category] = update
            self._update()
        elif isinstance(update, SaveResult):
            self._on_save_result(update)
        elif isinstance(update, AiStatusView):
            self._ai_status = update
            self._update()
        elif isinstance(update, ReportListView):
            self._on_report_list(update)
        elif isinstance(update, ReportView):
            self._on_report_view(update)
        elif isinstance(update, CoinTradeView):
            self._trade_views[update.market] = update  # 코인 칸과 보유 코인을 뺄 때의 확인(3.11.4)
            if self._mode() is Mode.PAPER:
                self._paper_trade_views[update.market] = update
            self._update()
        elif isinstance(update, BelowStopView):
            self._on_below_stop(update)
        elif isinstance(update, TradeStatusView):
            self._trade_status = update
            self._refresh_tray_tooltip()
            self._update()
        elif isinstance(update, TodayView):
            self._today = update
            if self._mode() is Mode.PAPER:
                self._paper_today = update
            self._update()
        elif isinstance(update, RoundNowView):
            self._round_now = update
            self._update()
        elif isinstance(update, PerformanceView):
            self._performance = update
            self._update()
        elif isinstance(update, HistoryView):
            self._history_view = update
            self._update()
        elif isinstance(update, AccountView):
            self._account_view = update
            self._update()
        elif isinstance(update, LiveStatusView):
            self._live_asked = False  # 막힌 까닭이 왔으면 확인 창 없이 끝난 것이다
            self._live_status = update
            self._update()
        elif isinstance(update, LiveTradeView):
            self._live_trade = update
            self._live.load_settings(update.settings, saved=update.saved)
            self._update()
        elif isinstance(update, LiveConfirmView):
            self._on_live_confirm(update)
        elif isinstance(update, CoinQuoteListView):
            self._first_setup.set_quotes(
                update
            )  # 코인 표의 시세(처음 설정 명세 3.3). 저장하지 않는다
            self._paper.form.set_quotes(update)
            self._live.set_form.set_quotes(update)
        elif isinstance(update, UpbitKeyView):
            self._key_view = update
            self._key_message = Message(update.message, Tone.WARNING) if update.message else None
            self._update()

    def set_confirm_handler(self, handler: ConfirmHandler | None) -> None:
        """확인 창 대신 `handler(제목, 본문)`을 부르게 한다. `None`이면 진짜 확인 창을 띄운다.

        시험이 모달 창에서 멈추지 않고 "확인"이나 "취소"를 고르는 길이다.
        """
        self._confirm = handler
        # 단계 화면의 확인 창("모든 코인에 같게")도 같은 길을 거친다(M4 명세 3.2.2). 처리가 없으면
        # 단계가 `ask_confirm`을 직접 부른다.
        steps_handler = None if handler is None else lambda title, body, _ok: handler(title, body)
        self._first_setup.set_confirm_handler(steps_handler)
        self._paper.form.set_confirm_handler(steps_handler)
        self._live.set_form.set_confirm_handler(steps_handler)
        self._settings.set_confirm_handler(steps_handler)

    def set_save_dialog_handler(self, handler: SaveDialogHandler | None) -> None:
        """파일 저장 창 대신 `handler(처음 이름)`을 부르게 한다. `None`이면 진짜 저장 창을 띄운다.

        시험이 모달 창에서 멈추지 않고 경로를 고르거나(경로를 돌려줌) 취소하는(빈 글) 길이다.
        """
        self._save_dialog = handler

    # --- 조립이 보낸 값 ---

    def _on_settings_view(self, view: SettingsView) -> None:
        if view.state is LoadState.FAILED:
            # 읽은 적이 있으면 마지막으로 읽은 값을 그대로 둔다. 켤 때 읽지 못한 때만 이 모습이다.
            if self._saved is None:
                self._phase = Phase.UNREADABLE
                self._update()
            return
        old = self._saved
        self._saved = view
        self._phase = Phase.READY
        key = (
            view.coins,
            view.retention_days,
            view.first_setup_done,
            view.candle_unit,
            view.candle_count,
            view.autostart,
            view.ai_choices,
            view.trade,
            view.live,
        )
        old_key = (
            None
            if old is None
            else (
                old.coins,
                old.retention_days,
                old.first_setup_done,
                old.candle_unit,
                old.candle_count,
                old.autostart,
                old.ai_choices,
                old.trade,
                old.live,
            )
        )
        if key != old_key:
            self._first_setup.load_saved(view)
            self._paper.form.load_saved(view)
            self._settings.load_saved(view)
            if self._live_trade is None:  # `LiveTradeView`가 오기 전에는 저장된 값에서 만든다
                self._live.load_settings(
                    LiveTradeSettings(
                        view.coins, view.candle_unit, view.trade, view.live or LiveSettings()
                    ),
                    saved=view.live is not None,
                )
        if self._restarting:
            if not view.first_setup_done:
                self._restart_arrived = True
            elif self._restart_arrived:
                self._restarting = False  # 다시 시작한 처음 설정을 마쳤다
                self._restart_arrived = False
        self._settings.set_autostart_state(view.autostart_supported, view.autostart_error)
        # 고른 코인에 없는 코인의 마지막 `CoinView`는 버린다(다시 고르면 새 값이 올 때까지
        # "불러오는 중").
        self._coin_views = {m: v for m, v in self._coin_views.items() if m in view.coins}
        if not self._first_settings_handled:
            self._first_settings_handled = True
            if view.first_setup_done:
                select_screen(self, ScreenId.STATUS)
        elif view.first_setup_done and ORIGIN_START in self._pending_saves:
            select_screen(self, ScreenId.STATUS)
        self._update()

    def _on_markets_view(self, view: MarketsView) -> None:
        self._markets = view
        if view.state is not LoadState.LOADING:
            self._markets_loading = False
        if view.state is LoadState.READY:
            self._first_setup.set_markets(view.markets)
            self._paper.form.set_markets(view.markets)
            self._live.set_form.set_markets(view.markets)
        self._update()

    def _on_coin_view(self, view: CoinView) -> None:
        # 첫 `SettingsView`가 온 뒤에는 고른 코인의 값만 받는다. 그 전에 온 것은 두었다가
        # 그때 거른다.
        if self._saved is not None and view.market not in self._saved.coins:
            return
        self._coin_views[view.market] = view
        self._update()

    def _on_save_result(self, result: SaveResult) -> None:
        if result.target == SAVE_TARGET_ALERT_DELETE:
            # 지우기의 결과: 지우지 못했으면 알림센터 아래에 경고 색으로 보이고, 지웠으면 지운다.
            failed = not result.ok and bool(result.message)
            self._delete_message = Message(result.message, Tone.WARNING) if failed else None
            self._update()
            return
        if result.target == SAVE_TARGET_UPBIT_KEY:
            # 키 넣기와 지우기의 결과: 묶음 아래의 글. 키의 값은 이 값에도 들지 않는다.
            self._key_message = (
                Message(result.message, Tone.NORMAL if result.ok else Tone.WARNING)
                if result.message
                else None
            )
            self._update()
            return
        if result.target == SAVE_TARGET_LIVE_ON:
            self._live_turning = False
            self._mode_message = (
                Message(result.message, Tone.NORMAL if result.ok else Tone.WARNING)
                if result.message
                else None
            )
            self._update()
            return
        if result.target == SAVE_TARGET_EXPORT:
            self._history.set_export_result(result)  # 단추 아래의 결과 글(M3 명세 3.15.2)
            return
        if result.target == SAVE_TARGET_REPORT:
            # 보고서를 읽지 못함: 오른쪽에 글 하나가 보인다. 다시 고르면 다시 부른다(3.12.1).
            if not result.ok:
                self._report_unreadable = True
                self._update()
            return
        if result.target == SAVE_TARGET_PAPER_RESTART:
            # 다시 시작이 끝나지 못했다(성공은 `SettingsView`로 온다. 설정 위치 명세 3.6).
            if not result.ok:
                self._restarting = False
                self._restart_arrived = False
                text = result.message or PAPER_RESTART_FAILED
                self._restart_message = Message(text, Tone.WARNING)
            else:
                self._restart_message = None
            self._update()
            return
        if result.target == SAVE_TARGET_UNINSTALL:
            self._on_uninstall_result(result)
            return
        if result.target != SAVE_TARGET_SETTINGS:
            return
        if self._pending_saves:
            origin = self._pending_saves.pop(0)
        else:
            shown = current_screen(self)
            if shown in (ScreenId.SETTINGS, ScreenId.PAPER, ScreenId.LIVE):
                origin = shown  # 저장을 보낸 적이 없으면 보이는 화면의 결과로 본다
            else:
                origin = ScreenId.PAPER if self._first_setup_done() else ORIGIN_START
        self._messages.pop(origin, None)
        self._saved_timer.stop()
        self._saved_message = None
        self._last_save = None
        self._last_live_save = None
        self._accepted_below_stop = ()
        # 받지 않는 값의 글은 걸린 칸 아래에 보인다(비어 있으면 이전 글을 걷는다. 3.11.2).
        if origin == ORIGIN_START:
            self._first_setup.show_errors(result.field_errors)
            self._first_setup.finish_start()  # 결과가 왔으니 오류면 다시 누를 수 있다
        elif origin == ScreenId.LIVE:
            self._live.show_errors(result.field_errors)
        elif origin == ScreenId.PAPER:
            self._paper.form.show_errors(result.field_errors)
        else:
            self._settings.show_errors(result.field_errors)
        if result.ok:
            if origin == ORIGIN_START:
                select_screen(self, ScreenId.STATUS)
            elif result.message:
                self._saved_message = Message(result.message, Tone.NORMAL)
                self._messages[origin] = self._saved_message
                self._saved_timer.start(SAVED_MESSAGE_MS)
        elif result.message:
            self._messages[origin] = Message(result.message, Tone.WARNING)
        self._update()

    def _clear_saved_message(self) -> None:
        # 타이머를 켠 "저장했습니다." 글만 지운다. 1 자리가 그 사이 경고 글로 바뀌었으면 둔다.
        for origin in (ScreenId.SETTINGS, ScreenId.PAPER, ScreenId.LIVE):
            shown = self._messages.get(origin)
            if shown is not None and shown is self._saved_message:
                del self._messages[origin]
        self._saved_message = None
        self._update()

    # --- 사용자의 동작 ---

    def _on_start(self, result: SetupResult) -> None:
        """S9의 "모의매매 시작": 모든 단계의 값을 코인마다 값으로 한 번 저장한다(3.8)."""
        sent = self._submit(
            ORIGIN_START,
            result.coins,
            result.retention_days,
            result.candle_unit,
            trade=result.trade,
        )
        if not sent:
            self._first_setup.finish_start()  # 보내지 못했으면 단추를 다시 연다

    def _on_setup_key(self, access: str, secret: str, created: date) -> None:
        """S8의 "키 넣기": 키 받기로만 넘긴다(3.7. 화면에 남기지 않는다)."""
        self._on_key_chosen(access, secret, created)

    def _on_uninstall(self) -> None:
        """ "프로그램 지우기…"를 눌렀다(프로그램 지우기 명세 3.6): 막힘이 있으면 "지금은 지울 수
        없습니다" 창, 없으면 확인 창. 확인 창의 "지우기"만 `start_uninstall`을 부른다."""
        saved = self._saved
        if self._actions is None or saved is None or self._phase is not Phase.READY:
            return
        self._uninstall_message = None
        block = saved.uninstall_block
        if block is not None:
            ask_uninstall_blocked(self, UNINSTALL_BLOCK_TEXTS[block])
            self._update()
            return
        program_dir = os.path.dirname(os.path.abspath(sys.executable))
        delete_data = ask_uninstall(self, program_dir, self._context.data_dir_display)
        self._update()
        if delete_data is not None:
            self._actions.start_uninstall(delete_data)

    def _on_uninstall_result(self, result: SaveResult) -> None:
        """지우기를 시작하지 못했다. 막힘 글이면 "지금은 지울 수 없습니다" 창, 그 밖의 글은 단추
        아래에 보인다."""
        text = result.message
        if result.ok or not text:
            self._uninstall_message = None
        elif text in UNINSTALL_BLOCK_TEXTS.values():
            self._uninstall_message = None
            ask_uninstall_blocked(self, text)
        else:
            self._uninstall_message = Message(text, Tone.WARNING)
        self._update()

    def _on_settings_save(self, days: int, autostart: bool | None, backup_days: int) -> None:
        """설정 화면의 "저장": 공통 값(알림 보관 기간, DB 백업, 윈도우 시작 시 실행)만 바꾸고
        나머지는 마지막으로 받은 값 그대로 넘긴다(설정 위치 명세 3.3. 두 화면의 저장이 서로 덮지
        않는다)."""
        saved = self._saved
        if saved is None:
            return
        shrinking = saved.retention_days is not None and days < saved.retention_days
        if shrinking and not self._ask_confirm(
            RETENTION_SHRINK_TITLE, retention_shrink_body(saved.retention_days, days)
        ):
            return
        trade = (
            dataclasses.replace(saved.trade, backup_days=backup_days)
            if saved.trade is not None
            else None
        )
        self._submit(ScreenId.SETTINGS, saved.coins, days, saved.candle_unit, autostart, trade)

    def _on_paper_save(
        self, coins: tuple[str, ...], days: int, unit: CandleUnit | None, trade: TradeSettings
    ) -> None:
        """모의매매 화면의 설정 묶음 "저장": 공통 값은 마지막으로 받은 값 그대로 넘긴다."""
        # 가상 보유가 있는 코인을 빼면 SCR-06-6(3.11.4). 하나라도 "취소"면 아무것도 저장하지 않는다.
        for market in self._removed_held_coins(coins):
            if not self._ask_confirm(HOLDING_REMOVE_TITLE, holding_remove_body(coin_label(market))):
                return
        self._submit(ScreenId.PAPER, coins, days, unit, None, trade)

    def _on_live_save(self, settings: LiveTradeSettings) -> None:
        """매매(실거래) 화면의 설정 묶음 "저장": `save_live_settings`(설정 위치 명세 3.8). 결과는
        `SaveResult`(`target`은 settings)로 온다."""
        if self._actions is None or self._phase is not Phase.READY or not self._first_setup_done():
            return
        self._messages.pop(ScreenId.LIVE, None)
        self._saved_timer.stop()
        self._saved_message = None
        self._pending_saves.append(ScreenId.LIVE)
        self._last_save = None
        self._last_live_save = settings
        self._accepted_below_stop = ()
        self._actions.save_live_settings(settings)
        self._update()

    def _on_restart(self) -> None:
        """ "처음부터 다시 시작": 확인 창(SCR-06-13) 뒤에 `restart_paper_setup`을 부른다."""
        if self._actions is None or self._phase is not Phase.READY:
            return
        if not self._ask_confirm(
            RESTART_CONFIRM_TITLE, RESTART_CONFIRM_BODY, RESTART_CONFIRM_OK, "paperRestartConfirm"
        ):
            return
        self._restart_message = None
        self._restarting = True
        self._restart_arrived = False
        self._actions.restart_paper_setup()
        self._update()

    def _on_guide_go(self, menu: str) -> None:
        target = {
            "Paper": ScreenId.PAPER,
            "Live": ScreenId.LIVE,
            "Status": ScreenId.STATUS,
            "Settings": ScreenId.SETTINGS,
        }.get(menu)
        if target is not None:
            self._open_screen(target)

    def _removed_held_coins(self, coins: tuple[str, ...]) -> list[str]:
        if self._saved is None:
            return []
        held = []
        for market in self._saved.coins:
            view = self._trade_views.get(market)
            holding = view.holding if view is not None else None
            if market not in coins and holding is not None and holding.qty > 0:
                held.append(market)
        return held

    def _submit(
        self,
        origin: str,
        coins: tuple[str, ...],
        days: int,
        unit: CandleUnit | None,
        autostart: bool | None = None,
        trade: TradeSettings | None = None,
        live: LiveSettings | None = None,
    ) -> bool:
        """저장을 부른다. 코인마다 값은 `trade.coin_settings`로만 넘긴다(전체 하나의 봉 개수와
        모델·노력의 인자는 쓰지 않는다. 처음 설정 명세 3.4, 3.11). 보냈으면 `True`."""
        first_setup = origin == ORIGIN_START
        if (
            self._actions is None
            or self._phase is not Phase.READY
            or first_setup is self._first_setup_done()
        ):
            return False
        self._messages.pop(origin, None)
        if origin != ORIGIN_START:
            self._saved_timer.stop()
            self._saved_message = None
        self._pending_saves.append(origin)
        extra: dict[str, object] = {}
        if autostart is not None:  # 쓸 수 없으면 넘기지 않는다(M1 명세 3.16.1)
            extra["autostart"] = autostart
        if trade is not None:  # 매매 칸이 있을 때만 넘긴다(M3 명세 3.11.2)
            extra["trade"] = trade
        if live is not None:  # 실거래 설정 칸을 채웠을 때만 넘긴다(M5 명세 3.7.5)
            extra["live"] = live
        self._last_save = {
            "coins": coins,
            "retention_days": days,
            "first_setup": first_setup,
            "candle_unit": unit,
            **extra,
        }
        self._accepted_below_stop = ()
        self._last_live_save = None
        self._actions.save_settings(
            coins,
            days,
            first_setup=first_setup,
            candle_unit=unit,
            **extra,  # type: ignore[arg-type]
        )
        self._update()
        return True

    def _on_below_stop(self, view: BelowStopView) -> None:
        """손절선 아래인 보유(3.11.4): 저장하지 않고 SCR-06-5를 띄운다. "확인"이면 그 코인을
        `accept_below_stop`에 넣어 다시 저장하고, "취소"면 아무것도 저장하지 않고 고친 값은 칸에
        남긴다(그 뒤의 모습은 M3 명세 7절의 물을 것 2)."""
        if self._live_turning and self._actions is not None:
            # 실거래를 켜는 중의 손절선 아래 보유(M5 명세 3.7.2의 뒤 차례 2): "취소"면 켜지 않는다.
            if not self._ask_confirm(BELOW_STOP_TITLE, self._below_stop_text(view)):
                self._live_turning = False
                self._update()
                return
            self._actions.turn_live_on()
            return
        live_pending = self._last_live_save
        if live_pending is not None and self._actions is not None:
            if not self._ask_confirm(BELOW_STOP_TITLE, self._below_stop_text(view)):
                if self._pending_saves:
                    self._pending_saves.pop(0)
                self._last_live_save = None
                self._accepted_below_stop = ()
                self._update()
                return
            if view.market not in self._accepted_below_stop:
                self._accepted_below_stop = (*self._accepted_below_stop, view.market)
            self._actions.save_live_settings(
                live_pending, accept_below_stop=self._accepted_below_stop
            )
            return
        pending = self._last_save
        if pending is None or self._actions is None:
            return
        body = below_stop_body(
            coin_label(view.market),
            calc_price_text(view.avg_price),
            price_text(view.price),
            calc_price_text(view.stop_line),
        )
        if not self._ask_confirm(BELOW_STOP_TITLE, body):
            if self._pending_saves:
                self._pending_saves.pop(0)
            self._last_save = None
            self._accepted_below_stop = ()
            self._update()
            return
        if view.market not in self._accepted_below_stop:
            self._accepted_below_stop = (*self._accepted_below_stop, view.market)
        arguments = dict(pending)
        coins = arguments.pop("coins")
        days = arguments.pop("retention_days")
        self._actions.save_settings(
            coins,  # type: ignore[arg-type]
            days,  # type: ignore[arg-type]
            accept_below_stop=self._accepted_below_stop,
            **arguments,  # type: ignore[arg-type]
        )

    def _below_stop_text(self, view: BelowStopView) -> str:
        return below_stop_body(
            coin_label(view.market),
            calc_price_text(view.avg_price),
            price_text(view.price),
            calc_price_text(view.stop_line),
        )

    # --- 업비트 키와 모드(M5 명세 3.8, 3.11) ---

    def _today_kst(self) -> date:
        return datetime.now(KST).date()

    def _mode(self) -> Mode:
        """지금 모드: 상태 띠의 값(`TradeStatusView.mode`)이 있으면 그것, 없으면 `LiveStatusView`의
        것, 둘 다 없으면 모의매매다."""
        if self._trade_status is not None:
            return self._trade_status.mode
        if self._live_status is not None:
            return self._live_status.mode
        return Mode.PAPER

    def _settings_mode(self) -> Mode:
        """설정 화면이 보이는 모드. 모드를 바꾸는 쪽이므로 `LiveStatusView`가 있으면 그것을 먼저
        본다."""
        if self._live_status is not None:
            return self._live_status.mode
        return self._mode()

    def _on_key_set(self) -> None:
        """ "키 넣기": 키 넣기 창을 연다(모달). 저장하면 `save_upbit_key`를 부른다."""
        if self._actions is None or self._phase is not Phase.READY:
            return
        dialog = UpbitKeyDialog(self, self._today_kst())
        dialog.key_chosen.connect(self._on_key_chosen)
        dialog.finished.connect(lambda _result, d=dialog: self._drop_key_dialog(d))
        self._key_dialog = dialog
        dialog.open()

    def _drop_key_dialog(self, dialog: UpbitKeyDialog) -> None:
        if self._key_dialog is dialog:
            self._key_dialog = None
        dialog.deleteLater()

    def _on_key_chosen(self, access: str, secret: str, created: date) -> None:
        if self._actions is None:
            return
        self._key_message = None
        self._actions.save_upbit_key(access, secret, created)
        self._update()

    def _on_key_delete(self) -> None:
        """ "키 지우기": SCR-06-11 뒤에 지운다."""
        if self._actions is None or self._phase is not Phase.READY:
            return
        if not self._ask_confirm(
            KEY_DELETE_CONFIRM_TITLE, KEY_DELETE_CONFIRM_BODY, KEY_DELETE_CONFIRM_OK
        ):
            return
        self._key_message = None
        self._actions.delete_upbit_key()
        self._update()

    def _on_live_on(self) -> None:
        """ "실거래 켜기": `prepare_live_on`을 부른다. 통과하면 `LiveConfirmView`가 와서 SCR-06-9가
        뜬다."""
        if self._actions is None or self._phase is not Phase.READY:
            return
        self._mode_message = None
        self._live_asked = True
        self._actions.prepare_live_on()
        self._update()

    def _on_live_confirm(self, view: LiveConfirmView) -> None:
        """SCR-06-9: "실거래 켜기"를 눌렀을 때만 `turn_live_on`을 부른다. "취소"면 그대로
        모의매매다."""
        if not self._live_asked or self._actions is None:
            return
        self._live_asked = False
        if self._confirm is not None:
            confirmed = self._confirm(LIVE_CONFIRM_TITLE, LIVE_CONFIRM_BODY)
        else:
            confirmed = ask_live_confirm(self, view)
        if not confirmed:
            return
        self._live_turning = True
        self._actions.turn_live_on()

    def _on_rounds_n(self, n: int) -> None:
        """설정 화면에서 고른 N을 저장하게 한다(모의매매에서만 칸이 켜진다)."""
        if self._actions is None or self._phase is not Phase.READY:
            return
        self._actions.save_live_rounds_n(n)

    def _on_live_off(self) -> None:
        """ "모의매매로 바꾸기": SCR-06-10 뒤에 `turn_live_off`를 부른다."""
        if self._actions is None or self._phase is not Phase.READY:
            return
        if not self._ask_confirm(
            LIVE_OFF_CONFIRM_TITLE, LIVE_OFF_CONFIRM_BODY, LIVE_OFF_CONFIRM_OK
        ):
            return
        self._mode_message = None
        self._actions.turn_live_off()
        self._update()

    def _on_pause(self) -> None:
        """ "멈춤": 확인 창 없이 바로 멈춘다(M3 명세 3.10.1)."""
        if self._actions is not None:
            self._actions.pause()

    def _on_sell_all(self) -> None:
        """ "멈추고 전량 매도": 확인 창 "모두 팔까요?"(판 1.3.0 S9, 화면 설계서 20.7)에서
        "모두 팔기"를 고를 때만 `pause_and_sell_all()`(M3 명세 3.10.3)을 부른다. 모의매매와
        실거래가 같은 창이다."""
        if self._actions is None:
            return
        body = sell_all_body(self._sell_all_lines())
        if self._confirm is not None:
            confirmed = self._confirm(SELL_ALL_TITLE, body)
        else:
            confirmed = ask_sell_all(self, SELL_ALL_TITLE, body)
        if confirmed:
            self._actions.pause_and_sell_all()

    def _sell_all_lines(self) -> tuple[str, ...]:
        """고른 코인 차례로, 보유가 있는 코인마다 팔 수량과 지금 가격 기준 예상 금액의 한 줄.

        팔 수량은 보유 전체다(전량 매도는 프로그램이 건 주문을 먼저 취소한다). 예상 금액은 그
        수량 × 지금 모드의 코인 칸이 받은 현재가이고 원 아래를 버린다. 보유가 없는 코인은 빼고,
        코인 칸의 값이 아직 오지 않은 코인은 "보유를 아직 읽지 못했어요"로 보인다.
        """
        coins = self._saved.coins if self._saved is not None else ()
        lines: list[str] = []
        for market in coins:
            coin = coin_label(market)
            view = self._trade_views.get(market)
            if view is None:
                lines.append(sell_all_coin_line(coin, None, None, None))
                continue
            holding = view.holding
            if holding is None or holding.qty <= 0:
                continue
            qty = holding.qty
            price = view.price
            amount = money_text(qty * price) if price is not None else None
            lines.append(
                sell_all_coin_line(
                    coin,
                    account_qty_text(qty),
                    price_text(price) if price is not None else None,
                    amount,
                    dust=view.dust,
                )
            )
        return tuple(lines)

    def _on_resume_user(self) -> None:
        if self._actions is not None:
            self._actions.resume_user()

    def _on_resume_error(self) -> None:
        if self._actions is not None:
            self._actions.resume_error()

    def _on_menu_chosen(self, screen_id: ScreenId) -> None:
        """사용자가 메뉴 줄의 메뉴를 눌렀다. 현황이면 보지 않은 알림이 있는 맨 앞 탭을 연다."""
        self._open_screen(screen_id)

    def _on_seen(self, ids: object) -> None:
        if self._actions is not None:
            self._actions.mark_seen(tuple(ids))  # type: ignore[arg-type]

    def _on_alert_delete(self, alert_id: int) -> None:
        if self._actions is None:
            return
        if self._ask_confirm(ALERT_DELETE_TITLE, ALERT_DELETE_BODY):
            self._delete_message = None
            self._actions.delete_alert(alert_id)
            self._update()

    def _on_alert_clear(self, category: AlertCategory, count: int) -> None:
        if self._actions is None:
            return
        title = ALERT_CATEGORY_TITLES[category]
        if self._ask_confirm(ALERT_CLEAR_TITLE, alert_clear_body(title, count)):
            self._delete_message = None
            self._actions.clear_alerts(category)
            self._update()

    def _on_webhook_save(self, category: AlertCategory, url: str) -> None:
        if self._actions is not None:
            self._actions.save_webhook(category, url)

    def _on_webhook_delete(self, category: AlertCategory) -> None:
        if self._actions is None:
            return
        title = ALERT_CATEGORY_TITLES[category]
        if self._ask_confirm(WEBHOOK_DELETE_TITLE, webhook_delete_body(title)):
            self._status.alert_center.mark_delete_requested(category)
            self._actions.delete_webhook(category)

    def _on_send_test(self, category: AlertCategory) -> None:
        if self._actions is not None:
            self._actions.send_test(category)

    def _retry_markets(self) -> None:
        self._request_markets()
        self._update()

    def _retry_candles(self) -> None:
        # 첫 `SettingsView` 전, 처음 설정 전, 설정을 읽지 못했을 때는 단추가 보이지 않고
        # 부르지 않는다.
        if self._actions is None or self._phase is not Phase.READY or not self._first_setup_done():
            return
        self._actions.retry_candles()

    def _ask_confirm(
        self, title: str, body: str, ok_text: str | None = None, ok_name: str | None = None
    ) -> bool:
        if self._confirm is not None:
            return self._confirm(title, body)
        if ok_text is None:
            return ask_confirm(self, title, body)
        if ok_name is None:
            return ask_confirm(self, title, body, ok_text)
        return ask_confirm(self, title, body, ok_text, ok_name)

    def _request_markets(self) -> None:
        if self._actions is None:
            return
        self._markets_loading = True
        self._actions.refresh_markets()

    def _on_screen_changed(self, index: int) -> None:
        self._menu.set_current(list(ScreenId)[index])
        if list(ScreenId)[index] is ScreenId.HELP:
            self._guide.reset()  # 나갔다 다시 오면 1단계부터 보인다(설정 위치 명세 3.14)
        elif list(ScreenId)[index] is ScreenId.REPORTS:
            self._request_reports()  # 보고서 화면이 보일 때 부른다(M2 명세 3.12.1)
        elif list(ScreenId)[index] is ScreenId.HISTORY:
            self._history.reset_day()  # 처음에는 오늘(M3 명세 3.17.4)
            self._request_history()  # 화면을 열 때 지금 고른 것으로 한 번 부른다
        self._notify_account_visible()  # 계정 화면을 고르거나 떠날 때(M5 명세 3.15.4)
        self._update()

    # --- 계정 화면(M5 명세 3.15) ---

    def _account_state(self) -> AccountState:
        """처음 설정 전이면 그 상태, 값이 오면 그 값의 상태, 오기 전이면 키가 없는지 본다."""
        if not self._first_setup_done():
            return AccountState.BEFORE_SETUP
        if self._account_view is not None:
            return self._account_view.state
        if self._key_view is not None and not self._key_view.present:
            return AccountState.NO_KEY
        return AccountState.LOADING

    def _render_account(self) -> None:
        state = self._account_state()
        view = (
            self._account_view
            if state
            not in (
                AccountState.BEFORE_SETUP,
                AccountState.NO_KEY,
                AccountState.LOADING,
            )
            else None
        )
        self._account_screen.render(state=state, view=view)

    def _on_account_refresh(self) -> None:
        """ "새로 고침": 읽는 중이면 단추가 흐려 눌리지 않는다."""
        if self._actions is not None and self._phase is Phase.READY:
            self._actions.refresh_account()

    def _go_account_key(self) -> None:
        """ "업비트 키 넣으러 가기": 매매(실거래) 화면의 '업비트 키' 묶음으로 간다."""
        select_screen(self, ScreenId.LIVE)
        self._scroll_page_to(self._live, self._live.key_widget())

    # --- 보고서 화면(M2 명세 3.12.1) ---

    def _reports_ready(self) -> bool:
        return (
            self._actions is not None
            and self._phase is Phase.READY
            and self._first_setup_done()
            and self._reports.chosen_market() is not None
        )

    def _request_reports(self) -> None:
        """고른 코인의 회차 목록을 부른다. 다시 부르는 것이므로 읽지 못함의 글은 걷는다."""
        if not self._reports_ready():
            return
        market = self._reports.chosen_market()
        if market is None or self._actions is None:
            return
        self._report_unreadable = False
        chosen = self._reports.chosen_mode()
        if chosen is self._mode():
            self._actions.load_reports(market)
        else:  # 지금 모드가 아닌 기록(M5 명세 3.11)
            self._actions.load_reports(market, mode=chosen)

    def _request_report(self, report_id: int) -> None:
        if self._actions is None or self._phase is not Phase.READY:
            return
        self._report_unreadable = False
        self._actions.load_report(report_id)

    def _on_report_coin(self, _market: str) -> None:
        """사용자가 코인을 골랐다."""
        self._report_selected = None
        self._report_wanted = None
        self._request_reports()
        self._update()

    def _on_report_mode(self, _mode: object) -> None:
        """ "모의매매 기록" / "실거래 기록"을 골랐다: 받아 둔 목록과 보고서를 버리고 다시 부른다."""
        self._clear_report_cache()
        self._request_reports()
        self._update()

    def _clear_report_cache(self) -> None:
        self._report_lists = {}
        self._report_views = {}
        self._report_selected = None
        self._report_wanted = None
        self._report_rounds_key = None

    def _on_report_round(self, report_id: int) -> None:
        """사용자가 회차를 골랐다."""
        self._report_selected = report_id
        self._report_wanted = None
        self._request_report(report_id)
        self._update()

    def _on_report_list(self, view: ReportListView) -> None:
        old = self._report_lists.get(view.market)
        self._report_lists[view.market] = view
        shown = current_screen(self) is ScreenId.REPORTS
        if shown and view.market == self._reports.chosen_market() and view.state is LoadState.READY:
            self._choose_round(view, old)
        self._update()

    def _choose_round(self, view: ReportListView, old: ReportListView | None) -> None:
        """받은 목록에서 볼 회차를 정한다. 주어진 번호(다른 화면에서 열 때)가 있으면 그것, 없으면
        보던 것, 그것도 없으면 맨 위다. 보던 줄의 `state`가 바뀌면 보고서를 다시 부른다."""
        ids = {item.report_id: item for item in view.items}
        if not ids:
            self._report_selected = None
            return
        if self._report_wanted in ids:
            chosen = self._report_wanted
        elif self._report_selected in ids:
            chosen = self._report_selected
        else:
            chosen = view.items[0].report_id
        self._report_wanted = None
        previous = self._report_selected
        changed = chosen != previous
        if not changed and old is not None:
            before = next((i for i in old.items if i.report_id == chosen), None)
            changed = before is None or before.state != ids[chosen].state
        self._report_selected = chosen
        if changed:
            self._request_report(chosen)

    def _on_report_view(self, view: ReportView) -> None:
        self._report_views[view.report_id] = view
        if view.report_id == self._report_selected:
            self._report_unreadable = False
        self._update()

    def _open_report(self, market: str, report_id: int | None = None) -> None:
        """다른 화면에서 보고서 화면을 연다: 그 코인을 고르고 목록을 부른다. `report_id`가 받은
        목록에 있으면 그 줄을, 아니면 맨 위 줄을 고른다."""
        self._reports.choose_market(market)
        self._report_selected = None
        self._report_wanted = report_id
        if current_screen(self) is ScreenId.REPORTS:
            self._request_reports()
            self._update()
        else:
            select_screen(self, ScreenId.REPORTS)

    # --- 기록 화면(M3 명세 3.15, 3.17.4) ---

    def _history_ready(self) -> bool:
        return self._actions is not None and self._phase is Phase.READY and self._first_setup_done()

    def _request_history(self) -> None:
        """지금 고른 탭, 코인, 날짜로 `load_history`를 부른다. 아직 부를 수 없으면 벼른다."""
        if not self._history_ready() or self._actions is None:
            self._history_pending = True
            return
        self._history_pending = False
        history = self._history
        arguments = (history.chosen_tab(), history.chosen_market(), history.chosen_day())
        if history.chosen_mode() is self._mode():
            self._actions.load_history(*arguments)
        else:  # 지금 모드가 아닌 기록(M5 명세 3.11)
            self._actions.load_history(*arguments, mode=history.chosen_mode())

    def _on_history_selection(self) -> None:
        """사용자가 코인, 날짜, 탭, 모드를 골랐다. 받아 둔 값은 다른 고르기의 것이다."""
        self._history_view = None
        self._request_history()
        self._update()

    def _on_history_export(self, tab: str, market: object, default_name: str) -> None:
        """ "CSV로 내보내기": 파일 저장 창에서 경로를 고르면 `export_history`를 부른다."""
        if self._actions is None or self._phase is not Phase.READY:
            return
        if self._save_dialog is not None:
            path = self._save_dialog(default_name)
        else:
            path, _filter = QFileDialog.getSaveFileName(
                self, HISTORY_EXPORT_TEXT, default_name, HISTORY_EXPORT_FILTER
            )
        if path:
            self._actions.export_history(
                HistoryTab(tab), market if isinstance(market, str) else None, path
            )

    def _open_history(
        self, tab: HistoryTab, market: str | None, day: date, mode: Mode | None = None
    ) -> None:
        """다른 화면(알림센터)에서 기록 화면을 연다: 그 탭, 코인, 날짜(와 알림의 모드)를 고른다."""
        self._history_view = None
        self._history.choose(tab, market, day, mode)
        if current_screen(self) is ScreenId.HISTORY:
            self._request_history()
            self._update()
        else:
            select_screen(self, ScreenId.HISTORY)

    def _history_message(self) -> Message | None:
        """표 자리에 글 하나만 보이는 모습. 없으면 `None`(받은 값으로 그린다)."""
        if self._phase is Phase.WAITING:
            return Message(LOADING_TEXT)
        if self._phase is Phase.UNREADABLE:
            return Message(SETTINGS_UNREADABLE, Tone.WARNING)
        if self._actions is None or not self._first_setup_done():
            return Message(HISTORY_NONE)
        return None

    def _sync_record_modes(self) -> None:
        """지금 모드의 기록이 먼저 골라져 있다(사용자가 고르기 전에만. M5 명세 3.11)."""
        mode = self._mode()
        shown = current_screen(self)
        if self._reports.set_default_mode(mode):
            self._clear_report_cache()
            if shown is ScreenId.REPORTS:
                self._request_reports()
        if self._history.set_default_mode(mode):
            self._history_view = None
            if shown is ScreenId.HISTORY:
                self._request_history()

    def _render_history(self) -> None:
        coins = self._saved.coins if self._saved is not None and self._first_setup_done() else ()
        coin_lost = self._history.set_coins(coins)
        shown = current_screen(self) is ScreenId.HISTORY
        if shown and (coin_lost or self._history_pending):
            self._request_history()
        self._history.render(message=self._history_message(), view=self._history_view)

    def _open_help(self) -> None:
        """F1: 도움말 화면을 연다(따로 뜨는 창은 없다. 명세 2절 A). 처음 설정 전에도 된다."""
        self._open_screen(ScreenId.HELP)

    def _open_screen(self, screen_id: ScreenId) -> None:
        """Ctrl+1~8과 메뉴 줄: 그 화면을 연다. 현황이면 보지 않은 알림이 있는 맨 앞 탭을 연다.

        현황을 여는 동안은 이전에 고른 탭의 줄을 본 것으로 알리지 않는다(열 탭은 그 뒤에 정한다).
        """
        self._opening_status = screen_id is ScreenId.STATUS
        try:
            select_screen(self, screen_id)
        finally:
            self._opening_status = False
        if screen_id is ScreenId.STATUS:
            self._hold_seen = False
            self._status.alert_center.select_first_unseen_tab()

    def _report_message(self) -> Message | None:
        """오른쪽에 글 하나만 보이는 모습. 없으면 `None`(고른 회차의 보고서를 그린다)."""
        if self._phase is Phase.WAITING:
            return Message(LOADING_TEXT)
        if self._phase is Phase.UNREADABLE:
            return Message(SETTINGS_UNREADABLE, Tone.WARNING)
        if not self._first_setup_done():
            return Message(REPORT_BEFORE_FIRST_SETUP)
        market = self._reports.chosen_market()
        listing = self._report_lists.get(market) if market is not None else None
        if listing is None or listing.state is LoadState.LOADING:
            return Message(LOADING_TEXT)
        if listing.state is LoadState.FAILED:
            return Message(REPORT_UNREADABLE, Tone.WARNING)
        if not listing.items:
            return Message(REPORT_NONE)
        if self._report_unreadable:
            return Message(REPORT_UNREADABLE, Tone.WARNING)
        if self._report_selected is None or self._report_selected not in self._report_views:
            return Message(LOADING_TEXT)
        return None

    def _render_reports(self) -> None:
        coins = self._saved.coins if self._saved is not None and self._first_setup_done() else ()
        if coins != self._report_coins:
            self._report_coins = coins
            self._reports.set_coins(coins)
        self._reports.set_ai_status(self._ai_status)
        market = self._reports.chosen_market()
        listing = self._report_lists.get(market) if market is not None else None
        items = listing.items if listing is not None and listing.state is LoadState.READY else ()
        key = (market, items, self._report_selected)
        if key != self._report_rounds_key:
            self._report_rounds_key = key
            self._reports.set_rounds(items, self._report_selected)
        message = self._report_message()
        view = None
        if message is None and self._report_selected is not None:
            view = self._report_views.get(self._report_selected)
        self._reports.render(message=message, view=view)

    # --- 알림의 곳으로 가기(M2 명세 3.12.6) ---

    def _go_alert(self, alert: AlertView) -> None:
        """알림이 가리키는 곳으로 화면만 바꾼다(알림을 지우거나 다른 동작을 부르지 않는다)."""
        code = alert.code
        done = self._first_setup_done()
        setup = ScreenId.PAPER  # 값을 넣던 곳(처음 설정 전이면 단계 화면)
        if code in COIN_CARD_CODES:
            self._go_status_coin(alert.coin)
        elif code == "A-12":  # 현황 화면의 오늘 요약(M3 명세 3.17.6)
            select_screen(self, ScreenId.STATUS)
            self._scroll_page_to(self._status, self._status.today_widget())
        elif code == CODE_STARTUP_FAILED:  # A-21: 현황 화면 맨 위(M4 명세 3.9.6)
            select_screen(self, ScreenId.STATUS)
            self._scroll_page_to(self._status, None)
        elif code == CODE_KEY_EXPIRY:  # A-32: 매매(실거래) 화면의 업비트 키 묶음(메뉴 나누기 3.5)
            select_screen(self, ScreenId.LIVE)
            self._scroll_page_to(self._live, self._live.key_widget())
        elif code == "A-23":  # 현황 화면 맨 위
            select_screen(self, ScreenId.STATUS)
            self._scroll_page_to(self._status, None)
        elif code == "A-15" and alert.mode is Mode.LIVE:  # 실거래 설정에 걸린 것(메뉴 나누기 3.5)
            select_screen(self, ScreenId.LIVE)
            self._scroll_page_to(self._live, self._live.first_error_widget())
        elif code == "A-15" and done and self._paper.form.first_error_widget() is not None:
            select_screen(self, ScreenId.PAPER)  # 모의매매 화면의 걸린 칸(설정 위치 명세 3.4)
            self._scroll_page_to(self._paper, self._paper.form.first_error_widget())
        elif code == "A-15":  # 설정 화면의 걸린 칸(공통 설정)
            select_screen(self, ScreenId.SETTINGS if done else ScreenId.PAPER)
            self._scroll_page_to(self._settings, self._settings.first_error_widget())
        elif code == "A-16":  # 모의매매 화면의 코인과 예산(처음 설정 전이면 단계 화면)
            select_screen(self, ScreenId.PAPER)
            self._scroll_page_to(self._paper, self._paper.form.coins_widget() if done else None)
        elif code in ("A-27", "A-28"):  # 기록 화면의 주문·체결 탭(그 알림의 날짜, 그 코인)
            tab = HistoryTab.ORDERS if code == "A-27" else HistoryTab.FILLS
            self._open_history(tab, alert.coin, history_day_of(alert.created_at), alert.mode)
        elif code in ("A-18", "A-19"):
            select_screen(self, ScreenId.REPORTS)
        elif code == "A-26":
            if alert.coin is not None:
                self._open_report(alert.coin, alert.report_id)
            else:
                select_screen(self, ScreenId.REPORTS)
        elif code == "A-29":
            stage = alert.detail.stage if alert.detail is not None else None
            if stage == STAGE_DUE_SAVE:  # 코인이 없다: 현황 화면 맨 위(M2 명세 3.12.6의 "그 밖")
                select_screen(self, ScreenId.STATUS)
                self._scroll_page_to(self._status, None)
            elif stage == STAGE_SETTINGS_SAVE:
                select_screen(self, setup)  # 값을 넣던 화면
            elif stage in (STAGE_WEBHOOK_SAVE, STAGE_WEBHOOK_DELETE):
                select_screen(self, ScreenId.STATUS)  # 알림센터(탭은 바꾸지 않는다)
                self._scroll_status_to(self._status.alert_center)
            else:
                self._go_status_coin(alert.coin)
        elif code == "A-31":
            select_screen(self, setup)

    def _go_status_coin(self, market: str | None) -> None:
        """현황 화면의 그 코인 칸으로 간다. 그 칸이 없으면 현황 화면 맨 위로 간다."""
        select_screen(self, ScreenId.STATUS)
        card = self._status.card_of(market) if market is not None else None
        self._scroll_status_to(card)

    def _scroll_status_to(self, widget: QWidget | None) -> None:
        self._scroll_page_to(self._status, widget)

    @staticmethod
    def _scroll_page_to(screen: QWidget, widget: QWidget | None) -> None:
        """그 화면의 자리를 `widget`이 보이게(없으면 맨 위로) 넘긴다."""
        page = screen.parentWidget()
        scroll = page.parentWidget() if page is not None else None
        if not isinstance(scroll, QScrollArea):
            return
        if widget is None:
            scroll.verticalScrollBar().setValue(0)
        else:
            scroll.ensureWidgetVisible(widget)

    # --- 그리기 ---

    def _dim_live_menu(self) -> None:
        """ "매매(실거래)" 메뉴는 고른 코인이 모두 N회를 채우기 전(`menu_locked`)에 흐린 글 색으로
        보인다. 흐려도 고를 수 있다(메뉴 나누기 명세 3.5)."""
        locked = self._live_status is not None and self._live_status.menu_locked
        self._menu.set_locked(ScreenId.LIVE, locked)

    def _install_go_paper(self) -> None:
        """처음 설정 전의 "처음 설정을 마치면 …" 글 아래에 "모의매매로 가기"(`goPaper`)를 둔다
        (설정 위치 명세 3.2). 현황, 매매(실거래), 계정, 보고서, 기록, 설정 화면이 가진다."""
        self._go_paper: list[QPushButton] = []
        for screen, name in (
            (self._status, "statusMessage"),
            (self._live, "liveMessage"),
            (self._account_screen, "accountMessage"),
            (self._reports, "reportMessage"),
            (self._history, "historyMessage"),
            (self._settings, "settingsMessage"),
        ):
            label = screen.findChild(QLabel, name)
            parent = label.parentWidget() if label is not None else None
            layout = parent.layout() if parent is not None else None
            if label is None or not isinstance(layout, QBoxLayout):
                continue
            button = QPushButton(GO_PAPER_TEXT)
            button.setObjectName("goPaper")
            button.clicked.connect(lambda _checked=False: self._open_screen(ScreenId.PAPER))
            button.hide()
            layout.insertWidget(layout.indexOf(label) + 1, button, 0, Qt.AlignmentFlag.AlignLeft)
            self._go_paper.append(button)

    def _sync_go_paper(self, done: bool) -> None:
        """설정을 읽었고 처음 설정 전일 때만 "모의매매로 가기"가 보인다."""
        show = self._phase is Phase.READY and not done and self._saved is not None
        for button in self._go_paper:
            button.setVisible(show)

    def _first_setup_done(self) -> bool:
        return self._saved is not None and self._saved.first_setup_done

    def _showing_picker(self) -> ScreenId | None:
        """코인 고르기가 지금 보이는 화면. 없으면 `None`."""
        if self._phase is not Phase.READY:
            return None
        current = current_screen(self)
        done = self._first_setup_done()
        if not done:
            # 처음 설정 전에는 사용 안내가 먼저 보여도 코인 목록을 미리 받아 둔다. 단계 화면을 열면
            # 목록이 이미 있다(첫 실행의 첫 요청).
            return ScreenId.PAPER
        if current is ScreenId.PAPER:
            return current  # 처음 설정 전의 단계 화면이나, 마친 뒤의 설정 묶음
        if current is ScreenId.LIVE and done:
            return current
        return None

    def _picker_mode(self) -> PickerMode:
        if self._phase is not Phase.READY:
            return PickerMode(PickerKind.IDLE)
        view = self._markets
        if self._markets_loading or (view is not None and view.state is LoadState.LOADING):
            return PickerMode(PickerKind.LOADING, MARKETS_LOADING)
        if view is None:
            return PickerMode(PickerKind.IDLE)
        if view.state is LoadState.READY:
            return PickerMode(PickerKind.READY)
        return PickerMode(PickerKind.FAILED, self._failed_text(view), retry=True)

    @staticmethod
    def _failed_text(view: MarketsView) -> str:
        if view.error_name == ERROR_BLOCKED and view.blocked_until is not None:
            try:
                return blocked_markets_text(kst_when_text(view.blocked_until, view.as_of))
            except ValueError:
                return MARKETS_FAILED
        return MARKETS_FAILED

    def _first_setup_message(self) -> Message | None:
        if self._phase is Phase.WAITING:
            return Message(LOADING_TEXT)
        if self._phase is Phase.UNREADABLE:
            return Message(SETTINGS_UNREADABLE, Tone.WARNING)
        return self._messages.get(ORIGIN_START)

    def _settings_message(self) -> Message | None:
        if self._phase is Phase.WAITING:
            return Message(LOADING_TEXT)
        if self._phase is Phase.UNREADABLE:
            return Message(SETTINGS_UNREADABLE, Tone.WARNING)
        if not self._first_setup_done():
            return Message(SETTINGS_BEFORE_FIRST_SETUP)
        return self._messages.get(ScreenId.SETTINGS)

    def _live_message(self) -> Message | None:
        if self._phase is Phase.WAITING:
            return Message(LOADING_TEXT)
        if self._phase is Phase.UNREADABLE:
            return Message(SETTINGS_UNREADABLE, Tone.WARNING)
        if not self._first_setup_done():
            status = self._live_status
            if status is not None and status.menu_locked:
                return None  # 처음부터 다시 시작한 뒤: 단계 화면 전에도 잠금 글과 0/N이 보인다
            return Message(LIVE_BEFORE_FIRST_SETUP)
        return None

    def _status_message(self) -> Message | None:
        if self._phase is Phase.WAITING:
            return Message(LOADING_TEXT)
        if self._phase is Phase.UNREADABLE:
            return Message(SETTINGS_UNREADABLE, Tone.WARNING)
        if not self._first_setup_done():
            return Message(STATUS_BEFORE_FIRST_SETUP)
        return None

    def _update(self) -> None:
        showing = self._showing_picker()
        if showing is not None and showing != self._showing:
            # 코인 고르기가 보이게 된 때(화면을 열었거나, 설정을 읽어 처음 설정이 보이게 된 때).
            self._showing = showing
            self._request_markets()
        else:
            self._showing = showing
        done = self._first_setup_done()
        mode = self._picker_mode()
        self._first_setup.render(
            phase=self._phase,
            done=done,
            picker=mode,
            message=self._first_setup_message(),
        )
        key = self._key_view
        if key is not None:
            created = key.created.isoformat() if key.created is not None else None
            self._first_setup.set_key_state(key.present, created)
        self._sync_record_modes()
        self._render_account()
        self._render_reports()
        self._render_history()
        status = self._trade_status
        paused = status is not None and (status.user_paused or status.error_paused)
        user_paused = status is not None and status.user_paused
        usable = self._phase is Phase.READY and done
        live_mode = self._settings_mode()
        self._settings.render(
            phase=self._phase,
            done=done,
            message=self._settings_message(),
            uninstall_block=self._saved.uninstall_block if self._saved is not None else None,
            uninstall_message=self._uninstall_message,
        )
        self._live.set_live_state(
            mode=live_mode,
            live_status=self._live_status,
            key=self._key_view,
            paused=paused,
            user_paused=user_paused,
            today=self._today_kst(),
            key_message=self._key_message,
            mode_message=self._mode_message,
        )
        self._live.render(active=usable, message=self._live_message(), lock=self._live_status)
        self._live.set_save_message(self._messages.get(ScreenId.LIVE))
        self._live.set_form.show_mode(mode)
        saved = self._saved
        self._first_setup.set_restart(self._restarting)
        self._paper.form.show_mode(mode)
        self._paper.set_form_message(self._messages.get(ScreenId.PAPER))
        self._paper.set_restart_message(self._restart_message)
        self._guide.set_done(done)
        self._sync_go_paper(done)
        self._paper.render(
            done=done,
            usable=usable,
            live_running=self._mode() is Mode.LIVE,
            coins=self._saved.coins if self._saved is not None else (),
            today=self._paper_today,
            trade_views=self._paper_trade_views,
            status=status,
            live_status=self._live_status,
            funds_editable=saved is not None and saved.funds_editable,
            funds_floor=saved.funds_floor if saved is not None else None,
        )
        self._dim_live_menu()
        self._status.render(
            message=self._status_message(),
            coins=self._saved.coins if self._saved is not None else (),
            views=self._coin_views,
            trade_views=self._trade_views,
            today=self._today,
            round_now=self._round_now,
            performance=self._performance,
            status=self._trade_status,
            live=self._mode() is Mode.LIVE,
        )
        # 메뉴 줄에는 " ({n})"이 없고, 보지 않은 알림의 수는 상태 머리의 "알림 {n}건"이다.
        unseen = sum(self._alerts.unseen.values()) if self._alerts is not None else 0
        self._band.render(
            self._trade_status, setup_done=done, unseen=unseen, round_now=self._round_now
        )
        self._reports.set_paused(
            self._trade_status is not None
            and (self._trade_status.user_paused or self._trade_status.error_paused)
        )
        self._status_label.setText(status_line_text(self._context))
        active = current_screen(self) is ScreenId.STATUS
        pressed = bool(QApplication.mouseButtons() & Qt.MouseButton.LeftButton)
        if active and not self._status_was_active and pressed:
            # 사용자가 현황을 누르는 중이다. 손을 뗄 때 열릴 탭이 정해지므로,
            # 그 전에 이전에 고른 탭의 줄을 본 것으로 알리지 않는다.
            self._hold_seen = True
        elif self._hold_seen and not pressed:
            self._hold_seen = False  # 다른 곳에서 손을 뗐다(누른 것으로 치지 않는다).
        self._status_was_active = active
        self._status.alert_center.render(
            alerts=self._alerts,
            webhooks=self._webhooks,
            active=active,
            delete_message=self._delete_message,
            hold_seen=self._hold_seen or self._opening_status,
        )


def create_main_window(context: UiContext) -> MainWindow:
    """창을 만들어 돌려준다. 띄우지(`show`) 않는다.

    부르기 전에 `QApplication`이 있어야 한다. 이 함수는 `QApplication`을 만들지 않고,
    파일, DB, 네트워크를 쓰지 않는다. 동작은 `context.actions`로만 부르고(`None`이면 부르지 않는다),
    결과는 `MainWindow.apply`로만 받는다. 스레드를 만들지 않는다.

    바깥(`--self-test`, 수용 시험)에서 읽고 움직이는 방법:

    - 창: `objectName`이 `mainWindow`, 제목이 `WINDOW_TITLE`, 상태 줄은 `statusLine` 라벨.
    - 자리의 순서: `screen_order(window)`. `ScreenId` 순서의 튜플이다.
    - 자리 위젯: `screen_widget(window, screen_id)`. `objectName`은 `screen_<ScreenId 값>`이다.
      여덟 자리 모두 제목 라벨 `screenTitle`(글은 `SCREEN_TITLES`)이 있다.
      빈 화면 문구 라벨 `screenBody`는 어느 자리에도 없다(여덟 자리 모두 채워졌다).
    - 지금 보이는 자리: `current_screen(window)`. 켰을 때는 `ScreenId.HELP`(도움말. 맨 위가 사용
      안내 1단계)이고, 처음 설정을 마쳤으면 설정을 읽은 뒤 현황으로 간다. 자리를 바꾸려면
      `select_screen(window, screen_id)`나 메뉴 줄의 단추 `menu_<ScreenId 값>`을 누른다.
      자리의 차례는 현황, 모의매매, 매매(실거래), 보고서, 기록, 계정, 설정, 도움말이다.

    판 1.3.0 화면 개편에서 바뀐 이름(명세 3.3):

    - 없어진 것: 사이드바 `screenLeft`와 화면 이름 목록 `screenNav`(`QListWidget`), 그 아래의
      "도움말" 단추 `helpButton`, 따로 뜨던 도움말 창 `helpWindow`(`HelpWindow`), 사용 안내 자리
      `screen_guide`와 `ScreenId.GUIDE`(옛 이름 `FIRST_SETUP`).
    - 새로 생긴 것: 위쪽 두 줄의 묶음 `windowHead`, 메뉴 줄 `screenMenu`(`ui/menu_bar.py`. 단추
      `menu_<ScreenId 값>`, 묶음 제목 `menuGroup_<0~2>`, 구분선 `menuDivider_<0~1>`), 상태 머리의 칸
      `tradeBandState`("● 돌고 있어요" / "‖ 멈춰 있어요")와 `tradeBandNext`("다음 회차 18:00 · 23분
      뒤", 처음 설정 전과 멈춤에는 "다음 회차 -"), 도움말 자리 `screen_help`(`ui/help_screen.py`).
    - 옮긴 것: 사용 안내 단계 카드는 도움말 자리 맨 위의 `guideCard`(제목 `guideTitle`)이고 안의
      `guide*` 이름은 그대로다. 안내 문서 전문의 글 칸(`helpGuide` 안의 `helpText`, `helpMessage`)은
      도움말 자리의 '전체 안내 보기' `helpShowAll`을 누르면 보인다(누를 때마다 다시 읽는다).
    - 바뀐 것: `ScreenId`와 단축키 차례(Ctrl+1 현황 … Ctrl+8 도움말), F1은 도움말 자리를 연다.
      상태 줄은 "판 v{판} · 자료 폴더 {경로}"이고 다음 예정 시각은 상태 머리에만 있다. 사용자 멈춤
      중에는 `pauseButton`이 숨고 그 자리에 `resumeUserButton`("멈춤 풀기")이 보인다.
    - 경고 색: 글 라벨의 동적 속성 `tone`("normal" 또는 "warning")으로 알아본다
      (`coin_report_trader.ui.widgets.TONE_PROPERTY`). 글이 없는 라벨은 숨겨져 있다(`isHidden()`).
    - 트레이(4단계. M4 명세 3.2): `UiContext.tray`가 있거나 시스템 트레이가 있으면 창을 닫을 때 숨고
      계속 돈다. 메뉴의 객체 이름은 `trayOpen`("열기"), `trayQuit`("끝내기")이고 아이콘 두 번 누름은
      "열기"와 같다. "끝내기"는 창을 부모로 둔 SCR-06-8(확인 창 길)을 거친다. 숨은 창은
      `window.bring_to_front()`로 다시 연다. 트레이가 없으면 창을 닫을 때 끝난다.
    - 확인 창: `window.set_confirm_handler(handler)`로 `handler(제목, 본문) -> bool`을 걸면 창을
      띄우지 않고 그 값("확인"이면 참)으로 답한다. 걸지 않으면 진짜 확인 창이 뜬다. 창의 모양은
      `coin_report_trader.ui.dialogs.build_confirm_box`가 띄우지 않고 만들어 주며, 버튼은
      `confirmOk`("확인"), `confirmCancel`("취소", 기본 버튼)이다. 전량 매도의 확인 창
      "모두 팔까요?"(판 1.3.0 S9)는 `build_sell_all_box`가 만들고, 버튼은 `sellAllOk`("모두 팔기",
      위험 색)와 `confirmCancel`("취소", 기본 버튼)이다. 본문에 코인마다 팔 수량과 지금 가격 기준
      예상 금액이 있다.

    도움말 자리 맨 위의 사용 안내 카드(`guideCard`. `ui/guide_screen.py`의 `GuideScreen`. 설정 위치
    명세 3.14)의 `objectName`: 읽기 전용이고 값을 넣는 칸이 없다.

    - 단계 표시 `guideProgress`("{n}/9 · 단계 이름"), 단계 글 자리 `guideStep<1~9>`(글 줄
      `guideStep<n>Text<i>`), 단추 `guideBack`(1단계에는 없다), `guideNext`(마지막 단계에는 없다),
      `guideStart`("모의매매 설정 시작". 마지막 단계에만 있다), `guideSkip`("건너뛰기". 처음 설정을
      마친 뒤에는 "닫기"). 그 메뉴로 가는 단추 `guideGoPaper`, `guideGoLive`, `guideGoStatus`,
      `guideGoSettings`. 처음 설정 전에는 `guideStart`와 건너뛰기가 모의매매 화면으로, 마친 뒤의
      "닫기"는 현황으로 간다. 도움말 자리를 나갔다 다시 열면 1단계부터 보인다.
    - 처음 설정 전의 다른 자리(현황, 매매(실거래), 계정, 보고서, 기록, 설정)의 "처음 설정을 마치면
      …"
      글 아래에 단추 `goPaper`("모의매매로 가기")가 보이고, 누르면 모의매매 자리로 간다.

    모의매매 자리(`screen_paper`. `ui/paper_screen.py`. 설정 위치 명세 3.2, 3.3, 3.5, 3.6)의 몸통:

    - 처음 설정 전(불러오는 중과 설정을 읽지 못함도)에는 몸통 `paperSetup`(`ui/setup_screen.py`의
      `SetupScreen`)이 보이고 그 안은 단계 화면 `setupFlow`(제목 `setupTitle`("모의매매"), 단계 표시
      `setupProgress`, 'ⓘ' `setupInfo`, 단추 `setupBack`·`setupNext`·`setupSkip`, 단계
      `setupStep<1~9>`)다. 칸의 이름 앞머리는 `firstSetup`이다(`ui/setup_steps.py`,
      `ui/setup_rest_steps.py`, `ui/setup_coin_step.py`의 문서 문자열). 코인은 표
      `setupCoinTable`에서
      고른다.
    - 글 라벨: `firstSetupMessage`(불러오는 중, 설정을 읽지 못함, 저장 거절·실패),
      `firstSetupSaveErrors`(저장 뒤 검사에 걸린 글 `SaveResult.field_errors`).
    - S9의 "모의매매 시작"은 `setupNext`다. 누르면 `save_settings(..., first_setup=True)`를 한 번
      부르고, 저장 결과가 올 때까지 흐리며, 오류면 다시 눌린다. 봉 개수와 모델·노력은
      `trade.coin_settings`로 보내고 `candle_count`와 `ai_choices`는 `None`이다. 업비트 키(S8)는
      `save_upbit_key`로만 가고 화면에 남기지 않는다.
    - 처음부터 다시 시작한 뒤의 단계 화면은 S7의 공통 값(알림 보관 기간, DB 백업)과 S8(키)을 숨기고
      건너뛴다.
    - 보유가 있는 코인을 빼고 모의매매 설정 묶음의 "저장"을 누르면 SCR-06-6을 띄우고
      (`CoinTradeView.holding.qty > 0`), `BelowStopView`가 오면 SCR-06-5를 띄운다. "확인"이면 그
      코인을 `accept_below_stop`에 넣어 다시 저장하고, "취소"면 아무것도 저장하지 않는다.
    - 처음 설정 뒤: 제목 옆 'ⓘ' `paperIntroInfo`, 실거래가 도는 동안 제목 옆 글 `paperRunningNote`,
      묶음 `paperContent`. 모의 계좌 `paperAccount`('ⓘ' `paperAccountInfo`, `paperAccountKrw`,
      `paperAccountHoldings`, `paperAccountTotal`, `paperAccountPnl`, `paperAccountLimit`), 멈춤
      `paperPauseCard`(`paperPauseState`, `paperSellAllResults`, `paperSellAll`, 단추 `paperPause`
      ("멈춤")와 `paperResume`("다시 돌리기". `pause()`와 `resume_user()`를 부른다. 모드가
      모의매매일
      때만 눌리고 아니면 흐리며 곁에 `paperPauseLiveNote`), 실거래 전 모의 회차 `paperRounds`('ⓘ'
      `paperRoundsInfo`, N 고르기 `paperRoundsN`, 코인마다 센 수 `paperRoundsCounts`). 실거래 중에는
      마지막 모의 값이 흐리다.
    - 모의매매 설정 `paperSetCard`('ⓘ' `paperSetInfo`, 묶음 `paperSetForm`, 저장 `paperSetSave`,
      되돌리기 `paperSetRevert`, 결과 글 `paperSetMessage`, 저장 뒤 검사 글 `paperSetSaveErrors`).
      칸은 처음 설정의 칸에서 앞머리만 바꾼 이름이다(`ui/trade_form.py`): 코인 표
      `paperSetCoinTable`,
      예산 `paperSetBudget`, 가상 자금 `paperSetPaperFunds`와 그 곁의 "줄일 수 있는 가장 작은 값"
      `paperSetFundsFloor`, 투자 비율 `paperSetCoinRatio_<m>`, 매매 방식 `paperSetMethod_<값>`, 봉
      단위
      `paperSetUnit_<값>`, 모델 `paperSetAiModel_<칸>` 등. 가상 자금 칸은
      `SettingsView.funds_editable`
      일 때만 열린다. 실거래 중에는 새 코인(`paperSetCoinsLiveNote`), 매매
      방식(`paperSetMethodLockNote`),
      봉 개수(`paperSetCandleLockNote`)가 흐린다. 저장은 `save_settings`를 부르고 공통 값은
      마지막으로 받은 `SettingsView`의 값 그대로 넘긴다.
    - 처음부터 다시 시작 `paperRestartCard`: 단추 `paperRestart`(모드가 모의매매일 때만 눌린다.
      실거래
      중에는 흐리고 곁에 `paperRestartNote`), 확인 창 SCR-06-13의 단추 `paperRestartConfirm`("다시
      시작", 기본은 `confirmCancel`), 결과 글 `paperRestartMessage`. 확인하면
      `restart_paper_setup()`을
      부르고, 끝나지 못한 결과(`SaveResult.target`이 "paper_restart"이고 오류)는 그 글로 보인다.

    설정 자리(`screen_settings`. `ui/settings_screen.py`. 설정 위치 명세 3.4)의 `objectName`:

    - 공통 값만 둔다. 글 라벨: `settingsMessage`(1 자리), `settingsSaveErrors`, 단추:
      `settingsSave`("저장"), `settingsRevert`("되돌리기". 저장된 값으로 칸을 되돌리고 동작은 부르지
      않는다), 묶음 `settingsForm`, 제목 옆 'ⓘ' `settingsIntroInfo`.
    - 알림 보관 기간 `settingsRetention<일>`, 백업 `settingsBackupDays`, `settingsBackupError`.
      저장은 공통 값만 바꾸고 `save_settings`의 나머지는 마지막으로 받은 `SettingsView`의 값
      그대로다.
    - 처음 설정 전, 불러오는 중, 설정을 읽지 못함에서는 칸이 비어 있고 흐리다(6.7).
    - 자동 시작(M1 명세 3.16.1. 알림 보관 기간 카드의 보관 기간 아래): 확인란 `settingsAutostart`
      ("PC를 켜면 자동으로 시작"), 그 옆 'ⓘ' `settingsAutostartInfo`(툴팁이 글 하나. 이 실행에서
      쓸 수 없으면 둘째 줄이 더해져 두 줄이 "• "로 시작), 결과 글 `settingsAutostartMessage`
      (`SettingsView.autostart_error`가 있을 때만 보이고 `tone`이 "warning"). 쓸 수 없으면
      (`autostart_supported`가 거짓) 확인란은 흐리고 "저장"이 `autostart`를 넘기지 않는다.

    프로그램 지우기(`ui/uninstall_group.py`, `ui/dialogs.py`. 프로그램 지우기 명세 3.2, 3.5, 3.6)의
    `objectName`:

    - 설정 자리의 묶음 `settingsUninstall`(안에 제목 `settingsUninstallTitle`, 안내 글
      `settingsUninstallInfo`, 단추 `settingsUninstallButton`("프로그램 지우기…"), 막혔을 때만
      보이는 글 `settingsUninstallReason`, 지우기를 시작하지 못했을 때의 '오류' 색 글
      `settingsUninstallMessage`). 저장·되돌리기와 상관없다. 설정을 읽지 못함(`Phase.UNREADABLE`)과
      `SettingsView.uninstall_block`이 `SETTINGS_UNREADABLE`, `NO_UNINSTALLER`이면 단추가 흐리고
      그 글이 보인다. `LIVE_ON`, `LIVE_ORDERS_OPEN`이면 단추는 켜져 있고 글이 보이며, 누르면 확인
      창 대신 "지금은 지울 수 없습니다" 창이 뜬다.
    - 확인 창 SCR-06-14(`ask_uninstall`. 시험은 `ui.main_window.ask_uninstall`을 바꿔 건다): 창
      `uninstallBox`, 줄 `uninstallRemoved`·`uninstallKept`·`uninstallNotice`, 칸
      `uninstallDataCheck`(처음 값은 꺼짐), 칸을 켰을 때만 보이는 줄 `uninstallDataExtra`, 단추
      `uninstallConfirm`("지우기")와 `uninstallCancel`("취소". 기본). "지우기"를 누르면
      `UiActions.start_uninstall(delete_data)`를 부르고 취소하면 부르지 않는다.
    - "지금은 지울 수 없습니다" 창(`ask_uninstall_blocked`): 창 `uninstallBlocked`, 단추
      `uninstallBlockedOk`("확인"). `SaveResult.target`이 "uninstall"이고 글이 막힘 글이면 이 창이
      뜨고, 그 밖의 글은 `settingsUninstallMessage`에 보인다.

    현황 자리(`screen_status`)의 `objectName`(`<m>`은 마켓 코드, 자세한 것은 `status_screen.py`):

    - 글 하나만 보이는 모습(설정을 불러오는 중, 처음 설정 전, 설정을 읽지 못함): 라벨
      `statusMessage`가 보이고 묶음 `statusContent`가 숨겨진다.
      설정을 읽지 못함은 `tone`이 "warning"이다.
    - 코인 칸: 묶음 `statusCoins` 안에 고른 코인마다 `statusCoin_<m>`(설정 목록 순서, 최대 셋).
      그 안에 `statusCoinName_<m>`, 값 자리의 글 `statusCoinNote_<m>`(글이 없으면 숨김),
      "다시 시도" `statusCoinRetry_<m>`(받지 못함과 일시 차단 중에만 보임),
      `statusCoinIncomplete_<m>`(미완성 봉 글), `statusCoinDisclaimer_<m>`('ⓘ'. 툴팁이
      보장 아님 글).
    - 봉 통계(`CoinView.stats`. M1 명세 3.14.5): 묶음 `statusStats`, 코인 고르기
      `statusStatsCoin`(`QComboBox`), 표 자리의 글 `statusStatsNote`, 표 위 글 `statusStatsSummary`,
      표 묶음 `statusStatsTable`(머리 `statusStatsHeader_<0~1>`,
      칸 `statusStatsCell_<줄 0~12>_<칸 0~1>`. 칸 0은 항목, 칸 1은 값),
      제목 옆 'ⓘ' `statusStatsDisclaimer`(툴팁이 보장 아님 글),
      `statusStatsFetched`("마지막으로 받은 때" 줄),
      `statusStatsIncomplete`, 표 아래의 하나뿐인 "다시 시도" `statusStatsRetry`.
      코인 칸 안은 `statusCoinStats_<m>`(묶음. 흐리게 남기면 `isEnabled()`가 거짓),
      `statusCoinStatsHeader_<m>`(첫 줄), `statusCoinStatsRow_<m>_<0~4>`("이름 값").
    - 흐리게 남긴 값(받기 실패, 일시 차단 중의 받아 둔 값)은 그 묶음(`statusStatsTable`,
      `statusCoinStats_<m>`)의 `isEnabled()`가 거짓이다.
      표의 줄과 요소를 그리지 않는 모습은
      그 묶음이 숨겨져 있다(`isHidden()`).
    - 알림센터(현황 자리 안, `alert_center.py`에 모든 `objectName`이 있다): 묶음 `alertCenter`,
      탭 `alertTab_<분류 값>`(여섯, `AlertCategory` 차례. 글은 "이름"이나 "이름 ({n})"이고
      골라진 탭은
      `font().bold()`와 `font().underline()`이 참), 줄 `alertRow_<id>`(골라진 탭의 줄만 있다.
      음수 id도 그대로), 줄 글 `alertLine_<id>`(보지 않은 줄은 "● "로 시작하고 `font().bold()`가 참.
      누르려면 `QTest.mouseClick`), `alertDelete_<id>`, `alertDiscordFailed_<id>`(경고 색),
      펼친 글 `alertDetail_<id>`, 목록 자리의 글 `alertListMessage`,
      "이 탭 모두 지우기" `alertClear`,
      주소 칸 `alertWebhookInput`(점으로 보임)과 단추 `alertWebhookSave`, `alertWebhookChange`,
      `alertWebhookDelete`, `alertWebhookCancel`, `alertWebhookTest`, 칸 아래 글
      `alertWebhookMessage`와 `alertWebhookTestMessage`, 지우기 결과 글 `alertDeleteMessage`.
      주소가 저장된 분류의 칸은 비어 있고 `placeholderText()`가 "(가려서 보임) 저장됨"이다.
      흐린 것은 `isEnabled()`가 거짓이다. 주소는 `UiActions.save_webhook`의 인자로만 창을 떠난다.
    - 코인 칸의 "보고서 보기" `statusCoinReport_<m>`(늘 보이고, 누르면 보고서 화면에서 그 코인을
      연다). 칸의 빈 곳을 눌러도 같다.
    - 알림센터 2단계: "가 보기" `alertGo_<id>`(오류·기타 알림을 펼쳤을 때), 줄은 Tab으로 초점을
      받고 Enter·Space로 누른 것과 같다, 주소를 읽지 못함 `alertWebhookUnreadable`(경고 색).
    - 메뉴 줄의 현황 단추 `menu_status`의 글은 늘 "현황"이다(" ({n})"이 없다). 사용자가 그 단추를
      누르면(`click()`) 보지 않은 알림이 있는 맨 앞 탭을 연다. `select_screen`은 누른 것이 아니라서
      마지막에 고른 탭을 그대로 둔다.
    - Ctrl+1~8은 메뉴 줄의 1~8째 메뉴를 누른 것과 같다(Ctrl+1 현황, Ctrl+2 모의매매, Ctrl+3
      매매(실거래), Ctrl+4 보고서, Ctrl+5 기록, Ctrl+6 계정, Ctrl+7 설정, Ctrl+8 도움말). F1은
      도움말 자리를 연다. `menu_locked`이면 `menu_live`의 동적 속성 `locked`가 참이고(흐린 글 색)
      그래도 고를 수 있다.
    - 계정 자리(`screen_account`, M5 명세 3.15.3): "새로 고침" `accountRefresh`, 글
      `accountMessage`, `accountGoKey`, 묶음 `accountSummary`('ⓘ' `accountSummaryInfo`, 값
      `accountKrwAvailable`, `accountKrwLocked`, `accountHoldingsValue`, `accountTotalAssets`,
      `accountTotalBuy`, `accountTotalPnl`, `accountTotalPnlRate`, `accountReadAt`,
      `accountExcluded`), 표 `accountTable`과 표 자리의 글 `accountTableNote`. 창이 계정 자리를
      고르거나 떠나고 최소화·숨음·복원될 때 `account_visible`을 부른다.
    - 보고서 자리(`screen_reports`, M2 명세 3.12.1): 맨 위 줄 `reportAiStatus`, 코인 `reportCoin`
      (`QListWidget`), 회차 `reportRounds`(`QListWidget`), 글 하나만 보이는 모습 `reportMessage`,
      `reportAiMark`, 오른쪽 `reportDetailScroll`(`QScrollArea`)의 묶음 `reportLastResult`,
      `reportChecks`, `reportDecision`, `reportEvidence`, `reportSources`, `reportUsage`,
      `reportNotices`, 'ⓘ' `reportUsageInfo`, `reportNoticesInfo`(판단의 'ⓘ'는 3단계에서 없앴다).
    - 공통 틀(M3 명세 3.17.1, 판 1.3.0 S1): 창 위쪽 상태 머리 `tradeBand`(칸 `tradeBandMode`,
      `tradeBandState`, `tradeBandNext`, `tradeBandPause`, `tradeBandStopOff`, `tradeBandStarting`,
      누르는 칸 `tradeBandAlerts` "알림 {n}건"), 단추 `pauseButton`(사용자 멈춤 중에는 숨고 그
      자리에 `resumeUserButton`), `sellAllButton`(SCR-06-7 뒤에 `pause_and_sell_all`),
      `resumeErrorButton`, 곁의 글 `tradeBandResumeNote`, `tradeBandSellAllNote`. 메뉴 줄에는
      " ({n})"이 없다.
    - 3단계의 현황(M3 명세 3.17.2): 제목 옆 'ⓘ' `statusIntroInfo`, 오류 멈춤의 줄
      `statusErrorPause`, 오늘 요약 `statusToday`, 코인 칸의 3단계 줄 `statusCoinTrade_<m>`,
      지금 회차 `statusRoundNow`, 모의 성적 `statusPerformance`와 'ⓘ' `statusPerformanceInfo`
      (이름은 `trade_status.py`의 문서 문자열에 모두 있다).
    - 3단계의 보고서(M3 명세 3.17.3): 판단으로 낸 주문 `reportOrder`, 주문까지 걸린 시간
      `reportOrderElapsed`, 멈춤의 맨 위 줄 `reportPause`.
    - 기록 자리(`screen_history`, M3 명세 3.17.4): 코인 `historyCoin`(`QComboBox`), 날짜
      `historyDay`(`QDateEdit`), 탭 `historyTab_<rounds|judgments|orders|fills|pauses>`, 표
      `historyTable`(`QTableWidget`), 표 자리의 글 하나 `historyMessage`, 자세한 글 `historyDetail`,
      "보고서 보기" `historyReport`, "CSV로 내보내기" `historyExport`와 결과 글
      `historyExportMessage`. 파일 저장 창은 `window.set_save_dialog_handler(handler)`로
      `handler(처음 이름) -> 경로`를 걸어 대신한다(빈 글이면 취소).
    - 매매(실거래) 자리(`screen_live`, 메뉴 나누기 명세 3.4~3.6, `ui/live_screen.py`): 제목 옆 'ⓘ'
      `liveIntroInfo`, 글 하나만 보이는 모습 `liveMessage`, 묶음 `liveContent`,
      잠금(`menu_locked`일 때만) `liveLock`(글 `liveLockText`, 코인마다 `liveLockCounts`), 업비트
      키 묶음 `liveUpbitKey`(제목 옆 'ⓘ' `liveUpbitKeyInfo`, 상태 `liveUpbitKeyState`, 만든 날
      `liveUpbitKeyCreated`, 만료일 `liveUpbitKeyExpires`, 단추 `liveUpbitKeySet`,
      `liveUpbitKeyDelete`, 곁의 글 `liveUpbitKeyLockNote`, 결과 글 `liveUpbitKeyMessage`), 키
      넣기 창 `upbitKeyDialog`(칸 `upbitKeyAccess`, `upbitKeySecret`, `upbitKeyCreated`, 칸 아래
      글 `<칸 이름>Error`, 단추 `upbitKeySave`, `upbitKeyCancel`. 창의 `findChild`로
      `upbitKeyDialog`를 찾는다), 실거래 매매 설정 `liveSetCard`('ⓘ' `liveSetInfo`, 복사한
      시작값이라는
      글 `liveSetCopiedNote`(실거래 값이 저장되기 전만), 실거래 중 곁의 글 `liveSetLockNote`, 묶음
      `liveSetForm`, 저장 `liveSetSave`, 되돌리기 `liveSetRevert`, 결과 글 `liveSetMessage`. 칸은
      처음 설정의 칸에서 앞머리만 바꾼 이름이다: 코인 표 `liveSetCoinTable`, 실거래 예산
      `liveSetBudget`, 코인별 투자 비율 `liveSetCoinRatio_<m>`, 하루 손실 한도 `liveSetDailyLoss`,
      매매 방식 `liveSetMethod_<값>` 등. 예산, 투자 비율, 하루 손실 한도는 비워 둘 수 있고 가상 자금
      칸은 없다. 저장은 `save_live_settings(LiveTradeSettings)`를 부르고 결과는
      `SaveResult`(`target`이
      settings)로 온다. 칸은 `LiveStatusView.live_values_editable`일 때, 예산과 투자 비율은
      `live_budget_editable`일 때만 열린다), 멈춤 `livePauseCard`(단추 `livePause`와 `liveResume`.
      모드가 실거래일 때만 눌리고 아니면 흐리며 곁에 `livePauseNote`), 모드 묶음
      `liveMode`('ⓘ' `liveModeInfo`, 글 `liveModeState`, 단추 `liveOn`, `liveOff`, 막힌 까닭
      `liveBlocks`, 켠 뒤 멈춤이 남았을 때의 글 `liveResumeNote`, 결과 글 `liveModeMessage`).
      SCR-06-9는 `ui/dialogs.py`의 `build_live_confirm_box`가 만들고 본문에 "확인하면 모의매매가
      멈춥니다…" 한 줄이 든다. 표 `liveConfirmTable`, "{시각}에 읽은 값" `liveConfirmReadAt`, 단추
      `confirmOk`와
      `confirmCancel`이 있다. 확인 창 대신 `set_confirm_handler`를 걸면 SCR-06-9~06-11도 그
      `handler(제목, 본문)`이 답한다. A-32와 계정 자리의 `accountGoKey`는 매매(실거래) 자리의
      업비트 키 묶음으로 가고, 실거래의 A-15는 그 자리의 걸린 칸으로 간다.
    - 5단계의 기록과 보고서(M5 명세 3.11): 모드 고르기 `historyMode_<paper|live>`,
      `reportsMode_<paper|live>`, 기록의 외부 변동 탭 `historyTab_external`. 실거래 기록이면 기록
      화면의 표 카드 `historyCard`와 보고서 화면의 목록 카드 `reportLeftCard`가 `error` 테두리다.
      실거래이면 상태 띠 `tradeBand`와 현황의 코인 칸 `statusCoin_<m>`도 같고, 오늘 요약의
      `statusTodayKrw`는 "원화 {금액}원"이며 모의 성적 `statusPerformanceCard`는 숨는다.
    - 현황 자리의 "다시 시도"는 `retry_candles()`를 부른다. 처음 설정을 마치고 설정을 읽은 뒤에만
      불리고, 그 밖의 때에는 단추가 보이지 않는다.
    """
    return MainWindow(context)


def _stack(window: QMainWindow) -> QStackedWidget:
    stack = window.findChild(QStackedWidget, STACK_NAME)
    if stack is None:
        raise LookupError("화면 자리 묶음이 없는 창이다")
    return stack


def screen_order(window: QMainWindow) -> tuple[ScreenId, ...]:
    """자리의 순서. `objectName`을 읽어 `ScreenId`로 돌려준다."""
    stack = _stack(window)
    prefix = screen_object_name(ScreenId.HELP).removesuffix(ScreenId.HELP.value)
    return tuple(
        ScreenId(_screen_of(stack.widget(i)).objectName().removeprefix(prefix))
        for i in range(stack.count())
    )


def _screen_of(page: QWidget) -> QWidget:
    """스크롤 자리 안의 화면(스크롤 자리가 아니면 그 위젯)."""
    if isinstance(page, QScrollArea):
        inner = page.widget()
        if inner is not None:
            return inner
    return page


def screen_widget(window: QMainWindow, screen_id: ScreenId) -> QWidget:
    widget = window.findChild(QWidget, screen_object_name(screen_id))
    if widget is None:
        raise LookupError(f"{screen_id.value} 자리가 없다")
    return widget


def current_screen(window: QMainWindow) -> ScreenId:
    """지금 보이는 자리(창을 띄우지 않았어도 현재 고른 자리)."""
    return screen_order(window)[_stack(window).currentIndex()]


def select_screen(window: QMainWindow, screen_id: ScreenId) -> None:
    """그 화면을 고른다(메뉴를 누른 것이 아니라서 현황의 알림 탭은 그대로다)."""
    menu = window.findChild(MenuBar, MENU_NAME)
    if menu is None:
        raise LookupError("메뉴 줄이 없는 창이다")
    _stack(window).setCurrentIndex(list(ScreenId).index(screen_id))
    menu.set_current(screen_id)
