const assert = require("node:assert/strict");
const test = require("node:test");
const signals = require("../web/api/signals.js");

const rows = [
  {
    id: "a",
    strategy: "resting bid",
    bet: true,
    filled: true,
    won: true,
    profit: 0.5,
    clv: 0.02,
    our_price: 0.4,
    side: "home",
    away: "TBL",
    home: "MTL",
    action_at: "2026-12-03T01:00:00Z",
    status: "settled",
    home_goals: 3,
    away_goals: 2,
  },
  {
    id: "b",
    strategy: "resting bid",
    bet: true,
    filled: true,
    won: false,
    profit: -1,
    clv: -0.01,
    our_price: 0.42,
    side: "away",
    away: "BOS",
    home: "NYR",
    action_at: "2026-12-03T02:00:00Z",
    status: "settled",
    home_goals: 1,
    away_goals: 4,
  },
  {
    id: "c",
    strategy: "resting bid",
    bet: false,
    filled: false,
    reason: "no trade",
    away: "EDM",
    home: "VAN",
    action_at: "2026-12-03T03:00:00Z",
  },
  {
    id: "d",
    strategy: "price jump",
    bet: true,
    filled: true,
    won: null,
    profit: null,
    status: "open",
    our_price: 0.55,
    side: "home",
    away: "CGY",
    home: "SEA",
    action_at: "2026-12-03T04:00:00Z",
  },
  {
    id: "e",
    strategy: "period total",
    bet: true,
    filled: true,
    won: false,
    profit: -1,
    clv: null,
    our_price: 0.37,
    side: "yes",
    label: "over",
    period: 2,
    away: "<script>",
    home: "OTT",
    action_at: "2026-12-03T00:30:00Z",
    status: "settled",
  },
];

test("only bet rows count, and losses stay in the record", () => {
  const summary = signals.summarize(rows);
  const resting = summary.table.find((row) => row.name === "resting bid");
  assert.equal(resting.bets, 2);
  assert.equal(resting.wins, 1);
  assert.equal(resting.losses, 1);
  assert.equal(resting.roi, -0.25);
  assert.ok(Math.abs(resting.clv - 0.005) < 1e-12);

  const jump = summary.table.find((row) => row.name === "price jump");
  assert.equal(jump.bets, 1);
  assert.equal(jump.wins, 0);
  assert.equal(jump.losses, 0);
  assert.equal(jump.roi, null);
  assert.equal(jump.clv, null);

  assert.equal(summary.total.bets, 4);
  assert.equal(summary.total.wins, 1);
  assert.equal(summary.total.losses, 2);
  assert.equal(summary.total.roi, (0.5 - 1 - 1) / 3);
  assert.ok(Math.abs(summary.total.clv - 0.005) < 1e-12);
  assert.deepEqual(
    summary.feed.map((row) => row.id),
    ["d", "c", "b", "a", "e"],
  );
});

test("the page shows the loss and escapes the game name", () => {
  const html = signals.buildPage({
    ok: true,
    log: { edges: rows, runs: [{ at: "2026-12-03T05:00:00Z" }], summary: { goals_seen: 7 } },
  });
  assert.match(html, /Loss 1–4/);
  assert.match(html, /Not filled/);
  assert.match(html, /No fill, no trade/);
  assert.match(html, /over yes/);
  assert.match(html, /Period total period 2/);
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /&lt;script&gt;/);
  assert.match(html, /7 goals seen/);
  assert.match(html, /All strategies/);
  assert.match(html, /-50\.0%/);
});

test("a log with no edges key is an empty record", () => {
  const html = signals.buildPage({
    ok: true,
    log: { summary: { goals_seen: 20 }, runs: [{ at: "2026-12-03T08:10:36Z" }] },
  });
  assert.match(html, /0 signals in edges/);
  assert.match(html, /20 goals seen/);
  assert.match(html, /last run 2026-12-03T08:10:36Z/);
  assert.match(html, /No signals yet/);
});

test("an empty log is an empty record, not an error", () => {
  const html = signals.buildPage({
    ok: true,
    log: { edges: [], runs: [], summary: { goals_seen: 0 } },
  });
  assert.match(html, /No signals yet/);
  assert.match(html, /0 signals in edges/);
  assert.match(html, />goal alert</);
  assert.match(html, />0</);
});

test("a failed read does not pretend the record is zero", () => {
  const html = signals.buildPage({ ok: false, message: "The paper log did not load." });
  assert.match(html, /The paper log did not load/);
  assert.doesNotMatch(html, /All strategies/);
  assert.match(html, /resting bid/);
});

test("a missing token and a missing file get different messages", () => {
  assert.match(signals.failureMessage(404, false), /ICE_GITHUB_TOKEN/);
  assert.match(signals.failureMessage(404, true), /not on the ice-paper branch/);
  assert.match(signals.failureMessage(401, true), /rejected/);
});

test("loadLog reads the edges list from the response", async () => {
  const body = JSON.stringify({ edges: [{ strategy: "puck line", bet: true, filled: true, won: true, profit: 1, status: "settled" }] });
  const loaded = await signals.loadLog({
    env: { ICE_GITHUB_TOKEN: "test-token" },
    fetch: async (url, options) => {
      assert.match(url, /ice-paper/);
      assert.match(url, /paper\/alerts\.json/);
      assert.equal(options.headers.Authorization, "Bearer test-token");
      assert.equal(options.cache, "no-store");
      return { ok: true, status: 200, text: async () => body };
    },
  });
  assert.equal(loaded.ok, true);
  assert.equal(signals.summarize(loaded.log.edges).total.wins, 1);
});
