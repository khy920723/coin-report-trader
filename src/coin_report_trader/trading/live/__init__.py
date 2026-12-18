"""실거래(M5 명세 3.6, 3.7): 실거래 허용 값, 연결 고르기, 실거래 켜기의 조건, 업비트 거래소 경계.

- `switch`: 실거래 허용 값 `LIVE_TRADING_ALLOWED`(3.7.1).
- `select`: `select_exchange`와 `LiveNotAllowed`(3.7.1). `UpbitExchange`를 만드는 곳은 여기 하나다.
- `unlock`: `live_blocks`, 모의 회차를 세는 셈(코인마다 매매 방식), 조건 7, 자산 검사
  `live_budget_fits`(3.7.2), 실거래 예산이 비었을 때의 기본값 `with_default_live_budget`(처음 설정
  3.5.3), 실거래 설정의 N회 검사 `live_edit_blocks`와 `live_trade_ok`, 마지막 `paper_reset`의
  때 `last_paper_reset`(모의매매 설정 명세 3.6~3.8).
- `open_orders`: 걸린 실거래 주문의 수 `open_live_orders`(프로그램 지우기 명세 3.5, 3.8).
- `pause_paper`: 실거래 켜기 때 모의매매를 멈추는 `pause_paper_for_live`(메뉴 나누기 명세 3.3, 3.7).
- `upbit_exchange`: `UpbitExchange`(3.6.1~3.6.4)와 체결·손익·원화 잔고의 셈.
- `reconcile`: 대조의 셈과 외부 변동·A-6·A-7의 셈(3.6.3, 3.6.5, 3.6.6).
- `account_view`: 계정 화면의 읽기와 셈 `build_account_view`(3.15.2).

`__all__`에는 이 폴더에서 정의한 이름만 넣는다(`core/`의 타입을 다시 내보내지 않는다).
"""

from coin_report_trader.trading.live.account_view import (
    NOTE_NO_AVG,
    NOTE_NO_KRW_MARKET,
    NOTE_NO_PRICE,
    account_price_markets,
    build_account_view,
)
from coin_report_trader.trading.live.open_orders import open_live_orders
from coin_report_trader.trading.live.pause_paper import PaperPauseResult, pause_paper_for_live
from coin_report_trader.trading.live.reconcile import (
    KRW_MARKET,
    ExternalChange,
    LiveSnapshot,
    canceled_direct_orders,
    direct_lock_started,
    direct_locked,
    direct_orders,
    find_external_changes,
    program_deltas,
    program_locked,
    queried_state,
    snapshot_rows,
)
from coin_report_trader.trading.live.select import LiveNotAllowed, select_exchange
from coin_report_trader.trading.live.switch import LIVE_TRADING_ALLOWED
from coin_report_trader.trading.live.unlock import (
    PAPER_RESET_KIND,
    RESET_KINDS,
    RoundReport,
    SettingEvent,
    count_paper_rounds,
    last_paper_reset,
    live_blocks,
    live_budget_fits,
    live_edit_blocks,
    live_settings_ok,
    live_trade_ok,
    paper_round_counts,
    with_default_live_budget,
)
from coin_report_trader.trading.live.upbit_exchange import (
    UPBIT_STATES,
    UpbitExchange,
    executed_qty,
    live_account_for_limits,
    live_krw_enough,
    live_realized_pnl,
    new_trades,
)

__all__ = [
    "KRW_MARKET",
    "LIVE_TRADING_ALLOWED",
    "NOTE_NO_AVG",
    "NOTE_NO_KRW_MARKET",
    "NOTE_NO_PRICE",
    "PAPER_RESET_KIND",
    "RESET_KINDS",
    "UPBIT_STATES",
    "ExternalChange",
    "LiveNotAllowed",
    "LiveSnapshot",
    "PaperPauseResult",
    "RoundReport",
    "SettingEvent",
    "UpbitExchange",
    "account_price_markets",
    "build_account_view",
    "canceled_direct_orders",
    "count_paper_rounds",
    "direct_lock_started",
    "direct_locked",
    "direct_orders",
    "executed_qty",
    "find_external_changes",
    "last_paper_reset",
    "live_account_for_limits",
    "live_blocks",
    "live_budget_fits",
    "live_edit_blocks",
    "live_krw_enough",
    "live_realized_pnl",
    "live_settings_ok",
    "live_trade_ok",
    "new_trades",
    "open_live_orders",
    "paper_round_counts",
    "pause_paper_for_live",
    "program_deltas",
    "program_locked",
    "queried_state",
    "select_exchange",
    "snapshot_rows",
    "with_default_live_budget",
]
