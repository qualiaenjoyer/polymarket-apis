from typing import TYPE_CHECKING, Any, cast
from unittest.mock import MagicMock, patch

import httpx

from polymarket_apis.clients.clob_client import (
    PolymarketClobClient,
    PolymarketReadOnlyClobClient,
)
from polymarket_apis.types.clob_types import (
    ApiCreds,
    MarketOrderArgs,
    OrderPostResponse,
    OrderSummary,
    OrderType,
)
from polymarket_apis.utilities.order_builder.builder import OrderBuilder
from polymarket_apis.utilities.order_builder.model import SignedOrder
from polymarket_apis.utilities.signing.signer import Signer

if TYPE_CHECKING:
    from eth_typing import ChecksumAddress

_TEST_PK = "0x" + "11" * 32
_TEST_ADDR = cast("ChecksumAddress", "0x19E7E376E7C213B7E7e7e46cc70A5dD086DAff2A")


def _make_builder() -> OrderBuilder:
    signer = Signer(private_key=_TEST_PK, chain_id=137)
    return OrderBuilder(signer=signer, sig_type=0, funder=_TEST_ADDR)


def test_get_spread_reads_spread_field() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/spread"
        return httpx.Response(200, json={"spread": "0.015"})

    ro = PolymarketReadOnlyClobClient()
    ro.client = httpx.Client(transport=httpx.MockTransport(handler))
    res = ro.get_spread("tok_123")
    assert res.token_id == "tok_123"
    assert res.value == 0.015


def test_market_price_walk_is_order_independent() -> None:
    builder = _make_builder()
    asks_desc = [
        OrderSummary(price=0.60, size=100.0),
        OrderSummary(price=0.52, size=50.0),
        OrderSummary(price=0.50, size=20.0),
    ]
    asks_asc = list(reversed(asks_desc))

    assert (
        builder.calculate_buy_market_price(asks_desc, 8.0, OrderType.FOK)
        == 0.50
    )
    assert (
        builder.calculate_buy_market_price(asks_asc, 8.0, OrderType.FOK)
        == 0.50
    )
    assert (
        builder.calculate_buy_market_price(asks_asc, 25.0, OrderType.FOK)
        == 0.52
    )
    assert (
        builder.calculate_buy_market_price(asks_asc, 5000.0, OrderType.FAK)
        == 0.60
    )

    bids_asc = [
        OrderSummary(price=0.40, size=100.0),
        OrderSummary(price=0.47, size=50.0),
        OrderSummary(price=0.49, size=20.0),
    ]
    bids_desc = list(reversed(bids_asc))

    assert (
        builder.calculate_sell_market_price(bids_asc, 15.0, OrderType.FOK)
        == 0.49
    )
    assert (
        builder.calculate_sell_market_price(bids_desc, 15.0, OrderType.FOK)
        == 0.49
    )
    assert (
        builder.calculate_sell_market_price(bids_desc, 40.0, OrderType.FOK)
        == 0.47
    )
    assert (
        builder.calculate_sell_market_price(bids_desc, 5000.0, OrderType.FAK)
        == 0.40
    )


def test_create_and_post_market_order_respects_order_args_order_type() -> None:
    creds = ApiCreds(key="k", secret="c2VjcmV0", passphrase="p")
    client = PolymarketClobClient(
        private_key=_TEST_PK,
        address=_TEST_ADDR,
        creds=creds,
        signature_type=0,
    )
    seen_create_types: list[OrderType] = []
    seen_post_types: list[OrderType] = []
    dummy_order = MagicMock(spec=SignedOrder)

    def fake_create(
        args: MarketOrderArgs, _options: Any = None
    ) -> SignedOrder:
        seen_create_types.append(args.order_type)
        return dummy_order

    def fake_post(
        order: SignedOrder,
        order_type: OrderType = OrderType.GTC,
        **_kw: Any,
    ) -> OrderPostResponse | None:
        assert order is dummy_order
        seen_post_types.append(order_type)
        return None

    with (
        patch.object(client, "create_market_order", side_effect=fake_create),
        patch.object(client, "post_order", side_effect=fake_post),
    ):
        fak_args = MarketOrderArgs(
            token_id="tok_fak",
            amount=50.0,
            side="BUY",
            order_type=OrderType.FAK,
        )
        client.create_and_post_market_order(fak_args)
        assert seen_create_types == [OrderType.FAK]
        assert seen_post_types == [OrderType.FAK]

        fok_args = MarketOrderArgs(
            token_id="tok_override",
            amount=50.0,
            side="BUY",
            order_type=OrderType.FOK,
        )
        client.create_and_post_market_order(fok_args, order_type=OrderType.FAK)
        assert seen_create_types[-1] == OrderType.FAK
        assert seen_post_types[-1] == OrderType.FAK
        assert fok_args.order_type == OrderType.FOK
