"""현황의 '최근 체결 3건'과 '해야 할 일'(판 1.3.0 명세 3.1의 B2, B3). 읽기 값만 만든다.

- 최근 체결: 지금 모드의 체결 가운데 가장 늦은 3건(늦은 순서). 없으면 빈 목록이다. `TodayView`의
  `recent_fills`로 간다.
- 해야 할 일: 지금 모드의 알림 가운데 행동이 필요한 것만이다. 알림 분류가 오류(`ERROR`)이고 아직
  보지 않은 것(오류, 오류 멈춤, 손절 안 됨, 확인 안 된 주문이 이 분류에 든다. 일반 거래·보고서·
  제한·보유·기타 알림은 아니다). 새것이 앞이고 없으면 빈 목록이다. `AlertsView`의 `todos`로 간다.
저장 구조는 바꾸지 않는다.
"""

from collections.abc import Sequence
from typing import Any, Final

from coin_report_trader.core.alerts import AlertCategory
from coin_report_trader.core.views import AlertView, RecentFill, TodoItem
from coin_report_trader.storage import trading as trade_store

RECENT_FILLS: Final = 3
"""현황에 보이는 최근 체결의 수."""
TODO_CATEGORIES: Final = frozenset({AlertCategory.ERROR})
"""행동이 필요한 알림의 분류."""


def todo_items(alerts: Sequence[AlertView], mode: Any) -> tuple[TodoItem, ...]:
    """`alerts`(아무 순서)에서 지금 모드의 안 본 행동 필요 알림을 새것 앞으로 뽑는다."""
    picked = [
        alert
        for alert in alerts
        if alert.category in TODO_CATEGORIES and not alert.seen and alert.mode is mode
    ]
    picked.sort(key=lambda alert: (alert.created_at, alert.id), reverse=True)
    return tuple(
        TodoItem(
            alert_id=alert.id,
            created_at=alert.created_at,
            code=alert.code,
            category=alert.category,
            coin=alert.coin,
            text=alert.text,
            report_id=alert.report_id,
        )
        for alert in picked
    )


class OverviewMixin:
    """`DataWorker`의 조각."""

    _conn: Any
    _mode: Any

    def _recent_fills(self) -> tuple[RecentFill, ...]:
        fills = sorted(
            trade_store.list_fills(self._conn, self._mode),
            key=lambda fill: (fill.filled_utc, fill.fill_id),
            reverse=True,
        )
        return tuple(
            RecentFill(fill.filled_utc, fill.market, fill.side, fill.qty, fill.price)
            for fill in fills[:RECENT_FILLS]
        )
