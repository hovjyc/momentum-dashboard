"use strict";

const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="local-token"]').content;
const number = new Intl.NumberFormat("fr-FR", {maximumFractionDigits: 4});
const percent = new Intl.NumberFormat("fr-FR", {style: "percent", maximumFractionDigits: 2});
const dateFormat = new Intl.DateTimeFormat("fr-FR", {dateStyle: "medium", timeZone: "UTC"});
const timeFormat = new Intl.DateTimeFormat("fr-FR", {dateStyle: "medium", timeStyle: "short", timeZone: "Europe/Paris"});
const format = {
  number: value => value == null ? "—" : number.format(value),
  percent: value => value == null ? "—" : percent.format(value),
  date: value => value ? dateFormat.format(new Date(value + "T00:00:00Z")) : "—",
};
const chart = createMomentumChart({
  chart: $("chart"), empty: $("chart-empty"), quote: $("quote"), visible: $("visible-return"),
  measurement: $("measure-value"), average: $("moving-average"), measure: $("measure-mode"), move: $("move-mode"),
}, format);

let result = null;
let envelope = "PEA";
let assetId = null;
let sequence = 0;
const sourceType = $("series-type");
const mode = $("mode");

function element(tag, text, className) {
  const item = document.createElement(tag);
  if (text !== undefined) item.textContent = text;
  if (className) item.className = className;
  return item;
}

function external(text, url) {
  const item = element("a", text);
  if (!url || !/^https:\/\//.test(url)) return null;
  item.href = url;
  item.target = "_blank";
  item.rel = "noopener noreferrer";
  return item;
}

function action(text, handler, className) {
  const button = element("button", text, className);
  button.type = "button";
  button.addEventListener("click", handler);
  return button;
}

function updateStatus(text, warning = false) {
  $("status").textContent = text;
  $("status").classList.toggle("warning", warning);
}

async function post(path, value) {
  const form = value instanceof FormData;
  const headers = {"X-Local-Token": token};
  if (!form) headers["Content-Type"] = "application/json";
  const response = await fetch("/api/" + path, {method: "POST", headers,
                                                body: form ? value : JSON.stringify(value)});
  if (!response.ok) {
    const details = await response.json().catch(() => ({}));
    throw new Error(details.error || "Erreur du serveur (" + response.status + ").");
  }
  return response.json();
}

function exactNumber(value) {
  return value == null ? "—" : String(value).replace(".", ",");
}

function selected() {
  const group = result.envelopes[envelope];
  return group.rows.find(row => row.id === assetId) ||
    group.rows.find(row => row.id === group.winner) || group.rows[0];
}

function selectEnvelope(name) {
  envelope = name;
  assetId = null;
  sourceType.value = "signal";
  if (result) render();
}

function supportTitle(row) {
  return row.support_name || row.support_meta.ticker;
}

function renderCards() {
  $("cards").replaceChildren(...Object.entries(result.envelopes).map(([name, group]) => {
    const row = group.rows.find(item => item.id === group.winner);
    const button = action(undefined, () => selectEnvelope(name), "card");
    button.setAttribute("aria-pressed", String(name === envelope));
    button.append(element("span", name), element("strong", row ? supportTitle(row) : "Signal incomplet"));
    if (row) {
      button.append(element("span", row.support_meta.ticker + " · " + row.support_meta.currency, "sub"));
      button.append(element("span", "Momentum " + format.percent(row.metrics.raw) +
        " · Écart MM200 " + format.percent(row.metrics.gap), "nums"));
      button.append(element("span", group.reason, "sub"));
      if (group.execution) {
        const label = group.market_execution !== group.execution ? " · séance du support " +
          format.date(group.market_execution) : "";
        button.append(element("span", "Exécution théorique " + format.date(group.execution) + label, "sub"));
      }
    } else {
      button.append(element("span", group.issues.join(" · "), "sub"));
    }
    return button;
  }));
}

function appendCell(line, text, className) {
  const cell = element("td", text, className);
  line.append(cell);
  return cell;
}

function metricClass(value) {
  if (value == null || !Number.isFinite(value)) return "metric-neutral";
  return value > 0 ? "metric-positive" : value < 0 ? "metric-negative" : "metric-neutral";
}

function renderTable(row) {
  const group = result.envelopes[envelope];
  const months = result.rules[envelope].months;
  $("rank-envelope").textContent = envelope;
  $("threshold").textContent = envelope === "CTO" ? "Seuil IB01 USD " + format.percent(group.threshold) : "";
  const headings = ["Actif", "Signal utilisé", "Support", ...months.map(month => month + " mois"),
                    "Momentum", ...(envelope === "PEA" ? ["Score ajusté"] : []),
                    "Cours", "MM200", "Écart MM200", "Statut", "Motif", "Cotation", "Source"];
  const head = element("tr");
  headings.forEach(label => {
    const heading = element("th", label);
    if (label === "Momentum" || label === "Écart MM200") heading.className = "metric-column";
    head.append(heading);
  });
  $("rank-head").replaceChildren(head);
  const items = group.rows.map(item => {
    const line = element("tr");
    line.tabIndex = 0;
    line.setAttribute("aria-selected", String(item.id === row.id));
    if (item.id === group.winner) line.classList.add("winner");
    if (item.id === row.id) line.classList.add("active");
    const m = item.metrics;
    appendCell(line, item.name);
    appendCell(line, item.signal_meta.ticker).append(element("small",
      (item.proxy_used ? "Proxy validé · " : "") + item.signal_meta.currency));
    appendCell(line, supportTitle(item)).append(element("small", item.support_meta.ticker));
    months.forEach(month => appendCell(line, format.percent(m.returns[month]?.value), "num"));
    appendCell(line, format.percent(m.raw), "num " + metricClass(m.raw));
    if (envelope === "PEA") appendCell(line, format.number(item.score), "num");
    appendCell(line, format.number(m.price), "num");
    appendCell(line, format.number(m.mm200), "num");
    appendCell(line, format.percent(m.gap), "num " + metricClass(m.gap));
    const status = item.id === group.winner ? "Sélectionné" : item.role === "refuge" ? "Refuge" :
      item.eligible === null ? "Incomplet" : item.eligible ? "Admissible" : "Non admissible";
    appendCell(line).append(element("span", status, "badge"));
    appendCell(line, [...new Set([...item.issues, ...item.reasons])].join(" · ") || "—");
    appendCell(line, format.date(m.date));
    const source = appendCell(line);
    const link = external(item.signal_meta.source || item.signal_meta.provider, item.signal_meta.url);
    source.append(link || element("span", item.signal_meta.source || item.signal_meta.provider));
    const activate = () => {
      assetId = item.id;
      renderDetails(item);
      for (const tr of $("rank-body").rows) {
        tr.classList.toggle("active", tr === line);
        tr.setAttribute("aria-selected", String(tr === line));
      }
    };
    line.addEventListener("click", event => { if (!event.target.closest("a")) activate(); });
    line.addEventListener("keydown", event => {
      if (event.target === line && ["Enter", " "].includes(event.key)) {
        event.preventDefault();
        activate();
      }
    });
    return line;
  });
  $("rank-body").replaceChildren(...items);
}

function csvExport(points, name) {
  const rows = ["date,close,mm200", ...points.map(point => [point.time, point.value, point.mm200 ?? ""].join(","))];
  const url = URL.createObjectURL(new Blob([rows.join("\r\n")], {type: "text/csv;charset=utf-8"}));
  const link = element("a");
  link.href = url;
  link.download = name + ".csv";
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function approve(target, proxy, approved) {
  try {
    await post("approval", {target, proxy, approved});
    await calculate();
  } catch (error) {
    updateStatus(error.message, true);
  }
}

function renderDetails(row) {
  const kind = sourceType.value;
  const data = result.charts[row.chart_ids[kind]];
  chart.setData(data);
  const meta = data.meta;
  $("asset-title").textContent = kind === "signal" ? row.name : supportTitle(row);
  const adjustment = meta.adjustment || (meta.adjusted ? "Clôture ajustée des dividendes" : "Clôture publiée");
  $("asset-subtitle").textContent = [meta.ticker, meta.currency, adjustment, meta.source,
                                      kind === "signal" && row.proxy_used ? "Proxy validé" : ""].filter(Boolean).join(" · ");
  const audit = $("audit");
  audit.replaceChildren(element("h2", "Détail des données · " + row.name));
  const warnings = [...(kind === "signal" ? row.issues : row.support_issues)];
  if (kind === "signal" && row.retrospective) warnings.push(row.retrospective);
  if (meta.warning) warnings.push(meta.warning);
  if (warnings.length) audit.append(element("p", warnings.join(" · "), "warning"));
  audit.append(element("p", "Dernier cours tracé " + format.date(data.points.at(-1)?.time) +
    " · ISIN du support " + row.isin + (row.fee ? " · Frais annuels " + format.percent(row.fee) : "") +
    (row.replication ? " · " + row.replication : "")));
  const links = element("div", undefined, "audit-links");
  const references = [
    external("Graphique externe du signal", row.signal_meta.provider === "yahoo"
      ? "https://finance.yahoo.com/quote/" + encodeURIComponent(row.signal_meta.ticker) + "/" : row.signal_meta.url),
    external("Site du support", row.issuer), external("Historique", meta.url),
    external("Graphique du support", row.support_external),
  ].filter(Boolean);
  links.append(...references, action("Exporter les cours CSV", () => csvExport(data.points, row.id + "-" + kind)));
  audit.append(links);
  if (row.proxy_option) {
    const proxy = row.proxy_option;
    const label = proxy.approved ? "Révoquer " : "Valider le proxy ";
    audit.append(element("p", "Cible " + (row.signal_name || row.signal) + " · Proxy " + proxy.ticker +
      " · Yahoo Finance · " + (proxy.has_history ? "Historique disponible" : "Historique à récupérer")));
    audit.append(action(label + proxy.ticker, () => approve(proxy.target, proxy.id, !proxy.approved)));
  }
  if (row.components.length) {
    const list = element("ul");
    for (const component of row.components) {
      const entry = element("li");
      entry.append(external(component.ticker, component.url) || element("span", component.ticker),
        document.createTextNode(" · " + format.percent(component.weight)));
      list.append(entry);
    }
    audit.append(list);
  }
  const returns = Object.entries(row.metrics.returns);
  if (!returns.length) return;
  const table = element("table");
  const head = element("tr");
  ["Horizon", "Date cible", "Clôture de départ", "Cours de départ", "Clôture finale", "Cours final", "Rendement"]
    .forEach(label => head.append(element("th", label)));
  const header = element("thead");
  header.append(head);
  const body = element("tbody");
  for (const [month, data] of returns) {
    const line = element("tr");
    [month + " m", format.date(data.target), format.date(data.start_date), exactNumber(data.start),
     format.date(data.end_date), exactNumber(data.end), format.percent(data.value)]
      .forEach(label => appendCell(line, label));
    body.append(line);
  }
  table.append(header, body);
  const wrap = element("div", undefined, "table-wrap");
  wrap.append(table);
  audit.append(wrap);
  if (envelope === "PEA") audit.append(element("p", "Volatilité annualisée " + format.percent(row.metrics.volatility)));
}

function render() {
  document.querySelectorAll(".tabs button").forEach(button => {
    button.setAttribute("aria-pressed", String(button.dataset.envelope === envelope));
  });
  const row = selected();
  renderCards();
  renderTable(row);
  renderDetails(row);
  const seen = new Set();
  const proxies = Object.values(result.envelopes).flatMap(group => group.rows)
    .filter(row => row.proxy_option?.approved || row.proxy_used).map(row => row.proxy_option)
    .filter(item => item && !seen.has(item.target) && seen.add(item.target));
  $("approval-list").replaceChildren(...proxies.map(proxy => action("Révoquer " + proxy.ticker,
    () => approve(proxy.target, proxy.id, false))));
}

async function calculate() {
  const id = ++sequence;
  updateStatus("Calcul en cours…");
  try {
    const payload = {mode: mode.value, date: mode.value === "historical" ? $("date").value : null};
    const data = await post("calculate", payload);
    if (id !== sequence) return;
    result = data;
    if (mode.value !== "historical") $("date").value = result.day;
    $("updated").textContent = result.refresh.time ? timeFormat.format(new Date(result.refresh.time)) : "Aucune tentative";
    $("archive").hidden = result.mode !== "official";
    $("archive").href = "/api/archive/" + result.day;
    const prefix = result.mode === "current" ? "Analyse uniquement · aucun arbitrage mensuel · " : "";
    updateStatus(prefix + "Coupure " + timeFormat.format(new Date(result.cutoff)) + " (Paris).");
    $("source-errors").replaceChildren(...Object.entries(result.refresh.sources || {}).filter(([, value]) => !value.ok)
      .map(([key, value]) => element("li", key + " · " + value.message)));
    render();
  } catch (error) {
    if (id === sequence) updateStatus(error.message, true);
  }
}

document.querySelectorAll(".tabs button").forEach(button => {
  button.addEventListener("click", () => selectEnvelope(button.dataset.envelope));
});
mode.addEventListener("change", () => {
  $("date").disabled = mode.value !== "historical";
  assetId = null;
  calculate();
});
$("date").addEventListener("change", () => { if ($("date").validity.valid) calculate(); });
sourceType.addEventListener("change", () => { if (result) renderDetails(selected()); });
$("refresh").addEventListener("click", async event => {
  const button = event.currentTarget;
  button.disabled = true;
  updateStatus("Actualisation des historiques en cours…");
  try {
    const report = await post("refresh", {});
    await calculate();
    const counts = Object.values(report);
    const success = counts.filter(item => item.ok).length;
    updateStatus($("status").textContent + " · " + success + "/" + counts.length +
      " sources mises à jour" + (success < counts.length ? ". Détails dans l’état des sources." : "."),
      success < counts.length);
  } catch (error) {
    updateStatus(error.message, true);
  } finally {
    button.disabled = false;
  }
});
$("import").addEventListener("submit", async event => {
  event.preventDefault();
  try {
    await post("import", new FormData(event.currentTarget));
    await calculate();
    updateStatus($("status").textContent + " · Série CSV importée.");
  } catch (error) {
    updateStatus(error.message, true);
  }
});
calculate();

