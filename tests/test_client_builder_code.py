from typing import cast

import pytest

from polymarket_apis.clients.clob_client import PolymarketClobClient
from polymarket_apis.types.clob_types import (
    ApiCreds,
    CreateOrderOptions,
    MarketOrderArgs,
    OrderArgs,
)
from polymarket_apis.types.common import EthAddress
from polymarket_apis.utilities.constants import BUY, BYTES32_ZERO, POLYGON
from polymarket_apis.utilities.order_builder.builder import normalize_builder_code

PRIVATE_KEY = "0x" + "1" * 64
ADDRESS = cast("EthAddress", "0x19e7E376E7C213B7E7e7e46cc70A5dD086DAff2A")
DUMMY_CREDS = ApiCreds(key="k", secret="s", passphrase="p")
CLIENT_CODE = "0x" + "ab" * 32
ORDER_CODE = "0x" + "cd" * 32


def _make_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    builder_code: str | None = None,
) -> PolymarketClobClient:
    monkeypatch.setattr(
        PolymarketClobClient,
        "detect_wallet_signature_type",
        staticmethod(lambda _addr: 0),
    )
    return PolymarketClobClient(
        private_key=PRIVATE_KEY,
        address=ADDRESS,
        creds=DUMMY_CREDS,
        chain_id=POLYGON,
        signature_type=0,
        builder_code=builder_code,
    )


@pytest.mark.contract
def test_normalize_builder_code_validation() -> None:
    """Validate optional 0x-prefixed bytes32 builder codes cleanly."""
    assert normalize_builder_code(None) is None
    assert normalize_builder_code("   ") is None
    assert normalize_builder_code(f"0X{CLIENT_CODE[2:].upper()}") == CLIENT_CODE

    for bad in ("1" * 64, "0x1234", f"0x{'zz' * 32}", f"0x{'a' * 63}"):
        with pytest.raises(ValueError, match="32-byte"):
            normalize_builder_code(bad)


@pytest.mark.contract
def test_client_builder_code_defaults_disabled_and_respects_opt_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Leave client builder_code disabled unless explicitly configured."""
    monkeypatch.delenv("POLYMARKET_BUILDER_CODE", raising=False)
    monkeypatch.delenv("POLY_BUILDER_CODE", raising=False)

    default_client = _make_client(monkeypatch)
    assert default_client.builder_code is None
    assert default_client.builder.builder_code == BYTES32_ZERO

    monkeypatch.setenv("POLY_BUILDER_CODE", CLIENT_CODE.upper().replace("0X", "0x"))
    env_client = _make_client(monkeypatch)
    assert env_client.builder_code == CLIENT_CODE
    assert env_client.builder.builder_code == CLIENT_CODE

    opted_out = _make_client(monkeypatch, builder_code="")
    assert opted_out.builder_code is None
    assert opted_out.builder.builder_code == BYTES32_ZERO


@pytest.mark.contract
def test_client_builder_code_applies_to_limit_and_market_orders_without_mutation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Apply client builder_code fallback to orders unless per-order code overrides."""
    monkeypatch.delenv("POLYMARKET_BUILDER_CODE", raising=False)
    monkeypatch.delenv("POLY_BUILDER_CODE", raising=False)

    client = _make_client(monkeypatch, builder_code=CLIENT_CODE)
    opts = CreateOrderOptions(tick_size="0.01", neg_risk=False)

    limit_args = OrderArgs(token_id="1001", price=0.5, size=10.0, side=BUY)
    signed_limit = client.builder.create_order(limit_args, opts)
    assert signed_limit.builder == CLIENT_CODE
    assert signed_limit.dict()["builder"] == CLIENT_CODE
    assert limit_args.builder_code == BYTES32_ZERO

    market_args = MarketOrderArgs(token_id="1001", amount=10.0, price=0.5, side=BUY)
    signed_market = client.builder.create_market_order(market_args, opts)
    assert signed_market.builder == CLIENT_CODE
    assert signed_market.dict()["builder"] == CLIENT_CODE
    assert market_args.builder_code == BYTES32_ZERO

    override_args = OrderArgs(
        token_id="1001",
        price=0.5,
        size=10.0,
        side=BUY,
        builder_code=ORDER_CODE,
    )
    signed_override = client.builder.create_order(override_args, opts)
    assert signed_override.builder == ORDER_CODE
    assert signed_override.dict()["builder"] == ORDER_CODE
