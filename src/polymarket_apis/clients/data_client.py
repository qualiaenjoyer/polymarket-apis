from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal, Optional, Union, cast
from urllib.parse import urljoin

import httpx

from ..clients.graphql_client import PolymarketGraphQLClient
from ..types.common import EthAddress, TimeseriesPoint
from ..types.data_types import (
    Activity,
    ActivityType,
    BuilderLeaderboardUser,
    ClosedPosition,
    EventLiveVolume,
    GQLPosition,
    HolderResponse,
    LeaderboardUser,
    MarketValue,
    PaginatedList,
    Position,
    PositionStatus,
    Trade,
    UserMetric,
    UserRank,
    ValueResponse,
)

# v1 position sort keys that have a direct Data API v2 equivalent
_V2_POSITION_SORT_BY = {
    "CURRENT": "CURRENT_VALUE",
    "CASHPNL": "UNREALIZED_PNL",
    "AVGPRICE": "AVG_PRICE",
}


def _join_ids(ids: Union[str, int, Sequence[str], Sequence[int]]) -> str:
    """Data API v2 takes multiple ids as one comma-separated value."""
    if isinstance(ids, str | int):
        return str(ids)
    return ",".join(str(i) for i in ids)


def _reject_offset(offset: int) -> None:
    if offset:
        msg = (
            "Data API v2 has no offset pagination; pass the previous page's "
            "`next_cursor` as `cursor` instead."
        )
        raise ValueError(msg)


def _next_cursor(body: dict[str, Any]) -> Optional[str]:
    pagination = body.get("pagination") or {}
    return cast("Optional[str]", pagination.get("next_cursor"))


class PolymarketDataClient:
    def __init__(
        self,
        base_url: str = "https://data-api.polymarket.com",
        proxy: Optional[str] = None,
    ):
        self.base_url = base_url
        self.client = httpx.Client(http2=True, timeout=30.0, proxy=proxy)
        self.gql_positions_client = PolymarketGraphQLClient(
            endpoint_name="positions_subgraph"
        )

    def _build_url(self, endpoint: str) -> str:
        return urljoin(self.base_url, endpoint)

    def _get_v2(
        self, endpoint: str, params: Optional[dict[str, Any]] = None
    ) -> dict[str, Any]:
        """GET a Data API v2 route; the payload is under the "data" key of the result."""
        response = self.client.get(self._build_url(endpoint), params=params)
        response.raise_for_status()
        return cast("dict[str, Any]", response.json())

    def get_ok(self) -> str:
        """Return "OK" if the Data API status route answers."""
        self._get_v2("/v2/status")
        return "OK"

    def get_all_positions_gql(
        self,
        user: EthAddress,
        size_threshold: float = 0.0,
    ) -> list[GQLPosition]:
        query = f"""query {{
                  userBalances(where: {{
                  user: "{user.lower()}",
                  balance_gt: "{int(size_threshold * 10**6)}"
                  }}) {{
                    user
                    asset {{
                      id
                      condition {{
                        id
                      }}
                      complement
                      outcomeIndex
                    }}
                    balance
                  }}
                }}
                """

        response = self.gql_positions_client.query(query)
        return [GQLPosition(**pos) for pos in response["userBalances"]]

    def get_positions(
        self,
        user: EthAddress,
        condition_id: Optional[
            Union[str, list[str]]
        ] = None,  # mutually exclusive with event_id
        event_id: Optional[
            Union[str, int, list[str], list[int]]
        ] = None,  # mutually exclusive with condition_id
        size_threshold: float = 1.0,
        redeemable: bool = False,
        mergeable: bool = False,
        title: Optional[str] = None,
        limit: int = 100,
        offset: int = 0,  # not supported by Data API v2, use cursor
        sort_by: Literal[
            "TOKENS",
            "CURRENT",
            "CASHPNL",
            "PRICE",
            "AVGPRICE",
            "CURRENT_VALUE",
            "AVG_PRICE",
            "UNREALIZED_PNL",
            "REALIZED_PNL",
            "TOTAL_PNL",
            "TIMESTAMP",
        ] = "TOKENS",
        sort_direction: Literal["ASC", "DESC"] = "DESC",
        status: Optional[PositionStatus] = None,  # overrides redeemable/mergeable
        cursor: Optional[str] = None,
    ) -> PaginatedList[Position]:
        """
        Get a page of a user's positions (open ones unless filtered by status).

        `redeemable=True` / `mergeable=True` are shortcuts for
        `status="REDEEMABLE"` / `status="MERGEABLE"`.
        """
        _reject_offset(offset)
        if status is None:
            if redeemable and mergeable:
                msg = "Data API v2 filters by one status: pass redeemable or mergeable, not both."
                raise ValueError(msg)
            if redeemable:
                status = "REDEEMABLE"
            elif mergeable:
                status = "MERGEABLE"

        params: dict[str, Any] = {
            "user": user,
            "filter_type": "TOKENS",
            "filter_amount": size_threshold,
            "limit": min(limit, 1000),
            "sort_by": _V2_POSITION_SORT_BY.get(sort_by, sort_by),
            "sort_direction": sort_direction,
        }
        if condition_id is not None:
            params["condition"] = _join_ids(condition_id)
        if event_id is not None:
            params["event_id"] = _join_ids(event_id)
        if status:
            params["status"] = status
        if title:
            params["title"] = title
        if cursor:
            params["cursor"] = cursor

        body = self._get_v2("/v2/positions", params)
        return PaginatedList(
            (Position(**pos) for pos in body["data"]), _next_cursor(body)
        )

    def get_all_positions(
        self,
        user: EthAddress,
    ) -> list[Position]:
        """Get all of a user's open positions, following the cursor across pages."""
        positions: list[Position] = []
        cursor = None
        while True:
            page = self.get_positions(
                user=user, size_threshold=0, limit=1000, cursor=cursor
            )
            positions.extend(page)
            if page.next_cursor is None:
                return positions
            cursor = page.next_cursor

    def get_trades(
        self,
        limit: int = 100,
        offset: int = 0,  # not supported by Data API v2, use cursor
        taker_only: bool = True,
        filter_type: Optional[Literal["CASH", "TOKENS"]] = None,
        filter_amount: Optional[
            float
        ] = None,  # must be provided together with filter_type
        condition_id: Optional[str | list[str]] = None,
        event_id: Optional[str | int | list[str] | list[int]] = None,
        user: Optional[str] = None,
        side: Optional[Literal["BUY", "SELL"]] = None,
        cursor: Optional[str] = None,
    ) -> PaginatedList[Trade]:
        _reject_offset(offset)
        params: dict[str, Any] = {
            "limit": min(limit, 1000),
            "taker_only": taker_only,
        }
        if filter_type:
            params["filter_type"] = filter_type
        if filter_amount:
            params["filter_amount"] = filter_amount
        if condition_id is not None:
            params["condition"] = _join_ids(condition_id)
        if event_id is not None:
            params["event_id"] = _join_ids(event_id)
        if user:
            params["user"] = user
        if side:
            params["side"] = side
        if cursor:
            params["cursor"] = cursor

        body = self._get_v2("/v2/trades", params)
        return PaginatedList(
            (Trade(**trade) for trade in body["data"]), _next_cursor(body)
        )

    def get_activity(
        self,
        user: EthAddress,
        limit: int = 100,
        offset: int = 0,  # not supported by Data API v2, use cursor
        condition_id: Optional[Union[str, list[str]]] = None,
        event_id: Optional[Union[str, int, list[str], list[int]]] = None,
        type: Optional[Union[ActivityType, list[ActivityType]]] = None,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
        side: Optional[Literal["BUY", "SELL"]] = None,
        sort_by: Literal["TIMESTAMP"] = "TIMESTAMP",
        sort_direction: Literal["ASC", "DESC"] = "DESC",
        cursor: Optional[str] = None,
    ) -> PaginatedList[Activity]:
        _reject_offset(offset)
        params: dict[str, Any] = {
            "user": user,
            "limit": min(limit, 1000),
        }
        if condition_id is not None:
            params["condition"] = _join_ids(condition_id)
        if event_id is not None:
            params["event_id"] = _join_ids(event_id)
        if isinstance(type, str):
            params["type"] = type
        if isinstance(type, list):
            params["type"] = ",".join(type)
        if start:
            params["start"] = int(start.timestamp())
        if end:
            params["end"] = int(end.timestamp())
        if side:
            params["side"] = side
        params["sort_by"] = sort_by
        if sort_direction:
            params["sort_direction"] = sort_direction
        if cursor:
            params["cursor"] = cursor

        body = self._get_v2("/v2/activity", params)
        return PaginatedList(
            (Activity(**activity) for activity in body["data"]), _next_cursor(body)
        )

    def get_holders(
        self,
        condition_id: str,
        limit: int = 500,
        min_balance: int = 1,
        cursor: Optional[str] = None,
    ) -> PaginatedList[HolderResponse]:
        """Takes in a condition_id and returns top holders for each corresponding token_id."""
        params: dict[str, Any] = {
            "condition": condition_id,
            "limit": limit,
            "min_balance": min_balance,
        }
        if cursor:
            params["cursor"] = cursor
        body = self._get_v2("/v2/holders", params)
        return PaginatedList(
            (HolderResponse(**holder_data) for holder_data in body["data"]),
            _next_cursor(body),
        )

    def get_value(
        self,
        user: EthAddress,
        condition_ids: Optional[Union[str, list[str]]] = None,
    ) -> ValueResponse:
        """
        Get the current value of a user's position in a set of markets.

        Takes in condition_id as:
            - None      --> total value of positions
            - str       --> value of position
            - list[str] --> sum of the values of positions.
        """
        params: dict[str, str] = {"user": user}
        if condition_ids is not None:
            params["condition"] = _join_ids(condition_ids)

        body = self._get_v2("/v2/value", params)
        return ValueResponse(**body["data"])

    def get_closed_positions(
        self,
        user: EthAddress,
        condition_ids: Optional[Union[str, list[str]]] = None,
        limit: int = 100,
        cursor: Optional[str] = None,
    ) -> PaginatedList[ClosedPosition]:
        """Get a page of closed positions."""
        params: dict[str, Any] = {
            "user": user,
            "status": "CLOSED",
            "limit": min(limit, 1000),
        }
        if condition_ids is not None:
            params["condition"] = _join_ids(condition_ids)
        if cursor:
            params["cursor"] = cursor

        body = self._get_v2("/v2/positions", params)
        return PaginatedList(
            (ClosedPosition(**pos) for pos in body["data"]), _next_cursor(body)
        )

    def get_total_markets_traded(
        self,
        user: EthAddress,
    ) -> int:
        """Get the total number of markets a user has traded in."""
        params = {"user": user}

        body = self._get_v2("/v2/user-stats", params)
        stats = body["data"]  # null for an unknown user
        return 0 if stats is None else cast("int", stats["trades"])

    def get_open_interest(
        self,
        condition_ids: Optional[Union[str, list[str]]] = None,
    ) -> list[MarketValue]:
        """Get open interest."""
        params = {}

        if condition_ids is not None:
            params["condition"] = _join_ids(condition_ids)

        body = self._get_v2("/v2/oi", params)
        return [MarketValue(**oi) for oi in body["data"]]

    def get_live_volume(
        self,
        event_id: str | int,
    ) -> EventLiveVolume:
        """Get live volume for a given event."""
        params = {"event_id": str(event_id)}

        body = self._get_v2("/v2/live-volume", params)
        return EventLiveVolume(**body["data"])

    def get_leaderboard_rankings(
        self,
        address: Optional[EthAddress] = None,
        username: Optional[str] = None,
        category: Literal[
            "OVERALL",
            "POLITICS",
            "SPORTS",
            "CRYPTO",
            "CULTURE",
            "MENTIONS",
            "WEATHER",
            "ECONOMICS",
            "TECH",
            "FINANCE",
        ] = "OVERALL",
        time_period: Literal["DAY", "WEEK", "MONTH", "ALL"] = "DAY",
        order_by: Literal["PNL", "VOL"] = "PNL",
        limit: int = 25,  # 1 <= x <= 1000
        offset: int = 0,  # not supported by Data API v2, use cursor
        cursor: Optional[str] = None,
    ) -> PaginatedList[LeaderboardUser]:
        """
        Get the leaderboard rankings with optional filters and pagination.

        With `address`, returns that user's entry (ranked by `order_by`), or an
        empty list if the user is unranked.
        """
        _reject_offset(offset)
        if username:
            msg = "Data API v2 leaderboard cannot filter by username; pass `address` instead."
            raise ValueError(msg)
        params: dict[str, str | int] = {
            "category": category.lower(),
            "time_period": time_period.lower(),
        }
        if address:
            params["user"] = address
            body = self._get_v2("/v2/leaderboard", params)
            standing = body["data"]
            rank = None
            if standing is not None:
                rank = standing["rank_pnl" if order_by == "PNL" else "rank_volume"]
            if rank is None:
                return PaginatedList()
            return PaginatedList([LeaderboardUser(**{**standing, "rank": rank})])

        params["sort_by"] = "VOLUME" if order_by == "VOL" else "PNL"
        params["limit"] = limit
        if cursor:
            params["cursor"] = cursor
        body = self._get_v2("/v2/leaderboard", params)
        return PaginatedList(
            (LeaderboardUser(**user) for user in body["data"]), _next_cursor(body)
        )

    def get_builder_leaderboard_aggregated(
        self,
        time_period: Literal["DAY", "WEEK", "MONTH", "ALL"] = "DAY",
        limit: Optional[int] = None,
        cursor: Optional[str] = None,
    ) -> PaginatedList[BuilderLeaderboardUser]:
        """Get the aggregated builder volume leaderboard rankings for a given time period."""
        params: dict[str, str | int] = {"time_period": time_period.lower()}
        if limit is not None:
            params["limit"] = limit
        if cursor:
            params["cursor"] = cursor
        body = self._get_v2("/v2/builders/leaderboard", params)
        return PaginatedList(
            (BuilderLeaderboardUser(**user) for user in body["data"]),
            _next_cursor(body),
        )

    def get_builder_leaderboard_timeseries(
        self, granularity: Literal["DAY", "WEEK", "MONTH", "ALL"] = "DAY"
    ) -> list[BuilderLeaderboardUser]:
        """Get the builder volume leaderboard timeseries with a given granularity."""
        params = {"interval": granularity.lower()}
        body = self._get_v2("/v2/builders/volume", params)
        return [BuilderLeaderboardUser(**user) for user in body["data"]]

    # website endpoints

    def get_pnl(
        self,
        user: EthAddress,
        period: Literal["all", "1m", "1w", "1d"] = "all",
        frequency: Literal["1h", "3h", "12h", "1d"] = "1h",
    ) -> list[TimeseriesPoint]:
        """Get a user's PnL timeseries in the last day, week, month or all with a given frequency."""
        params = {
            "user_address": user,
            "interval": period,
            "fidelity": frequency,
        }

        response = self.client.get(
            "https://user-pnl-api.polymarket.com/user-pnl", params=params
        )
        response.raise_for_status()
        return [TimeseriesPoint(**point) for point in response.json()]

    def get_user_metric(
        self,
        user: EthAddress,
        metric: Literal["profit", "volume"] = "profit",
        window: Literal["1d", "7d", "30d", "all"] = "all",
    ) -> UserMetric:
        """Get a user's overall profit or volume in the last day, week, month or all."""
        params: dict[str, int | str] = {
            "address": user,
            "window": window,
            "limit": 1,
        }
        response = self.client.get(
            "https://lb-api.polymarket.com/" + metric, params=params
        )
        response.raise_for_status()
        return UserMetric(**response.json()[0])

    def get_leaderboard_user_rank(
        self,
        user: EthAddress,
        metric: Literal["profit", "volume"] = "profit",
        window: Literal["1d", "7d", "30d", "all"] = "all",
    ) -> UserRank:
        """Get a user's rank on the leaderboard by profit or volume."""
        params = {
            "address": user,
            "window": window,
            "rankType": "pnl" if metric == "profit" else "vol",
        }
        response = self.client.get("https://lb-api.polymarket.com/rank", params=params)
        response.raise_for_status()
        return UserRank(**response.json()[0])

    def get_leaderboard_top_users(
        self,
        metric: Literal["profit", "volume"] = "profit",
        window: Literal["1d", "7d", "30d", "all"] = "all",
        limit: int = 100,
    ) -> list[UserMetric]:
        """Get the leaderboard of the top at most 100 users by profit or volume."""
        params = {
            "window": window,
            "limit": limit,
        }
        response = self.client.get(
            "https://lb-api.polymarket.com/" + metric, params=params
        )
        response.raise_for_status()
        return [UserMetric(**user) for user in response.json()]

    def __enter__(self) -> object:
        return self

    def __exit__(self, exc_type: object, exc_val: object, exc_tb: object) -> None:
        self.client.close()
