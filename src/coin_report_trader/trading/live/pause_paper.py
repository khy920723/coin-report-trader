"""실거래 켜기 때 모의매매를 멈추는 일(메뉴 나누기 명세 3.3의 4, 3.7).

계산과 차례만 정한다. DB를 열지 않고 시세를 부르지 않는다. 멈춤 상태를 표 `pauses`에 쓰고 도는
회차를 버리는 것은 `app`의 '멈춤'(`pause_flow`)이 하던 대로 `app`이 한다.

- 사용자 멈춤을 건다('멈춤'과 같은 `pause_user`). 이미 사용자 멈춤이면 그대로 두고 주문도
  건드리지 않는다(그때의 '멈춤'이 이미 취소했다). 오류 멈춤은 그대로다.
- 프로그램이 건 모의 주문(`orders`의 걸린 모의 주문)을 취소한다. 취소하는 길은 새로 만들지 않는다.
  `cancel`은 '멈춤'이 모든 걸린 주문에 쓰는 취소(취소 전 판정, 체결이면 체결로 씀, 판정하지
  못하면 취소를 확인하지 못한 주문으로 둠)이고, 이 모듈은 그것을 걸린 모의 주문마다 부르기만
  한다. 실거래 주문은 건드리지 않는다.
- 처음부터 다시 시작(모의매매 설정 명세 3.6의 차례 2)도 이 함수를 쓴다. 취소를 확인하지 못한 주문이
  남았는지는 `PaperPauseResult.uncanceled`다.
- 가상 보유는 팔지 않는다. 가상 평균 매수가도 그대로다(이 모듈은 계정을 읽지도 쓰지도 않는다).
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

from coin_report_trader.core.alerts import Mode
from coin_report_trader.core.trade import OrderRecord, OrderState
from coin_report_trader.trading.risk.pause import PauseState, pause_user


@dataclass(frozen=True)
class PaperPauseResult:
    """모의매매를 멈춘 결과."""

    pause: PauseState
    """멈춘 뒤의 멈춤 상태."""
    newly_paused: bool
    """이번에 사용자 멈춤을 새로 걸었다(이미 사용자 멈춤이면 거짓)."""
    canceled: tuple[int, ...]
    """취소한 주문의 `order_id`."""
    kept: tuple[int, ...]
    """취소하지 못한 주문의 `order_id`(체결로 판정되었거나 판정하지 못해 걸린 그대로)."""

    @property
    def uncanceled(self) -> bool:
        """취소를 확인하지 못한 모의 주문이 남았다(처음부터 다시 시작이 이때 멈춘다.
        모의매매 설정 명세 3.6의 차례 2)."""
        return bool(self.kept)


def pause_paper_for_live(
    pause: PauseState,
    open_orders: Iterable[OrderRecord],
    cancel: Callable[[OrderRecord], bool],
    *,
    cancel_when_paused: bool = False,
) -> PaperPauseResult:
    """실거래를 켜기로 확인했을 때 모의매매를 멈춘다(차례는 모듈 설명).

    `open_orders`는 지금 걸린 주문이다. 모의 주문(`mode`가 `PAPER`)이고 `OPEN`인 것만 `cancel`로
    취소한다. `cancel`은 취소했으면 참이다.

    이미 사용자 멈춤이면 상태와 주문을 그대로 둔다. 처음부터 다시 시작은 `cancel_when_paused`를
    참으로 불러, 앞서 취소를 확인하지 못해 남은 모의 주문이 있으면 이미 멈춘 상태에서도 다시
    취소해 본다(`newly_paused`는 거짓이고 상태는 그대로다).
    """
    if pause.user and not cancel_when_paused:
        return PaperPauseResult(pause, False, (), ())
    canceled: list[int] = []
    kept: list[int] = []
    for order in open_orders:
        if order.mode is not Mode.PAPER or order.state is not OrderState.OPEN:
            continue
        (canceled if cancel(order) else kept).append(order.order_id)
    return PaperPauseResult(
        pause_user(pause), not pause.user, tuple(canceled), tuple(kept)
    )
