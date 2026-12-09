"""처음 설정 S1: 코인 고르기(표. 처음 설정 명세 3.3, PPT 5-1 판 5의 32~33장).

표 `setupCoinTable`: 앞의 "고름" 칸과 한글명(위 줄 한글 이름, 아래 줄 코드명, 유의·주의면 옆),
현재가, 전일대비(▲▼와 부호. `rise`·`fall`), 거래대금(백만 원). 네 열 머리글을 누르면 정렬한다(한 번
오름차순, 두 번 내림차순, 세 번 기본 정렬=거래대금 내림차순). 값이 없는 줄("-")은 방향과 상관없이
맨 아래다. 줄이나 "고름" 칸을 누르면 고르고 다시 누르면 푼다(1~3개. 4개째는 고를 수 없다). 고른
코인은 표 아래 `setupPicked`에 순서대로 보이고 "위로", "아래로", "빼기"로 바꾼다.

객체 이름: 표 `setupCoinTable`, 찾기 `setupCoinSearch`, 새로 고침 `setupCoinRefresh`, 고른 코인 자리
`setupPicked`(줄마다 `setupPickedName_<m>`, `setupPickUp_<m>`, `setupPickDown_<m>`,
`setupPickRemove_<m>`), 글 하나만 보이는 모습의 글 `setupCoinsMessage`와 "다시 시도"
`setupCoinsRetry`,
찾는 것이 없을 때 `setupCoinsNoMatch`, 시세를 읽지 못함 `setupQuoteError`, 유의·주의 글
`setupCautionNote`, 한글명 칸의 글 `setupCoinName_<m>`.

이 화면은 거래소를 부르지 않는다. 시세는 `set_quotes`로 받고(읽기는 틀이 부른다), 어디에도 저장하지
않는다.
"""

from decimal import Decimal
from html import escape

from PySide6.QtCore import QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QShowEvent
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from coin_report_trader.core import CoinQuote, CoinQuoteListView, Market, coin_label, format_price
from coin_report_trader.core.texts import SETUP_COINS_INFO
from coin_report_trader.ui import theme
from coin_report_trader.ui.history_screen import make_data_table
from coin_report_trader.ui.setup_step import SetupStep
from coin_report_trader.ui.state import PickerKind, PickerMode
from coin_report_trader.ui.texts import (
    CAUTION_LABEL,
    CAUTION_NOTE,
    LIVE_NEW_COIN_NOTE,
    MOVE_DOWN_TEXT,
    MOVE_UP_TEXT,
    NO_COIN_FOUND,
    NO_VALUE,
    REMOVE_TEXT,
    RETRY_TEXT,
    SETUP_COIN_COLUMNS,
    SETUP_COIN_REFRESH_TEXT,
    SETUP_COIN_SEARCH_PLACEHOLDER,
    SETUP_PICKED_MARK,
    SETUP_PICKED_TITLE,
    SETUP_SEARCH_LABEL,
    SETUP_UNPICKED_MARK,
    setup_quote_error_text,
    setup_trade_value_text,
)
from coin_report_trader.ui.trade_status import signed_percent
from coin_report_trader.ui.widgets import LOCK_PROPERTY, make_label, set_role, trend_of

MAX_COINS = 3
TABLE_MIN_ROWS = 8
"""최소 창 크기에서 보이는 줄 수(3.9)."""
_COL_MARK, _COL_NAME, _COL_PRICE, _COL_CHANGE, _COL_VALUE = range(5)
_DEFAULT_SORT = (_COL_VALUE, False)
"""기본 정렬: 거래대금 내림차순(순서도 Q11)."""
_MESSAGE_PAGE = 0
_TABLE_PAGE = 1


def name_sort_key(name: str) -> tuple[int, str]:
    """한글명의 차례: 영문·숫자로 시작하는 이름이 앞, 그 뒤는 가나다순."""
    first = name[:1]
    return (0 if first.isascii() else 1, name.casefold())


def sort_rows(
    rows: list[tuple[Market, CoinQuote | None]], sort: tuple[int, bool] | None
) -> list[tuple[Market, CoinQuote | None]]:
    """정렬한 줄. 값이 없는 줄은 방향과 상관없이 맨 아래이고, 같으면 원래 차례를 지킨다."""
    column, ascending = sort if sort is not None else _DEFAULT_SORT
    if column == _COL_NAME:
        return sorted(rows, key=lambda row: name_sort_key(row[0].name), reverse=not ascending)

    def value(row: tuple[Market, CoinQuote | None]) -> Decimal | None:
        quote = row[1]
        if quote is None:
            return None
        return {
            _COL_PRICE: quote.price,
            _COL_CHANGE: quote.change_rate,
            _COL_VALUE: quote.trade_value,
        }[column]

    have = [row for row in rows if value(row) is not None]
    missing = [row for row in rows if value(row) is None]
    have.sort(key=lambda row: value(row), reverse=not ascending)  # type: ignore[arg-type,return-value]
    return have + missing


class CoinStep(SetupStep):
    refresh_requested = Signal()
    retry_requested = Signal()

    def _fit_table_height(self) -> None:
        """표의 최소 높이: 실제 머리줄 + 줄 `TABLE_MIN_ROWS`개 + 테두리 + 가로 스크롤 막대.
        화면부가 어느 글꼴과 배율에서도 8줄을 다 보이게 한다(처음 설정 명세 3.3)."""
        table = self._table
        scrollbar = table.horizontalScrollBar().sizeHint().height()
        height = (
            table.horizontalHeader().sizeHint().height()
            + theme.TABLE_ROW_HEIGHT * TABLE_MIN_ROWS
            + table.frameWidth() * 2
            + scrollbar
        )
        if table.minimumHeight() != height:
            table.setMinimumHeight(height)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (
            QEvent.Type.FontChange,
            QEvent.Type.StyleChange,
            QEvent.Type.Polish,
            QEvent.Type.ScreenChangeInternal,
            QEvent.Type.FocusIn,  # 고른 표의 테두리(`:focus`)가 두꺼워진다
            QEvent.Type.FocusOut,
        ):
            self._fit_table_height()
            # 테두리 폭과 막대 크기는 스타일이 다 입혀진 다음에 정해지므로 한 번 더 잰다
            QTimer.singleShot(0, self, self._fit_table_height)
        return super().eventFilter(watched, event)

    def showEvent(self, event: QShowEvent) -> None:
        self._fit_table_height()  # 스타일이 입혀진 뒤의 머리줄로 다시 잰다
        super().showEvent(event)

    def __init__(self, prefix: str = "firstSetup") -> None:
        super().__init__(1, SETUP_COINS_INFO, prefix=prefix)
        self._markets: tuple[Market, ...] = ()
        self._quotes: dict[str, CoinQuote] = {}
        self._stale = False
        self._picks: list[str] = []
        self._sort: tuple[int, bool] | None = None
        self._rows: list[tuple[Market, CoinQuote | None]] = []

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(theme.FIELD_GAP)
        top.addWidget(make_label(SETUP_SEARCH_LABEL, f"{self.area}CoinSearchLabel"))
        self._search = QLineEdit()
        self._search.setObjectName(f"{self.area}CoinSearch")
        self._search.setPlaceholderText(SETUP_COIN_SEARCH_PLACEHOLDER)
        self._search.setMinimumHeight(theme.FIELD_MIN_HEIGHT)
        self._search.textChanged.connect(lambda _text: self._rebuild())
        self._set_search_open(False)  # 받으라고 한 목록이 아직 없다(M1 명세 3.14.3)
        top.addWidget(self._search, 1)
        self._refresh = QPushButton(SETUP_COIN_REFRESH_TEXT)
        self._refresh.setObjectName(f"{self.area}CoinRefresh")
        self._refresh.clicked.connect(self.refresh_requested)
        top.addWidget(self._refresh)
        self.body.addLayout(top)

        self._quote_error = make_label("", f"{self.area}QuoteError")
        self._quote_error.setStyleSheet(f"color: {theme.ERROR};")
        self._quote_error.hide()
        self.body.addWidget(self._quote_error)

        self._pages = QStackedWidget()
        self._pages.setObjectName(f"{self.area}CoinPages")
        message_page = QWidget()
        message_layout = QVBoxLayout(message_page)
        message_layout.setContentsMargins(0, 0, 0, 0)
        self._message = make_label("", f"{self.area}CoinsMessage")
        self._retry = QPushButton(RETRY_TEXT)
        self._retry.setObjectName(f"{self.area}CoinsRetry")
        self._retry.clicked.connect(self.retry_requested)
        message_layout.addWidget(self._message)
        message_layout.addWidget(self._retry, 0, Qt.AlignmentFlag.AlignLeft)
        message_layout.addStretch(1)
        self._pages.addWidget(message_page)
        table_page = QWidget()
        table_layout = QVBoxLayout(table_page)
        table_layout.setContentsMargins(0, 0, 0, 0)
        table_layout.setSpacing(theme.LABEL_GAP)
        self._table = make_data_table(f"{self.area}CoinTable")
        self._table.setColumnCount(len(SETUP_COIN_COLUMNS))
        self._table.verticalHeader().setDefaultSectionSize(theme.TABLE_ROW_HEIGHT)
        self._table.horizontalHeader().setSectionsClickable(True)
        self._table.horizontalHeader().sectionClicked.connect(self._on_header)
        self._table.cellClicked.connect(self._on_cell)
        self._table.setSelectionMode(self._table.SelectionMode.NoSelection)
        self._fit_table_height()
        # 머리줄 글꼴이나 스타일이 바뀌면(배율 변경, 스타일 적용) 최소 높이를 다시 잰다
        self._table.installEventFilter(self)
        self._table.horizontalHeader().installEventFilter(self)
        table_layout.addWidget(self._table, 1)
        self._no_match = make_label(NO_COIN_FOUND, f"{self.area}CoinsNoMatch")
        set_role(self._no_match, theme.ROLE_SUB)
        self._no_match.hide()
        table_layout.addWidget(self._no_match)
        self._pages.addWidget(table_page)
        self.body.addWidget(self._pages, 1)

        self._live_note = make_label(LIVE_NEW_COIN_NOTE, f"{self.area}CoinsLiveNote")
        self._live_note.hide()
        self.body.addWidget(self._live_note)
        self._adding_locked = False
        self._caution = make_label(CAUTION_NOTE, f"{self.area}CautionNote")
        self._caution.setStyleSheet(f"color: {theme.CAUTION};")
        self._caution.hide()
        self.body.addWidget(self._caution)
        title = make_label(SETUP_PICKED_TITLE, f"{self.area}PickedTitle")
        set_role(title, theme.ROLE_GROUP)
        self.body.addWidget(title)
        self._picked = QWidget()
        self._picked.setObjectName(f"{self.area}Picked")
        self._picked_layout = QVBoxLayout(self._picked)
        self._picked_layout.setContentsMargins(0, 0, 0, 0)
        self._picked_layout.setSpacing(theme.LABEL_GAP)
        self.body.addWidget(self._picked)
        self._header_labels()
        self._rebuild()
        self._rebuild_picked()

    # --- 바깥에서 쓰는 것 ---

    def picks(self) -> tuple[str, ...]:
        """고른 마켓 코드. 이 순서가 설정 목록의 순서다."""
        return tuple(self._picks)

    def set_picks(self, coins: tuple[str, ...]) -> None:
        """고른 코인을 바꾼다(`changed`를 내지 않는다). 3개까지만 받는다."""
        picks: list[str] = []
        for market in coins:
            if market not in picks and len(picks) < MAX_COINS:
                picks.append(market)
        self._picks = picks
        self._rebuild()
        self._rebuild_picked()

    def set_markets(self, markets: tuple[Market, ...]) -> None:
        self._markets = markets
        self._rebuild()
        self._rebuild_picked()

    def _set_search_open(self, has_list: bool) -> None:
        """코인 찾기 칸은 목록이 있을 때만 쓸 수 있다. 칸 전체를 흐리게 하는 `set_dim`이 다시 켜지
        않게 잠금 속성을 함께 둔다."""
        self._search.setProperty(LOCK_PROPERTY, not has_list)
        pages = getattr(self, "_pages", None)
        form_open = pages is None or pages.isEnabledTo(self)  # 칸 전체가 흐리면 그대로 흐리다
        self._search.setEnabled(has_list and form_open)

    def show_mode(self, mode: PickerMode) -> None:
        """코인 목록의 모습: 목록이 있으면 표, 아니면 글 하나(불러오는 중, 받지 못함, 일시 차단).
        목록이 없는 동안 찾기 칸은 흐리다."""
        self._set_search_open(mode.kind is PickerKind.READY)
        if mode.kind is PickerKind.READY:
            self._pages.setCurrentIndex(_TABLE_PAGE)
            return
        self._pages.setCurrentIndex(_MESSAGE_PAGE)
        self._message.setText(mode.text)
        self._message.setVisible(bool(mode.text))
        self._retry.setVisible(mode.retry)

    def set_quotes(self, view: CoinQuoteListView) -> None:
        """받은 시세를 표에 보인다. 읽지 못했으면 마지막 값을 흐리게 두고 글을 보인다(3.3)."""
        if view.error_name is not None:
            self._stale = True
            self._quote_error.setText(setup_quote_error_text(view.error_name))
            self._quote_error.show()
        else:
            self._stale = False
            self._quote_error.setText("")
            self._quote_error.hide()
            self._quotes = {quote.market: quote for quote in view.quotes}
        self._rebuild()

    def blocked(self) -> bool:
        """고른 코인이 없으면 "다음"만 흐리다(까닭 글은 명세에 없다)."""
        return not self._picks

    def sort_state(self) -> tuple[int, bool] | None:
        """지금 정렬(열, 오름차순인지). 기본 정렬이면 `None`."""
        return self._sort

    def row_markets(self) -> tuple[str, ...]:
        """표에 보이는 줄의 마켓 코드(위에서부터)."""
        return tuple(market.market for market, _quote in self._rows)

    def set_adding_locked(self, locked: bool) -> None:
        """실거래 중에는 새 코인을 고를 수 없다. 이미 고른 코인을 빼는 것과 순서를 바꾸는 것은
        된다(M5 명세 3.7.4). 곁에 글이 보인다."""
        self._adding_locked = locked
        self._live_note.setVisible(locked)

    def toggle(self, market: str) -> None:
        """그 코인을 고르거나 푼다(줄을 누른 것과 같다)."""
        if market in self._picks:
            self._picks.remove(market)
        elif len(self._picks) < MAX_COINS and not self._adding_locked:
            self._picks.append(market)
        else:
            return
        self._rebuild()
        self._rebuild_picked()
        self.changed.emit()

    # --- 안쪽 ---

    def _header_labels(self) -> None:
        labels = list(SETUP_COIN_COLUMNS)
        column, ascending = self._sort if self._sort is not None else _DEFAULT_SORT
        arrow = "▲" if ascending else "▼"
        labels[column] = f"{labels[column]} {arrow}"
        self._table.setHorizontalHeaderLabels(labels)

    def _on_header(self, column: int) -> None:
        if column == _COL_MARK:
            return
        if self._sort is None or self._sort[0] != column:
            self._sort = (column, True)
        elif self._sort[1]:
            self._sort = (column, False)
        else:
            self._sort = None  # 세 번째: 기본 정렬
        self._header_labels()
        self._rebuild()

    def _on_cell(self, row: int, _column: int) -> None:
        item = self._table.item(row, _COL_MARK)
        market = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        if isinstance(market, str):
            self.toggle(market)

    def _matches(self, market: Market) -> bool:
        text = self._search.text().strip().casefold()
        if not text:
            return True
        return text in coin_label(market.market).casefold() or text in market.name.casefold()

    def _rebuild(self) -> None:
        rows = [
            (market, self._quotes.get(market.market))
            for market in self._markets
            if self._matches(market)
        ]
        self._rows = sort_rows(rows, self._sort)
        table = self._table
        table.blockSignals(True)
        table.clearContents()
        table.setRowCount(len(self._rows))
        for index, (market, quote) in enumerate(self._rows):
            mark = QTableWidgetItem(
                SETUP_PICKED_MARK if market.market in self._picks else SETUP_UNPICKED_MARK
            )
            mark.setData(Qt.ItemDataRole.UserRole, market.market)
            mark.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            table.setItem(index, _COL_MARK, mark)
            table.setCellWidget(index, _COL_NAME, self._name_label(market))
            price = format_price(quote.price) if quote and quote.price is not None else NO_VALUE
            change = (
                signed_percent(quote.change_rate)
                if quote is not None and quote.change_rate is not None
                else NO_VALUE
            )
            value = setup_trade_value_text(quote.trade_value if quote else None)
            for column, text in ((_COL_PRICE, price), (_COL_CHANGE, change), (_COL_VALUE, value)):
                table.setItem(index, column, self._value_item(column, text))
        table.blockSignals(False)
        empty = bool(self._markets) and not self._rows
        self._no_match.setVisible(empty)
        table.setVisible(not empty)
        self._caution.setVisible(any(m.caution for m in self._markets if m.market in self._picks))

    def _name_label(self, market: Market) -> QLabel:
        caution = (
            f' <span style="color:{theme.CAUTION};">{escape(CAUTION_LABEL)}</span>'
            if market.caution
            else ""
        )
        label = QLabel(
            f"{escape(market.name)}{caution}<br>"
            f'<span style="color:{theme.TEXT_SUB};">{escape(coin_label(market.market))}</span>'
        )
        label.setObjectName(f"{self.area}CoinName_{market.market}")
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setContentsMargins(theme.FIELD_GAP, 0, theme.FIELD_GAP, 0)
        label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        return label

    def _value_item(self, column: int, text: str) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        color: str | None = None
        if self._stale:
            color = theme.TEXT_DISABLED  # 마지막 값을 흐리게(3.3)
        elif text == NO_VALUE:
            color = theme.TEXT_SUB
        elif column == _COL_CHANGE:
            trend = trend_of(text)
            if trend == theme.TREND_RISE:
                color = theme.RISE
            elif trend == theme.TREND_FALL:
                color = theme.FALL
        if color is not None:
            item.setForeground(QColor(color))
        return item

    def _rebuild_picked(self) -> None:
        layout = self._picked_layout
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        names = {market.market: market.name for market in self._markets}
        count = len(self._picks)
        for index, market in enumerate(self._picks):
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(theme.FIELD_GAP)
            name = names.get(market)
            text = f"{index + 1}. {coin_label(market)}" + (f" {name}" if name else "")
            label = make_label(text, f"{self.area}PickedName_{market}")
            row_layout.addWidget(label, 1)
            up = self._small_button(MOVE_UP_TEXT, f"{self.area}PickUp_{market}", index > 0)
            up.clicked.connect(lambda _c=False, m=market: self._move(m, -1))
            down = self._small_button(
                MOVE_DOWN_TEXT, f"{self.area}PickDown_{market}", index < count - 1
            )
            down.clicked.connect(lambda _c=False, m=market: self._move(m, 1))
            remove = self._small_button(REMOVE_TEXT, f"{self.area}PickRemove_{market}", True)
            remove.clicked.connect(lambda _c=False, m=market: self.toggle(m))
            for button in (up, down, remove):
                row_layout.addWidget(button)
            layout.addWidget(row)

    @staticmethod
    def _small_button(text: str, name: str, enabled: bool) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(name)
        button.setEnabled(enabled)
        return button

    def _move(self, market: str, step: int) -> None:
        index = self._picks.index(market)
        target = index + step
        if not 0 <= target < len(self._picks):
            return
        self._picks[index], self._picks[target] = self._picks[target], self._picks[index]
        self._rebuild_picked()
        self.changed.emit()
