"""Polymarket and Kalshi, behind one small interface.

Dry-run never constructs these and never calls place_order. The private
keys are read from the environment only when a live order is about to
be sent. They are not printed.
"""

import importlib.machinery
import importlib.util
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import bot.route as route

_SECURE_CLIENT = None

CLOB = "https://clob.polymarket.com"
DATA_POSITIONS = "https://data-api.polymarket.com/v2/positions"
KALSHI = "https://external-api.kalshi.com"
KALSHI_PREFIX = "/trade-api/v2"


class Book:
    """place_order, cancel, positions, and balance."""

    def place_order(self, order: dict) -> dict:
        raise NotImplementedError

    def cancel(self, order_id: str, ticker: str = "") -> dict:
        raise NotImplementedError

    def order_status(self, order_id: str) -> dict:
        """Matched size, fill price, and venue status for one order."""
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


def positions_url(address: str, cursor: str | None = None) -> str:
    """Data API v2 open positions for one wallet. v1 is retired."""
    query = {"user": address, "status": "OPEN", "limit": "500"}
    if cursor:
        query["cursor"] = cursor
    return DATA_POSITIONS + "?" + urllib.parse.urlencode(query)


def position_rows(payload) -> list:
    data = payload.get("data") if isinstance(payload, dict) else None
    rows = []
    for row in data or []:
        if not isinstance(row, dict):
            continue
        rows.append({
            "token_id": row.get("token_id"),
            "size": row.get("current_size"),
        })
    return rows


def _model_polymarket_file() -> Path:
    return Path(__file__).resolve().parents[1] / "model" / "polymarket.py"


def _is_model_module(module) -> bool:
    """True when this module is model/polymarket.py, not polymarket-client."""
    file = getattr(module, "__file__", None)
    if not file:
        return False
    try:
        return Path(file).resolve() == _model_polymarket_file().resolve()
    except OSError:
        return str(file).replace("\\", "/").endswith("model/polymarket.py")


def _client_search_paths() -> list:
    """sys.path without ROOT/model, so the model file cannot shadow the client."""
    model_dir = _model_polymarket_file().parent.resolve()
    paths = []
    for entry in sys.path:
        candidate = Path.cwd() if entry == "" else Path(entry)
        try:
            if candidate.resolve() == model_dir:
                continue
        except OSError:
            continue
        paths.append(entry)
    return paths


def _load_secure_client():
    """SecureClient from the installed polymarket-client package.

    icepath puts ROOT/model first on sys.path, and alert imports that file
    as sys.modules["polymarket"]. A plain `from polymarket import SecureClient`
    then raises ImportError. The class is loaded from the package on the
    rest of the path and cached. If the model module is already loaded, it
    is put back so the rest of the codebase still uses model/polymarket.py.
    Its __path__ is pointed at the real package so the client's later
    `from polymarket...` imports still resolve.
    """
    global _SECURE_CLIENT
    if _SECURE_CLIENT is not None:
        return _SECURE_CLIENT
    existing = sys.modules.get("polymarket")
    if existing is not None and not _is_model_module(existing):
        client = getattr(existing, "SecureClient", None)
        if client is None:
            raise ImportError("polymarket-client has no SecureClient")
        _SECURE_CLIENT = client
        return client
    spec = importlib.machinery.PathFinder.find_spec("polymarket", _client_search_paths())
    if spec is None or spec.loader is None or not spec.submodule_search_locations:
        raise ImportError("polymarket-client is not installed")
    saved = sys.modules.pop("polymarket", None)
    before = set(sys.modules)
    try:
        module = importlib.util.module_from_spec(spec)
        sys.modules["polymarket"] = module
        spec.loader.exec_module(module)
        client = getattr(module, "SecureClient", None)
        if client is None:
            raise ImportError("polymarket-client has no SecureClient")
    except Exception:
        sys.modules.pop("polymarket", None)
        for name in list(sys.modules):
            if name not in before and (name == "polymarket" or name.startswith("polymarket.")):
                sys.modules.pop(name, None)
        if saved is not None:
            sys.modules["polymarket"] = saved
        raise
    if saved is not None and _is_model_module(saved):
        package_path = list(getattr(module, "__path__", []) or spec.submodule_search_locations)
        sys.modules["polymarket"] = saved
        saved.__path__ = package_path
        spec_obj = getattr(saved, "__spec__", None)
        if spec_obj is not None:
            spec_obj.submodule_search_locations = package_path
    _SECURE_CLIENT = client
    return client


class PolymarketBook(Book):
    """Deposit Wallet orders. The key derives the CLOB credentials at runtime.

    Signature type 3 is chosen by the client from the funder wallet. A
    relayer key is not used. place_order reads the geoblock on the order
    path and does not sign or post when that path is blocked.
    """

    def _client(self):
        key = (os.environ.get("POLYMARKET_PRIVATE_KEY") or "").strip()
        funder = (os.environ.get("POLYMARKET_FUNDER") or "").strip()
        if not key or not funder:
            raise RuntimeError("Polymarket key is not set")
        SecureClient = _load_secure_client()

        client = SecureClient.create(private_key=key, wallet=funder)
        if client.wallet_type != "DEPOSIT_WALLET":
            client.close()
            raise RuntimeError("Polymarket wallet is not a deposit wallet")
        return client

    def place_order(self, order: dict, order_route=None) -> dict:
        path = order_route if order_route is not None else route.OrderRoute.from_env()
        path.require_clear()
        client = self._client()
        try:
            path.attach(client)
            signed = client.create_limit_order(
                token_id=str(order["token_id"]),
                price=float(order["price"]),
                size=float(order["size"]),
                side="BUY",
                post_only=bool(order.get("post_only")),
            )
            posted = client.post_order(signed)
        finally:
            client.close()
        if getattr(posted, "ok", None) is False:
            raise route.OrderRejected(getattr(posted, "code", None) or "rejected")
        return {
            "order_id": str(posted.order_id),
            "status": posted.status,
            "success": True,
        }

    def cancel(self, order_id: str, ticker: str = "") -> dict:
        del ticker
        client = self._client()
        try:
            route.OrderRoute.from_env().attach(client)
            client.cancel_order(order_id=order_id)
        finally:
            client.close()
        return {"order_id": order_id, "status": "cancelled"}

    def order_status(self, order_id: str) -> dict:
        """Matched size and price. get_order reads any status, including a fill."""
        client = self._client()
        try:
            route.OrderRoute.from_env().attach(client)
            found = client.get_order(order_id=str(order_id))
        finally:
            client.close()
        return normalize_match(found)

    def balance(self) -> float:
        client = self._client()
        try:
            route.OrderRoute.from_env().attach(client)
            payload = client.get_balance_allowance(asset_type="COLLATERAL")
        finally:
            client.close()
        return _usdc({"balance": payload.balance})

    def positions(self) -> list:
        address = (os.environ.get("POLYMARKET_FUNDER") or "").strip()
        if not address:
            raise RuntimeError("Polymarket funder is not set")
        rows = []
        cursor = None
        for _ in range(5):
            payload = _get_public(positions_url(address, cursor))
            rows.extend(position_rows(payload))
            page = payload.get("pagination") if isinstance(payload, dict) else None
            cursor = page.get("next_cursor") if isinstance(page, dict) else None
            if not cursor:
                break
        return rows


class KalshiBook(Book):
    """Authenticated Kalshi calls are refused. Paper still reads the public book."""

    def place_order(self, order: dict) -> dict:
        del order
        raise RuntimeError("kalshi is not live")

    def cancel(self, order_id: str, ticker: str = "") -> dict:
        del order_id, ticker
        raise RuntimeError("kalshi is not live")

    def order_status(self, order_id: str) -> dict:
        del order_id
        raise RuntimeError("kalshi is not live")

    def balance(self) -> float:
        raise RuntimeError("kalshi is not live")

    def positions(self) -> list:
        raise RuntimeError("kalshi is not live")


def order_id_of(entry) -> str:
    """The venue order id stored on a bot row. Empty when it was never sent."""
    result = entry.get("result") if isinstance(entry, dict) else None
    if not isinstance(result, dict):
        return ""
    for name in ("order_id", "orderID", "id"):
        if result.get(name):
            return str(result[name])
    return ""


def normalize_match(payload) -> dict:
    """size_matched, fill_price, and status from a venue order.

    A dict or an OpenOrder both work. The fill price prefers an average
    when the venue sends one, and otherwise uses the order's limit.
    """
    if payload is None:
        raise ValueError("no order")
    if not isinstance(payload, dict):
        payload = {
            "status": getattr(payload, "status", None),
            "size_matched": getattr(payload, "size_matched", None),
            "price": getattr(payload, "price", None),
            "average_price": getattr(payload, "average_price", None),
        }
    order = payload.get("order") if isinstance(payload.get("order"), dict) else payload
    if not isinstance(order, dict):
        raise ValueError("no order")
    matched = order.get("size_matched")
    if matched is None:
        matched = order.get("sizeMatched")
    if matched is None:
        matched = 0
    price = None
    for name in ("average_price", "avg_price", "fill_price", "price"):
        if order.get(name) not in (None, ""):
            price = order.get(name)
            break
    status = str(order.get("status") or "")
    return {
        "size_matched": float(matched or 0),
        "fill_price": None if price is None else float(price),
        "status": status,
    }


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
