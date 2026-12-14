"""Polymarket and Kalshi, behind one small interface.

Dry-run never constructs these and never calls place_order. The private
keys are read from the environment only when a live order is about to
be sent. They are not printed.
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

CLOB = "https://clob.polymarket.com"
KALSHI = "https://external-api.kalshi.com"
KALSHI_PREFIX = "/trade-api/v2"


class Book:
    """place_order, cancel, positions, and balance."""

    def place_order(self, order: dict) -> dict:
        raise NotImplementedError

    def cancel(self, order_id: str, ticker: str = "") -> dict:
        raise NotImplementedError

    def positions(self) -> list:
        raise NotImplementedError

    def balance(self) -> float:
        raise NotImplementedError


def open_book(venue: str) -> Book:
    if venue == "polymarket":
        return PolymarketBook()
    if venue == "kalshi":
        return KalshiBook()
    raise ValueError("unknown venue")


def _pem(raw: str) -> str:
    text = raw.strip()
    if "\\n" in text and "-----BEGIN" in text:
        text = text.replace("\\n", "\n")
    return text


class PolymarketBook(Book):
    """The official py-clob-client. The key is POLYMARKET_PRIVATE_KEY."""

    def _client(self):
        key = os.environ.get("POLYMARKET_PRIVATE_KEY") or ""
        if not key:
            raise RuntimeError("Polymarket key is not set")
        from py_clob_client.client import ClobClient

        funder = os.environ.get("POLYMARKET_FUNDER") or None
        try:
            signature = int(os.environ.get("POLYMARKET_SIGNATURE_TYPE") or "0")
        except ValueError:
            signature = 0
        client = ClobClient(
            CLOB,
            key=key,
            chain_id=137,
            signature_type=signature,
            funder=funder,
        )
        client.set_api_creds(client.create_or_derive_api_creds())
        return client

    def place_order(self, order: dict) -> dict:
        from py_clob_client.clob_types import OrderArgs, OrderType
        from py_clob_client.order_builder.constants import BUY

        client = self._client()
        signed = client.create_order(OrderArgs(
            token_id=str(order["token_id"]),
            price=float(order["price"]),
            size=float(order["size"]),
            side=BUY,
        ))
        return client.post_order(
            signed,
            OrderType.GTC,
            post_only=bool(order.get("post_only")),
        )

    def cancel(self, order_id: str, ticker: str = "") -> dict:
        del ticker
        return self._client().cancel(order_id)

    def balance(self) -> float:
        from py_clob_client.clob_types import AssetType, BalanceAllowanceParams

        payload = self._client().get_balance_allowance(
            BalanceAllowanceParams(asset_type=AssetType.COLLATERAL)
        )
        return _usdc(payload)

    def positions(self) -> list:
        client = self._client()
        address = os.environ.get("POLYMARKET_FUNDER") or client.get_address()
        url = "https://data-api.polymarket.com/positions?user=" + urllib.parse.quote(address)
        payload = _get_public(url)
        rows = payload if isinstance(payload, list) else []
        slim = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            slim.append({
                "token_id": row.get("asset") or row.get("token_id"),
                "size": row.get("size"),
            })
        return slim


class KalshiBook(Book):
    """The official trade API. Key id and RSA private key come from the environment."""

    def place_order(self, order: dict) -> dict:
        return _kalshi("POST", KALSHI_PREFIX + "/portfolio/events/orders", order)

    def cancel(self, order_id: str, ticker: str = "") -> dict:
        path = KALSHI_PREFIX + "/portfolio/events/orders/" + urllib.parse.quote(order_id)
        if ticker:
            path += "?market_ticker=" + urllib.parse.quote(ticker)
        return _kalshi("DELETE", path, None)

    def balance(self) -> float:
        payload = _kalshi("GET", KALSHI_PREFIX + "/portfolio/balance", None)
        if payload.get("balance_dollars") not in (None, ""):
            return float(payload["balance_dollars"])
        return float(payload.get("balance") or 0) / 100.0

    def positions(self) -> list:
        payload = _kalshi(
            "GET",
            KALSHI_PREFIX + "/portfolio/positions?limit=100&count_filter=position",
            None,
        )
        rows = []
        for item in payload.get("market_positions") or []:
            if not isinstance(item, dict):
                continue
            rows.append({
                "ticker": item.get("ticker"),
                "position": item.get("position"),
            })
        return rows


def _usdc(payload) -> float:
    if not isinstance(payload, dict) or payload.get("balance") is None:
        raise RuntimeError("Polymarket balance did not answer")
    text = str(payload["balance"])
    if "." in text:
        return float(text)
    return float(text) / 1_000_000.0


def _sign(private_key, timestamp: str, method: str, path: str) -> str:
    import base64

    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    message = f"{timestamp}{method}{path.split('?')[0]}".encode("utf-8")
    if isinstance(private_key, Ed25519PrivateKey):
        signature = private_key.sign(message)
    else:
        signature = private_key.sign(
            message,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.DIGEST_LENGTH,
            ),
            hashes.SHA256(),
        )
    return base64.b64encode(signature).decode("utf-8")


def _load_key():
    from cryptography.hazmat.primitives import serialization

    raw = os.environ.get("KALSHI_PRIVATE_KEY") or ""
    if not raw.strip():
        raise RuntimeError("Kalshi key is not set")
    return serialization.load_pem_private_key(_pem(raw).encode("utf-8"), password=None)


def _kalshi(method: str, path: str, body) -> dict:
    key_id = os.environ.get("KALSHI_API_KEY_ID") or ""
    if not key_id:
        raise RuntimeError("Kalshi key is not set")
    timestamp = str(int(time.time() * 1000))
    signature = _sign(_load_key(), timestamp, method, path)
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(
        KALSHI + path,
        data=data,
        method=method,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/json",
            "KALSHI-ACCESS-KEY": key_id,
            "KALSHI-ACCESS-TIMESTAMP": timestamp,
            "KALSHI-ACCESS-SIGNATURE": signature,
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Kalshi HTTP {error.code}") from None
    except urllib.error.URLError:
        raise RuntimeError("Kalshi did not answer") from None
    if not raw:
        return {}
    return json.loads(raw.decode("utf-8"))


def _get_public(url: str):
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "ice-paper"},
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))
