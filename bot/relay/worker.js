// Forwards the geoblock check and already-signed CLOB calls.
// The private key never comes here.
// On 16 Dec 2026 this worker was placed in Spain, Ireland, Sweden, and
// Switzerland. Polymarket still reported blocked:true and a US address
// (2a06:98c0:3600::103) from Madrid, London, Stockholm, and Zurich.
// Do not point live orders here until a geoblock check returns blocked:false.

const CLOB = "https://clob.polymarket.com";
const GEOBLOCK = "https://polymarket.com/api/geoblock";
const ESPN = "https://site.api.espn.com";
const ESPN_AGENT = "Mozilla/5.0 (compatible; ICE/0.1; +https://github.com/vladhacketh/ice)";

async function tokenMatches(provided, expected) {
  const encoder = new TextEncoder();
  const [providedHash, expectedHash] = await Promise.all([
    crypto.subtle.digest("SHA-256", encoder.encode(provided)),
    crypto.subtle.digest("SHA-256", encoder.encode(expected)),
  ]);
  return crypto.subtle.timingSafeEqual(providedHash, expectedHash);
}

function forwardHeader(name) {
  const lower = name.toLowerCase();
  return (
    lower.startsWith("poly_") ||
    lower === "content-type" ||
    lower === "accept" ||
    lower === "user-agent"
  );
}

export default {
  async fetch(request, env) {
    const expected = env.RELAY_TOKEN || "";
    if (!expected) {
      return new Response("relay token is not set", { status: 503 });
    }
    const provided = request.headers.get("x-ice-relay") || "";
    if (!(await tokenMatches(provided, expected))) {
      return new Response("unauthorized", { status: 401 });
    }

    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/geoblock") {
      const upstream = await fetch(GEOBLOCK, {
        headers: { Accept: "application/json", "User-Agent": "ice-paper" },
      });
      return new Response(upstream.body, {
        status: upstream.status,
        headers: { "content-type": "application/json; charset=utf-8" },
      });
    }

    if (request.method === "GET" && (url.pathname === "/espn" || url.pathname.startsWith("/espn/"))) {
      const suffix = url.pathname.slice("/espn".length) || "/";
      const upstream = await fetch(ESPN + suffix + url.search, {
        headers: { Accept: "application/json", "User-Agent": ESPN_AGENT },
      });
      const type = upstream.headers.get("content-type");
      const out = new Headers();
      if (type) {
        out.set("content-type", type);
      }
      return new Response(upstream.body, { status: upstream.status, headers: out });
    }

    if (url.pathname === "/clob" || url.pathname.startsWith("/clob/")) {
      const suffix = url.pathname.slice("/clob".length) || "/";
      const headers = new Headers();
      for (const [name, value] of request.headers) {
        if (forwardHeader(name)) {
          headers.set(name, value);
        }
      }
      const init = { method: request.method, headers };
      if (request.method !== "GET" && request.method !== "HEAD") {
        init.body = request.body;
      }
      const upstream = await fetch(CLOB + suffix + url.search, init);
      const type = upstream.headers.get("content-type");
      const out = new Headers();
      if (type) {
        out.set("content-type", type);
      }
      return new Response(upstream.body, { status: upstream.status, headers: out });
    }

    return new Response("not found", { status: 404 });
  },
};
