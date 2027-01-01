const $ = id => document.getElementById(id);
const names = { nvidia: "NVIDIA", openai: "OpenAI", anthropic: "Anthropic", ollama: "Ollama" };
const views = {
  overview: ["Overview", "Gateway activity and usage for the selected window."],
  analytics: ["Analytics", "Explore request, latency and usage trends."],
  providers: ["Providers", "Observed provider health and route participation."],
  budgets: ["Budgets", "Monthly team allowances and pending accounting."],
  routes: ["Routes", "Draft, validate and publish ordered model routes."],
  playground: ["Playground", "Test model aliases with streaming conversations."]
};
const nf = new Intl.NumberFormat();
let view = "overview", params = new URLSearchParams(), ticket = 0, draft = null, chatController = null;
let selectedTeam = null, selectedProvider = null;

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text !== undefined && text !== null) n.textContent = text;
  return n;
}
function btn(text, action, cls = "secondary") {
  const b = el("button", cls, text);
  b.type = "button";
  b.addEventListener("click", action);
  return b;
}
function field(label, input) {
  const n = el("label", "field", label);
  n.append(input);
  return n;
}
function input(value, type = "text") {
  const n = el("input");
  n.type = type;
  n.value = value ?? "";
  return n;
}
function select(values, value) {
  const n = el("select");
  for (const [key, label] of values) {
    const o = el("option", "", label);
    o.value = key;
    n.append(o);
  }
  n.value = value;
  return n;
}
function panel(title, subtitle) {
  const p = el("section", "panel");
  const head = el("div", "panel-head");
  const copy = el("div");
  copy.append(el("h3", "", title));
  if (subtitle) copy.append(el("p", "", subtitle));
  head.append(copy);
  p.append(head);
  return p;
}
function pill(text, state) {
  return el("span", "pill " + (state === "good" ? "good" : state === "warn" ? "warn" : ""), text);
}
function table(headers, rows) {
  const wrap = el("div", "table-wrap");
  const t = el("table"), head = el("thead"), h = el("tr"), body = el("tbody");
  headers.forEach(x => h.append(el("th", "", x)));
  head.append(h);
  rows.forEach(row => {
    const tr = el("tr");
    row.forEach(value => {
      const td = el("td");
      if (value instanceof Node) td.append(value);
      else td.textContent = value ?? "—";
      tr.append(td);
    });
    body.append(tr);
  });
  if (!rows.length) {
    const tr = el("tr"), td = el("td", "empty", "No data for this selection.");
    td.colSpan = headers.length; tr.append(td); body.append(tr);
  }
  t.append(head, body); wrap.append(t); return wrap;
}
async function api(path, options) {
  const response = await fetch("/console/v2" + path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail || data));
  return data;
}
function jsonOptions(method, body) {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}
function notice(message = "") {
  $("notice").hidden = !message;
  $("notice").textContent = message;
}
function navigate(target, changes = {}) {
  const p = new URLSearchParams(params);
  Object.entries(changes).forEach(([key, value]) => value ? p.set(key, value) : p.delete(key));
  location.hash = target + (p.toString() ? "?" + p.toString() : "");
}
function query(extra = {}) {
  const range = params.get("range") || "1h";
  const durations = { "1h": 3600000, "24h": 86400000, "7d": 604800000 };
  const end = range === "custom" ? new Date(params.get("end")) : new Date();
  const start = range === "custom" ? new Date(params.get("start")) : new Date(end - durations[range]);
  const p = new URLSearchParams({ start: start.toISOString(), end: end.toISOString() });
  for (const key of ["team", "alias", "provider"]) if (params.get(key)) p.set(key, params.get(key));
  Object.entries(extra).forEach(([key, value]) => p.set(key, value));
  return p.toString();
}
function money(value) { return value == null ? "Not available" : "$" + (value / 1000000).toFixed(4); }
function number(value) { return value == null ? "—" : nf.format(value); }
function provider(value) { return names[value] || value || "—"; }
function timeText(value) { return new Date(value * 1000).toLocaleString(); }
function stat(label, value, caption, color) {
  const n = el("article", "stat");
  n.append(el("div", "stat-icon " + color, "✦"), el("div", "stat-label", label),
           el("strong", "", value), el("small", "", caption));
  return n;
}
function chart(series, key, title, unit = "") {
  const p = panel(title, "Latest available bucket");
  const values = series.map(x => x[key]);
  const available = values.filter(x => x != null);
  p.append(el("div", "chart-value", available.length ? number(available[available.length - 1]) + unit : "—"));
  if (!available.length) { p.append(el("p", "empty", "No measurements in this window.")); return p; }
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", "0 0 400 145");
  svg.setAttribute("class", "chart");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", title + " over time");
  function shape(tag, attrs, text) {
    const n = document.createElementNS(ns, tag);
    Object.entries(attrs).forEach(([k, v]) => n.setAttribute(k, v));
    if (text) n.textContent = text;
    svg.append(n);
  }
  for (const y of [15, 48, 81, 114]) shape("line", { x1: 0, x2: 400, y1: y, y2: y, class: "gridline" });
  const max = Math.max(1, ...available);
  const points = values.map((v, i) => v == null ? null :
    [values.length === 1 ? 200 : i * 396 / (values.length - 1), 114 - v / max * 96]);
  let segment = [];
  function draw() {
    if (segment.length > 1) shape("polyline", { points: segment.map(p => p.join(",")).join(" "), class: "trend" });
    if (segment.length === 1) shape("circle", { cx: segment[0][0], cy: segment[0][1], r: 3, fill: "#a28bff" });
    segment = [];
  }
  for (const point of points) { if (point) segment.push(point); else draw(); }
  draw();
  if (series.length) {
    shape("text", { x: 0, y: 138 }, new Date(series[0].start).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
    shape("text", { x: 400, y: 138, "text-anchor": "end" }, new Date(series.at(-1).start).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
  }
  p.append(svg);
  return p;
}
function bucketSize() {
  const r = params.get("range") || "1h";
  const seconds = r === "custom" ? (new Date(params.get("end")) - new Date(params.get("start"))) / 1000 :
    ({ "1h": 3600, "24h": 86400, "7d": 604800 })[r];
  return seconds <= 86400 ? 60 : seconds <= 604800 ? 3600 : 86400;
}
async function overview(analytics) {
  const base = query(), q = new URLSearchParams(base);
  q.set("bucket_seconds", bucketSize());
  const [data, series] = await Promise.all([api("/overview?" + base), api("/analytics?" + q)]);
  const box = el("div");
  const cards = el("div", "stats");
  cards.append(stat("Requests", number(data.requests), "Selected window", "violet"),
    stat("Tokens", number(data.input_tokens == null && data.output_tokens == null ? null : (data.input_tokens || 0) + (data.output_tokens || 0)), "Reported usage", "blue"),
    stat("Fallbacks", number(data.fallbacks), "Additional attempts", "amber"),
    stat("Est. cost", money(data.cost_micro_usd), "Reconciled estimate", "mint"));
  const charts = el("div", "chart-grid");
  const volume = chart(series.series, "requests", "Request volume");
  const populated = series.series.filter(row => row.requests > 0);
  if (populated.length) {
    const bucket = select(populated.map(row => [row.start, new Date(row.start).toLocaleString()]), populated.at(-1).start);
    const controls = el("div", "actions");
    controls.append(field("Inspect bucket", bucket), btn("View requests", () => {
      const begin = new Date(bucket.value);
      const finish = new Date(Math.min(+begin + bucketSize() * 1000, +new Date(base.get("end"))));
      navigate("analytics", { range: "custom", start: begin.toISOString(), end: finish.toISOString() });
    }, "secondary small-button"));
    volume.append(controls);
  }
  charts.append(volume, chart(series.series, "p95_ms", "p95 latency", " ms"));
  box.className = "view-stack"; box.append(cards, charts);
  if (data.coverage !== "complete") box.append(el("p", "muted", "Partial coverage. History begins when v2 event recording starts."));
  if (analytics) {
    const more = el("div", "chart-grid");
    more.append(chart(series.series, "input_tokens", "Input tokens"), chart(series.series, "output_tokens", "Output tokens"),
                chart(series.series, "cost_micro_usd", "Estimated cost (micro-USD)"), chart(series.series, "errors", "Errors"));
    box.append(more);
    const exportButton = btn("Export CSV", () => {
      const keys = ["start", "requests", "success", "errors", "p50_ms", "p95_ms", "input_tokens", "output_tokens", "cost_micro_usd", "fallbacks"];
      const csv = [keys.join(","), ...series.series.map(row => keys.map(k => row[k] ?? "").join(","))].join("\n");
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
      const a = el("a"); a.href = url; a.download = "promptrelay-analytics.csv"; a.click(); URL.revokeObjectURL(url);
    });
    box.append(exportButton);
  }
  const activity = panel("Request activity", "Most recent requests in the selected window.");
  const rows = el("div");
  let cursor = 0;
  async function page() {
    const result = await api("/requests?" + query({ cursor, limit: 25 }));
    const content = table(["Alias", "Provider", "Status", "Latency", "Time"], result.items.map(r => [
      r.alias, provider(r.provider), pill(r.interrupted ? "Interrupted" : String(r.status), r.status < 400 && !r.interrupted ? "good" : "warn"),
      r.duration + " ms", timeText(r.started)]));
    const actions = el("div", "actions");
    if (cursor) actions.append(btn("Previous", () => { cursor = Math.max(0, cursor - 25); page().catch(e => notice(e.message)); }));
    if (result.next_cursor != null) actions.append(btn("Next", () => { cursor = result.next_cursor; page().catch(e => notice(e.message)); }));
    rows.replaceChildren(content, actions);
  }
  await page(); activity.append(rows); box.append(activity);
  return box;
}
async function providersView() {
  const data = await api("/providers?" + query());
  const p = panel("Provider health", "Observed attempts in the selected window. At least " + data.minimum_samples + " samples are required.");
  const grid = el("div", "provider-grid");
  for (const item of data.items) {
    const card = el("article", "provider-card");
    card.append(el("h3", "", provider(item.provider)), pill(item.state, item.state === "Healthy" ? "good" : item.state === "Degraded" ? "warn" : ""));
    for (const [label, value] of [["Attempts", number(item.attempts)], ["Success", item.success_rate == null ? "—" : (item.success_rate * 100).toFixed(1) + "%"],
      ["p95", item.p95_ms == null ? "—" : item.p95_ms + " ms"], ["Last status", item.last_status ?? "—"],
      ["Configured", item.configured ? "Yes" : "No"]]) {
      const line = el("div", "metric-line", label); line.append(el("strong", "", value)); card.append(line);
    }
    card.append(btn("View activity", () => navigate("analytics", { provider: item.provider }), "secondary small-button"));
    const details = el("details");
    details.append(el("summary", "text-link", "Routes and recent attempts"),
      el("p", "muted", "Aliases: " + (item.aliases.join(", ") || "None")));
    details.append(table(["Model", "Status", "Latency"], item.recent_attempts.map(a => [
      a.model, a.status || "Transport error", a.duration + " ms"])));
    card.append(details);
    grid.append(card);
  }
  p.append(grid); return p;
}
async function budgetsView() {
  const period = params.get("period") || new Date().toISOString().slice(0, 7);
  const data = await api("/budgets?period=" + encodeURIComponent(period));
  const p = panel("Monthly budgets", "UTC period. Committed totals include pending reservations.");
  const month = input(period, "month");
  month.addEventListener("change", () => navigate("budgets", { period: month.value }));
  p.append(field("Billing month", month));
  p.append(table(["Team", "Tokens committed", "Token limit", "Estimated cost", "USD limit", "Pending tokens"],
    data.items.map(t => [btn(t.team, () => { selectedTeam = t.team; render(); }, "secondary small-button"),
      number(t.tokens_committed), number(t.token_limit), data.cost_enabled ? money(t.cost_committed_micro_usd) : "Not configured",
      money(t.cost_limit_micro_usd), number(t.tokens_pending)])));
  const box = el("div", "view-stack"); box.append(p);
  if (selectedTeam) {
    const detail = await api("/budgets/" + encodeURIComponent(selectedTeam) + "?period=" + period);
    const d = panel(selectedTeam + " details", "Daily usage and pending reservations.");
    if (detail.team) {
      const used = detail.team.tokens_committed, limit = detail.team.token_limit;
      const track = el("div", "budget-track"), fill = el("div", "budget-fill");
      fill.style.width = Math.min(100, limit ? used / limit * 100 : 100) + "%";
      track.append(fill); d.append(el("p", "muted", number(used) + " of " + number(limit) + " tokens"), track);
      d.append(el("p", "muted", "Estimated cost " + money(detail.team.cost_committed_micro_usd) +
        " / " + money(detail.team.cost_limit_micro_usd)));
    }
    d.append(table(["Day", "Requests", "Input", "Output", "Est. cost"], detail.daily.map(r => [
      r.day, number(r.requests), number(r.input_tokens), number(r.output_tokens), money(r.cost_micro_usd)])),
      el("h3", "", "Cost by provider"),
      table(["Provider", "Est. cost"], detail.providers.map(r => [provider(r.provider), money(r.cost_micro_usd)])),
      el("h3", "", "Pending reservations"),
      table(["ID", "Kind", "Reserved", "State"], detail.pending.map(r => [r.id, r.kind, r.reserved, r.state])),
      btn("Close details", () => { selectedTeam = null; render(); }));
    box.append(d);
  }
  return box;
}

function makeDraft(data) {
  return { revision: data.revision, note: "Route update",
    entries: Object.entries(data.aliases).map(([alias, chain]) => ({ alias, chain: structuredClone(chain) })) };
}
function draftAliases() {
  const aliases = {};
  for (const entry of draft.entries) {
    const alias = entry.alias.trim();
    if (Object.hasOwn(aliases, alias)) throw new Error("Duplicate alias: " + alias);
    aliases[alias] = entry.chain.map(r => {
      const route = { provider: r.provider, model: r.model.trim() };
      if (r.stream_usage != null) route.stream_usage = r.stream_usage;
      return route;
    });
  }
  return aliases;
}
async function routesView() {
  if (!draft) draft = makeDraft(await api("/routes"));
  const revisions = await api("/routes/revisions");
  const box = el("div", "view-stack");
  const p = panel("Route editor", "Active base revision " + draft.revision + ". Changes stay in this draft until published.");
  const entries = el("div");
  function draw() {
    entries.replaceChildren();
    draft.entries.forEach((entry, ei) => {
      const card = el("div", "editor-alias");
      const alias = input(entry.alias);
      alias.addEventListener("input", () => { entry.alias = alias.value; });
      const head = el("div", "actions");
      head.append(field("Model alias", alias), btn("Remove alias", () => {
        draft.entries.splice(ei, 1); draw();
      }, "secondary small-button"));
      card.append(head);
      entry.chain.forEach((route, ri) => {
        const row = el("div", "editor-route");
        const prov = select(Object.entries(names), route.provider);
        prov.addEventListener("change", () => { route.provider = prov.value; delete route.stream_usage; draw(); });
        const model = input(route.model);
        model.addEventListener("input", () => { route.model = model.value; });
        const actions = el("div", "actions");
        if (ri > 0) actions.append(btn("↑", () => {
          [entry.chain[ri - 1], entry.chain[ri]] = [entry.chain[ri], entry.chain[ri - 1]]; draw();
        }, "secondary small-button"));
        if (ri < entry.chain.length - 1) actions.append(btn("↓", () => {
          [entry.chain[ri + 1], entry.chain[ri]] = [entry.chain[ri], entry.chain[ri + 1]]; draw();
        }, "secondary small-button"));
        actions.append(btn("Remove", () => { entry.chain.splice(ri, 1); draw(); }, "secondary small-button"));
        const usage = input("", "checkbox");
        usage.checked = route.stream_usage ?? route.provider === "openai";
        usage.disabled = route.provider === "anthropic";
        usage.addEventListener("change", () => { route.stream_usage = usage.checked; });
        row.append(el("span", "pill", ri ? "Fallback " + ri : "Primary"),
          field("Provider", prov), field("Model", model), field("Stream usage", usage), actions);
        card.append(row);
      });
      const add = btn("Add fallback", () => {
        entry.chain.push({ provider: "ollama", model: "" }); draw();
      }, "secondary small-button");
      add.disabled = entry.chain.length >= 3;
      card.append(add); entries.append(card);
    });
  }
  draw(); p.append(entries);
  const actions = el("div", "actions");
  actions.append(btn("Add alias", () => { draft.entries.push({ alias: "", chain: [{ provider: "ollama", model: "" }] }); draw(); }, "secondary"),
    btn("Validate", async () => {
      try {
        const result = await api("/routes/validate", jsonOptions("POST", { aliases: draftAliases() }));
        notice(result.valid ? "Draft is valid." : result.errors.join(" · "));
      } catch (e) { notice(e.message); }
    }, "secondary"),
    btn("Publish revision", async () => {
      try {
        const aliases = draftAliases();
        const check = await api("/routes/validate", jsonOptions("POST", { aliases }));
        if (!check.valid) return notice(check.errors.join(" · "));
        if (!confirm("Publish this route revision for new requests?")) return;
        await api("/routes", jsonOptions("PUT", { expected_revision: draft.revision, aliases, note: draft.note }));
        draft = null; notice("Route revision published."); render();
      } catch (e) { notice(e.message + " Your draft is preserved."); }
    }, ""),
    btn("Reload active", async () => {
      if (!confirm("Discard the current draft and reload active routes?")) return;
      draft = null; render();
    }, "secondary"));
  const note = input(draft.note);
  note.maxLength = 200; note.addEventListener("input", () => { draft.note = note.value; });
  p.append(field("Change note", note), actions);
  box.append(p);
  const history = panel("Revision history", "Restoration publishes a new revision.");
  history.append(table(["Revision", "Created", "Note", "Action"], revisions.map(r => [
    r.revision, timeText(r.created), r.note, btn("Restore", async () => {
      if (!confirm("Restore this configuration as a new revision?")) return;
      try {
        await api("/routes/revisions/" + encodeURIComponent(r.revision) + "/restore",
          jsonOptions("POST", { expected_revision: draft.revision }));
        draft = null; notice("Revision restored."); render();
      } catch (e) { notice(e.message); }
    }, "secondary small-button")])));
  box.append(history);
  return box;
}

let chatTurns = [];
function historyRead() {
  try { return JSON.parse(sessionStorage.getItem("promptrelay-history") || "[]"); }
  catch { return []; }
}
function historyWrite(rows) {
  try { sessionStorage.setItem("promptrelay-history", JSON.stringify(rows.slice(0, 30))); } catch {}
}
async function playgroundView() {
  const routes = await api("/routes");
  const box = el("div", "chat-layout"), p = panel("Chat playground", "Requests may incur provider charges.");
  const alias = select(Object.keys(routes.aliases).map(k => [k, k]), Object.keys(routes.aliases)[0]);
  const stream = input("", "checkbox"); stream.checked = true;
  function capabilities() {
    const supported = !(routes.aliases[alias.value] || []).some(r => r.provider === "anthropic");
    stream.disabled = !supported;
    if (!supported) stream.checked = false;
  }
  alias.addEventListener("change", capabilities); capabilities();
  const tokens = input(512, "number"); tokens.min = 1; tokens.max = 8192;
  const temp = input(0.7, "number"); temp.min = 0; temp.max = 2; temp.step = 0.1;
  const team = input("demo");
  const message = el("textarea"); message.rows = 4; message.placeholder = "Enter a message…";
  const turns = el("div", "muted");
  function showTurns() {
    turns.replaceChildren();
    chatTurns.forEach((turn, index) => {
      const line = el("p", "", turn.role + ": " + turn.content.slice(0, 180));
      line.append(" ", btn("Remove", () => { chatTurns.splice(index, 1); showTurns(); }, "secondary small-button"));
      turns.append(line);
    });
  }
  showTurns();
  const output = el("pre", "chat-output", "Output appears here.");
  const meta = el("p", "muted");
  const actions = el("div", "actions");
  const send = btn("Send request", async () => {
    if (!message.value.trim()) return;
    const messages = [...chatTurns, { role: "user", content: message.value }];
    const body = { model: alias.value, messages, max_tokens: Number(tokens.value),
      temperature: Number(temp.value), stream: stream.checked };
    chatController = new AbortController();
    send.disabled = true; stop.disabled = false; output.textContent = ""; meta.textContent = "Running…";
    let answer = "", requestId = "", selectedProvider = "", usage = null;
    const started = performance.now();
    try {
      const response = await fetch("/v1/chat/completions", { ...jsonOptions("POST", body),
        headers: { "Content-Type": "application/json", "X-Team": team.value || "demo" }, signal: chatController.signal });
      requestId = response.headers.get("x-request-id") || "";
      selectedProvider = response.headers.get("x-promptrelay-provider") || "";
      if (!response.ok) throw new Error((await response.json()).detail || "Request failed");
      if (stream.checked) {
        const reader = response.body.getReader(), decoder = new TextDecoder();
        let buffer = "";
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split(/\r?\n/); buffer = lines.pop();
          for (const line of lines) {
            if (!line.startsWith("data:")) continue;
            const data = line.slice(5).trim();
            if (!data || data === "[DONE]") continue;
            try {
              const event = JSON.parse(data);
              answer += event.choices?.[0]?.delta?.content || "";
              if (event.usage) usage = event.usage;
            } catch {}
            output.textContent = answer;
          }
        }
      } else {
        const data = await response.json();
        answer = data.choices?.[0]?.message?.content || "";
        usage = data.usage;
        output.textContent = answer;
      }
      chatTurns = [...messages, { role: "assistant", content: answer }];
      message.value = ""; showTurns();
      historyWrite([{ alias: alias.value, messages: chatTurns }, ...historyRead()]);
      drawHistory();
      meta.textContent = "Completed";
    } catch (e) {
      meta.textContent = e.name === "AbortError" ? "Stopped. Partial output retained." : e.message;
      if (!answer) output.textContent = "No output.";
    } finally {
      meta.textContent += " · " + Math.round(performance.now() - started) + " ms" +
        (selectedProvider ? " · " + provider(selectedProvider) : "") +
        (usage?.total_tokens != null ? " · " + usage.total_tokens + " tokens" : "") +
        (requestId ? " · " + requestId : "");
      send.disabled = false; stop.disabled = true; chatController = null;
    }
  }, "");
  const stop = btn("Stop", () => chatController?.abort(), "secondary"); stop.disabled = true;
  actions.append(send, stop, btn("Clear conversation", () => { chatTurns = []; showTurns(); }, "secondary"));
  p.append(field("Model alias", alias), field("Team", team), field("Maximum output tokens", tokens),
    field("Temperature", temp), field("Stream response", stream), turns, field("Message", message), actions,
    el("h3", "", "Response"), output, meta);
  const history = panel("Session history", "Stored in this browser tab.");
  const list = el("div", "chat-history"); history.append(list);
  function drawHistory() {
    list.replaceChildren();
    const rows = historyRead();
    if (!rows.length) list.append(el("p", "empty", "No saved requests in this session."));
    rows.forEach((row, i) => list.append(btn((i + 1) + ". " + row.alias, () => {
      if (routes.aliases[row.alias]) alias.value = row.alias;
      chatTurns = structuredClone(row.messages); capabilities(); showTurns();
    }, "secondary small-button")));
  }
  drawHistory();
  history.append(btn("Clear history", () => { historyWrite([]); drawHistory(); }, "secondary small-button"));
  box.append(p, history); return box;
}

function localInput(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}
function syncFilters() {
  $("filter-bar").hidden = !["overview", "analytics", "providers"].includes(view);
  $("range").value = params.get("range") || "1h";
  document.querySelectorAll(".custom-range").forEach(n => { n.hidden = $("range").value !== "custom"; });
  document.querySelectorAll(".analytics-filter").forEach(n => { n.hidden = view !== "analytics"; });
  $("start").value = localInput(params.get("start"));
  $("end").value = localInput(params.get("end"));
  for (const key of ["team", "alias", "provider"]) $(key + "-filter").value = params.get(key) || "";
}
$("range").addEventListener("change", () => {
  document.querySelectorAll(".custom-range").forEach(n => { n.hidden = $("range").value !== "custom"; });
  if ($("range").value === "custom" && !$("start").value) {
    const end = new Date(), start = new Date(end - 3600000);
    $("start").value = localInput(start.toISOString()); $("end").value = localInput(end.toISOString());
  }
});
$("apply-filters").addEventListener("click", () => {
  const range = $("range").value, changes = { range, start: "", end: "" };
  if (range === "custom") {
    const start = new Date($("start").value), end = new Date($("end").value);
    if (!Number.isFinite(+start) || !Number.isFinite(+end) || end <= start || end - start > 30 * 86400000) {
      return notice("Choose a valid time window of at most 30 days.");
    }
    changes.start = start.toISOString(); changes.end = end.toISOString();
  }
  for (const key of ["team", "alias", "provider"]) changes[key] = $(key + "-filter").value.trim();
  navigate(view, changes);
});

const glyphs = { overview: "▦", analytics: "▥", providers: "◉", budgets: "$", routes: "⇄", playground: "◇" };
for (const [key, [label]] of Object.entries(views)) {
  const link = el("a", "nav-item");
  link.href = "#" + key;
  link.dataset.view = key;
  link.append(el("span", "nav-glyph", glyphs[key]), label);
  link.addEventListener("click", event => { event.preventDefault(); navigate(key); });
  $("navigation").append(link);
}
async function refreshHealth() {
  try {
    const [ready, summary] = await Promise.all([fetch("/ready"), fetch("/console/summary")]);
    const data = await summary.json();
    $("version").textContent = "v" + data.version;
    $("demo-label").hidden = !data.demo;
    $("health").classList.toggle("offline", !ready.ok);
    $("health").querySelector("span").textContent = ready.ok ? "Gateway ready" : "Not ready";
  } catch {
    $("health").classList.add("offline");
    $("health").querySelector("span").textContent = "Unavailable";
  }
}
async function render() {
  const id = ++ticket;
  const target = $("view");
  try {
    let content;
    if (view === "overview" || view === "analytics") content = await overview(view === "analytics");
    else if (view === "providers") content = await providersView();
    else if (view === "budgets") content = await budgetsView();
    else if (view === "routes") content = await routesView();
    else content = await playgroundView();
    if (id !== ticket) return;
    target.replaceChildren(content);
    $("freshness").textContent = "Updated " + new Date().toLocaleTimeString();
  } catch (e) {
    if (id !== ticket) return;
    notice("Unable to refresh. " + e.message);
    $("freshness").textContent = "Data may be stale";
  }
}
function onHash() {
  const [name, queryString = ""] = location.hash.slice(1).split("?");
  const next = Object.hasOwn(views, name) ? name : "overview";
  if (view !== next && chatController) chatController.abort();
  view = next; params = new URLSearchParams(queryString);
  if (params.get("range") === "custom" && (!params.get("start") || !params.get("end"))) {
    params.set("range", "1h");
  }
  $("view-title").textContent = views[view][0];
  $("view-description").textContent = views[view][1];
  $("crumb").textContent = views[view][0];
  document.querySelectorAll(".nav-item").forEach(n => n.classList.toggle("active", n.dataset.view === view));
  notice(); syncFilters(); $("view").replaceChildren(el("p", "muted", "Loading…"));
  refreshHealth(); render();
}
$("refresh").addEventListener("click", () => {
  if (view === "playground" && chatController) return;
  notice(); refreshHealth(); render();
});
window.addEventListener("hashchange", onHash);
setInterval(() => {
  refreshHealth();
  if (["overview", "providers"].includes(view)) render();
}, 5000);
onHash();
