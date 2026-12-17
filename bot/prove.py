"""Prove the live path. Do not post an order.

Checks that model/polymarket.py does not shadow the client, reads the
geoblock and the collateral balance, reads Data API v2 positions, and
reads the latest open or matched order (the settlement fallback
included). A cancelled order in the log has to come back with no fill.
It signs a one-dollar limit order and never calls post_order. NHL, the
CLOB, and Kalshi have to answer. ESPN HTTP 403 is a warning: that is
what the Mac's VPN sees.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

_root = Path(__file__).resolve().parents[1]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

import bot.books as books
import bot.route as route

# The Deposit Wallet funded in December 2026, and the signer that controls it.
EXPECTED_SIGNER = "0x918C09C9DD6Aea110D0A34BB8189F20297A38943"
EXPECTED_FUNDER = "0xaa77b24f7734d89f237edd7d23689aeb873617e2"
ACCOUNT_SECRETS = ("POLYMARKET_PRIVATE_KEY", "POLYMARKET_FUNDER")
RELAY_SECRETS = ("POLYMARKET_RELAY_URL", "POLYMARKET_RELAY_TOKEN")
SAMPLE_PRICE = 0.50
SAMPLE_SIZE = 2

# name, url, required. ESPN is warned, not failed, when the VPN returns 403.
REACH = (
    ("nhl", "https://api-web.nhle.com/v1/schedule/{day}", True),
    ("clob", "https://clob.polymarket.com/time", True),
    ("kalshi", "https://external-api.kalshi.com/trade-api/v2/exchange/status", True),
    ("espn", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard", False),
)


def missing(names, environ=None) -> list:
    found = environ if environ is not None else os.environ
    return [name for name in names if not (found.get(name) or "").strip()]


def same_address(left, right) -> bool:
    return str(left).strip().lower() == str(right).strip().lower()


def _say(name, value) -> None:
    print(f"{name} {value}", flush=True)


def exit_code(blocked: bool, failed: bool, absent: bool) -> int:
    """1 is a failed check. 2 is missing secrets. 3 is a clear account on a blocked path."""
    if failed:
        return 1
    if absent:
        return 2
    if blocked:
        return 3
    return 0


def check_client(loader=None):
    """SecureClient from polymarket-client, not model/polymarket.py."""
    load = loader or books._load_secure_client
    client = load()
    if getattr(client, "__name__", "") != "SecureClient":
        raise RuntimeError("polymarket-client was not loaded")
    module = sys.modules.get(getattr(client, "__module__", ""))
    file = str(getattr(module, "__file__", "") or "")
    if "model/polymarket.py" in file.replace("\\", "/"):
        raise RuntimeError("model/polymarket.py shadowed polymarket-client")
    return client


def _text(value) -> str:
    if value is None:
        return ""
    return str(value).strip().lower()


def _posted_status(entry) -> str:
    result = entry.get("result") if isinstance(entry, dict) else None
    if not isinstance(result, dict):
        return ""
    return _text(result.get("status"))


def _live_row(entry) -> bool:
    if not isinstance(entry, dict):
        return False
    return entry.get("kind") in (None, "", "live")


def _fill_order(entry) -> bool:
    """An open or matched live order. The proof reads this one for the fill."""
    if not _live_row(entry):
        return False
    if _text(entry.get("status")) in ("cancelled", "canceled"):
        return False
    return _text(entry.get("status")) == "open" or _posted_status(entry) == "matched"


def _cancelled_order(entry) -> bool:
    if not _live_row(entry):
        return False
    status = _text(entry.get("status"))
    posted = _posted_status(entry)
    return status in ("cancelled", "canceled") or posted in ("cancelled", "canceled")


def _newest_id(payload, want) -> str:
    best = ""
    best_at = ""
    for entry in payload.get("entries") or []:
        if not want(entry):
            continue
        order_id = books.order_id_of(entry)
        if not order_id:
            continue
        at = str(entry.get("at") or "")
        if not best or at >= best_at:
            best = order_id
            best_at = at
    return best


def latest_order_id(payload) -> str:
    """The newest open or matched order. The newest id when the log has neither."""
    if not isinstance(payload, dict):
        return ""
    chosen = _newest_id(payload, _fill_order)
    if chosen:
        return chosen
    return _newest_id(payload, lambda entry: isinstance(entry, dict))


def cancelled_order_id(payload) -> str:
    """The newest cancelled order. Empty when the log has none."""
    if not isinstance(payload, dict):
        return ""
    return _newest_id(payload, _cancelled_order)


def read_log():
    import bot.logbook as logbook

    try:
        return logbook.load()
    except Exception:
        return {"entries": []}


def _probe(url: str, opener):
    if opener is not None:
        result = opener(url)
        if isinstance(result, tuple):
            return result
        return result, ""
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "ice-paper"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, ""
    except urllib.error.HTTPError as error:
        return error.code, ""
    except Exception as error:
        return None, type(error).__name__


def reachability(opener=None, day=None) -> list:
    """PASS, WARN, or FAIL for each live host. ESPN is never a failure."""
    if day is None:
        day = datetime.now(timezone.utc).date().isoformat()
    rows = []
    for name, template, required in REACH:
        url = template.format(day=day)
        code, detail = _probe(url, opener)
        if code is not None and 200 <= int(code) < 300:
            line = f"PASS {code}"
            fail = False
        else:
            shown = code if code is not None else (detail or "down")
            if required:
                line = f"FAIL {shown}"
                fail = True
            else:
                line = f"WARN {shown}"
                fail = False
        rows.append({"name": name, "code": code, "line": line, "fail": fail, "url": url})
    return rows


def _sample_asset(client) -> str:
    page = client.list_markets(closed=False, page_size=15).first_page()
    for market in page.items:
        outcomes = getattr(market, "outcomes", None)
        yes = getattr(outcomes, "yes", None)
        if yes is None:
            continue
        asset = yes.token_id or yes.position_id
        if asset:
            return str(asset)
    raise RuntimeError("no open market")


def _refuse_post(*_args, **_kwargs):
    raise RuntimeError("proof refused to post an order")


def _redact(text: str, key: str) -> str:
    cleaned = books.public_error(RuntimeError(text)).removeprefix("RuntimeError: ")
    if key and key in cleaned:
        cleaned = cleaned.replace(key, "[redacted]")
    return cleaned


def _sign(client, path, key: str) -> bool:
    """Sign a one-dollar order. True when the signature is the deposit wallet's."""
    path.attach(client)
    _say("wallet_type", client.wallet_type)
    _say("signer_type", client._ctx.signer_type)
    _say("wallet_match", "true" if same_address(client.wallet, EXPECTED_FUNDER) else "false")
    if client.wallet_type != "DEPOSIT_WALLET" or not same_address(client.wallet, EXPECTED_FUNDER):
        return False
    balance = client.get_balance_allowance(asset_type="COLLATERAL")
    dollars = balance.balance / route.COLLATERAL_SCALE
    _say("balance_raw", balance.balance)
    _say("balance_usd", f"{dollars:.2f}")

    client.post_order = _refuse_post
    client.post_orders = _refuse_post
    client.place_limit_order = _refuse_post
    client.place_market_order = _refuse_post
    asset = _sample_asset(client)
    signed = client.create_limit_order(
        asset_id=asset,
        price=SAMPLE_PRICE,
        size=SAMPLE_SIZE,
        side="BUY",
        post_only=False,
    )
    collateral = signed.maker_amount / route.COLLATERAL_SCALE
    _say("signed", "true")
    _say("signature_type", signed.signature_type)
    _say("maker", signed.maker)
    _say("order_signer", signed.signer)
    _say("collateral_usd", f"{collateral:.4f}")
    _say("posted", "false")
    failed = False
    if signed.signature_type != 3:
        failed = True
    if not same_address(signed.maker, EXPECTED_FUNDER):
        failed = True
    if not same_address(signed.signer, EXPECTED_FUNDER):
        failed = True
    if abs(collateral - 1.0) > 0.02:
        failed = True
    return not failed


def _read_status(book, order_id: str, label: str):
    try:
        status = book.order_status(order_id)
    except Exception as error:
        _say(label, "FAIL " + books.public_error(error))
        return None
    if not isinstance(status, dict):
        _say(label, "FAIL no status")
        return None
    return status


def _unfilled(status) -> bool:
    try:
        size = float(status.get("size_matched") or 0)
    except (TypeError, ValueError):
        return False
    return size == 0.0


def _settlement(book, order_id: str, cancelled_id: str = "") -> bool:
    """Positions, one fill, and a cancelled order when the log has one.

    The cancelled read has to come back with no fill. False on 410 or a reject.
    """
    try:
        rows = book.positions()
    except Exception as error:
        _say("positions", "FAIL " + books.public_error(error))
        return False
    _say("positions", f"PASS {len(rows)}")
    ok = True
    primary = None
    if not order_id:
        _say("order_status", "SKIP no order")
    else:
        primary = _read_status(book, order_id, "order_status")
        if primary is None:
            ok = False
        else:
            _say("order_status", "PASS")
            _say("order_matched", primary.get("size_matched"))
    if not cancelled_id:
        return ok
    if cancelled_id == order_id:
        status = primary
        if status is None:
            return False
    else:
        status = _read_status(book, cancelled_id, "order_cancelled")
        if status is None:
            return False
    if not _unfilled(status):
        _say("order_cancelled", "FAIL size_matched " + str(status.get("size_matched")))
        return False
    _say("order_cancelled", "PASS")
    _say("order_cancelled_matched", status.get("size_matched"))
    return ok


def main(environ=None, opener=None, loader=None, book=None, log=None, signer=None) -> int:
    found = environ if environ is not None else os.environ
    failed = False
    try:
        client_cls = check_client(loader)
    except Exception as error:
        _say("client", "FAIL " + books.public_error(error))
        client_cls = None
        failed = True
    else:
        _say("client", "PASS")

    try:
        path = route.OrderRoute.from_env(found)
    except RuntimeError as error:
        _say("order_path", "misconfigured")
        _say("error", error)
        return 1
    _say("order_path", "relay" if path.relay_url else "direct")
    blocked = True
    try:
        payload = path.geoblock()
    except Exception as error:
        _say("geoblock_error", type(error).__name__)
        payload = None
    else:
        _say("geoblock", json.dumps(payload, sort_keys=True))
        blocked = payload.get("blocked") is not False
    if blocked:
        why = route.explain(payload) if isinstance(payload, dict) else "geoblock did not answer"
        _say("live_orders", f"refused {why}")
    else:
        _say("live_orders", "path is clear")

    for row in reachability(opener):
        _say(row["name"], row["line"])
        if row["fail"]:
            failed = True

    absent = missing(ACCOUNT_SECRETS, found)
    if absent:
        _say("missing_secrets", " ".join(absent))
        _say("relay_secrets", " ".join(RELAY_SECRETS))
        return exit_code(blocked, failed, True)
    if client_cls is None:
        return 1

    key = found["POLYMARKET_PRIVATE_KEY"].strip().strip('"')
    funder = found["POLYMARKET_FUNDER"].strip()
    if not same_address(funder, EXPECTED_FUNDER):
        _say("funder_match", "false")
        return 1
    _say("funder_match", "true")
    _say("funder", EXPECTED_FUNDER)

    from eth_account import Account

    try:
        signer_address = Account.from_key(key).address
    except Exception:
        _say("signer_match", "false")
        _say("error", "private key did not derive an address")
        return 1
    _say("signer", signer_address)
    _say("signer_match", "true" if same_address(signer_address, EXPECTED_SIGNER) else "false")
    if not same_address(signer_address, EXPECTED_SIGNER):
        return 1

    venue = book if book is not None else books.PolymarketBook()
    saved = log if log is not None else read_log()
    if not _settlement(venue, latest_order_id(saved), cancelled_order_id(saved)):
        failed = True

    sign = signer if signer is not None else _sign
    client = client_cls.create(private_key=key, wallet=funder)
    try:
        signed_ok = sign(client, path, key)
    except Exception as error:
        text = f"{type(error).__name__}: {error}"
        text = _redact(text, key)
        _say("error", text)
        return 1
    finally:
        client.close()
    if not signed_ok:
        failed = True
    return exit_code(blocked, failed, False)


if __name__ == "__main__":
    raise SystemExit(main())
