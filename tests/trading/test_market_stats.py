"""코인 시세 읽기(처음 설정 명세 3.3, 4절의 1번)의 시험.

- 진짜 `HttpQuoteSource.get_market_stats`는 소켓을 열지 않고 `httpx.MockTransport`로 본다.
- `QuoteClient.read_market_stats`는 가짜 시세와 가짜 시계로 본다.
- 응답은 필드 이름의 꼴만 따르고, 값은 모두 만든 숫자다.
"""

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from decimal import Decimal

import httpx
import pytest
from fakes.clock import FakeClock
from fakes.quote import FakeQuoteSource

from coin_report_trader.core import QuoteError
from coin_report_trader.core.texts import ERROR_BAD_RESPONSE, ERROR_NETWORK, ERROR_SERVER
from coin_report_trader.trading.quote import (
    HttpQuoteSource,
    MarketStat,
    MarketStatSource,
    QuoteClient,
)

BASE = "https://quote.test"
A = "KRW-AAA"
B = "KRW-BBB"
NOW = datetime(2026, 1, 5, 3, 20, tzinfo=UTC)
D = Decimal


def item(market: str, price: str = "1100", rate: str | None = "0.0125", value: str | None = "5000"):
    parts = [f'"market": "{market}"', f'"trade_price": {price}']
    if rate is not None:
        parts.append(f'"signed_change_rate": {rate}')
    if value is not None:
        parts.append(f'"acc_trade_price_24h": {value}')
    return "{" + ", ".join(parts) + "}"


def source_with(text: str, status: int = 200):
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(status, content=text.encode())

    return HttpQuoteSource(transport=httpx.MockTransport(respond), base_url=BASE), requests


# --- 값 ---------------------------------------------------------------------------------------


def test_market_stat_is_frozen_with_the_four_fields_in_order() -> None:
    stat = MarketStat(A, D(1100), D("0.0125"), D(5000))
    assert (stat.market, stat.price, stat.change_rate, stat.trade_value) == (
        A,
        D(1100),
        D("0.0125"),
        D(5000),
    )
    with pytest.raises(FrozenInstanceError):
        stat.price = D(1)  # type: ignore[misc]


# --- 진짜 소스 --------------------------------------------------------------------------------


def test_http_source_is_a_stat_source() -> None:
    source, _ = source_with("[]")
    assert isinstance(source, MarketStatSource)


def test_reads_three_values_in_the_asked_order_with_one_request() -> None:
    text = f"[{item(B, '500.5', '-0.034', '12345.5')}, {item(A, '1100', '0.0125', '5000')}]"
    source, requests = source_with(text)
    assert source.get_market_stats((A, B)) == (
        MarketStat(A, D(1100), D("0.0125"), D(5000)),
        MarketStat(B, D("500.5"), D("-0.034"), D("12345.5")),
    )
    (request,) = requests
    assert request.url.path == "/v1/ticker"
    assert request.url.params["markets"] == "KRW-AAA,KRW-BBB"
    assert "origin" not in request.headers
    assert "authorization" not in request.headers


def test_missing_rate_or_value_becomes_none() -> None:
    source, _ = source_with(f"[{item(A, rate=None, value=None)}, {item(B, rate='null')}]")
    assert source.get_market_stats((A, B)) == (
        MarketStat(A, D(1100), None, None),
        MarketStat(B, D(1100), None, D(5000)),
    )


def test_change_rate_may_be_zero_and_value_may_be_zero() -> None:
    source, _ = source_with(f"[{item(A, rate='0', value='0')}]")
    assert source.get_market_stats((A,)) == (MarketStat(A, D(1100), D(0), D(0)),)


@pytest.mark.parametrize(
    "text",
    [
        f"[{item(A)}]",  # B가 빠짐
        f"[{item(A)}, {item(A)}]",  # 겹침
        f"[{item(A)}, {item(B)}, {item(A)}]",  # 다 있지만 겹침
        f"[{item(A)}, {item(B)}, {item('KRW-CCC')}]",  # 다 있지만 더 있음
        f"[{item(A)}, {item('KRW-CCC')}]",  # 묻지 않은 마켓
        f"[{item(A, price='0')}, {item(B)}]",  # 현재가 0
        f'[{item(A)}, {{"market": "{B}", "signed_change_rate": 0.1}}]',  # trade_price 없음
        f"[{item(A, rate=chr(34) + 'abc' + chr(34))}, {item(B)}]",  # 숫자 글이 아님
        f"[{item(A, rate='true')}, {item(B)}]",  # 참·거짓
        f"[{item(A, value='-1')}, {item(B)}]",  # 거래대금이 0보다 작음
        "{}",
        "not json",
    ],
)
def test_unreadable_replies_are_bad_response(text: str) -> None:
    source, _ = source_with(text)
    with pytest.raises(QuoteError) as caught:
        source.get_market_stats((A, B))
    assert caught.value.error_name == ERROR_BAD_RESPONSE


def test_status_errors_keep_their_names() -> None:
    source, _ = source_with("{}", status=500)
    with pytest.raises(QuoteError) as caught:
        source.get_market_stats((A,))
    assert caught.value.error_name == ERROR_SERVER


@pytest.mark.parametrize("markets", [(), (A, A), ("KRW-aaa",)])
def test_bad_arguments_are_refused_before_sending(markets: tuple[str, ...]) -> None:
    source, requests = source_with("[]")
    with pytest.raises(ValueError, match="마켓"):
        source.get_market_stats(markets)
    assert requests == []


# --- 감싸는 부품 ------------------------------------------------------------------------------


def client_with():
    clock = FakeClock(NOW)
    quotes = FakeQuoteSource(clock=clock)
    quotes.set_stats(
        MarketStat(A, D(1100), D("0.01"), D(5000)),
        MarketStat(B, D(500), None, None),  # 전일대비와 거래대금이 없는 코인
    )
    return QuoteClient(quotes, clock), quotes


def test_read_market_stats_is_one_request_in_the_asked_order() -> None:
    client, quotes = client_with()
    assert client.read_market_stats((B, A)) == (
        MarketStat(B, D(500), None, None),
        MarketStat(A, D(1100), D("0.01"), D(5000)),
    )
    assert [r.market for r in quotes.stats_requests()] == ["KRW-BBB,KRW-AAA"]
    assert len(quotes.requests) == 1


def test_read_market_stats_with_nothing_to_ask_sends_nothing() -> None:
    client, quotes = client_with()
    assert client.read_market_stats(()) == ()
    assert quotes.requests == []


def test_read_market_stats_shares_the_limit_with_the_other_reads() -> None:
    client, quotes = client_with()
    quotes.set_prices({A: D(1100)})
    for _ in range(3):
        client.read_price(A)
    client.list_markets()
    client.read_market_stats((A, B))  # 다섯째
    client.read_market_stats((A,))  # 여섯째는 첫 요청에서 1초 뒤
    times = [r.monotonic for r in quotes.requests]
    assert times[5] - times[0] > 1.0


def test_read_market_stats_errors_are_raised_as_is_without_retrying() -> None:
    client, quotes = client_with()
    quotes.script(QuoteError(ERROR_NETWORK), kind="stats")
    with pytest.raises(QuoteError) as caught:
        client.read_market_stats((A, B))
    assert caught.value.error_name == ERROR_NETWORK
    assert len(quotes.stats_requests()) == 1


def test_read_market_stats_refuses_an_answer_in_another_order_or_set() -> None:
    class Wrong:
        def get_market_stats(self, markets: tuple[str, ...]) -> tuple[MarketStat, ...]:
            return (MarketStat(B, D(1), None, None),)

    with pytest.raises(QuoteError) as caught:
        QuoteClient(Wrong(), FakeClock(NOW)).read_market_stats((A,))  # type: ignore[arg-type]
    assert caught.value.error_name == ERROR_BAD_RESPONSE


def test_read_market_stats_needs_a_stat_source() -> None:
    class OnlyPrice:
        def get_price(self, market: str) -> Decimal:
            return Decimal(1)

    with pytest.raises(TypeError, match="MarketStatSource"):
        QuoteClient(OnlyPrice(), FakeClock(NOW)).read_market_stats((A,))  # type: ignore[arg-type]


# --- 가짜 -------------------------------------------------------------------------------------


def test_fake_is_a_stat_source_and_refuses_unset_or_bad_asks() -> None:
    fake = FakeQuoteSource()
    assert isinstance(fake, MarketStatSource)
    with pytest.raises(KeyError):
        fake.get_market_stats((A,))
    with pytest.raises(ValueError, match="마켓"):
        fake.get_market_stats(())
    with pytest.raises(ValueError, match="마켓"):
        fake.get_market_stats((A, A))
    assert fake.requests == []
