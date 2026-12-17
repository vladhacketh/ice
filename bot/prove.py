"""Prove the Polymarket account is reachable. Do not post an order.

Prints the geoblock result from the order path, checks the signer and the
deposit wallet, reads the collateral balance, and signs a one-dollar limit
order. It never calls post_order.

The same run checks that model/polymarket.py did not shadow the client,
reads Data API v2 positions and one live order, and names which of the
NHL, CLOB, Kalshi, and ESPN hosts answered. ESPN HTTP 403 is a warning.
The Mac's VPN gets that. A GitHub runner should not.
"""

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

_root = Path(__file__).resolve().parents[1]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))

import bot.books as books
import bot.route as route

# Public reads. None of these place an order.
HOSTS = (
    ("nhl", "https://api-web.nhle.com/v1/schedule/now"),
    ("clob", "https://clob.polymarket.com/time"),
    ("kalshi", "https://external-api.kalshi.com/trade-api/v2/exchange/status"),
    ("espn", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard"),
)

# The Deposit Wallet funded in December 2026, and the signer that controls it.
EXPECTED_SIGNER = "0x918C09C9DD6Aea110D0A34BB8189F20297A38943"
EXPECTED_FUNDER = "0xaa77b24f7734d89f237edd7d23689aeb873617e2"
ACCOUNT_SECRETS = ("POLYMARKET_PRIVATE_KEY", "POLYMARKET_FUNDER")
RELAY_SECRETS = ("POLYMARKET_RELAY_URL", "POLYMARKET_RELAY_TOKEN")
SAMPLE_PRICE = 0.50
SAMPLE_SIZE = 2


def missing(names, environ=None) -> list:
    found = environ if environ is not None else os.environ
    return [name for name in names if not (found.get(name) or "").strip()]


def same_address(left, right) -> bool:
    return str(left).strip().lower() == str(right).strip().lower()


def _say(name, value) -> None:
    print(f"{name} {value}", flush=True)


def check_client_import() -> tuple:
    """The installed SecureClient, after icepath has loaded the model file.

    A plain `import polymarket` would get model/polymarket.py. The loader
    is the path the bot uses, so this is the check that import has to pass.
    """
    import icepath  # noqa: F401

    saved = books._SECURE_CLIENT
    books._SECURE_CLIENT = None
    try:
        client = books._load_secure_client()
    except Exception as error:
        books._SECURE_CLIENT = saved
        return False, books.public_failure(error)
    module = sys.modules.get(getattr(client, "__module__", "") or "")
    file = str(getattr(module, "__file__", "") or "").replace("\\", "/")
    if "model/polymarket.py" in file or getattr(client, "__name__", "") != "SecureClient":
        books._SECURE_CLIENT = saved
        return False, "model shadow"
    return True, "PASS"


def _status_of(url: str) -> int:
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "ice-paper"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            response.read(32)
            return int(response.status)
    except urllib.error.HTTPError as error:
        return int(error.code)


def probe_hosts(fetch=None) -> list:
    """(name, PASS | WARN HTTP 403 | FAIL ...) for each live dependency."""
    fetch = fetch or _status_of
    rows = []
    for name, url in HOSTS:
        try:
            code = int(fetch(url))
        except Exception as error:
            rows.append((name, "FAIL " + books.public_failure(error)))
            continue
        if code == 200:
            rows.append((name, "PASS"))
        elif name == "espn" and code == 403:
            rows.append((name, "WARN HTTP 403"))
        else:
            rows.append((name, f"FAIL HTTP {code}"))
    return rows


def _report_hosts() -> bool:
    """Print each host. True when one of them failed. ESPN 403 is not a failure."""
    failed = False
    for name, status in probe_hosts():
        _say(name, status)
        if str(status).startswith("FAIL"):
            failed = True
    return failed


def _check_data() -> bool:
    """Positions, then one order. A 410 or a rejected order that does not recover fails."""
    book = books.PolymarketBook()
    try:
        rows = book.positions()
    except Exception as error:
        _say("positions", "FAIL " + books.public_failure(error))
        return False
    _say("positions", f"PASS {len(rows)}")
    order_id = books.latest_order_id()
    if not order_id:
        _say("order_status", "SKIP no order in the log")
        return True
    try:
        match = book.order_status(order_id)
    except Exception as error:
        _say("order_status", "FAIL " + books.public_failure(error))
        return False
    _say("order_status", "PASS")
    _say("size_matched", match.get("size_matched"))
    if match.get("fee") is not None:
        _say("fee", match.get("fee"))
    if match.get("total_cost") is not None:
        _say("total_cost", match.get("total_cost"))
    return True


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


def main(environ=None) -> int:
    ok, detail = check_client_import()
    _say("client_import", "PASS" if ok else detail)
    host_failed = _report_hosts()
    if not ok:
        return 1
    found = environ if environ is not None else os.environ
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

    absent = missing(ACCOUNT_SECRETS, found)
    if absent:
        _say("missing_secrets", " ".join(absent))
        _say("relay_secrets", " ".join(RELAY_SECRETS))
        return 2

    key = found["POLYMARKET_PRIVATE_KEY"].strip().strip('"')
    funder = found["POLYMARKET_FUNDER"].strip()
    if not same_address(funder, EXPECTED_FUNDER):
        _say("funder_match", "false")
        return 1
    _say("funder_match", "true")
    _say("funder", EXPECTED_FUNDER)

    from eth_account import Account

    try:
        signer = Account.from_key(key).address
    except Exception:
        _say("signer_match", "false")
        _say("error", "private key did not derive an address")
        return 1
    _say("signer", signer)
    _say("signer_match", "true" if same_address(signer, EXPECTED_SIGNER) else "false")
    if not same_address(signer, EXPECTED_SIGNER):
        return 1

    SecureClient = books._load_secure_client()

    client = SecureClient.create(private_key=key, wallet=funder)
    failed = False
    try:
        path.attach(client)
        _say("wallet_type", client.wallet_type)
        _say("signer_type", client._ctx.signer_type)
        _say("wallet_match", "true" if same_address(client.wallet, EXPECTED_FUNDER) else "false")
        if client.wallet_type != "DEPOSIT_WALLET" or not same_address(client.wallet, EXPECTED_FUNDER):
            return 1
        balance = client.get_balance_allowance(asset_type="COLLATERAL")
        dollars = balance.balance / route.COLLATERAL_SCALE
        _say("balance_raw", balance.balance)
        _say("balance_usd", f"{dollars:.2f}")
        if not _check_data():
            failed = True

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
        if signed.signature_type != 3:
            failed = True
        if not same_address(signed.maker, EXPECTED_FUNDER):
            failed = True
        if not same_address(signed.signer, EXPECTED_FUNDER):
            failed = True
        if abs(collateral - 1.0) > 0.02:
            failed = True
    except Exception as error:
        text = f"{type(error).__name__}: {error}"
        if key and key in text:
            text = text.replace(key, "[redacted]")
        _say("error", text)
        return 1
    finally:
        client.close()
    if failed or host_failed:
        return 1
    if blocked:
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
