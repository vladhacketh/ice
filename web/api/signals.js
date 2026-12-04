// Subscriber page. Reads paper/alerts.json on ice-paper when the page is opened.
// The table counts edges with bet true. Losses stay in.

const LOG_URL =
  "https://api.github.com/repos/vladhacketh/ice/contents/paper/alerts.json?ref=ice-paper";

const STRATEGIES = [
  [
    "goal alert",
    "Thirty seconds after a regulation goal, take the first ask that is far enough under the model. One fill per game.",
  ],
  [
    "puck-line fade",
    "Bet against the -1.5 at the price from a day before puck drop. The side does not come from a model.",
  ],
  [
    "resting bid",
    "After a goal, bid the model minus 8 cents for a minute, when the last trade was already that far under.",
  ],
  [
    "price jump",
    "When the price jumps 10 cents and no goal is nearby, take the first ask that is 8 cents under the model.",
  ],
  [
    "period winner",
    "After a goal, bid the period-winner price minus 8 cents. It is graded on that period, not the game.",
  ],
  [
    "period total",
    "After a goal, bid over or under 1.5 goals in that period. It is not a bet once the period already has two goals.",
  ],
  [
    "kalshi moneyline",
    "After a goal, rest a Kalshi moneyline bid at the live model minus 8 cents. It wins if that side wins the game.",
  ],
  [
    "puck line",
    "After a goal, rest a bid on the -1.5. It wins when the chosen team wins by two or more.",
  ],
];

const KNOWN = new Map(STRATEGIES);

function num(value) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function stamp(row) {
  return row.action_at || row.event_at || row.fill_at || row.detect_at || "";
}

function outcome(row) {
  if (row.won === true) return "win";
  if (row.won === false) return "loss";
  if (row.status === "settled" && num(row.profit) !== null) {
    return row.profit > 0 ? "win" : "loss";
  }
  return "open";
}

function average(values) {
  if (!values.length) return null;
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

function statsFor(bets) {
  const settled = bets.filter((row) => outcome(row) !== "open" && num(row.profit) !== null);
  return {
    bets: bets.length,
    wins: bets.filter((row) => outcome(row) === "win").length,
    losses: bets.filter((row) => outcome(row) === "loss").length,
    roi: average(settled.map((row) => row.profit)),
    clv: average(bets.map((row) => num(row.clv)).filter((value) => value !== null)),
  };
}

function summarize(edges) {
  const rows = Array.isArray(edges) ? edges : [];
  const names = STRATEGIES.map(([name]) => name);
  for (const row of rows) {
    const name = row && row.strategy ? String(row.strategy) : "unnamed";
    if (!names.includes(name)) names.push(name);
  }
  const table = names.map((name) => {
    const bets = rows.filter((row) => row && row.strategy === name && row.bet === true);
    return {
      name,
      sentence:
        KNOWN.get(name) ||
        "Paper signal from the log. The rules for this name are not written on this page yet.",
      ...statsFor(bets),
    };
  });
  const counted = rows.filter((row) => row && row.bet === true);
  const feed = rows.slice().sort((a, b) => {
    const left = stamp(a);
    const right = stamp(b);
    if (left !== right) return left < right ? 1 : -1;
    return String(b.id || "").localeCompare(String(a.id || ""));
  });
  return { table, total: statsFor(counted), feed };
}

function formatRoi(roi) {
  if (roi === null) return "—";
  const pct = roi * 100;
  const sign = pct > 0 ? "+" : "";
  return `${sign}${pct.toFixed(1)}%`;
}

function formatClv(clv) {
  if (clv === null) return "—";
  const cents = clv * 100;
  const sign = cents > 0 ? "+" : "";
  return `${sign}${cents.toFixed(1)}¢`;
}

function formatPrice(value) {
  const price = num(value);
  if (price === null) return "—";
  const cents = price * 100;
  const rounded = Math.abs(cents - Math.round(cents)) < 0.05 ? String(Math.round(cents)) : cents.toFixed(1);
  return `${rounded}¢`;
}

function whenLabel(row) {
  const value = stamp(row);
  const match = String(value).match(/^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/);
  if (!match) return row.date ? String(row.date) : "";
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${Number(match[3])} ${months[Number(match[2]) - 1]} ${match[4]}:${match[5]} UTC`;
}

function marketLabel(row) {
  const strategy = String(row.strategy || "");
  const period = row.period ? ` period ${row.period}` : "";
  if (strategy === "period winner") return `Period winner${period}`;
  if (strategy === "period total") return `Period total${period}`;
  if (strategy === "puck line" || strategy === "puck-line fade") return "Puck line -1.5";
  if (strategy === "kalshi moneyline") return "Kalshi moneyline";
  if (strategy === "goal alert" || strategy === "resting bid" || strategy === "price jump") return "Moneyline";
  return strategy || "—";
}

function sideLabel(row) {
  const parts = [];
  for (const value of [row.label, row.line_side, row.side]) {
    if (value === undefined || value === null || value === "") continue;
    const text = String(value);
    if (!parts.includes(text)) parts.push(text);
  }
  return parts.join(" ") || "—";
}

function resultLabel(row) {
  if (!row.filled) return row.reason ? `No fill, ${row.reason}` : "No fill";
  const kind = outcome(row);
  const word = kind === "win" ? "Win" : kind === "loss" ? "Loss" : "Open";
  let score = "";
  if (num(row.period_home) !== null && num(row.period_away) !== null) {
    score = ` ${row.period_home}–${row.period_away}`;
  } else if (num(row.home_goals) !== null && num(row.away_goals) !== null) {
    score = ` ${row.home_goals}–${row.away_goals}`;
  }
  return word + score;
}

function statusLine(log) {
  const edges = Array.isArray(log.edges) ? log.edges.length : 0;
  const runs = Array.isArray(log.runs) ? log.runs : [];
  const last = runs.length ? runs[runs.length - 1] : null;
  const goals = log.summary && num(log.summary.goals_seen);
  const bits = [`${edges} signal${edges === 1 ? "" : "s"} in edges`];
  if (goals !== null) bits.push(`${goals} goals seen`);
  if (last && last.at) bits.push(`last run ${last.at}`);
  return `Read paper/alerts.json on ice-paper. ${bits.join(". ")}.`;
}

function page(body) {
  return `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex">
  <title>ICE live signals</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body>
  <main>
    <p class="mark">ICE</p>
    <h1>Live signals</h1>
    <p class="note">The paper record, read when you open this page. Losses stay in.</p>
    ${body}
    <p class="fine">Paper only. Nothing on this page sends an order. Analysis, not a bet. 18+.</p>
  </main>
</body>
</html>
`;
}

function explanations(table) {
  const items = (table || STRATEGIES.map(([name, sentence]) => ({ name, sentence })))
    .map((row) => `<li><strong>${escapeHtml(row.name)}.</strong> ${escapeHtml(row.sentence)}</li>`)
    .join("");
  return `<h2>What each strategy is</h2><ul class="plain">${items}</ul>`;
}

function tableHtml(summary) {
  const body = summary.table
    .map((row) => {
      return `<tr>
        <td>${escapeHtml(row.name)}</td>
        <td class="num">${row.bets}</td>
        <td class="num">${row.wins}</td>
        <td class="num">${row.losses}</td>
        <td class="num">${formatRoi(row.roi)}</td>
        <td class="num">${formatClv(row.clv)}</td>
      </tr>`;
    })
    .join("");
  const total = summary.total;
  return `<div class="table-wrap"><table>
    <thead>
      <tr>
        <th>Strategy</th>
        <th class="num">Bets</th>
        <th class="num">Wins</th>
        <th class="num">Losses</th>
        <th class="num">ROI</th>
        <th class="num">Avg CLV</th>
      </tr>
    </thead>
    <tbody>
      ${body}
      <tr class="total">
        <td>All strategies</td>
        <td class="num">${total.bets}</td>
        <td class="num">${total.wins}</td>
        <td class="num">${total.losses}</td>
        <td class="num">${formatRoi(total.roi)}</td>
        <td class="num">${formatClv(total.clv)}</td>
      </tr>
    </tbody>
  </table></div>
  <p class="note">A row counts only when bet is true. ROI is the average result on a $1 stake, after the fee, for settled bets. Average CLV is the closing-line value on bets that have one.</p>`;
}

function feedHtml(summary) {
  if (!summary.feed.length) {
    return `<h2>Signals</h2><p class="note">No signals yet.</p>`;
  }
  const items = summary.feed
    .map((row) => {
      const result = resultLabel(row);
      const resultClass = result.startsWith("Win") ? "win" : result.startsWith("Loss") ? "loss" : "";
      const game = `${row.away || "?"} at ${row.home || "?"}`;
      const when = whenLabel(row);
      return `<li>
        <p class="game">${escapeHtml(row.strategy || "Signal")}</p>
        <p class="meta">${escapeHtml(game)}${when ? ` · ${escapeHtml(when)}` : ""}</p>
        <p class="detail">Market ${escapeHtml(marketLabel(row))} · Side ${escapeHtml(sideLabel(row))} · Bid ${escapeHtml(formatPrice(num(row.our_price) !== null ? row.our_price : row.price))} · ${row.filled ? "Filled" : "Not filled"} · <span class="${resultClass}">${escapeHtml(result)}</span></p>
      </li>`;
    })
    .join("");
  return `<h2>Signals</h2>
    <p class="note">Newest first. A signal that did not fill is listed here and is not in the table.</p>
    <ul class="feed">${items}</ul>`;
}

function buildPage(model) {
  if (!model.ok) {
    return page(`<p class="banner">${escapeHtml(model.message)}</p>${explanations()}`);
  }
  const summary = summarize(model.log.edges);
  const open = summary.total.bets - summary.total.wins - summary.total.losses;
  const openNote =
    open > 0
      ? `<p class="note">${open} ${open === 1 ? "bet is" : "bets are"} still open, so ${open === 1 ? "it is" : "they are"} not in the ROI yet.</p>`
      : "";
  return page(
    `<p class="status">${escapeHtml(statusLine(model.log))}</p>${tableHtml(summary)}${openNote}${feedHtml(summary)}${explanations(summary.table)}`,
  );
}

function failureMessage(status, hasToken) {
  if (status === 401 || status === 403) return "The GitHub token was rejected. Check ICE_GITHUB_TOKEN.";
  if (status === 404 && hasToken) return "paper/alerts.json is not on the ice-paper branch yet.";
  if (status === 404) {
    return "The paper log is private or not there yet. Set ICE_GITHUB_TOKEN so this page can read the repository.";
  }
  if (status) return `The paper log did not load (HTTP ${status}).`;
  return "The paper log did not load.";
}

async function loadLog(options = {}) {
  const env = options.env || process.env;
  const fetchImpl = options.fetch || fetch;
  const token = env.ICE_GITHUB_TOKEN || "";
  const headers = {
    Accept: "application/vnd.github.raw",
    "User-Agent": "ice-signals",
  };
  if (token) headers.Authorization = `Bearer ${token}`;
  let response;
  try {
    response = await fetchImpl(LOG_URL, { headers, cache: "no-store" });
  } catch (error) {
    return { ok: false, message: failureMessage(0, Boolean(token)) };
  }
  if (!response.ok) return { ok: false, message: failureMessage(response.status, Boolean(token)) };
  let text;
  try {
    text = await response.text();
  } catch (error) {
    return { ok: false, message: failureMessage(0, Boolean(token)) };
  }
  let parsed;
  try {
    parsed = JSON.parse(text);
  } catch (error) {
    return { ok: false, message: "The paper log was not valid JSON." };
  }
  if (parsed && parsed.encoding === "base64" && typeof parsed.content === "string" && !Array.isArray(parsed.edges)) {
    try {
      parsed = JSON.parse(Buffer.from(parsed.content, "base64").toString("utf8"));
    } catch (error) {
      return { ok: false, message: "The paper log was not valid JSON." };
    }
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return { ok: false, message: "The paper log was not valid JSON." };
  }
  return { ok: true, log: parsed };
}

async function handler(req, res) {
  const loaded = await loadLog();
  const html = buildPage(loaded);
  res.statusCode = 200;
  res.setHeader("Content-Type", "text/html; charset=utf-8");
  res.setHeader("Cache-Control", "no-store");
  res.setHeader("Vercel-CDN-Cache-Control", "no-store");
  res.setHeader("X-Robots-Tag", "noindex");
  res.end(html);
}

handler.summarize = summarize;
handler.buildPage = buildPage;
handler.loadLog = loadLog;
handler.failureMessage = failureMessage;
module.exports = handler;
