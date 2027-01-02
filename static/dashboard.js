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
  measurement: $("measure-value"), legend: $("chart-legend"), averages: document.querySelectorAll("[data-average]"), measure: $("measure-mode"), move: $("move-mode"),
}, format);

let result = null;
let envelope = "PEA";
let assetId = null;
let sequence = 0;
let preferenceWrites = Promise.resolve();
let chartPreferences = {};
let refreshing = false;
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

function returnTooltip(data, currency) {
  if (!data) return "Rendement indisponible.";
  const startTarget = data.start_target || data.target;
  const price = value => value == null ? "—" : [exactNumber(value), currency].filter(Boolean).join(" ");
  const quotation = (date, value, target) => format.date(date) + " · " + price(value) +
    (target && target !== date ? " (cible " + format.date(target) + ")" : "");
  const calculation = data.value == null ? "Rendement indisponible." :
    exactNumber(data.end) + " / " + exactNumber(data.start) + " − 1 = " + format.percent(data.value);
  return ["Départ le " + quotation(data.start_date, data.start, startTarget),
          "Arrivée le " + quotation(data.end_date, data.end, data.end_target), calculation].join("\n");
}

function compositeTooltip(metrics, months, value, currency) {
  const returns = months.map(month => metrics.returns[month]);
  const formula = value == null ? "Composite indisponible." :
    "(" + returns.map(item => format.percent(item.value)).join(" + ") + ") / " +
    months.length + " ≈ " + format.percent(value);
  return [formula, ...months.map((month, index) =>
    month + " mois\n" + returnTooltip(returns[index], currency))].join("\n\n");
}

function adjustedTooltip(metrics, months, score, currency) {
  const composite = compositeTooltip(metrics, months, metrics.raw, currency);
  return score == null ? composite : composite + "\n\nScore ajusté = " + exactNumber(metrics.raw) +
    " / " + exactNumber(metrics.volatility) + "^0,25 = " + exactNumber(score);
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

function trendDisplay(name, metrics, row) {
  const [short, long] = (row?.selection_rules || result.rules[name]).trend;
  const windows = short === null ? [long] : [short, long];
  const values = windows.map(period => metrics["mm" + period]);
  const gap = short === null ? metrics.gap :
    values.every(value => value != null) ? values[0] / values[1] - 1 : null;
  const gapLabel = short === null ? "Écart MM" + long : "Écart MM" + short + "/MM" + long;
  return {windows, values, gap, gapLabel};
}

function renderCards() {
  $("cards").replaceChildren(...Object.entries(result.envelopes).map(([name, group]) => {
    const row = group.rows.find(item => item.id === group.winner);
    const button = action(undefined, () => selectEnvelope(name), "card");
    button.setAttribute("aria-pressed", String(name === envelope));
    button.append(element("span", name), element("strong", row ? supportTitle(row) : "Signal incomplet"));
    if (row) {
      if (row.support_meta.ticker) {
        button.append(element("span", row.support_meta.ticker + " · " + row.support_meta.currency, "sub"));
      }
      const {gap, gapLabel} = trendDisplay(name, row.metrics, row);
      const signal = name === "CTO" ? row.votes + "/3 voix" : name === "PER" ?
        "Momentum t−12 → t−6 " + format.percent(row.score) : "Momentum " + format.percent(row.metrics.raw);
      const performance = element("span", signal + " · " + gapLabel + " " + format.percent(gap), "nums");
      if (name === "PER" && row.metrics.intermediate) {
        performance.title = returnTooltip(row.metrics.intermediate, row.signal_meta.currency);
      }
      if (name === "PEA" && row.metrics.raw != null) {
        performance.title = compositeTooltip(row.metrics, row.selection_rules.months, row.metrics.raw, row.signal_meta.currency);
      }
      button.append(performance);
      button.append(element("span", group.reason, "sub"));
      if (group.execution) {
        const label = group.market_execution && group.market_execution !== group.execution ? " · séance du support " +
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
  const voters = result.rules[envelope].voters;
  const months = voters ? [1, ...voters] : result.rules[envelope].months;
  const per = envelope === "PER";
  const {windows, gapLabel} = trendDisplay(envelope, row.metrics, row);
  $("rank-envelope").textContent = envelope + (voters && result.mode === "historical" && !result.include_bitcoin ?
    " · Simulation sans Bitcoin" : "");
  $("threshold").textContent = voters ? "Seuils IB01 USD · " + voters.map(month =>
    "1/" + month + " " + format.percent(group.thresholds[month])).join(" · ") : per ?
    "Indices : meilleur composite 2/3/6/12 ajusté (α = 0,25), MM21 > MM175. " +
    "Secteurs : tous les composites 6/9/12 positifs, MM15 > MM225. " +
    "Classement final : Prix(t−6) / Prix(t−12) − 1, même négatif. Égalités : ordre de configuration." : "";
  const scoreHeadings = voters ? [...voters.map(month => "Vote 1/" + month), "Voix"] :
    per ? ["Composite de présélection", "Score ajusté (indices)", "Momentum t−12 → t−6", "Rang final"] :
    ["Momentum", ...(envelope === "PEA" ? ["Score ajusté"] : [])];
  const numericHeadings = [...months.map(month => month + " mois"), ...scoreHeadings,
                           "Cours", ...(per ? ["MM courte", "MM longue", "Écart MM courte/longue"] :
                             [...windows.map(period => "MM" + period), gapLabel])];
  const head = element("tr");
  function addHeading(label, numeric = false) {
    const heading = element("th", label, numeric ? "num" : undefined);
    heading.scope = "col";
    if (label === "Momentum" || label.startsWith("Vote 1/") || label === gapLabel) {
      heading.classList.add("metric-column");
    }
    head.append(heading);
  }
  ["Actif", "Signal utilisé", "Support"].forEach(label => addHeading(label));
  numericHeadings.forEach(label => addHeading(label, true));
  ["Statut", "Motif", "Cotation", "Source"].forEach(label => addHeading(label));
  $("rank-head").replaceChildren(head);
  const items = group.rows.map(item => {
    const line = element("tr");
    line.tabIndex = 0;
    line.setAttribute("aria-selected", String(item.id === row.id));
    if (item.id === group.winner) line.classList.add("winner");
    if (item.id === row.id) line.classList.add("active");
    const m = item.metrics;
    const currency = item.signal_meta.currency;
    const horizons = item.selection_rules.months;
    appendCell(line, item.name);
    appendCell(line, item.signal_meta.ticker).append(element("small",
      (item.proxy_used ? "Proxy validé · " : "") + item.signal_meta.currency));
    appendCell(line, supportTitle(item)).append(element("small", item.support_meta.ticker));
    months.forEach(month => {
      const measurement = m.returns[month];
      appendCell(line, format.percent(measurement?.value), "num").title = returnTooltip(measurement, currency);
    });
    if (voters) {
      for (const month of voters) {
        const score = item.scores[month];
        const vote = appendCell(line, format.percent(score), "num " + metricClass(score));
        vote.title = compositeTooltip(m, [1, month], score, currency);
        vote.append(element("small", "Rang " + format.number(item.ranks[month])));
      }
      appendCell(line, format.number(item.votes), "num");
    } else if (per) {
      const composite = appendCell(line, format.percent(m.raw), "num " + metricClass(m.raw));
      if (item.role !== "refuge") composite.title = compositeTooltip(m, horizons, m.raw, currency);
      composite.append(element("small", item.role === "refuge" ? "Refuge" :
        (item.family === "index" ? "Indice · " : "Secteur · ") + horizons.join("/") + " mois"));
      const score = appendCell(line, item.family === "index" ? format.number(item.preselection_score) : "—", "num");
      if (item.family === "index") score.title = adjustedTooltip(m, horizons, item.preselection_score, currency);
      appendCell(line, format.percent(item.score), "num " + metricClass(item.score)).title =
        returnTooltip(m.intermediate, currency);
      appendCell(line, format.number(item.final_rank), "num");
    } else {
      const composite = appendCell(line, format.percent(m.raw), "num " + metricClass(m.raw));
      const score = appendCell(line, format.number(item.score), "num");
      if (item.role !== "refuge") {
        composite.title = compositeTooltip(m, horizons, m.raw, currency);
        score.title = adjustedTooltip(m, horizons, item.score, currency);
      }
    }
    appendCell(line, format.number(m.price), "num");
    const {values, gap, windows: itemWindows} = trendDisplay(envelope, m, item);
    values.forEach((value, index) => {
      const cell = appendCell(line, format.number(value), "num");
      if (per) cell.append(element("small", "MM" + itemWindows[index]));
    });
    appendCell(line, format.percent(gap), "num " + metricClass(gap));
    const status = item.id === group.winner ? "Sélectionné" : item.role === "refuge" ? "Refuge" :
      item.eligible === null ? "Incomplet" : per && item.eligible ?
        (item.finalist ? "Finaliste" : "Admissible · non présélectionné") : item.eligible ? "Admissible" : "Non admissible";
    appendCell(line).append(element("span", status, "badge"));
    const reasons = [...new Set([...item.issues, ...item.reasons])].join(" · ") || "—";
    appendCell(line, reasons, "rank-reason");
    const quotation = appendCell(line, format.date(m.date), "rank-date");
    if (item.signal_meta.intraday_at) quotation.append(element("small", "En séance"));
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

function csvExport({points, meta}, name) {
  const periods = Array.from(document.querySelectorAll("[data-average]"), input => "mm" + input.dataset.average);
  const fields = ["mm200", ...periods.filter(key => key !== "mm200")];
  const rows = [["date", "close", ...fields, "provisional"].join(","), ...points.map((point, index) =>
    [point.time, point.value, ...fields.map(key => point[key] ?? ""),
      Boolean(meta.intraday_at && index === points.length - 1)].join(","))];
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

function applyChartPreference(row) {
  const defaults = envelope === "PER" ? row.selection_rules.trend : undefined;
  chart.setEnvelope(envelope, chartPreferences[envelope + "/" + row.id] ?? defaults);
}

function saveChartPreference(periods) {
  if (!result) return;
  const row = selected();
  const key = envelope + "/" + row.id;
  const payload = {envelope, asset: row.id, periods};
  if (periods === null) delete chartPreferences[key];
  else chartPreferences[key] = periods;
  preferenceWrites = preferenceWrites.then(() => post("chart-preference", payload))
    .catch(error => updateStatus(error.message, true));
}

function renderDetails(row) {
  applyChartPreference(row);
  const kind = sourceType.value;
  const data = result.charts[row.chart_ids[kind]];
  chart.setData(data);
  const meta = data.meta;
  $("asset-title").textContent = kind === "signal" ? row.name : supportTitle(row);
  const adjustment = meta.adjustment || (meta.adjusted ? "Clôture ajustée des dividendes" : "Clôture publiée");
  $("asset-subtitle").textContent = [meta.ticker, meta.currency, adjustment, meta.source,
                                      meta.intraday_at ? "En séance · relevé " + timeFormat.format(new Date(meta.intraday_at)) : "",
                                      kind === "signal" && row.proxy_used ? "Proxy validé" : ""].filter(Boolean).join(" · ");
  const audit = $("audit");
  audit.replaceChildren(element("h2", "Détail des données · " + row.name));
  const warnings = [...(kind === "signal" ? row.issues : row.support_issues)];
  if (kind === "signal" && row.retrospective) warnings.push(row.retrospective);
  if (meta.warning) warnings.push(meta.warning);
  if (warnings.length) audit.append(element("p", warnings.join(" · "), "warning"));
  if (kind === "signal" && row.reasons.length) {
    const reasons = element("ul");
    for (const reason of row.reasons) reasons.append(element("li", reason));
    audit.append(reasons);
  }
  audit.append(element("p", "Dernier cours tracé " + format.date(data.points.at(-1)?.time) +
    (row.isin ? " · ISIN du support " + row.isin : " · Support UCITS à sélectionner") + (row.fee ? " · Frais annuels " + format.percent(row.fee) : "") +
    (row.replication ? " · " + row.replication : "")));
  const links = element("div", undefined, "audit-links");
  const references = [
    external("Graphique externe du signal", row.signal_meta.provider === "yahoo"
      ? "https://finance.yahoo.com/quote/" + encodeURIComponent(row.signal_meta.ticker) + "/" : row.signal_meta.url),
    external("Site du support", row.issuer), external("Historique", meta.url),
    external("Graphique du support", row.support_external),
  ].filter(Boolean);
  links.append(...references, action("Exporter les cours CSV", () => csvExport(data, row.id + "-" + kind)));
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
  if (envelope === "PER") {
    const m = row.metrics;
    const intermediate = m.intermediate;
    audit.append(element("p", "Présélection " + (row.family === "index" ? "indice" : "secteur") +
      " : moyenne des rendements " + row.selection_rules.months.join("/") + " mois = " + exactNumber(m.raw) +
      " (" + format.percent(m.raw) + ")" +
      (row.family === "index" ? " ; score ajusté = composite / volatilité^0,25 = " + exactNumber(row.preselection_score) :
        " ; sans ajustement de volatilité") + "; " + (row.eligible === null ? "données incomplètes" :
        row.eligible ? "admissible" : "non admissible") +
      (row.eligible ? row.finalist ? " ; retenu au classement final" : " ; non retenu à la présélection" : "")));
    if (intermediate) {
      audit.append(element("p", "Momentum intermédiaire : Prix(t−6 mois) / Prix(t−12 mois) − 1 = " +
        exactNumber(intermediate.end) + " / " + exactNumber(intermediate.start) + " − 1 = " +
        exactNumber(intermediate.value) + " (" + format.percent(intermediate.value) + "). " +
        "Cible t−12 : " + format.date(intermediate.start_target) + ", observation : " + format.date(intermediate.start_date) +
        " ; cible t−6 : " + format.date(intermediate.end_target) + ", observation : " + format.date(intermediate.end_date) +
        ". Devise native : " + row.signal_meta.currency + ". Aucun filtre de positivité sur ce score. " +
        "Rang final : " + format.number(row.final_rank) + "."));
    }
  }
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
     format.date(data.end_date), exactNumber(data.end)]
      .forEach(label => appendCell(line, label));
    appendCell(line, format.percent(data.value)).title = returnTooltip(data, row.signal_meta.currency);
    body.append(line);
  }
  table.append(header, body);
  const wrap = element("div", undefined, "table-wrap");
  wrap.append(table);
  audit.append(wrap);
  if (envelope === "PEA" || envelope === "PER" && row.family === "index") {
    audit.append(element("p", "Volatilité annualisée sur 63 rendements logarithmiques (252 séances) " +
      exactNumber(row.metrics.volatility) + " (" + format.percent(row.metrics.volatility) + ")"));
  }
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
    const historical = mode.value === "historical";
    const payload = {mode: mode.value, date: historical ? $("date").value : null,
                     include_bitcoin: !historical || !$("exclude-bitcoin").checked};
    const data = await post("calculate", payload);
    if (id !== sequence) return;
    if (!result) chartPreferences = data.chart_preferences || {};
    result = data;
    if (mode.value !== "historical") $("date").value = result.day;
    $("updated").textContent = result.refresh.time ? timeFormat.format(new Date(result.refresh.time)) : "Aucune tentative";
    $("archive").hidden = result.mode !== "official";
    $("archive").href = "/api/archive/" + result.day;
    const prefix = result.mode === "current" ?
      "Analyse indicative · les cours en séance peuvent être différés · " : "";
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
  $("simulation-control").hidden = mode.value !== "historical";
  assetId = null;
  if (mode.value === "current") calculate().then(refreshCurrent);
  else calculate();
});
$("date").addEventListener("change", () => { if ($("date").validity.valid) calculate(); });
$("exclude-bitcoin").addEventListener("change", () => { assetId = null; calculate(); });
document.querySelectorAll("[data-average]").forEach(input => {
  input.addEventListener("change", () => saveChartPreference(chart.visibleAverages()));
});
$("reset-averages").addEventListener("click", () => {
  if (!result) return;
  saveChartPreference(null);
  applyChartPreference(selected());
});
sourceType.addEventListener("change", () => { if (result) renderDetails(selected()); });
async function refreshData(recent) {
  if (refreshing) return;
  refreshing = true;
  const button = $("refresh");
  button.disabled = true;
  const startingMode = mode.value;
  if (!recent) updateStatus("Actualisation des historiques en cours…");
  try {
    const report = await post("refresh", {recent});
    if (mode.value !== startingMode) return;
    await calculate();
    const counts = Object.values(report);
    const success = counts.filter(item => item.ok).length;
    updateStatus($("status").textContent + " · " + success + "/" + counts.length +
      " sources mises à jour" + (success < counts.length ? ". Détails dans l’état des sources." : "."),
      success < counts.length);
  } catch (error) {
    if (mode.value === startingMode) updateStatus(error.message, true);
  } finally {
    refreshing = false;
    button.disabled = false;
  }
}

function refreshCurrent() {
  if (mode.value === "current" && !document.hidden) return refreshData(true);
}

$("refresh").addEventListener("click", () => refreshData(false));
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
calculate().then(refreshCurrent);
setInterval(refreshCurrent, 5 * 60 * 1000);

