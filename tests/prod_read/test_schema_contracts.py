from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import httpx
import pytest

from polymarket_apis.testing.contract_assertions import (
    assert_api_contract,
    contract_failure,
    fail_contract,
    fetch_json,
)
from polymarket_apis.types.clob_types import ClobMarket, OrderBookSummary
from polymarket_apis.types.common import TimeseriesPoint
from polymarket_apis.types.data_types import (
    Activity,
    ClosedPosition,
    EventLiveVolume,
    HolderResponse,
    LeaderboardUser,
    MarketValue,
    Position,
    Trade,
    UserMetric,
    UserRank,
    ValueResponse,
)
from polymarket_apis.types.gamma_types import (
    Event,
    GammaMarket,
    Series,
    Sport,
    Tag,
    TagRelation,
    Team,
)


@pytest.fixture(scope="module")
def http_client() -> Iterator[httpx.Client]:
    with httpx.Client(http2=True, timeout=30.0) as client:
        yield client


def fetch_data_api_v2(
    name: str,
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    paginated: bool = False,
) -> Any:
    """Fetch a Data API v2 route and return the payload inside its `data` envelope."""
    body = fetch_json(name, client, url, params=params)
    if not isinstance(body, dict) or "data" not in body:
        fail_contract("schema mismatch", f"{name} response has no `data` envelope.")
    if paginated and not isinstance(body.get("pagination"), dict):
        fail_contract("schema mismatch", f"{name} response has no `pagination`.")
    return body["data"]


@pytest.fixture(scope="module")
def gamma_markets_payload(http_client: httpx.Client) -> list[dict[str, Any]]:
    payload = fetch_json(
        "gamma /markets",
        http_client,
        "https://gamma-api.polymarket.com/markets",
        params={
            "limit": 25,
            "offset": 0,
            "active": True,
            "closed": False,
            "start_date_min": int(
                (datetime.now(tz=UTC) - timedelta(days=1)).timestamp()
            ),
        },
    )
    if not isinstance(payload, list):
        fail_contract("schema mismatch", "gamma /markets returned a non-list payload.")
    if not payload:
        fail_contract("endpoint unavailable", "gamma /markets returned an empty list.")
    return payload


@pytest.fixture(scope="module")
def validated_gamma_markets(
    gamma_markets_payload: list[dict[str, Any]],
) -> list[GammaMarket]:
    markets = cast(
        "list[GammaMarket]",
        assert_api_contract("gamma /markets", list[GammaMarket], gamma_markets_payload),
    )
    return markets


@pytest.fixture(scope="module")
def gamma_market(validated_gamma_markets: list[GammaMarket]) -> GammaMarket:
    markets = validated_gamma_markets
    return markets[0]


@pytest.fixture(scope="module")
def clob_order_book_sample(
    http_client: httpx.Client,
    validated_gamma_markets: list[GammaMarket],
) -> tuple[GammaMarket, OrderBookSummary]:
    unavailable_markets: list[str] = []

    for market in validated_gamma_markets:
        if not market.token_ids:
            continue

        market_unavailable_tokens: list[str] = []
        for token_id in market.token_ids:
            try:
                response = http_client.get(
                    "https://clob.polymarket.com/book",
                    params={"token_id": token_id},
                )
            except httpx.RequestError as exc:
                market_unavailable_tokens.append(f"{token_id} (request error: {exc!r})")
                continue

            if response.status_code == 404:
                market_unavailable_tokens.append(f"{token_id} (HTTP 404)")
                continue

            try:
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                fail_contract(
                    "endpoint unavailable",
                    (
                        f"clob /book returned HTTP {exc.response.status_code}.\n"
                        f"URL: {exc.request.url}\n"
                        f"Token id: {token_id}\n"
                        "This looks like endpoint instability, auth/rate limiting, or an upstream outage."
                    ),
                )

            return market, assert_api_contract(
                "clob /book", OrderBookSummary, response.json()
            )

        if market_unavailable_tokens:
            unavailable_markets.append(
                f"{market.condition_id}: {', '.join(market_unavailable_tokens)}"
            )

    category = "endpoint unavailable"
    msg = (
        "clob /book returned no order book for any sampled Gamma market token id.\n"
        f"Checked {len(validated_gamma_markets)} recent active Gamma markets.\n"
        f"Tried: {'; '.join(unavailable_markets)}"
    )
    raise contract_failure(category, msg)


@pytest.fixture(scope="module")
def gamma_events_payload(http_client: httpx.Client) -> list[dict[str, Any]]:
    payload = fetch_json(
        "gamma /events",
        http_client,
        "https://gamma-api.polymarket.com/events",
        params={
            "limit": 5,
            "offset": 0,
            "active": "true",
            "archived": "false",
            "start_date_min": (datetime.now(tz=UTC) - timedelta(days=1)).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
        },
    )
    if not isinstance(payload, list):
        fail_contract("schema mismatch", "gamma /events returned a non-list payload.")
    if not payload:
        fail_contract("endpoint unavailable", "gamma /events returned an empty list.")
    return payload


@pytest.fixture(scope="module")
def gamma_event(gamma_events_payload: list[dict[str, Any]]) -> Event:
    events = cast(
        "list[Event]",
        assert_api_contract("gamma /events", list[Event], gamma_events_payload),
    )
    return events[0]


@pytest.fixture(scope="module")
def gamma_series_payload(http_client: httpx.Client) -> list[dict[str, Any]]:
    payload = fetch_json(
        "gamma /series",
        http_client,
        "https://gamma-api.polymarket.com/series",
        params={"limit": 5, "order": "updatedAt", "ascending": "false"},
    )
    if not isinstance(payload, list):
        fail_contract("schema mismatch", "gamma /series returned a non-list payload.")
    if not payload:
        fail_contract("endpoint unavailable", "gamma /series returned an empty list.")
    return payload


@pytest.fixture(scope="module")
def validated_gamma_series(
    gamma_series_payload: list[dict[str, Any]],
) -> list[Series]:
    series = cast(
        "list[Series]",
        assert_api_contract("gamma /series", list[Series], gamma_series_payload),
    )
    return series


@pytest.fixture(scope="module")
def gamma_series(validated_gamma_series: list[Series]) -> Series:
    series = validated_gamma_series
    for item in series:
        if item.id is not None:
            return item
    fail_contract("schema mismatch", "gamma /series returned no series with an id.")
    msg = "unreachable"
    raise AssertionError(msg)


@pytest.fixture(scope="module")
def recent_tag_id(
    gamma_events_payload: list[dict[str, Any]],
    gamma_markets_payload: list[dict[str, Any]],
) -> str:
    for payload in (*gamma_events_payload, *gamma_markets_payload):
        tags = payload.get("tags")
        if not isinstance(tags, list):
            continue
        for tag in tags:
            if not isinstance(tag, dict):
                continue
            tag_id = tag.get("id")
            if isinstance(tag_id, str) and tag_id:
                return tag_id

    fail_contract(
        "endpoint unavailable",
        "Could not derive a recent tag id from gamma /events or gamma /markets.",
    )
    msg = "unreachable"
    raise AssertionError(msg)


@pytest.fixture(scope="module")
def gamma_tags_payload(http_client: httpx.Client) -> list[dict[str, Any]]:
    payload = fetch_json(
        "gamma /tags",
        http_client,
        "https://gamma-api.polymarket.com/tags",
        params={"limit": 100, "order": "updatedAt", "ascending": "false"},
    )
    if not isinstance(payload, list):
        fail_contract("schema mismatch", "gamma /tags returned a non-list payload.")
    if not payload:
        fail_contract("endpoint unavailable", "gamma /tags returned an empty list.")
    return payload


@pytest.fixture(scope="module")
def gamma_related_tag_payload(
    http_client: httpx.Client,
    recent_tag_id: str,
) -> tuple[str, list[dict[str, Any]]]:
    payload = fetch_json(
        "gamma /tags/{id}/related-tags",
        http_client,
        f"https://gamma-api.polymarket.com/tags/{recent_tag_id}/related-tags",
        params={"status": "all"},
    )
    if not isinstance(payload, list):
        fail_contract(
            "schema mismatch",
            "gamma /tags/{id}/related-tags returned a non-list payload.",
        )
    return recent_tag_id, payload


@pytest.fixture(scope="module")
def leaderboard_payload(http_client: httpx.Client) -> list[dict[str, Any]]:
    payload = fetch_data_api_v2(
        "data /v2/leaderboard",
        http_client,
        "https://data-api.polymarket.com/v2/leaderboard",
        params={
            "category": "overall",
            "time_period": "day",
            "sort_by": "VOLUME",
            "limit": 5,
        },
        paginated=True,
    )
    if not isinstance(payload, list):
        fail_contract(
            "schema mismatch",
            "data /v2/leaderboard returned a non-list payload.",
        )
    if not payload:
        fail_contract(
            "endpoint unavailable",
            "data /v2/leaderboard returned an empty list.",
        )
    return payload


@pytest.fixture(scope="module")
def leaderboard_user(leaderboard_payload: list[dict[str, Any]]) -> LeaderboardUser:
    users = cast(
        "list[LeaderboardUser]",
        assert_api_contract(
            "data /v2/leaderboard",
            list[LeaderboardUser],
            leaderboard_payload,
        ),
    )
    with httpx.Client(http2=True, timeout=30.0) as client:
        for user in users:
            try:
                response = client.get(
                    "https://lb-api.polymarket.com/profit",
                    params={
                        "address": user.proxy_wallet,
                        "window": "all",
                        "limit": 1,
                    },
                )
                response.raise_for_status()
            except httpx.HTTPError:
                continue

            payload = response.json()
            metrics = assert_api_contract("lb-api /profit", list[UserMetric], payload)
            if metrics:
                return user

    fail_contract(
        "endpoint unavailable",
        (
            "lb-api /profit returned no rows for any sampled leaderboard user.\n"
            "Tried the top 5 leaderboard candidates from data /v2/leaderboard."
        ),
    )


@pytest.mark.prod_read
def test_gamma_markets_schema(gamma_markets_payload: list[dict[str, Any]]) -> None:
    markets = assert_api_contract(
        "gamma /markets", list[GammaMarket], gamma_markets_payload
    )
    if not markets:
        fail_contract(
            "endpoint unavailable", "gamma /markets produced no validated markets."
        )


@pytest.mark.prod_read
def test_gamma_events_schema(gamma_events_payload: list[dict[str, Any]]) -> None:
    events = assert_api_contract("gamma /events", list[Event], gamma_events_payload)
    if not events:
        fail_contract(
            "endpoint unavailable", "gamma /events produced no validated events."
        )


@pytest.mark.prod_read
def test_gamma_series_schema(validated_gamma_series: list[Series]) -> None:
    series = validated_gamma_series
    if not series:
        fail_contract(
            "endpoint unavailable", "gamma /series produced no validated series."
        )


@pytest.mark.prod_read
def test_gamma_series_by_id_schema(
    http_client: httpx.Client,
    gamma_series: Series,
) -> None:
    if gamma_series.id is None:
        fail_contract("schema mismatch", "Gamma series is missing id.")
    payload = fetch_json(
        "gamma /series/{id}",
        http_client,
        f"https://gamma-api.polymarket.com/series/{gamma_series.id}",
    )
    series = assert_api_contract("gamma /series/{id}", Series, payload)
    if series.id != gamma_series.id:
        fail_contract(
            "schema mismatch",
            "Gamma series detail id did not match the source Gamma series id.",
        )


@pytest.mark.prod_read
def test_gamma_sports_schema(http_client: httpx.Client) -> None:
    payload = fetch_json(
        "gamma /sports",
        http_client,
        "https://gamma-api.polymarket.com/sports",
    )
    sports = assert_api_contract("gamma /sports", list[Sport], payload)
    if not sports:
        fail_contract("endpoint unavailable", "gamma /sports returned no rows.")


@pytest.mark.prod_read
def test_gamma_tags_schema(gamma_tags_payload: list[dict[str, Any]]) -> None:
    tags = assert_api_contract("gamma /tags", list[Tag], gamma_tags_payload)
    if not tags:
        fail_contract("endpoint unavailable", "gamma /tags produced no validated tags.")


@pytest.mark.prod_read
def test_gamma_tag_schema(http_client: httpx.Client, recent_tag_id: str) -> None:
    payload = fetch_json(
        "gamma /tags/{id}",
        http_client,
        f"https://gamma-api.polymarket.com/tags/{recent_tag_id}",
    )
    tag = assert_api_contract("gamma /tags/{id}", Tag, payload)
    if tag.id != recent_tag_id:
        fail_contract(
            "schema mismatch",
            "Gamma tag detail id did not match the source Gamma tag id.",
        )


@pytest.mark.prod_read
def test_gamma_related_tags_schema(
    gamma_related_tag_payload: tuple[str, list[dict[str, Any]]],
) -> None:
    tag_id, payload = gamma_related_tag_payload
    relations = assert_api_contract(
        "gamma /tags/{id}/related-tags", list[TagRelation], payload
    )
    if relations and not any(str(relation.tag_id) == tag_id for relation in relations):
        fail_contract(
            "schema mismatch",
            "Gamma related-tag relations did not include the source tag id.",
        )


@pytest.mark.prod_read
def test_gamma_teams_schema(http_client: httpx.Client) -> None:
    payload = fetch_json(
        "gamma /teams",
        http_client,
        "https://gamma-api.polymarket.com/teams",
        params={"limit": 5, "order": "updatedAt", "ascending": "false"},
    )
    teams = assert_api_contract("gamma /teams", list[Team], payload)
    if not teams:
        fail_contract("endpoint unavailable", "gamma /teams returned no rows.")


@pytest.mark.prod_read
def test_clob_market_schema(
    http_client: httpx.Client, gamma_market: GammaMarket
) -> None:
    if not gamma_market.condition_id:
        fail_contract("schema mismatch", "Gamma market is missing condition_id.")
    payload = fetch_json(
        "clob /markets/{condition_id}",
        http_client,
        f"https://clob.polymarket.com/markets/{gamma_market.condition_id}",
    )
    market = assert_api_contract("clob /markets/{condition_id}", ClobMarket, payload)
    if market.condition_id != gamma_market.condition_id:
        fail_contract(
            "schema mismatch",
            "CLOB market condition_id did not match the source Gamma market condition_id.",
        )


@pytest.mark.prod_read
def test_clob_order_book_schema(
    clob_order_book_sample: tuple[GammaMarket, OrderBookSummary],
) -> None:
    gamma_market, order_book = clob_order_book_sample
    if order_book.condition_id != gamma_market.condition_id:
        fail_contract(
            "schema mismatch",
            "CLOB order book condition_id did not match the source Gamma market condition_id.",
        )


@pytest.mark.prod_read
def test_data_positions_schema(
    http_client: httpx.Client,
    leaderboard_user: LeaderboardUser,
) -> None:
    payload = fetch_data_api_v2(
        "data /v2/positions",
        http_client,
        "https://data-api.polymarket.com/v2/positions",
        params={
            "user": leaderboard_user.proxy_wallet,
            "filter_type": "TOKENS",
            "filter_amount": 0,
            "limit": 5,
        },
        paginated=True,
    )
    positions = assert_api_contract("data /v2/positions", list[Position], payload)
    if not isinstance(positions, list):
        fail_contract(
            "schema mismatch", "data /v2/positions did not validate as a list."
        )


@pytest.mark.prod_read
def test_data_activity_schema(
    http_client: httpx.Client,
    leaderboard_user: LeaderboardUser,
) -> None:
    payload = fetch_data_api_v2(
        "data /v2/activity",
        http_client,
        "https://data-api.polymarket.com/v2/activity",
        params={"user": leaderboard_user.proxy_wallet, "limit": 5},
        paginated=True,
    )
    activity = assert_api_contract("data /v2/activity", list[Activity], payload)
    if not isinstance(activity, list):
        fail_contract(
            "schema mismatch", "data /v2/activity did not validate as a list."
        )


@pytest.mark.prod_read
def test_data_trades_schema(
    http_client: httpx.Client,
    gamma_market: GammaMarket,
) -> None:
    if not gamma_market.condition_id:
        fail_contract("schema mismatch", "Gamma market is missing condition_id.")
    payload = fetch_data_api_v2(
        "data /v2/trades",
        http_client,
        "https://data-api.polymarket.com/v2/trades",
        params={"condition": gamma_market.condition_id, "limit": 5},
        paginated=True,
    )
    trades = assert_api_contract("data /v2/trades", list[Trade], payload)
    if not isinstance(trades, list):
        fail_contract("schema mismatch", "data /v2/trades did not validate as a list.")


@pytest.mark.prod_read
def test_data_holders_schema(
    http_client: httpx.Client,
    gamma_market: GammaMarket,
) -> None:
    if not gamma_market.condition_id:
        fail_contract("schema mismatch", "Gamma market is missing condition_id.")
    payload = fetch_data_api_v2(
        "data /v2/holders",
        http_client,
        "https://data-api.polymarket.com/v2/holders",
        params={"condition": gamma_market.condition_id, "limit": 5, "min_balance": 1},
        paginated=True,
    )
    holders = assert_api_contract("data /v2/holders", list[HolderResponse], payload)
    if not isinstance(holders, list):
        fail_contract("schema mismatch", "data /v2/holders did not validate as a list.")


@pytest.mark.prod_read
def test_data_value_schema(
    http_client: httpx.Client,
    leaderboard_user: LeaderboardUser,
) -> None:
    payload = fetch_data_api_v2(
        "data /v2/value",
        http_client,
        "https://data-api.polymarket.com/v2/value",
        params={"user": leaderboard_user.proxy_wallet},
    )
    assert_api_contract("data /v2/value", ValueResponse, payload)


@pytest.mark.prod_read
def test_data_closed_positions_schema(
    http_client: httpx.Client,
    leaderboard_user: LeaderboardUser,
) -> None:
    payload = fetch_data_api_v2(
        "data /v2/positions closed",
        http_client,
        "https://data-api.polymarket.com/v2/positions",
        params={"user": leaderboard_user.proxy_wallet, "status": "CLOSED", "limit": 5},
        paginated=True,
    )
    positions = assert_api_contract(
        "data /v2/positions closed", list[ClosedPosition], payload
    )
    if not isinstance(positions, list):
        fail_contract(
            "schema mismatch",
            "data /v2/positions closed did not validate as a list.",
        )


@pytest.mark.prod_read
def test_data_traded_schema(
    http_client: httpx.Client,
    leaderboard_user: LeaderboardUser,
) -> None:
    payload = fetch_data_api_v2(
        "data /v2/user-stats",
        http_client,
        "https://data-api.polymarket.com/v2/user-stats",
        params={"user": leaderboard_user.proxy_wallet},
    )
    if not isinstance(payload, dict):
        fail_contract(
            "schema mismatch", "data /v2/user-stats returned a non-object payload."
        )
    if "trades" not in payload:
        fail_contract(
            "schema mismatch",
            "data /v2/user-stats payload is missing the `trades` field.",
        )
    if not isinstance(payload["trades"], int):
        fail_contract(
            "schema mismatch", "data /v2/user-stats `trades` field is not an int."
        )


@pytest.mark.prod_read
def test_data_open_interest_schema(
    http_client: httpx.Client,
    gamma_market: GammaMarket,
) -> None:
    if not gamma_market.condition_id:
        fail_contract("schema mismatch", "Gamma market is missing condition_id.")
    payload = fetch_data_api_v2(
        "data /v2/oi",
        http_client,
        "https://data-api.polymarket.com/v2/oi",
        params={"condition": gamma_market.condition_id},
    )
    open_interest = assert_api_contract("data /v2/oi", list[MarketValue], payload)
    if not isinstance(open_interest, list):
        fail_contract("schema mismatch", "data /v2/oi did not validate as a list.")


@pytest.mark.prod_read
def test_data_live_volume_schema(
    http_client: httpx.Client,
    gamma_event: Event,
) -> None:
    if gamma_event.id is None:
        fail_contract("schema mismatch", "Gamma event is missing id.")
    payload = fetch_data_api_v2(
        "data /v2/live-volume",
        http_client,
        "https://data-api.polymarket.com/v2/live-volume",
        params={"event_id": gamma_event.id},
    )
    assert_api_contract("data /v2/live-volume", EventLiveVolume, payload)


@pytest.mark.prod_read
def test_user_pnl_schema(
    http_client: httpx.Client,
    leaderboard_user: LeaderboardUser,
) -> None:
    payload = fetch_json(
        "user-pnl /user-pnl",
        http_client,
        "https://user-pnl-api.polymarket.com/user-pnl",
        params={
            "user_address": leaderboard_user.proxy_wallet,
            "interval": "1d",
            "fidelity": "1h",
        },
    )
    points = assert_api_contract("user-pnl /user-pnl", list[TimeseriesPoint], payload)
    if not isinstance(points, list):
        fail_contract(
            "schema mismatch", "user-pnl /user-pnl did not validate as a list."
        )


@pytest.mark.prod_read
def test_lb_profit_schema(
    http_client: httpx.Client,
    leaderboard_user: LeaderboardUser,
) -> None:
    payload = fetch_json(
        "lb-api /profit",
        http_client,
        "https://lb-api.polymarket.com/profit",
        params={"address": leaderboard_user.proxy_wallet, "window": "1d", "limit": 1},
    )
    metrics = assert_api_contract("lb-api /profit", list[UserMetric], payload)
    if not metrics:
        fail_contract(
            "endpoint unavailable",
            "lb-api /profit returned no rows for the selected leaderboard user.",
        )


@pytest.mark.prod_read
def test_lb_rank_schema(
    http_client: httpx.Client,
    leaderboard_user: LeaderboardUser,
) -> None:
    payload = fetch_json(
        "lb-api /rank",
        http_client,
        "https://lb-api.polymarket.com/rank",
        params={
            "address": leaderboard_user.proxy_wallet,
            "window": "1d",
            "rankType": "vol",
        },
    )
    ranks = assert_api_contract("lb-api /rank", list[UserRank], payload)
    if not ranks:
        fail_contract("endpoint unavailable", "lb-api /rank returned no rows.")
