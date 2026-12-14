"""Turn one paper bet into the order we would send.

The price is the paper price, rounded down to the next cent. A maker
posts that bid. A taker will pay up to that ask and no more.
"""

import math
import sys
import uuid
from pathlib import Path

_ice_root = Path(__file__).resolve().parents[1]
if str(_ice_root) not in sys.path:
    sys.path.insert(0, str(_ice_root))
import icepath  # noqa: F401

# These rules rest a bid. Every other paper rule takes the ask.
MAKERS = {
    "resting bid",
    "resting bid 6c",
    "period winner",
    "period total",
    "kalshi moneyline",
    "puck line",
    "Period 1 total at the start",
    "Third-period winner after a goal",
    "Period winner after a goal in periods 1-2",
    "Period winner after a goal P1-2 at detection",
    "fast goal",
    "fast goal at confirm",
}


def paper_key(row: dict) -> str:
    if row.get("id"):
        return str(row["id"])
    parts = [
        row.get("strategy") or "",
        str(row.get("game_id") or ""),
        str(row.get("action") if row.get("action") is not None else row.get("action_at") or ""),
        str(row.get("ticker") or ""),
        str(row.get("side") or ""),
        str(row.get("market") or ""),
    ]
    return "|".join(parts)


def style_of(row: dict) -> str:
    if row.get("fill_model") == "bid" or row.get("strategy") in MAKERS:
        return "maker"
    return "taker"


def _number(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def paper_price(row: dict, style: str):
    """The most we may pay. Makers use the bid. Takers use the ask."""
    our = _number(row.get("our_price"))
    paid = _number(row.get("price"))
    if style == "maker":
        return our if our is not None else paid
    if our is not None:
        return our
    return paid


def pay_at(ceiling: float):
    """Round down to a cent. None when that cent would be above the paper price."""
    cents = math.floor(float(ceiling) * 100 + 1e-9)
    if cents < 1 or cents > 99:
        return None
    price = cents / 100.0
    if price > float(ceiling) + 1e-9:
        return None
    return price


def _game(log: dict, row: dict) -> dict:
    games = log.get("games") or {}
    key = str(row.get("game_id"))
    info = games.get(key) or games.get(row.get("game_id")) or {}
    return info if isinstance(info, dict) else {}


def contract(log: dict, row: dict):
    """('kalshi', ticker, 'yes'|'no') or ('polymarket', token, 'buy')."""
    side = (row.get("side") or "").lower()
    ticker = row.get("ticker")
    strategy = row.get("strategy") or ""
    if ticker and side in ("yes", "no"):
        return ("kalshi", str(ticker), side)
    if strategy == "kalshi moneyline" and side in ("home", "away"):
        import kalshi

        team = row.get("home") if side == "home" else row.get("away")
        date = row.get("date") or ""
        if not (date and row.get("away") and row.get("home") and team):
            return None
        return ("kalshi", kalshi.ticker(date, row["away"], row["home"], team), "yes")
    if strategy == "puck line" and side in ("yes", "no"):
        markets = (log.get("line_markets") or {}).get(str(row.get("game_id"))) or {}
        token = markets.get("yes_token") if side == "yes" else markets.get("no_token")
        if not token:
            return None
        return ("polymarket", str(token), "buy")
    if side in ("home", "away"):
        info = _game(log, row)
        token = info.get("token") if side == "home" else info.get("away_token")
        if token:
            return ("polymarket", str(token), "buy")
    token = row.get("token")
    if token and (row.get("venue") or "").lower() == "polymarket":
        return ("polymarket", str(token), "buy")
    return None


def _client_id(key: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "ice:" + key))


def order_body(intent: dict) -> dict:
    """The exact limit order, with no account secrets in it."""
    if intent["venue"] == "polymarket":
        return {
            "token_id": intent["market_id"],
            "price": intent["limit_price"],
            "size": float(intent["size"]),
            "side": "BUY",
            "order_type": "GTC",
            "post_only": intent["style"] == "maker",
        }
    pays = float(intent["limit_price"])
    if intent["side"] == "yes":
        book_side = "bid"
        yes_price = pays
    else:
        # Buying no is selling yes. A lower yes price would pay more for no.
        book_side = "ask"
        yes_price = round(1.0 - pays, 2)
        if round(1.0 - yes_price, 2) > pays + 1e-9:
            yes_price = round(yes_price + 0.01, 2)
    return {
        "ticker": intent["market_id"],
        "client_order_id": _client_id(intent["paper_id"]),
        "side": book_side,
        "count": f"{int(intent['size']):.2f}",
        "price": f"{yes_price:.4f}",
        "time_in_force": "good_till_canceled",
        "self_trade_prevention_type": "taker_at_cross",
        "post_only": intent["style"] == "maker",
    }


def build(log: dict, row: dict, stake: float) -> dict:
    """The order intent. Raises ValueError with a short reason when it cannot."""
    style = style_of(row)
    ceiling = paper_price(row, style)
    if ceiling is None:
        raise ValueError("no paper price")
    limit = pay_at(ceiling)
    if limit is None:
        raise ValueError("price is outside 1 to 99 cents")
    if limit > ceiling + 1e-9:
        raise ValueError("price is worse than the paper bet")
    found = contract(log, row)
    if found is None:
        raise ValueError("no market id")
    venue, market_id, side = found
    count = math.floor(float(stake) / limit + 1e-9)
    if count < 1:
        raise ValueError("stake does not buy one contract")
    away = row.get("away") or ""
    home = row.get("home") or ""
    intent = {
        "strategy": row.get("strategy") or "",
        "venue": venue,
        "market_id": market_id,
        "side": side,
        "paper_side": row.get("side"),
        "limit_price": limit,
        "paper_price": float(ceiling),
        "size": count,
        "stake": float(stake),
        "cost": round(count * limit, 2),
        "game": f"{away}@{home}" if away or home else "",
        "game_id": row.get("game_id"),
        "market": row.get("market") or "",
        "paper_id": paper_key(row),
        "style": style,
    }
    intent["order"] = order_body(intent)
    paid = order_pays(intent)
    if paid > float(ceiling) + 1e-9:
        raise ValueError("price is worse than the paper bet")
    intent["limit_price"] = paid
    return intent


def order_pays(intent: dict) -> float:
    """What this order will pay per contract."""
    order = intent["order"]
    if intent["venue"] == "polymarket":
        return float(order["price"])
    yes = float(order["price"])
    if order.get("side") == "bid":
        return yes
    return round(1.0 - yes, 2)

