"""걸린 실거래 주문의 수(프로그램 지우기 명세 3.5, 3.8).

읽기만 한다. 주문도 취소도 대조도 하지 않고 거래소를 부르지 않는다. 앱의 "프로그램 지우기" 단추와
지우기 파일의 읽기 전용 점검이 같은 함수를 쓴다(읽기 전용으로 연 DB 연결을 받는다).

닫히지 않은 주문은 `OrderState`의 끝난 상태(체결, 취소, 보내지지 않음, 실패)가 아닌 것이다.
곧 거래소에 아직 걸려 있을 수 있는 걸림(`OPEN`)과 확인 안 됨(`UNCONFIRMED`)이다
(`orders/states.py`의 상태 차례).
"""

import sqlite3

from coin_report_trader.core.alerts import Mode
from coin_report_trader.core.errors import StorageError
from coin_report_trader.trading.orders.states import STATE_CHANGES

_NOT_CLOSED = tuple(
    sorted(state.value for state, next_states in STATE_CHANGES.items() if next_states)
)
"""아직 다른 상태로 바뀔 수 있는, 곧 닫히지 않은 상태의 값."""

_MARKS = ", ".join("?" for _ in _NOT_CLOSED)
_QUERY = f"SELECT COUNT(*) FROM orders WHERE mode = ? AND state IN ({_MARKS})"


def open_live_orders(conn: sqlite3.Connection) -> int:
    """모드가 `live`인 주문 가운데 아직 닫히지 않은 것의 수.

    읽기만 하므로 `mode=ro`로 연 연결도 받는다. 표를 읽지 못하면 `StorageError`다(앱은 읽지 못함을
    알리고, 지우기 파일은 줄을 더하지 않는다. 프로그램 지우기 명세 3.5).
    """
    try:
        row = conn.execute(_QUERY, (Mode.LIVE.value, *_NOT_CLOSED)).fetchone()
    except sqlite3.Error as exc:
        raise StorageError("주문 읽기") from exc
    return int(row[0])

