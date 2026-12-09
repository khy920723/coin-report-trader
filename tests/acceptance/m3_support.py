"""처음 설정을 누르는 시험이 함께 쓰는 도구(M3 명세 4절 15번).

3단계의 처음 설정(M3 명세 3.17.5. 17번이 만든다)에는 매매 칸과 "꼭 읽을 글을 읽었습니다"가 있고,
그 칸을 다 채워야 시작 단추(`firstSetupStart`)가 눌린다. 17번 앞에는 그 칸이 없다. 이 도구는 칸이
있으면 만든 값으로 채우고 없으면 아무것도 하지 않아, 같은 시험이 17번 앞뒤 모두에서 통과한다.

객체 이름은 3.17.5의 것이다(앞머리 `firstSetup`). 일부만 있으면 17번이 덜 된 것이라 실패로 본다.
값은 모두 만든 값이다.

이 파일은 시험을 담지 않는다(`test_`로 시작하지 않아 모으지 않는다).
"""

from collections.abc import Iterable
from decimal import Decimal
from typing import Any

from PySide6.QtWidgets import QCheckBox, QWidget

from coin_report_trader.core import PauseStopLoss, TradeMethod, TradeSettings, TradeStatusView

PREFIX = "firstSetup"
COIN_RATIO = "CoinRatio_"
"""투자 비율 칸의 이름 앞머리(`{앞머리}CoinRatio_{마켓 코드}`)."""

# (이름 뒤쪽, 만든 값): 고른 코인 하나(100%)의 예산 1,000,000원에서 첫 매수 20%(200,000원)와 추가
# 한 번 10%(100,000원)는 3.11.2의 하한(5,790원, 5,500원)을 넘고 합 30%는 100% 안이다.
LINE_VALUES = (
    ("Budget", "1,000,000"),
    ("FirstRatio", "20"),
    ("MrFirstRatio", "20"),
    ("AddRatio", "10"),
    ("Tolerance", "1"),
    ("StopRatio", "5"),
    ("DailyLoss", "3,000"),
    ("OrderInterval", "60"),
    ("MrLoss", "5"),
    ("PaperFunds", "1,000,000"),
    ("BackupDays", "7"),
)
BUTTONS = ("Method_trend", "PauseStop_keep", "MrSell_no")
"""둥근 단추(매매 방식, '멈춤' 중 손절, '팔지')의 이름 뒤쪽. 값은 3.11.1의 값이다."""
READ = "Read"
TRADE_NAMES = (*(name for name, _ in LINE_VALUES), *BUTTONS, READ)


PLANTED_PRICE = Decimal(1000)
"""고른 코인의 만든 현재가(1,000 근처의 정수. M3 명세 3.19). 23번 뒤의 손절 점검이 읽는다(3.9)."""


def planted_trade(coins: Iterable[str]) -> TradeSettings:
    """'처음 설정을 마친 DB'에 심는 3단계 값(3.11.1. 위의 만든 값과 같다).

    `write_settings`가 이 값이 든 설정을 쓰면 `first_setup_level`이 "3"이 되고 `paper_accounts`에
    가상 계정(가상 자금 1,000,000원)이 한 줄 생긴다(3.11.3, 3.12). 투자 비율은 고른 코인마다 나눈다.
    """
    markets = tuple(coins)
    ratios = dict(zip(markets, _shares(len(markets)), strict=True)) if markets else {}
    return TradeSettings(
        budget=Decimal(1_000_000),
        coin_ratios=ratios,
        first_ratio=Decimal(20),
        mr_first_ratio=Decimal(20),
        add_ratio=Decimal(10),
        tolerance=Decimal(1),
        stop_ratio=Decimal(5),
        daily_loss_limit=Decimal(3000),
        order_interval_s=60,
        method=TradeMethod.TREND,
        pause_stop_loss=PauseStopLoss.KEEP,
        mr_sell_unknown_fee=False,
        mr_tolerable_loss=Decimal(5),
        paper_funds=Decimal(1_000_000),
        backup_days=7,
    )


def plant_prices(quote: Any, coins: Iterable[str]) -> None:
    """가짜 시세에 고른 코인의 현재가를 정한다(정하지 않으면 가짜가 `KeyError`를 낸다. 3.19)."""
    quote.set_prices(dict.fromkeys(coins, PLANTED_PRICE))


def release_error_pause(rig: Any) -> bool:
    """다시 켠 뒤 오류 멈춤이면 푼다(`resume_error`. 앱의 `resumeErrorButton`을 누르는 것과 같다).

    오류 멈춤이 아니거나 멈춤의 값이 아직 없으면(25번 앞) 아무것도 하지 않고 거짓이다.
    """
    views = rig.sink.of(TradeStatusView)
    if not views or not views[-1].error_paused:
        return False
    rig.data.resume_error()
    rig.settle()
    return True


def _shares(count: int) -> list[Decimal]:
    """합이 100이 되는 소수 둘째 자리까지의 몫. 마지막 칸이 나머지를 받는다."""
    each = (Decimal(100) / count).quantize(Decimal("0.01"), rounding="ROUND_DOWN")
    return [*([each] * (count - 1)), Decimal(100) - each * (count - 1)]


def trade_fields_exist(parent: QWidget, *, prefix: str = PREFIX) -> bool:
    """처음 설정의 단계 화면(`SetupScreen`)이 이 화면에 있는지. 틀(`flow`)로 본다."""
    return prefix == PREFIX and getattr(parent, "flow", None) is not None


def fill_trade_fields(parent: QWidget, *, prefix: str = PREFIX, read: bool = True) -> int:
    """처음 설정을 S1~S9의 기본값 그대로 넘기고(코인을 먼저 고른 뒤에 부른다) `read`가 참이면
    S9의 "꼭 읽을 글을 읽었습니다"도 고른다. "모의매매 시작"은 누르지 않는다(`start_first_setup`).
    넘긴 단계의 수를 돌려준다. 단계 화면이 없는 화면(설정 화면)이면 0이고 아무것도 하지 않는다.
    """
    flow = getattr(parent, "flow", None)
    if prefix != PREFIX or flow is None:
        return 0
    steps = 0
    while flow.current_number() < len(flow.steps):
        assert flow.next.isEnabled(), f"S{flow.current_number()}: {flow.reason_label.text()}"
        flow.next.click()
        steps += 1
    if read:
        check = parent.findChild(QCheckBox, f"{prefix}{READ}")
        assert check is not None, f"{prefix}{READ}가 없다"
        check.setChecked(True)
    return steps


def start_first_setup(parent: QWidget) -> None:
    """S9의 "모의매매 시작"을 누른다(`fill_trade_fields` 뒤)."""
    flow = parent.flow  # type: ignore[attr-defined]
    assert flow.next.isEnabled(), flow.reason_label.text()
    flow.next.click()
