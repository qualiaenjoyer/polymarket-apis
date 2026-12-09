from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Literal, Optional, cast

from pydantic import AliasChoices, BaseModel, Field, field_validator, model_validator

from .common import ConditionId, EmptyString, EthAddress, Keccak256

# Type aliases
type ActivityType = Literal[
    "TRADE",
    "SPLIT",
    "MERGE",
    "REDEEM",
    "REWARD",
    "CONVERSION",
    "MAKER_REBATE",
    "YIELD",
    "MIGRATION",
    "TAKER_REBATE",
    "REFERRAL_REWARD",
    "DEPOSIT",
    "WITHDRAWAL",
    "TIP",
    "DIRECTIONAL_SPLIT",
    "DIRECTIONAL_MERGE",
    "THRESHOLD_COMPOSE",
    "THRESHOLD_DECOMPOSE",
]
type PositionStatus = Literal[
    "OPEN", "REDEEMABLE", "REDEEMABLE_LOST", "MERGEABLE", "CLOSED"
]


class PaginatedList[T](list[T]):
    """
    One page of a cursor-paginated Data API v2 response.

    Behaves like a plain list. Pass ``next_cursor`` as ``cursor`` to the same
    method (with the same filters) to get the next page; it is ``None`` on the last page.
    """

    def __init__(self, items: Iterable[T] = (), next_cursor: Optional[str] = None):
        super().__init__(items)
        self.next_cursor = next_cursor

    @property
    def has_more(self) -> bool:
        return self.next_cursor is not None


class GQLPosition(BaseModel):
    user: EthAddress
    token_id: str
    complementary_token_id: str
    condition_id: Keccak256
    outcome_index: int
    balance: float

    @model_validator(mode="before")
    def _flatten(cls, values: dict[str, object]) -> dict[str, object]:
        asset = values.get("asset")
        if isinstance(asset, dict):
            if "id" in asset:
                values.setdefault("token_id", asset["id"])
            if "complement" in asset:
                values.setdefault("complementary_token_id", asset["complement"])
            condition = asset.get("condition")
            if isinstance(condition, dict) and "id" in condition:
                values.setdefault("condition_id", condition["id"])
            if "outcomeIndex" in asset:
                values.setdefault("outcome_index", asset["outcomeIndex"])
            values.pop("asset", None)
        return values

    @field_validator("balance", mode="before")
    @classmethod
    def _parse_balance(cls, value: str | float) -> float:
        if isinstance(value, str):
            value = int(value)
        return value / 10**6


class Position(BaseModel):
    # User identification
    proxy_wallet: EthAddress

    # Asset information
    token_id: str
    complementary_token_id: str = Field(alias="opposite_token_id")
    condition_id: ConditionId
    event_id: int | None = None
    outcome: str
    complementary_outcome: str = Field(alias="opposite_outcome")
    outcome_index: int

    # Position details
    size: float = Field(alias="current_size")
    avg_price: float
    current_price: float
    redeemable: bool
    mergeable: bool = False
    status: Optional[str] = None
    archived: Optional[bool] = None

    # Financial metrics
    initial_value: float = Field(alias="entry_cost_usdc")
    current_value: float
    cash_pnl: float = Field(alias="unrealized_pnl")
    percent_pnl: float
    total_bought: float = Field(alias="total_size")
    realized_pnl: float
    percent_realized_pnl: float
    total_pnl: Optional[float] = None
    entry_fees_usdc: Optional[float] = None
    total_cost_usdc: Optional[float] = None

    # Event information
    title: str
    slug: str
    icon: str
    event_slug: str
    event_title: Optional[str] = None
    group_item_title: Optional[str] = None
    end_date: datetime
    negative_risk: bool

    # Timestamps
    first_entry_at: Optional[datetime] = None
    last_event_at: Optional[datetime] = None

    # User profile
    name: Optional[str] = None
    profile_image: Optional[str] = None
    verified: Optional[bool] = None

    @field_validator("end_date", mode="before")
    def handle_empty_end_date(cls, v: datetime | str) -> datetime:
        # v2 reports a missing end date as "1970-01-01" (v1 used "")
        if v in {"", "1970-01-01"}:
            return datetime(2099, 12, 31, tzinfo=UTC)
        if isinstance(v, datetime):
            return v
        return cast("datetime", v)

    @field_validator("event_id", mode="before")
    def handle_empty_event_id(cls, v: int | str | None) -> int | str | None:
        return None if v == "" else v

    @field_validator("first_entry_at", "last_event_at", mode="before")
    def handle_unrecorded_timestamp(cls, v: int | None) -> int | None:
        return None if v == 0 else v


class ClosedPosition(Position):
    """A closed position, served by the v2 positions route with ``status=CLOSED``."""

    @property
    def timestamp(self) -> datetime | None:
        """Time of the last event on the position (v2 ``last_event_at``)."""
        return self.last_event_at


class Trade(BaseModel):
    # User identification
    proxy_wallet: EthAddress

    # Trade details
    side: Literal["BUY", "SELL"]
    token_id: str
    condition_id: ConditionId
    size: float
    price: float
    timestamp: datetime

    # Event information
    title: str
    slug: str
    icon: str
    event_slug: str
    outcome: str
    outcome_index: int

    # User profile
    name: str
    pseudonym: str
    bio: str
    profile_image: str
    profile_image_optimized: str

    # Transaction information
    transaction_hash: Keccak256


class Activity(BaseModel):
    # User identification
    proxy_wallet: EthAddress

    # Activity details
    timestamp: datetime
    condition_id: ConditionId | EmptyString
    type: ActivityType
    size: float
    usdc_size: float
    price: float
    asset: str = Field(alias="token_id")
    side: str | None
    outcome_index: int
    is_combo: Optional[bool] = None

    # Event information
    title: str
    slug: str
    icon: str
    event_slug: str
    outcome: str

    # User profile
    name: str
    pseudonym: str
    bio: str
    profile_image: str
    profile_image_optimized: str

    # Transaction information
    transaction_hash: Keccak256


class Holder(BaseModel):
    # User identification
    proxy_wallet: EthAddress

    # Holder details
    token_id: str
    amount: float
    outcome_index: int

    # User profile
    name: str
    pseudonym: str
    bio: str
    profile_image: str
    profile_image_optimized: str
    display_username_public: bool
    verified: bool | None = None


class HolderResponse(BaseModel):
    # Asset information
    token_id: str

    # Holders list
    holders: list[Holder]


class ValueResponse(BaseModel):
    # User identification
    user: EthAddress = Field(alias="proxy_wallet")

    # Value information
    value: float


class User(BaseModel):
    proxy_wallet: EthAddress = Field(alias="proxyWallet")
    name: str
    bio: str
    profile_image: str = Field(alias="profileImage")
    profile_image_optimized: str = Field(alias="profileImageOptimized")


class UserMetric(User):
    amount: float
    pseudonym: str


class UserRank(User):
    amount: float
    rank: int


class UserID(BaseModel):
    id: str
    creator: bool
    mod: bool
    community_mod: Optional[bool] = Field(None, alias="communityMod")


class UserProfile(BaseModel):
    created_at: datetime = Field(alias="createdAt")
    proxy_wallet: EthAddress = Field(alias="proxyWallet")
    profile_image: Optional[str] = Field(None, alias="profileImage")
    display_username_public: bool = Field(alias="displayUsernamePublic")
    bio: Optional[str] = None
    pseudonym: str
    name: Optional[str] = None
    users: Optional[list[UserID]] = None
    x_username: Optional[str] = Field(None, alias="xUsername")
    verified_badge: bool = Field(alias="verifiedBadge")


class LeaderboardUser(BaseModel):
    rank: int
    proxy_wallet: EthAddress = Field(alias="user_id")
    username: str = Field(alias="user_name")
    x_username: str
    verified_badge: bool = Field(alias="verified")
    vol: float = Field(alias="volume")
    pnl: float
    profile_image: str


class BuilderLeaderboardUser(BaseModel):
    date: Optional[datetime] = None  # bucket start date (timeseries only)
    rank: int
    builder: str = Field(alias="builder_name")
    builder_code: Optional[str] = None
    volume: float
    active_users: int
    verified: float
    builder_logo: str = Field(alias="profile_image")


class MarketValue(BaseModel):
    condition_id: Keccak256 | Literal["GLOBAL"]
    value: float = Field(validation_alias=AliasChoices("value", "taker_volume"))


class EventLiveVolume(BaseModel):
    total: Optional[float] = Field(alias="taker_volume_total")
    markets: Optional[list[MarketValue]] = Field(alias="conditions")
