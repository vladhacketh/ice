"""Polymarket and Kalshi, behind one small interface.

Dry-run never constructs these and never calls place_order. The private
keys are read from the environment only when a live order is about to
be sent. They are not printed.
"""

import importlib.machinery
import importlib.util
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import bot.route as route

_SECURE_CLIENT = None

CLOB = "https://clob.polymarket.com"
DATA_POSITIONS = "https://data-api.polymarket.com/v2/positions"
DATA_ACTIVITY = "https://data-api.polymarket.com/v2/activity"
KALSHI = "https://external-api.kalshi.com"
KALSHI_PREFIX = "/trade-api/v2"
# A fill and the order that made it. Wider than one poll, shorter than a second game.
FILL_WINDOW = 6 * 3600
SIZE_TOLERANCE = 0.05
_SECRET_ENV = (
    "POLYMARKET_PRIVATE_KEY",
    "POLYMARKET_RELAY_TOKEN",
    "KALSHI_PRIVATE_KEY",
    "ICE_WEBHOOK_SECRET",
)
_KEY_RE = re.compile(r"\b0x[a-fA-F0-9]{64}\b")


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


class OrderStatusError(RuntimeError):
    """The CLOB read and the data-API read both failed. The message is safe to log."""


def positions_url(address: str, cursor: str | None = None) -> str:
    """Data API v2 positions for one wallet. v1 is retired.

    No status filter. A resolved fill is REDEEMABLE, not OPEN, and the
    settlement read still has to see it.
    """
    query = {"user": address, "limit": "500"}
    if cursor:
        query["cursor"] = cursor
    return DATA_POSITIONS + "?" + urllib.parse.urlencode(query)


def activity_url(address: str, cursor: str | None = None, limit: int = 100) -> str:
    """Data API v2 activity for one wallet. v1 is retired."""
    query = {"user": address, "limit": str(limit)}
    if cursor:
        query["cursor"] = cursor
    return DATA_ACTIVITY + "?" + urllib.parse.urlencode(query)


def _num(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _stamp(value):
    """Unix seconds from an int or an ISO time. None when it is blank."""
    if isinstance(value, (int, float)):
        return float(value)
    if value in (None, ""):
        return None
    text = str(value).replace("Z", "+00:00")
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


def _data_page(payload) -> list:
    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if not isinstance(payload, dict):
        return []
    data = payload.get("data")
    if not isinstance(data, list):
        return []
    return [row for row in data if isinstance(row, dict)]


def _next_cursor(payload):
    if not isinstance(payload, dict):
        return None
    page = payload.get("pagination")
    if not isinstance(page, dict):
        return None
    cursor = page.get("next_cursor")
    if cursor in (None, ""):
        return None
    return str(cursor)


def position_rows(payload) -> list:
    """One row per position. `size` is the shares still held, else the entry size."""
    rows = []
    for row in _data_page(payload):
        size = row.get("current_size")
        if size is None:
            size = row.get("total_size")
        if size is None:
            size = row.get("size")
        rows.append({
            "token_id": None if row.get("token_id") is None else str(row.get("token_id")),
            "size": size,
            "avg_price": row.get("avg_price"),
            "entry_cost_usdc": row.get("entry_cost_usdc"),
            "entry_fees_usdc": row.get("entry_fees_usdc"),
            "total_cost_usdc": row.get("total_cost_usdc"),
            "total_size": row.get("total_size"),
            "current_size": row.get("current_size"),
            "status": row.get("status"),
            "first_entry_at": row.get("first_entry_at"),
            "side": row.get("side") or "BUY",
        })
    return rows


def activity_rows(payload) -> list:
    """Trades from one activity page. Other event types stay out."""
    rows = []
    for row in _data_page(payload):
        kind = str(row.get("type") or "TRADE").upper()
        if kind != "TRADE":
            continue
        rows.append({
            "token_id": None if row.get("token_id") is None else str(row.get("token_id")),
            "side": str(row.get("side") or "BUY").upper(),
            "size": row.get("size"),
            "price": row.get("price"),
            "usdc_size": row.get("usdc_size"),
            "timestamp": row.get("timestamp"),
            "type": kind,
            "order_id": row.get("order_id") or row.get("orderId") or row.get("id"),
        })
    return rows


def _close_size(left, right) -> bool:
    if left is None or right is None:
        return False
    span = max(SIZE_TOLERANCE, abs(float(right)) * 0.02)
    return abs(float(left) - float(right)) <= span


def _order_view(entry) -> dict:
    """token, side, size, limit, and time from the order we sent."""
    if not isinstance(entry, dict):
        return {}
    order = entry.get("order") if isinstance(entry.get("order"), dict) else {}
    token = order.get("token_id") or entry.get("market_id") or ""
    side = str(order.get("side") or "BUY").upper()
    size = _num(order.get("size"))
    if size is None:
        size = _num(entry.get("size"))
    price = _num(order.get("price"))
    if price is None:
        price = _num(entry.get("limit_price"))
    return {
        "token_id": str(token) if token else "",
        "side": side,
        "size": size,
        "price": price,
        "at": _stamp(entry.get("at")),
        "order_id": order_id_of(entry),
    }


def _pick_trade(trades, want, when, order_id: str):
    """The trade for this order. An order id wins. Size, then time."""
    if not trades:
        return None
    for row in trades:
        if order_id and row.get("order_id") and str(row.get("order_id")) == str(order_id):
            return row

    def rank(row):
        size = _num(row.get("size")) or 0.0
        size_gap = 0.0 if want is None else abs(size - float(want))
        stamp = _stamp(row.get("timestamp"))
        time_gap = 0.0 if when is None or stamp is None else abs(stamp - when)
        size_miss = want is not None and not _close_size(size, want)
        return (size_miss, size_gap, time_gap)

    return sorted(trades, key=rank)[0]


def _position_costs(position, size, price, trade):
    """Fee and total cost. The position's own numbers win when the size is that fill."""
    usdc = _num(trade.get("usdc_size")) if isinstance(trade, dict) else None
    if isinstance(position, dict):
        total_size = _num(position.get("total_size"))
        if total_size is None:
            total_size = _num(position.get("current_size"))
        fees = _num(position.get("entry_fees_usdc"))
        total = _num(position.get("total_cost_usdc"))
        if total_size and _close_size(total_size, size) and (fees is not None or total is not None):
            return fees, total
        if (
            total_size
            and total_size > 0
            and size <= total_size + 1e-9
            and fees is not None
            and total is not None
            and not _close_size(total_size, size)
        ):
            share = float(size) / float(total_size)
            return round(fees * share, 4), round(total * share, 4)
    if usdc is not None:
        fee = round(usdc - float(size) * float(price), 4)
        if fee < 0:
            fee = 0.0
        return fee, usdc
    return None, None


def recover_match(entry, positions, activity) -> dict | None:
    """Matched size, price, and fees for one stored order.

    The CLOB drops a resolved order. The data API still has the position
    and the trade. Match the order's token, side, and size, and prefer a
    trade near the time we sent it.
    """
    view = _order_view(entry)
    token = view.get("token_id") or ""
    if not token:
        return None
    side = view.get("side") or "BUY"
    want = view.get("size")
    when = view.get("at")
    order_id = view.get("order_id") or ""
    trades = []
    for row in activity or []:
        if not isinstance(row, dict):
            continue
        if str(row.get("token_id") or "") != token:
            continue
        if str(row.get("side") or "BUY").upper() != side:
            continue
        size = _num(row.get("size"))
        price = _num(row.get("price"))
        if size is None or size <= 0 or price is None:
            continue
        stamp = _stamp(row.get("timestamp"))
        if when is not None and stamp is not None and abs(stamp - when) > FILL_WINDOW:
            if not (order_id and row.get("order_id") and str(row.get("order_id")) == order_id):
                continue
        trades.append(row)
    trade = _pick_trade(trades, want, when, order_id)
    held = None
    for row in positions or []:
        if isinstance(row, dict) and str(row.get("token_id") or "") == token:
            held = row
            break
    if trade is None and held is None:
        return None
    if trade is not None:
        size = float(trade["size"])
        price = float(trade["price"])
        fee, total = _position_costs(held, size, price, trade)
        found = {
            "size_matched": size,
            "fill_price": price,
            "status": "MATCHED",
        }
        if fee is not None:
            found["fee"] = fee
        if total is not None:
            found["total_cost"] = total
        return found
    size = _num(held.get("total_size"))
    if size is None or size <= 0:
        size = _num(held.get("current_size"))
    price = _num(held.get("avg_price"))
    if size is None or size <= 0 or price is None:
        return None
    if want is not None and not _close_size(size, want):
        return None
    stamp = _stamp(held.get("first_entry_at"))
    if when is not None and stamp is not None and abs(stamp - when) > FILL_WINDOW:
        return None
    fee = _num(held.get("entry_fees_usdc"))
    total = _num(held.get("total_cost_usdc"))
    found = {
        "size_matched": float(size),
        "fill_price": float(price),
        "status": str(held.get("status") or "MATCHED"),
    }
    if fee is not None:
        found["fee"] = fee
    if total is not None:
        found["total_cost"] = total
    return found


def _read_pages(url_for, take_rows, getter) -> list:
    rows = []
    cursor = None
    seen = set()
    for _ in range(5):
        if cursor in seen:
            break
        seen.add(cursor)
        payload = getter(url_for(cursor))
        rows.extend(take_rows(payload))
        cursor = _next_cursor(payload)
        if not cursor:
            break
    return rows


def lookup_fill(entry, getter=None, environ=None):
    """The data-API fill for one bot row. None when the wallet has no such trade.

    `getter` is the HTTP read. Tests pass their own. The funder is the
    deposit wallet, which is not a secret.
    """
    view = _order_view(entry)
    if not view.get("token_id"):
        return None
    found = environ if environ is not None else os.environ
    address = (found.get("POLYMARKET_FUNDER") or "").strip()
    if not address:
        raise RuntimeError("Polymarket funder is not set")
    get = getter or _get_public
    positions = _read_pages(
        lambda cursor: positions_url(address, cursor),
        position_rows,
        get,
    )
    activity = _read_pages(
        lambda cursor: activity_url(address, cursor),
        activity_rows,
        get,
    )
    return recover_match(entry, positions, activity)


def _saved_entries() -> list:
    import bot.logbook as logbook

    try:
        saved = logbook.load()
    except (OSError, ValueError):
        return []
    entries = saved.get("entries") if isinstance(saved, dict) else None
    return entries if isinstance(entries, list) else []


def latest_order_id() -> str:
    """The newest order id in the bot log. Empty when the log has none."""
    found = ""
    found_at = ""
    for entry in _saved_entries():
        order_id = order_id_of(entry)
        if not order_id:
            continue
        stamp = str(entry.get("at") or "")
        if stamp >= found_at:
            found_at = stamp
            found = order_id
    return found


def _entry_for_order(order_id: str):
    """The live row that carries this order id, from the bot log."""
    found = None
    found_at = ""
    for entry in _saved_entries():
        if order_id_of(entry) != str(order_id):
            continue
        stamp = str(entry.get("at") or "")
        if found is None or stamp >= found_at:
            found = entry
            found_at = stamp
    return found


def public_failure(failure) -> str:
    """One log line. Status and code stay. Secrets and private keys do not."""
    if failure is None:
        return ""
    text = " ".join(str(failure).split())
    for name in _SECRET_ENV:
        secret = (os.environ.get(name) or "").strip().strip('"')
        if len(secret) >= 8 and secret in text:
            text = text.replace(secret, "[redacted]")
    text = _KEY_RE.sub("0x[redacted]", text)
    if len(text) > 240:
        text = text[:240]
    kind = type(failure).__name__
    status = getattr(failure, "status", None)
    if status is None:
        status = getattr(failure, "status_code", None)
    code = getattr(failure, "code", None)
    if isinstance(code, int) and status is None:
        status = code
        code = None
    if isinstance(code, int):
        code = None
    bits = [kind]
    if status not in (None, ""):
        bits.append(str(status))
    if code not in (None, ""):
        bits.append(str(code))
    head = " ".join(bits)
    if text and text not in head:
        return f"{head}: {text}"
    return head


def _status_message(failure, recover_error) -> str:
    parts = []
    for error in (failure, recover_error):
        text = public_failure(error)
        if text and text not in parts:
            parts.append(text)
    return "; ".join(parts) or "order status failed"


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

    `recovers_fills` tells the hook that `order_status` already reads the
    data API when the CLOB rejects a resolved order. The hook must not
    read it a second time.

    Signature type 3 is chosen by the client from the funder wallet. A
    relayer key is not used. place_order reads the geoblock on the order
    path and does not sign or post when that path is blocked.
    """

    recovers_fills = True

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
        """Matched size and price.

        get_order reads any status still on the book. A matched order on a
        resolved market is no longer there: the client raises
        RequestRejectedError with status 404. The data API still has the
        trade, matched from the bot row's token, side, and size.
        """
        failure = None
        found = None
        client = None
        try:
            client = self._client()
            route.OrderRoute.from_env().attach(client)
            found = client.get_order(order_id=str(order_id))
        except Exception as error:
            failure = error
        finally:
            if client is not None:
                client.close()
        if failure is None and found is not None:
            try:
                return normalize_match(found)
            except ValueError as error:
                failure = error
        recover_error = None
        recovered = None
        try:
            recovered = lookup_fill(_entry_for_order(str(order_id)))
        except Exception as error:
            recover_error = error
        if recovered is not None:
            return normalize_match(recovered)
        if failure is None and recover_error is None:
            raise OrderStatusError("no order")
        raise OrderStatusError(_status_message(failure, recover_error))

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
        return _read_pages(
            lambda cursor: positions_url(address, cursor),
            position_rows,
            _get_public,
        )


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
    found = {
        "size_matched": float(matched or 0),
        "fill_price": None if price is None else float(price),
        "status": status,
    }
    fee = _num(order.get("fee"))
    if fee is None:
        fee = _num(order.get("entry_fees_usdc"))
    total = _num(order.get("total_cost"))
    if total is None:
        total = _num(order.get("total_cost_usdc"))
    if fee is not None:
        found["fee"] = fee
    if total is not None:
        found["total_cost"] = total
    return found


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
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Polymarket data HTTP {error.code}") from None
    except urllib.error.URLError:
        raise RuntimeError("Polymarket data did not answer") from None
