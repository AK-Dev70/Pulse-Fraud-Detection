const $ = (s) => document.querySelector(s);
const offline = window.PREVIEW;
let items = [],
  settings,
  metrics,
  tab = "monitor",
  chosen = null,
  playing = false,
  waiting = false,
  scope = "all",
  filter = "",
  offset = 0,
  threshold,
  trend = "test",
  toast,
  driftData;
const fmt = (n) => Number(n).toLocaleString("en-US");
const pct = (n, k = 1) => (100 * n).toFixed(k) + "%";
const money = (n) =>
  Number(n).toLocaleString("en-US", { style: "currency", currency: "EUR" });
const safe = (x) =>
  String(x).replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const icons = {
  monitor: "M2 12h5l3-8 4 16 3-8h5",
  queue: "M4 5h16v14H4zM4 13h5l1 2h4l1-2h5",
  lab: "M4 20V9m8 11V4m8 16v-7",
  drift: "M3 19h18M4 15l6-6 4 4 6-9",
  play: "M6 4v16l13-8z",
  pause: "M7 4v16M17 4v16",
  add: "M12 4v16M4 12h16",
  down: "M12 2v14m-5-5 5 5 5-5M3 16v5h18v-5",
  close: "M5 5l14 14M5 19 19 5",
  arrow: "M5 12h14m-6-6 6 6-6 6",
};
const icon = (k) =>
  `<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${icons[k]}"/></svg>`;
const btn = (a, label, c = "", disabled = false) =>
  `<button data-act="${a}" class="${c}" ${disabled ? "disabled" : ""}>${label}</button>`;
function say(msg) {
  clearTimeout(toast);
  $("#toast").textContent = msg;
  toast = setTimeout(() => ($("#toast").textContent = ""), 4200);
}
async function api(path, body, method) {
  const r = await fetch("/api/" + path, {
    method: method || (body ? "POST" : "GET"),
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await r.json();
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Invalid transaction. Check all 28 numeric components.",
    );
  return data;
}
const names = {
  monitor: "Monitor",
  queue: "Review queue",
  lab: "Model lab",
  drift: "Data drift",
};
const heading = (title, sub, tools = "") =>
  `<div class="heading"><div><h1>${title}</h1><p>${sub}</p></div><div class="actions">${tools}</div></div>`;
const stat = (label, value, note, color = "") =>
  `<div class="stat box"><small>${label}</small><b class="${color}">${value}</b><span>${note}</span></div>`;
function status() {
  $("#status").innerHTML =
    `<i></i>${offline ? "Offline preview" : settings.family + " · Local"}`;
  $("#tabs").innerHTML = Object.entries(names)
    .map(([k, v]) =>
      btn(
        k,
        icon(k) +
          v +
          (k === "queue"
            ? `<b>${items.filter((e) => e.state === "pending").length}</b>`
            : ""),
        tab === k ? "selected" : "",
      ),
    )
    .join("");
}
function plot() {
  const arr = items.slice(0, 80).reverse(),
    w = 760,
    h = 145,
    axis = 42;
  const x = (i) => axis + ((w - axis - 9) * i) / Math.max(1, arr.length - 1),
    y = (v) => 10 + (h - 16) * (1 - v);
  const pts = arr.map((d, i) => x(i) + "," + y(d.score)).join(" ");
  const horizontal = [1, 0.5, 0]
    .map(
      (v) =>
        `<text x="0" y="${y(v) + 4}">${pct(v, 0)}</text><path d="M${axis} ${y(v)}H${w}" stroke="#e8edf3"/>`,
    )
    .join("");
  return `<div class="box chart"><div class="row"><h2>Risk over time</h2><small>Last ${arr.length} events · oldest to newest</small></div>
 <svg viewBox="0 0 766 155" role="img" aria-label="Risk scores over time and review threshold">
 ${horizontal}<line x1="${axis}" x2="${w}" y1="${y(settings.threshold)}" y2="${y(settings.threshold)}" stroke="#f19b65" stroke-width="1.7" stroke-dasharray="5 5"/>
 <polyline points="${pts}" stroke="#4668d9" stroke-width="1.65" fill="none"/>
 ${arr.map((e, i) => `<circle cx="${x(i)}" cy="${y(e.score)}" r="${e.flagged ? 4.6 : 2.3}" fill="${e.flagged ? "#dc613b" : "#4668d9"}" data-act="event" data-id="${e.id}"><title>${e.id} · ${pct(e.score)}</title></circle>`).join("")}
 </svg><div class="legend"><small>Risk score</small><small>Flagged</small><small>Review at ${pct(settings.threshold, 2)}</small></div></div>`;
}
function state(t) {
  return `<span class="pill ${t.state}">${{ clear: "Below cutoff", pending: "Review", confirmed: "Confirmed", dismissed: "Dismissed" }[t.state]}</span>`;
}
const risk = (t) => (t.score < 0.001 ? "<0.1%" : pct(t.score));
const clock = (e) => new Date(e.at).toLocaleTimeString("en-GB");
function matches() {
  return items.filter(
    (e) =>
      (tab !== "queue" || e.flagged) &&
      (scope === "all" || e.state === scope) &&
      e.id.toLowerCase().includes(filter.toLowerCase()),
  );
}
function table() {
  const arr = matches();
  if (offset >= arr.length) offset = 0;
  return `<div class="scroll"><table><thead><tr><th>Event ID</th><th>Time</th><th>Amount</th><th>Risk</th><th>Decision</th></tr></thead><tbody>${arr
    .slice(offset, offset + 9)
    .map(
      (e) =>
        `<tr data-act="event" data-id="${e.id}" class="${e.id === chosen ? "current" : ""}"><td><button class="link" data-act="event" data-id="${e.id}">${e.id}</button></td><td>${clock(e)}</td><td>${money(e.amount)}</td><td class="${e.flagged ? "warn" : ""}">${risk(e)}</td><td>${state(e)}</td></tr>`,
    )
    .join(
      "",
    )}</tbody></table></div>${!arr.length ? '<p class="pad">No matching events.</p>' : ""}<div class="pager row"><small>${arr.length ? offset + 1 : 0}–${Math.min(arr.length, offset + 9)} of ${arr.length}</small><div class="actions">${btn("prev", "Previous", "", !offset)}${btn("next", "Next", "", offset + 9 >= arr.length)}</div></div>`;
}
function inspector() {
  let e = items.find((e) => e.id === chosen);
  if (!e)
    return '<div class="box pad"><h2>Event details</h2><p>Select a transaction to inspect its score.</p></div>';
  let factors = e.factors.slice(0, 6),
    max = Math.max(0.00001, ...factors.map((f) => Math.abs(f.impact)));
  return `<div class="box inspector">
 <div class="row"><h2>Event details</h2>${state(e)}</div>
 <div class="row eventid"><strong>${e.id}</strong><small>${e.source} · ${clock(e)}</small></div>
 <div class="row score"><b class="${e.flagged ? "warn" : "green"}">${risk(e)}</b><strong>${money(e.amount)}</strong></div>
 <div class="meter"><i style="width:${e.score * 100}%;background:${e.flagged ? "#e06b47" : "#139777"}"></i><em style="left:${e.threshold * 100}%"></em></div>
 <div class="row"><small>Model score</small><small>Cutoff ${pct(e.threshold, 2)}</small></div><hr>
 <h2>Why this score?</h2><p>Top TreeSHAP contributions in log-odds</p>
 ${factors.map((f) => `<div class="factor"><b>${f.name}</b><div><i style="width:${(Math.abs(f.impact) * 48) / max}%;${f.impact >= 0 ? "left:50%;background:#dd6646" : "right:50%;background:#159579"}"></i></div><span>${f.impact > 0 ? "+" : ""}${f.impact.toFixed(2)}</span></div>`).join("")}
 <div class="row"><small class="green">← Lowers score</small><small class="warn">Raises score →</small></div>
 <p>V1–V28 are anonymized components. Their original business meanings are unknown.</p>
 ${e.flagged ? `<hr><h2>Analyst review</h2><p>Practice decisions only. Labels are unverified.</p><div class="actions">${e.state === "pending" ? btn("confirmed", "Confirm flag", "primary") + btn("dismissed", "Dismiss") : btn("pending", "Reopen case")}</div>` : ""}
 <hr><small>Model ${e.version} · ${e.ms.toFixed(2)} ms</small></div>`;
}
function dashboard() {
  const alerts = items.filter((e) => e.flagged),
    pending = alerts.filter((e) => e.state === "pending").length;
  const total = items.reduce((s, e) => s + e.amount, 0),
    times = items.map((e) => e.ms).sort((a, b) => a - b);
  let tools = btn("export", icon("down") + " CSV");
  if (tab === "monitor")
    tools =
      (offline ? "" : btn("custom", icon("add") + " Score event")) +
      btn("stress", "Inject high risk") +
      btn(
        "play",
        icon(playing ? "pause" : "play") + (playing ? "Pause" : "Start stream"),
        "primary",
      );
  let title = tab === "monitor" ? "Transaction monitor" : "Review queue";
  const text = offline
    ? "Recorded synthetic scores · Changes stay in this tab."
    : "Local event log · Demo transactions are synthetic and enriched for alerts.";
  return (
    heading(title, text, tools) +
    `<div class="stats">
 ${stat("Transactions", fmt(items.length), "Up to 200 recent events")}
 ${stat("Flagged", alerts.length, pct(alerts.length / Math.max(1, items.length)) + " of displayed events", "warn")}
 ${stat("Awaiting review", pending, alerts.length - pending + " decisions recorded", "blue")}
 ${stat("Scoring p95", (times[Math.max(0, Math.ceil(times.length * 0.95) - 1)] || 0).toFixed(2) + " ms", "Inference + explanation")}
 </div><div class="layout"><div class="left">${tab === "monitor" ? plot() : ""}
 <div class="box list"><div class="row toolbar"><h2>${tab === "monitor" ? "Recent transactions" : "Flagged events"}</h2><div class="actions"><input type="search" id="filter" placeholder="Find ID" aria-label="Find event" value="${safe(filter)}"><select id="scope" aria-label="Decision filter">${Object.entries(
   {
     all: "All states",
     pending: "Review",
     confirmed: "Confirmed",
     dismissed: "Dismissed",
     ...(tab === "monitor" ? { clear: "Below cutoff" } : {}),
   },
 )
   .map(
     ([k, v]) =>
       `<option value="${k}" ${scope === k ? "selected" : ""}>${v}</option>`,
   )
   .join("")}</select></div></div><div id="table">${table()}</div></div>
 <p>Displayed volume ${money(total)} · Amounts shown in EUR. Scores are for demonstration only.</p></div>
 <div id="details">${inspector()}</div></div>`
  );
}
function experiment() {
  let t = metrics.curve[threshold];
  return `<div class="row"><strong>Review threshold · ${pct(t.threshold, 2)}</strong>${btn("reset", "Restore deployed cutoff")}</div>
 <input type="range" min="0" max="${metrics.curve.length - 1}" value="${threshold}" id="cut" aria-label="Review threshold">
 <div class="stats">${stat("Precision", pct(t.precision), t.tp + " true alerts", "green")}${stat("Recall", pct(t.recall), t.fn + " missed frauds", "blue")}${stat("F1", t.f1.toFixed(3), t.alerts + " alerts")}${stat("False positive rate", pct(t.false_positive_rate, 4), t.fp + " false alarms", "warn")}</div>
 <div class="matrix"><span>Detected fraud <b>${fmt(t.tp)}</b></span><span>False alerts <b>${fmt(t.fp)}</b></span><span>Missed fraud <b>${fmt(t.fn)}</b></span><span>Correctly cleared <b>${fmt(t.tn)}</b></span></div>`;
}
function lab() {
  return (
    heading(
      "Model lab",
      "Historical benchmark · Held-out transactions, separate from the synthetic stream.",
    ) +
    `<div class="stats">${stat("Training source", fmt(metrics.raw_rows), fmt(metrics.removed) + " repeats removed")}${stat("Test transactions", fmt(metrics.splits[3].rows), metrics.splits[3].fraud + " labeled frauds")}${stat("Average precision", metrics.test.average_precision.toFixed(4), "Area summary of the PR curve", "blue")}${stat("ROC AUC", metrics.test.roc_auc.toFixed(4), settings.family + " · run " + metrics.chosen)}</div>
 <div class="box pad"><h2>Threshold experiment</h2><p>Explore the holdout trade-off. This slider leaves live decisions unchanged.</p><div id="experiment">${experiment()}</div></div>
 <div class="two"><div class="box pad"><h2>Model comparison</h2><p>Eight runs ranked by validation average precision.</p>${[
   ...metrics.candidates,
 ]
   .sort((a, b) => b.validation_ap - a.validation_ap)
   .map(
     (r) =>
       `<div class="leader"><span>${r.id} · ${r.family}</span><div><i style="width:${r.validation_ap * 100}%;background:${r.id === metrics.chosen ? "#0b9578" : "#8094de"}"></i></div><b>${r.validation_ap.toFixed(4)}</b></div>`,
   )
   .join("")}</div>
 <div class="box pad"><h2>Chronological split</h2><p>Transactions with identical timestamps stay together.</p><table><thead><tr><th>Stage</th><th>Rows</th><th>Fraud</th></tr></thead><tbody>${metrics.splits.map((r) => `<tr><td>${r.name}</td><td>${fmt(r.rows)}</td><td>${r.fraud}</td></tr>`).join("")}</tbody></table><p>Class weighting addresses imbalance. The best boosted model is calibrated on the third period. Its cutoff maximizes that period’s F1.</p></div></div>`
  );
}
function drift() {
  let d =
    trend === "test"
      ? { features: metrics.drift, n: metrics.splits[3].rows }
      : driftData;
  return (
    heading(
      "Feature drift",
      "Population Stability Index (PSI) against the training distribution.",
      offline
        ? ""
        : btn("test", "Holdout", trend === "test" ? "primary" : "") +
            btn("live", "Local events", trend === "live" ? "primary" : ""),
    ) +
    `<div class="box pad"><h2>${trend === "test" ? "Held-out transactions" : "Recent local events"} · ${fmt(d.n)} rows</h2><p>Features above 0.20 warrant investigation. This diagnostic uses training quantiles. Simulated traffic has a deliberately different distribution.</p>
 ${d.features.length ? `<div class="scroll"><table><thead><tr><th>Feature</th><th>PSI</th><th>Relative shift</th><th>Status</th></tr></thead><tbody>${d.features.map((f) => `<tr><td>${f.feature}</td><td>${f.psi.toFixed(4)}</td><td><div class="bar"><i style="width:${Math.min(100, f.psi * 200)}%"></i></div></td><td><span class="pill ${f.psi > 0.2 ? "pending" : "clear"}">${f.psi > 0.2 ? "Investigate" : "Within limit"}</span></td></tr>`).join("")}</tbody></table></div>` : "At least 100 events are required. Start the stream to collect more."}</div>`
  );
}
function render() {
  status();
  $("#app").innerHTML =
    tab === "lab" ? lab() : tab === "drift" ? drift() : dashboard();
}
function modal(title, body) {
  const dialog = $("#modal");
  dialog.innerHTML = `<div class="row"><h2>${title}</h2>${btn("close", icon("close") + " Close")}</div>${body}`;
  if (!dialog.open) dialog.showModal();
}
async function custom(idx = 3) {
  playing = false;
  render();
  let tx = await api("example/" + idx);
  modal(
    "Score a transaction",
    `<p>Use a synthetic sample or edit its values. Enter all 28 anonymized components in order.</p><div class="actions">${btn("normal", "Routine sample")}${btn("flag", "High-risk sample")}</div>
 <form id="form"><label>Event ID<input name="id" value="${tx.id}" pattern="[a-zA-Z0-9][a-zA-Z0-9_\\-]{0,63}" required></label>
 <div class="two"><label>Amount in EUR<input type="number" name="amount" min="0" max="100000000" step=".01" value="${tx.amount}" required></label><label>Elapsed seconds<input name="time" type="number" min="0" step="any" value="${tx.time}" required></label></div>
 <label>Components V1 to V28<textarea name="components" required>${tx.components.join(", ")}</textarea></label>
 <p id="err" class="warn"></p><button class="primary">Score and save ${icon("arrow")}</button></form>`,
  );
}
function csv() {
  const rows = [
    [
      "id",
      "time_utc",
      "amount_eur",
      "risk",
      "threshold",
      "state",
      "source",
      "version",
      "scoring_ms",
    ],
    ...matches().map((t) => [
      t.id,
      new Date(t.at).toISOString(),
      t.amount,
      t.score,
      t.threshold,
      t.state,
      t.source,
      t.version,
      t.ms,
    ]),
  ];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([rows.map((r) => r.join(",")).join("\r\n")], { type: "text/csv" }),
  );
  link.download = "pulse-events.csv";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
let replay = 0;
async function tick(stress = false) {
  let tx;
  if (offline) {
    tx = structuredClone(
      stress ? offline.high : offline.replay[replay % offline.replay.length],
    );
    tx.id = "SIM-" + (63000 + ++replay);
    tx.at = Date.now();
    items = [tx, ...items].slice(0, 200);
  } else {
    tx = await api("simulate?stress=" + stress, {});
    items = await api("events");
  }
  if (stress) {
    chosen = tx.id;
    scope = "all";
    filter = "";
    offset = 0;
  }
  if (!items.some((e) => e.id === chosen)) chosen = items[0]?.id;
  render();
}
async function action(b) {
  let a = b.dataset.act;
  if (a in names) {
    tab = a;
    scope = "all";
    filter = "";
    offset = 0;
    playing = false;
    trend = "test";
    if (!offline) items = await api("events");
    chosen = matches()[0]?.id;
    render();
    scrollTo(0, 0);
  } else if (a === "event") {
    chosen = b.dataset.id;
    $("#details").innerHTML = inspector();
    $("#table").innerHTML = table();
    if (innerWidth <= 920) $("#details").scrollIntoView({ behavior: "smooth" });
  } else if (["confirmed", "dismissed", "pending"].includes(a)) {
    if (!offline) await api("events/" + chosen, { outcome: a }, "PATCH");
    items.find((t) => t.id === chosen).state = a;
    render();
    say("Review updated");
  } else if (a === "next" || a === "prev") {
    offset += a === "next" ? 9 : -9;
    $("#table").innerHTML = table();
  } else if (a === "export") csv();
  else if (a === "play") {
    playing = !playing;
    render();
    if (playing) await tick();
  } else if (a === "stress") await tick(true);
  else if (["custom", "normal", "flag"].includes(a))
    await custom(a === "flag" ? 519 : 3);
  else if (a === "close") $("#modal").close();
  else if (a === "reset") {
    threshold = metrics.curve.findIndex(
      (t) => t.threshold === settings.threshold,
    );
    render();
  } else if (a === "live" || a === "test") {
    trend = a;
    if (a === "live") driftData = await api("drift");
    render();
  }
}
async function run(fn) {
  if (waiting) return;
  waiting = true;
  try {
    await fn();
  } catch (e) {
    playing = false;
    if ($("#err")) $("#err").textContent = e.message;
    else say(e.message);
  } finally {
    waiting = false;
  }
}
document.addEventListener("click", (e) => {
  let b = e.target.closest("[data-act]");
  if (b) run(() => action(b));
});
document.addEventListener("input", (e) => {
  let id = e.target.id;
  if (id === "filter" || id === "scope") {
    if (id === "filter") filter = e.target.value;
    else scope = e.target.value;
    offset = 0;
    $("#table").innerHTML = table();
  } else if (id === "cut") {
    threshold = +e.target.value;
    const old = e.target,
      container = $("#experiment"),
      temp = document.createElement("div");
    temp.innerHTML = experiment();
    container.querySelector("strong").textContent =
      temp.querySelector("strong").textContent;
    for (const s of [".stats", ".matrix"])
      container.querySelector(s).innerHTML = temp.querySelector(s).innerHTML;
  }
});
document.addEventListener("submit", (e) => {
  e.preventDefault();
  run(async () => {
    let t = Object.fromEntries(new FormData(e.target));
    const parts = t.components.split(",");
    if (
      parts.length !== 28 ||
      parts.some((x) => !x.trim() || !Number.isFinite(Number(x)))
    )
      throw Error("Enter exactly 28 numbers separated by commas.");
    let row = await api("score", {
      id: t.id,
      time: +t.time,
      amount: +t.amount,
      components: parts.map(Number),
    });
    $("#modal").close();
    items = await api("events");
    scope = "all";
    offset = 0;
    filter = "";
    chosen = row.id;
    render();
  });
});
async function boot() {
  const bundle = offline || (await api("model"));
  settings = bundle.info;
  metrics = bundle.metrics;
  threshold = metrics.curve.findIndex(
    (t) => t.threshold === settings.threshold,
  );
  items = offline ? offline.events : await api("events");
  if (offline) items.forEach((e, i) => (e.at = Date.now() - i * 2000));
  chosen = items[0]?.id;
  render();
  setInterval(() => {
    if (
      document.hidden ||
      tab !== "monitor" ||
      $("#modal").open ||
      $("#filter") === document.activeElement
    )
      return;
    if (playing) run(() => tick());
    else if (!offline)
      run(async () => {
        let latest = await api("events");
        if (
          latest[0]?.id !== items[0]?.id ||
          items.some((e, i) => e.state !== latest[i]?.state)
        ) {
          items = latest;
          if (!items.find((e) => e.id === chosen)) chosen = items[0]?.id;
          render();
        }
      });
  }, 2400);
}
boot().catch(
  (e) => ($("#app").textContent = "Could not load Pulse. " + e.message),
);
