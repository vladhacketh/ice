"""The path a Polymarket order actually leaves from.

GitHub Actions runners are in the United States, and Polymarket rejects
orders from there. When both relay settings are set, the geoblock check
and the order post leave through that relay. A free Cloudflare Worker
does not clear the check: its egress address is still seen as US. Leave
the settings unset until a relay's own geoblock check is clear. With
neither set, both calls leave from this machine.
"""

import json
import os
import urllib.error
import urllib.request

GEOBLOCK_URL = "https://polymarket.com/api/geoblock"
COLLATERAL_SCALE = 1_000_000


class Geoblocked(RuntimeError):
    """The order path is not allowed to trade. The message says why."""


class OrderRejected(RuntimeError):
    """The venue refused the order. The message is the venue's code."""


def explain(payload: dict) -> str:
    """Country, region, and IP from a geoblock response."""
    country = payload.get("country") or "?"
    region = payload.get("region") or "?"
    ip = payload.get("ip") or "?"
    return f"geoblock {country}-{region} {ip}"


class OrderRoute:
    """Geoblock and, when a relay is configured, the authenticated CLOB calls."""

    def __init__(self, relay_url: str = "", relay_token: str = "", opener=None):
        self.relay_url = (relay_url or "").rstrip("/")
        self.relay_token = relay_token or ""
        self._opener = opener

    @classmethod
    def from_env(cls, environ=None):
        found = environ if environ is not None else os.environ
        url = (found.get("POLYMARKET_RELAY_URL") or "").strip()
        token = (found.get("POLYMARKET_RELAY_TOKEN") or "").strip()
        if bool(url) != bool(token):
            raise RuntimeError("relay url and token are both required")
        return cls(relay_url=url, relay_token=token)

    def geoblock_url(self) -> str:
        if self.relay_url:
            return self.relay_url + "/geoblock"
        return GEOBLOCK_URL

    def geoblock(self) -> dict:
        """The geoblock response from this same path. Raises when it cannot be read."""
        headers = {"Accept": "application/json", "User-Agent": "ice-paper"}
        if self.relay_url:
            headers["X-Ice-Relay"] = self.relay_token
        request = urllib.request.Request(self.geoblock_url(), headers=headers)
        opener = self._opener or urllib.request.urlopen
        try:
            with opener(request, timeout=20) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"geoblock HTTP {error.code}") from None
        except urllib.error.URLError:
            raise RuntimeError("geoblock did not answer") from None
        except (OSError, ValueError, TimeoutError):
            raise RuntimeError("geoblock did not answer") from None
        if not isinstance(payload, dict):
            raise RuntimeError("geoblock did not answer")
        return payload

    def require_clear(self) -> dict:
        """The geoblock body when trading is allowed. Geoblocked otherwise."""
        try:
            payload = self.geoblock()
        except Geoblocked:
            raise
        except Exception:
            raise Geoblocked("geoblock did not answer") from None
        if not isinstance(payload.get("blocked"), bool):
            raise Geoblocked("geoblock did not answer")
        if payload["blocked"]:
            raise Geoblocked(explain(payload))
        return payload

    def attach(self, client) -> None:
        """Send this client's authenticated CLOB calls through the relay.

        Signing stays local. The request path the client signs is unchanged.
        The relay forwards that path to the CLOB.
        """
        if not self.relay_url:
            return
        import httpx

        secure = client._ctx.secure_clob
        previous = secure._client
        secure._client = httpx.Client(
            base_url=self.relay_url + "/clob",
            timeout=previous.timeout,
            headers={"x-ice-relay": self.relay_token},
        )
        secure._owns_client = True
        previous.close()
