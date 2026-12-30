const byId = id => document.getElementById(id);
const number = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
let routes = [];
const providerNames = { nvidia: "NVIDIA", openai: "OpenAI", anthropic: "Anthropic", ollama: "Ollama" };

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function renderFlow() {
  const selected = routes.find(item => item.alias === byId("alias-select").value);
  const flow = byId("route-flow");
  flow.replaceChildren();
  if (!selected) {
    flow.append(element("p", "empty", "No routes configured."));
    return;
  }
  selected.routes.forEach((route, index) => {
    if (index) flow.append(element("span", "connector", "→"));
    const node = element("div", "route-node" + (index === 0 ? " primary" : ""));
    node.append(element("div", "node-kind", index === 0 ? "Primary" : `Fallback ${index}`),
                element("b", "", providerNames[route.provider] || route.provider), element("small", "", route.model));
    flow.append(node);
  });
}

async function loadRoutes() {
  const response = await fetch("/console/routes");
  if (!response.ok) throw new Error("Routes unavailable");
  routes = await response.json();
  for (const id of ["alias-select", "chat-alias"]) {
    const select = byId(id);
    const previous = select.value;
    select.replaceChildren(...routes.map(route => {
      const option = element("option", "", route.alias);
      option.value = route.alias;
      return option;
    }));
    if (routes.some(route => route.alias === previous)) select.value = previous;
  }
  renderFlow();
}

function renderActivity(rows) {
  const body = byId("activity-rows");
  body.replaceChildren();
  if (!rows.length) {
    const tr = element("tr");
    const td = element("td", "", "No requests yet. Use the playground to send one.");
    td.colSpan = 5;
    tr.append(td);
    body.append(tr);
    return;
  }
  rows.slice(0, 6).forEach(row => {
    const tr = element("tr");
    tr.append(element("td", "", row.alias), element("td", "", providerNames[row.provider] || row.provider));
    const status = element("td");
    status.append(element("span", "status" + (row.status >= 400 ? " bad" : ""), String(row.status)));
    tr.append(status, element("td", "", `${row.duration_ms} ms`),
              element("td", "", new Date(row.time).toLocaleTimeString()));
    body.append(tr);
  });
}

async function refresh() {
  const health = byId("health");
  try {
    const [summary, ready] = await Promise.all([fetch("/console/summary"), fetch("/ready")]);
    if (!summary.ok) throw new Error("Console unavailable");
    const data = await summary.json();
    byId("demo-label").hidden = !data.demo;
    byId("requests").textContent = number.format(data.requests);
    byId("tokens").textContent = number.format(data.tokens);
    byId("fallbacks").textContent = number.format(data.fallbacks);
    byId("cost").textContent = "$" + data.cost_usd.toFixed(4);
    byId("runtime-version").textContent = `v${data.version}`;
    renderActivity(data.activity);
    health.classList.toggle("offline", !ready.ok);
    health.querySelector("span").textContent = ready.ok ? "Gateway ready" : "Not ready";
  } catch {
    health.classList.add("offline");
    health.querySelector("span").textContent = "Unavailable";
  }
}

byId("alias-select").addEventListener("change", renderFlow);
document.querySelectorAll(".nav-item").forEach(link => link.addEventListener("click", () => {
  document.querySelectorAll(".nav-item").forEach(item => item.classList.remove("active"));
  link.classList.add("active");
  document.querySelector(".breadcrumb strong").textContent = link.textContent.trim();
}));
byId("chat-form").addEventListener("submit", async event => {
  event.preventDefault();
  const output = byId("chat-result");
  output.hidden = false;
  output.textContent = "Sending…";
  const button = event.currentTarget.querySelector("button");
  button.disabled = true;
  try {
    const response = await fetch("/v1/chat/completions", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: byId("chat-alias").value,
        messages: [{ role: "user", content: byId("message").value }] })
    });
    const data = await response.json();
    output.textContent = response.ok ? (data.choices?.[0]?.message?.content || JSON.stringify(data, null, 2))
      : JSON.stringify(data, null, 2);
  } catch (error) {
    output.textContent = String(error);
  } finally {
    button.disabled = false;
    refresh();
  }
});

loadRoutes().catch(() => { byId("route-flow").textContent = "Unable to load routes."; });
refresh();
setInterval(refresh, 5000);
