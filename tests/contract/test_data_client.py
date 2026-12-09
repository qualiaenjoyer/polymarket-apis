"""Mocked Data API v2 responses for PolymarketDataClient (no network)."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

import httpx
import pytest
from pydantic import ValidationError

from polymarket_apis.clients.data_client import PolymarketDataClient
from polymarket_apis.types.common import EthAddress
from polymarket_apis.types.data_types import (
    ActivityType,
    ClosedPosition,
    PaginatedList,
    Position,
    Trade,
)

if TYPE_CHECKING:
    import respx

pytestmark = pytest.mark.contract

BASE = "https://data-api.polymarket.com"
USER = cast("EthAddress", "0x7c3db723f1d4d8cb9c550095203b686cb11e5c6b")
CONDITION = "0x7ad403c3508f8e3912940fd1a913f227591145ca0614074208e0b962d5fcc422"
OTHER_CONDITION = "0xd86a816093fcd0a0e1ca440bc5ce199bd3c5a8d6139e044b076958164f8c5423"
TOKEN = "94476829201604408463453426454480212459887267917122244941405244686637914508323"
OPPOSITE_TOKEN = (
    "16040015440196279900485035793550429453516625694844857319147506590755961451627"
)
TX_HASH = "0xa661459fc2483ddb4e5c7d13c76347fa2b1fb2faae10eed484c810ae46c471dd"
# combo markets use a 31-byte condition id (0x + 62 hex) and 76-digit token ids
COMBO_CONDITION = "0x033c" + "7d2e" * 14 + "a1"
COMBO_TOKEN = "1" * 76


def page(data: list[dict[str, Any]], next_cursor: str | None = None) -> dict[str, Any]:
    return {
        "data": data,
        "pagination": {
            "has_more": next_cursor is not None,
            "limit": len(data),
            "next_cursor": next_cursor,
            "offset": 0,
        },
    }


def position_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "proxy_wallet": USER,
        "token_id": TOKEN,
        "condition_id": CONDITION,
        "current_size": 125.5,
        "avg_price": 0.42,
        "entry_cost_usdc": 52.71,
        "entry_fees_usdc": 0.1,
        "total_cost_usdc": 52.81,
        "current_price": 0.49,
        "current_value": 61.5,
        "total_size": 150.0,
        "realized_pnl": 1.25,
        "unrealized_pnl": 8.79,
        "total_pnl": 10.04,
        "percent_pnl": 16.68,
        "percent_realized_pnl": 2.5,
        "status": "OPEN",
        "redeemable": False,
        "mergeable": True,
        "negative_risk": True,
        "archived": False,
        "title": "Will JD Vance win the 2028 US Presidential Election?",
        "slug": "will-jd-vance-win-the-2028-us-presidential-election",
        "icon": "https://example.com/icon.png",
        "event_id": "31552",
        "event_slug": "presidential-election-winner-2028",
        "event_title": "Presidential Election Winner 2028",
        "group_item_title": "JD Vance",
        "outcome": "No",
        "outcome_index": 1,
        "opposite_outcome": "Yes",
        "opposite_token_id": OPPOSITE_TOKEN,
        "end_date": "2028-11-07",
        "first_entry_at": 1780335835,
        "last_event_at": 1787499970,
        "name": "Car",
        "profile_image": "https://example.com/profile.png",
        "verified": True,
    }
    row.update(overrides)
    return row


def trade_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "proxy_wallet": USER,
        "side": "BUY",
        "token_id": TOKEN,
        "condition_id": CONDITION,
        "size": 78.55,
        "price": 0.62,
        "timestamp": 1788887014,
        "title": "Will Real Madrid CF win on 2026-09-08?",
        "slug": "ucl-rma-int-2026-09-08-rma",
        "icon": "",
        "event_slug": "",
        "outcome": "Yes",
        "outcome_index": 999,
        "name": "",
        "pseudonym": "Agitated-Bricklaying",
        "bio": "",
        "profile_image": "",
        "profile_image_optimized": "",
        "transaction_hash": TX_HASH,
    }
    row.update(overrides)
    return row


def activity_row(**overrides: Any) -> dict[str, Any]:
    row = trade_row(type="TRADE", usdc_size=48.701, outcome_index=0)
    row.update(overrides)
    return row


@pytest.fixture
def client() -> Iterator[PolymarketDataClient]:
    data_client = PolymarketDataClient()
    yield data_client
    data_client.client.close()


def last_params(route: respx.Route) -> httpx.QueryParams:
    return route.calls.last.request.url.params


def test_get_ok_uses_v2_status(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(f"{BASE}/v2/status").respond(
        json={"data": {"age_seconds": 21, "computed_at": "2026-12-05T15:12:13Z"}}
    )
    assert client.get_ok() == "OK"


def test_get_positions_maps_v2_fields(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(f"{BASE}/v2/positions").respond(
        json=page([position_row()], next_cursor="cursor-2")
    )

    positions = client.get_positions(
        USER,
        condition_id=[CONDITION, OTHER_CONDITION],
        size_threshold=0.5,
        limit=5000,
        sort_by="CURRENT",
        sort_direction="ASC",
        title="election",
    )

    assert dict(last_params(route)) == {
        "user": USER,
        "condition": f"{CONDITION},{OTHER_CONDITION}",
        "filter_type": "TOKENS",
        "filter_amount": "0.5",
        "limit": "1000",
        "sort_by": "CURRENT_VALUE",
        "sort_direction": "ASC",
        "title": "election",
    }
    assert isinstance(positions, list)
    assert isinstance(positions, PaginatedList)
    assert positions.next_cursor == "cursor-2"
    assert positions.has_more
    [position] = positions
    assert position.proxy_wallet == USER
    assert position.token_id == TOKEN
    assert position.complementary_token_id == OPPOSITE_TOKEN
    assert position.complementary_outcome == "Yes"
    assert position.event_id == 31552
    assert position.size == 125.5
    assert position.initial_value == 52.71
    assert position.cash_pnl == 8.79
    assert position.total_bought == 150.0
    assert position.current_price == 0.49
    assert position.total_pnl == 10.04
    assert position.status == "OPEN"
    assert position.end_date == datetime(2028, 11, 7)  # noqa: DTZ001
    assert position.first_entry_at == datetime.fromtimestamp(1780335835, tz=UTC)


def test_get_positions_status_cursor_and_sentinels(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(f"{BASE}/v2/positions").respond(
        json=page(
            [
                position_row(
                    event_id="",
                    end_date="1970-01-01",
                    first_entry_at=0,
                    status="REDEEMABLE",
                    redeemable=True,
                )
            ]
        )
    )

    positions = client.get_positions(
        USER, event_id=[31552, 357807], redeemable=True, cursor="cursor-2"
    )

    params = last_params(route)
    assert params["event_id"] == "31552,357807"
    assert params["status"] == "REDEEMABLE"
    assert params["cursor"] == "cursor-2"
    assert params["sort_by"] == "TOKENS"
    assert "offset" not in params
    assert "market" not in params
    assert positions.next_cursor is None
    assert not positions.has_more
    assert positions[0].event_id is None
    assert positions[0].end_date == datetime(2099, 12, 31, tzinfo=UTC)
    assert positions[0].first_entry_at is None


def test_get_positions_rejects_v1_only_arguments(client: PolymarketDataClient) -> None:
    with pytest.raises(ValueError, match="cursor"):
        client.get_positions(USER, offset=100)
    with pytest.raises(ValueError, match="redeemable or mergeable"):
        client.get_positions(USER, redeemable=True, mergeable=True)


def test_get_all_positions_follows_cursor(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(f"{BASE}/v2/positions")
    route.side_effect = [
        httpx.Response(200, json=page([position_row()], next_cursor="cursor-2")),
        httpx.Response(200, json=page([position_row(outcome_index=0)])),
    ]

    positions = client.get_all_positions(USER)

    assert [p.outcome_index for p in positions] == [1, 0]
    first, second = (call.request.url.params for call in route.calls)
    assert "cursor" not in first
    assert second["cursor"] == "cursor-2"
    assert second["filter_amount"] == "0"
    assert second["user"] == USER


def test_get_closed_positions_uses_status_closed(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(f"{BASE}/v2/positions").respond(
        json=page(
            [
                position_row(
                    status="CLOSED",
                    current_size=0.0,
                    current_value=0.0,
                    entry_cost_usdc=0.0,
                    unrealized_pnl=0.0,
                    total_size=1044306.1883,
                    realized_pnl=79459.0213,
                    last_event_at=1781742737,
                )
            ],
            next_cursor="cursor-2",
        )
    )

    closed = client.get_closed_positions(USER, condition_ids=CONDITION)

    assert dict(last_params(route)) == {
        "user": USER,
        "status": "CLOSED",
        "limit": "100",
        "condition": CONDITION,
    }
    assert closed.next_cursor == "cursor-2"
    [position] = closed
    assert isinstance(position, ClosedPosition)
    assert isinstance(position, Position)
    assert position.total_bought == 1044306.1883
    assert position.realized_pnl == 79459.0213
    assert position.timestamp == datetime.fromtimestamp(1781742737, tz=UTC)


def test_get_trades(client: PolymarketDataClient, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(f"{BASE}/v2/trades").respond(
        json=page(
            [
                trade_row(),
                trade_row(condition_id=COMBO_CONDITION, token_id=COMBO_TOKEN),
            ],
            next_cursor="cursor-2",
        )
    )

    trades = client.get_trades(
        limit=50,
        taker_only=False,
        filter_type="CASH",
        filter_amount=10,
        event_id="31552",
        user=USER,
        side="BUY",
        cursor="cursor-1",
    )

    assert dict(last_params(route)) == {
        "limit": "50",
        "taker_only": "false",
        "filter_type": "CASH",
        "filter_amount": "10",
        "event_id": "31552",
        "user": USER,
        "side": "BUY",
        "cursor": "cursor-1",
    }
    assert trades.next_cursor == "cursor-2"
    trade, combo_trade = trades
    assert combo_trade.condition_id == COMBO_CONDITION
    assert combo_trade.token_id == COMBO_TOKEN
    assert trade.token_id == TOKEN
    assert trade.condition_id == CONDITION
    assert trade.transaction_hash == TX_HASH
    assert trade.outcome_index == 999
    assert trade.timestamp == datetime.fromtimestamp(1788887014, tz=UTC)


@pytest.mark.parametrize(
    "condition_id",
    ["0x" + "a" * 63, "0x" + "a" * 60, "0x" + "a" * 65, "0x" + "g" * 62],
)
def test_condition_id_rejects_malformed_ids(condition_id: str) -> None:
    with pytest.raises(ValidationError):
        Trade.model_validate(trade_row(condition_id=condition_id))


def test_get_trades_rejects_offset(client: PolymarketDataClient) -> None:
    with pytest.raises(ValueError, match="cursor"):
        client.get_trades(offset=500)


def test_get_activity(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(f"{BASE}/v2/activity").respond(
        json=page(
            [
                activity_row(
                    is_combo=True, condition_id=COMBO_CONDITION, token_id=COMBO_TOKEN
                ),
                activity_row(
                    type="TAKER_REBATE",
                    condition_id="",
                    side="",
                    size=0.0,
                    usdc_size=0.42,
                    price=0.0,
                ),
            ]
        )
    )

    types: list[ActivityType] = ["TRADE", "TAKER_REBATE"]
    activity = client.get_activity(
        USER,
        condition_id=CONDITION,
        type=types,
        start=datetime(2026, 1, 1, tzinfo=UTC),
        end=datetime(2026, 2, 1, tzinfo=UTC),
        side="BUY",
    )

    assert dict(last_params(route)) == {
        "user": USER,
        "limit": "100",
        "condition": CONDITION,
        "type": "TRADE,TAKER_REBATE",
        "start": "1767225600",
        "end": "1769904000",
        "side": "BUY",
        "sort_by": "TIMESTAMP",
        "sort_direction": "DESC",
    }
    assert activity.next_cursor is None
    trade, rebate = activity
    assert trade.asset == COMBO_TOKEN
    assert trade.condition_id == COMBO_CONDITION
    assert trade.usdc_size == 48.701
    assert trade.is_combo is True
    assert rebate.type == "TAKER_REBATE"
    assert rebate.condition_id == ""
    assert rebate.is_combo is None


def test_get_holders(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    holder = {
        "proxy_wallet": "0xa8a9c7a2f1d8eca2c20b6dc58df52caa85cdbb81",
        "bio": "",
        "token_id": OPPOSITE_TOKEN,
        "pseudonym": "Pointless-Affidavit-Rectangle",
        "amount": 1039315.277948,
        "display_username_public": True,
        "outcome_index": 0,
        "name": "98better",
        "profile_image": "",
        "profile_image_optimized": "",
        "verified": False,
    }
    route = respx_mock.get(f"{BASE}/v2/holders").respond(
        json=page(
            [{"token_id": OPPOSITE_TOKEN, "holders": [holder]}], next_cursor="cursor-2"
        )
    )

    holders = client.get_holders(CONDITION, limit=20, cursor="cursor-1")

    assert dict(last_params(route)) == {
        "condition": CONDITION,
        "limit": "20",
        "min_balance": "1",
        "cursor": "cursor-1",
    }
    assert holders.next_cursor == "cursor-2"
    [token_holders] = holders
    assert token_holders.token_id == OPPOSITE_TOKEN
    assert token_holders.holders[0].amount == 1039315.277948
    assert token_holders.holders[0].display_username_public is True


def test_get_value(client: PolymarketDataClient, respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(f"{BASE}/v2/value").respond(
        json={"data": {"proxy_wallet": USER, "value": 1842.37}}
    )

    value = client.get_value(USER, condition_ids=[CONDITION, OTHER_CONDITION])

    assert dict(last_params(route)) == {
        "user": USER,
        "condition": f"{CONDITION},{OTHER_CONDITION}",
    }
    assert value.user == USER
    assert value.value == 1842.37


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({"proxy_wallet": USER, "trades": 8740, "biggest_win": 1.0, "views": 1}, 8740),
        (None, 0),
    ],
)
def test_get_total_markets_traded_uses_user_stats(
    client: PolymarketDataClient,
    respx_mock: respx.MockRouter,
    data: dict[str, Any] | None,
    expected: int,
) -> None:
    route = respx_mock.get(f"{BASE}/v2/user-stats").respond(json={"data": data})

    assert client.get_total_markets_traded(USER) == expected
    assert dict(last_params(route)) == {"user": USER}


def test_get_open_interest(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(f"{BASE}/v2/oi")
    route.side_effect = [
        httpx.Response(
            200, json={"data": [{"condition_id": "GLOBAL", "value": 318436933.29}]}
        ),
        httpx.Response(200, json={"data": [{"condition_id": CONDITION, "value": 5.5}]}),
    ]

    [total] = client.get_open_interest()
    [market] = client.get_open_interest(CONDITION)

    assert "condition" not in route.calls[0].request.url.params
    assert route.calls[1].request.url.params["condition"] == CONDITION
    assert total.condition_id == "GLOBAL"
    assert total.value == 318436933.29
    assert market.condition_id == CONDITION


def test_get_live_volume(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(f"{BASE}/v2/live-volume").respond(
        json={
            "data": {
                "taker_volume_total": 4439931.266595,
                "conditions": [
                    {"condition_id": CONDITION, "taker_volume": 1057493.399838}
                ],
            }
        }
    )

    volume = client.get_live_volume(31552)

    assert dict(last_params(route)) == {"event_id": "31552"}
    assert volume.total == 4439931.266595
    assert volume.markets is not None
    assert volume.markets[0].condition_id == CONDITION
    assert volume.markets[0].value == 1057493.399838


def test_get_leaderboard_rankings(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(f"{BASE}/v2/leaderboard").respond(
        json=page(
            [
                {
                    "rank": 1,
                    "user_id": "0x31e5d54aded22aa7cd80dbe9e33102abe2504879",
                    "pnl": 966725.578196,
                    "volume": 1491184.383039,
                    "user_name": "Noprajsk",
                    "profile_image": "",
                    "x_username": "",
                    "verified": False,
                }
            ],
            next_cursor="cursor-2",
        )
    )

    leaders = client.get_leaderboard_rankings(
        category="POLITICS", time_period="WEEK", order_by="VOL", limit=10
    )

    assert dict(last_params(route)) == {
        "category": "politics",
        "time_period": "week",
        "sort_by": "VOLUME",
        "limit": "10",
    }
    assert leaders.next_cursor == "cursor-2"
    [leader] = leaders
    assert leader.rank == 1
    assert leader.proxy_wallet == "0x31e5d54aded22aa7cd80dbe9e33102abe2504879"
    assert leader.username == "Noprajsk"
    assert leader.vol == 1491184.383039
    assert leader.verified_badge is False


def test_get_leaderboard_rankings_for_address(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    standing = {
        "user_id": USER,
        "pnl": 1662757.042015,
        "volume": 197613893.1944771,
        "rank_pnl": 106,
        "rank_volume": None,
        "user_name": "Car",
        "profile_image": "",
        "x_username": "CarOnPolymarket",
        "verified": True,
    }
    route = respx_mock.get(f"{BASE}/v2/leaderboard").respond(json={"data": standing})

    [entry] = client.get_leaderboard_rankings(address=USER, time_period="ALL")
    unranked = client.get_leaderboard_rankings(address=USER, order_by="VOL")

    assert dict(last_params(route)) == {
        "category": "overall",
        "time_period": "day",
        "user": USER,
    }
    assert entry.rank == 106
    assert entry.proxy_wallet == USER
    assert entry.x_username == "CarOnPolymarket"
    assert unranked == []


def test_get_leaderboard_rankings_for_unknown_address(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    respx_mock.get(f"{BASE}/v2/leaderboard").respond(json={"data": None})

    assert client.get_leaderboard_rankings(address=USER) == []


def test_get_leaderboard_rankings_rejects_v1_only_arguments(
    client: PolymarketDataClient,
) -> None:
    with pytest.raises(ValueError, match="username"):
        client.get_leaderboard_rankings(username="Car")
    with pytest.raises(ValueError, match="cursor"):
        client.get_leaderboard_rankings(offset=25)


def builder_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "rank": 1,
        "builder_name": "betmoar",
        "builder_code": "0xceebf77a833b30520287ddd9478ff51abbdffa30aa90a8d655dba0e8a79ce0c1",
        "profile_image": "https://example.com/betmoar.png",
        "verified": True,
        "volume": 3420022.424486,
        "active_users": 165,
    }
    row.update(overrides)
    return row


def test_get_builder_leaderboard_aggregated(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(f"{BASE}/v2/builders/leaderboard").respond(
        json=page([builder_row()], next_cursor="cursor-2")
    )

    builders = client.get_builder_leaderboard_aggregated("WEEK", limit=1)

    assert dict(last_params(route)) == {"time_period": "week", "limit": "1"}
    assert builders.next_cursor == "cursor-2"
    [builder] = builders
    assert builder.builder == "betmoar"
    assert builder.builder_logo == "https://example.com/betmoar.png"
    assert builder.active_users == 165
    assert builder.verified == 1.0
    assert builder.date is None


def test_get_builder_leaderboard_timeseries(
    client: PolymarketDataClient, respx_mock: respx.MockRouter
) -> None:
    route = respx_mock.get(f"{BASE}/v2/builders/volume").respond(
        json={"data": [builder_row(date="2026-09-08")]}
    )

    [point] = client.get_builder_leaderboard_timeseries("MONTH")

    assert dict(last_params(route)) == {"interval": "month"}
    assert point.date == datetime(2026, 9, 8)  # noqa: DTZ001
    assert point.builder == "betmoar"
