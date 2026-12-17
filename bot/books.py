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
from datetime import datetime, timezone
from pathlib import Path

import bot.route as route

_SECURE_CLIENT = None

CLOB = "https://clob.polymarket.com"
DATA = "https://data-api.polymarket.com"
DATA_POSITIONS = DATA + "/v2/positions"
DATA_ACTIVITY = DATA + "/v2/activity"
KALSHI = "https://external-api.kalshi.com"
KALSHI_PREFIX = "/trade-api/v2"
# A fill and the order that sent it. Farther apart is a different trade.
FILL_WINDOW = 6 * 3600
_SECRET_ENV = (
    "POLYMARKET_PRIVATE_KEY",
    "POLYMARKET_RELAY_TOKEN",
    "KALSHI_PRIVATE_KEY",
    "ICE_WEBHOOK_SECRET",
)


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


def _funder() -> str:
    return (os.environ.get("POLYMARKET_FUNDER") or "").strip()


def positions_url(address: str, cursor: str | None = None, status: str | None = None) -> str:
    """Data API v2 positions for one wallet.

    v1 `/positions` is HTTP 410. Leave status unset: a lost game is
    REDEEMABLE, and filtering to OPEN hides the fill we have to settle.
    """
    query = {"user": address, "limit": "500"}
    if status:
        query["status"] = status
    if cursor:
        query["cursor"] = cursor
    return DATA_POSITIONS + "?" + urllib.parse.urlencode(query)


def activity_url(address: str, cursor: str | None = None) -> str:
    """Data API v2 activity for one wallet. v1 `/activity` is HTTP 410."""
    query = {"user": address, "limit": "500"}
    if cursor:
        query["cursor"] = cursor
    return DATA_ACTIVITY + "?" + urllib.parse.urlencode(query)


def _v2_data(payload) -> list:
    """The row list from a v2 page. A bare list is the retired v1 shape."""
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise RuntimeError("Polymarket data was not a v2 page")
    return payload["data"]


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


def _keep(row: dict, source: str, dest: str, parsed: dict) -> None:
    if row.get(source) not in (None, ""):
        parsed[dest] = row.get(source)


def position_rows(payload) -> list:
    """token, size, price, and fees from `{"data": [...]}`."""
    rows = []
    for row in _v2_data(payload):
        if not isinstance(row, dict):
            continue
        size = row.get("current_size")
        if size is None:
            size = row.get("total_size")
        parsed = {
            "token_id": None if row.get("token_id") is None else str(row.get("token_id")),
            "size": size,
        }
        _keep(row, "avg_price", "avg_price", parsed)
        _keep(row, "entry_fees_usdc", "fee", parsed)
        _keep(row, "total_cost_usdc", "total_cost", parsed)
        _keep(row, "total_size", "total_size", parsed)
        _keep(row, "first_entry_at", "first_entry_at", parsed)
        _keep(row, "status", "status", parsed)
        _keep(row, "current_price", "current_price", parsed)
        rows.append(parsed)
    return rows


def activity_rows(payload) -> list:
    """Trades from `{"data": [...]}`. `usdc_size` is the all-in cost."""
    rows = []
    for row in _v2_data(payload):
        if not isinstance(row, dict):
            continue
        parsed = {
            "token_id": None if row.get("token_id") is None else str(row.get("token_id")),
            "side": row.get("side"),
            "size": row.get("size"),
            "price": row.get("price"),
            "timestamp": row.get("timestamp"),
            "type": row.get("type"),
        }
        _keep(row, "usdc_size", "total_cost", parsed)
        rows.append(parsed)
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

    def order_status(self, order_id: str, entry=None) -> dict:
        """Matched size and price.

        get_order raises RequestRejectedError once a fill is matched and
        the book has moved on. Data API v2 positions and activity still
        have the size, the average price, and the fee. A cancelled order
        that never filled is deleted too, and that 404 has no trade to
        recover: it is a flat cancel, not an error.
        """
        failure = None
        found = None
        client = self._client()
        try:
            route.OrderRoute.from_env().attach(client)
            found = client.get_order(order_id=str(order_id))
        except Exception as error:
            failure = error
        finally:
            client.close()
        if failure is None:
            return normalize_match(found)
        if not status_rejected(failure):
            raise failure
        hint = entry if isinstance(entry, dict) else entry_for_order(str(order_id))
        try:
            recovered = recover_fill(hint) if hint else None
        except Exception as again:
            raise RuntimeError(f"{public_error(failure)}; fallback {public_error(again)}") from None
        if recovered:
            return normalize_match(recovered)
        if order_not_found(failure):
            return {"status": "cancelled", "size_matched": 0.0, "fill_price": None}
        raise failure

    def balance(self) -> float:
        client = self._client()
        try:
            route.OrderRoute.from_env().attach(client)
            payload = client.get_balance_allowance(asset_type="COLLATERAL")
        finally:
            client.close()
        return _usdc({"balance": payload.balance})

    def positions(self) -> list:
        address = _funder()
        if not address:
            raise RuntimeError("Polymarket funder is not set")
        return _collect(lambda cursor: positions_url(address, cursor), position_rows)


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
    result = {
        "size_matched": float(matched or 0),
        "fill_price": None if price is None else float(price),
        "status": status,
    }
    fee = _first_number(order, ("fee", "entry_fees_usdc"))
    total = _first_number(order, ("total_cost", "total_cost_usdc"))
    if fee is not None:
        result["fee"] = fee
    if total is not None:
        result["total_cost"] = total
    return result


def _first_number(order: dict, names):
    for name in names:
        if order.get(name) not in (None, ""):
            return float(order[name])
    return None


def _number(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _token(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def public_error(error) -> str:
    """The exception name, message, and code. Secrets are not included."""
    name = type(error).__name__
    detail = str(error).strip()
    text = name if not detail or detail == name else f"{name}: {detail}"
    status = getattr(error, "status", None)
    if status is None:
        status = getattr(error, "status_code", None)
    code = getattr(error, "code", None)
    if status not in (None, ""):
        text = f"{text} status={status}"
    if code not in (None, "") and code != status:
        text = f"{text} code={code}"
    for secret_name in _SECRET_ENV:
        secret = (os.environ.get(secret_name) or "").strip().strip('"')
        if len(secret) >= 8 and secret in text:
            text = text.replace(secret, "[redacted]")
    return text[:400]


def _error_status(error):
    status = getattr(error, "status", None)
    if status is None:
        status = getattr(error, "status_code", None)
    return status


def status_rejected(error) -> bool:
    """True when get_order will not return a matched or resolved order."""
    if type(error).__name__ == "RequestRejectedError":
        return True
    status = _error_status(error)
    if status in (404, 410) or str(status) in ("404", "410"):
        return True
    text = str(error).lower()
    if "order" in text and ("matched" in text or "resolved" in text or "not found" in text):
        return True
    return False


def order_not_found(error) -> bool:
    """True when the book has dropped this order. A 401, 403, or 500 is not this.

    Polymarket removes a cancelled or expired order, and get_order then
    answers HTTP 404. A matched fill raises the same exception once the
    book has moved on, and that one is recovered from Data API v2.
    """
    if type(error).__name__ != "RequestRejectedError":
        return False
    status = _error_status(error)
    if status in (404, "404"):
        return True
    if status not in (None, ""):
        return False
    return "not found" in str(error).lower()


def _entry_time(entry: dict):
    text = entry.get("at")
    if text:
        try:
            moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
        except ValueError:
            moment = None
        if moment is not None:
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
            return moment.timestamp()
    return _number(entry.get("time"))


def order_hint(entry) -> dict:
    """token, side, size, price, and time from the order we sent."""
    order = entry.get("order") if isinstance(entry, dict) and isinstance(entry.get("order"), dict) else {}
    token = order.get("token_id")
    if token in (None, "") and isinstance(entry, dict):
        token = entry.get("market_id")
    size = _number(order.get("size"))
    if size is None and isinstance(entry, dict):
        size = _number(entry.get("size"))
    price = _number(order.get("price"))
    if price is None and isinstance(entry, dict):
        price = _number(entry.get("limit_price"))
    return {
        "token_id": _token(token),
        "side": str(order.get("side") or "BUY").upper(),
        "size": size,
        "price": price,
        "time": _entry_time(entry) if isinstance(entry, dict) else None,
    }


def _near(hint, when) -> bool:
    if hint.get("time") is None or when is None:
        return True
    return abs(when - hint["time"]) <= FILL_WINDOW


def _position_size(row: dict):
    size = _number(row.get("total_size"))
    if size is None or size <= 0:
        size = _number(row.get("size"))
    if size is None or size <= 0:
        size = _number(row.get("current_size"))
    return size


def _same_size(hint, size) -> bool:
    if hint.get("size") is None or size is None:
        return False
    return abs(size - hint["size"]) <= 0.05


def _closest(hint, rows, field):
    if hint.get("time") is None:
        return rows[0]
    return min(rows, key=lambda row: abs((_number(row.get(field)) or hint["time"]) - hint["time"]))


def _positions_for(hint, rows):
    found = []
    for row in rows or []:
        if not isinstance(row, dict) or _token(row.get("token_id")) != hint["token_id"]:
            continue
        if not _near(hint, _number(row.get("first_entry_at"))):
            continue
        found.append(row)
    return found


def _trades_for(hint, rows):
    found = []
    for row in rows or []:
        if not isinstance(row, dict) or _token(row.get("token_id")) != hint["token_id"]:
            continue
        kind = str(row.get("type") or "TRADE").upper()
        if kind not in ("TRADE", ""):
            continue
        side = str(row.get("side") or "").upper()
        if hint["side"] and side and side != hint["side"]:
            continue
        if not _near(hint, _number(row.get("timestamp"))):
            continue
        found.append(row)
    return found


def _side_conflict(hint, rows) -> bool:
    """True when activity shows the other side and not the side we sent."""
    same = False
    other = False
    for row in rows or []:
        if not isinstance(row, dict) or _token(row.get("token_id")) != hint["token_id"]:
            continue
        kind = str(row.get("type") or "TRADE").upper()
        if kind not in ("TRADE", ""):
            continue
        side = str(row.get("side") or "").upper()
        if not side or not _near(hint, _number(row.get("timestamp"))):
            continue
        if side == hint["side"]:
            same = True
        else:
            other = True
    return other and not same


def _pick(hint, rows, size_of, when_field):
    if not rows:
        return None
    sized = [row for row in rows if _same_size(hint, size_of(row))]
    if len(sized) == 1:
        return sized[0]
    if len(sized) > 1:
        return _closest(hint, sized, when_field)
    if len(rows) == 1:
        return rows[0]
    return None


def _clean_fill(size, price, fee, total):
    if size is None or size <= 0:
        return None
    result = {
        "size_matched": float(size),
        "fill_price": None if price is None else float(price),
        "status": "MATCHED",
    }
    if fee is not None:
        result["fee"] = float(fee)
    if total is not None:
        result["total_cost"] = float(total)
    return result


def _fill_from_position(row):
    size = _position_size(row)
    price = _number(row.get("avg_price"))
    fee = _number(row.get("fee"))
    if fee is None:
        fee = _number(row.get("entry_fees_usdc"))
    total = _number(row.get("total_cost"))
    if total is None:
        total = _number(row.get("total_cost_usdc"))
    return _clean_fill(size, price, fee, total)


def _fill_from_trade(row):
    size = _number(row.get("size"))
    price = _number(row.get("price"))
    total = _number(row.get("total_cost"))
    if total is None:
        total = _number(row.get("usdc_size"))
    fee = None
    if total is not None and price is not None and size:
        fee = round(total - size * price, 4)
        if -0.0001 < fee < 0:
            fee = 0.0
        if fee < 0:
            fee = None
    return _clean_fill(size, price, fee, total)


def match_fill(entry, positions, activity):
    """One fill from v2 positions and activity, matched to the order we sent.

    Token, side, and size have to line up. Time breaks a tie. The position
    row wins when both exist, because it carries entry_fees_usdc and
    total_cost_usdc. None when nothing lines up.
    """
    hint = order_hint(entry)
    if not hint["token_id"]:
        return None
    if _side_conflict(hint, activity):
        return None
    position = _pick(hint, _positions_for(hint, positions), _position_size, "first_entry_at")
    trade = _pick(hint, _trades_for(hint, activity), lambda row: _number(row.get("size")), "timestamp")
    chosen = _fill_from_position(position) if position is not None else None
    if chosen is not None:
        return chosen
    if trade is None:
        return None
    return _fill_from_trade(trade)


def _collect(url_for, reader, getter=None) -> list:
    get = getter or _get_public
    rows = []
    cursor = None
    seen = set()
    for _ in range(5):
        if cursor:
            if cursor in seen:
                break
            seen.add(cursor)
        payload = get(url_for(cursor))
        rows.extend(reader(payload))
        cursor = _next_cursor(payload)
        if not cursor:
            break
    return rows


def recover_fill(entry, positions=None, activity=None, getter=None):
    """The fill for one bot row. Fetches v2 when the pages are not supplied."""
    if not isinstance(entry, dict):
        return None
    if positions is None or activity is None:
        address = _funder()
        if not address:
            return None
        get = getter or _get_public
        if positions is None:
            positions = _collect(lambda cursor: positions_url(address, cursor), position_rows, get)
        if activity is None:
            activity = _collect(lambda cursor: activity_url(address, cursor), activity_rows, get)
    return match_fill(entry, positions, activity)


def entry_for_order(order_id: str):
    """The bot row that sent this order, when the log is on disk."""
    try:
        import bot.logbook as logbook

        saved = logbook.load()
    except Exception:
        return None
    found = None
    found_at = ""
    for entry in saved.get("entries") or []:
        if not isinstance(entry, dict) or order_id_of(entry) != str(order_id):
            continue
        at = str(entry.get("at") or "")
        if found is None or at >= found_at:
            found = entry
            found_at = at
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
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Polymarket data HTTP {error.code}") from None
    except urllib.error.URLError:
        raise RuntimeError("Polymarket data did not answer") from None
    if not raw:
        raise RuntimeError("Polymarket data was empty")
    try:
        return json.loads(raw.decode("utf-8"))
    except ValueError:
        raise RuntimeError("Polymarket data was not JSON") from None
