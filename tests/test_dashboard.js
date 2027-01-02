"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const vm = require("node:vm");

// DOM minimal : les assertions portent sur les textes et cellules réellement rendus.
class Element {
  constructor() {
    this.children = [];
    this.textContent = "";
    this.classList = {add() {}, toggle() {}};
    this.value = "signal";
  }
  append(...items) { this.children.push(...items); }
  replaceChildren(...items) { this.children = items; }
  addEventListener() {}
  setAttribute() {}
  get text() { return this.textContent + this.children.map(item => item.text ?? item).join(" "); }
}

function fixture() {
  const nodes = new Map();
  const get = id => {
    if (!nodes.has(id)) nodes.set(id, new Element());
    return nodes.get(id);
  };
  const chartCalls = [];
  const context = vm.createContext({
    document: {getElementById: get, querySelector: () => ({content: "token"}),
      querySelectorAll: () => [], createElement: () => new Element()},
    createMomentumChart: () => ({setEnvelope: (...args) => chartCalls.push(args), setData() {}}),
    fetch: () => new Promise(() => {}), setInterval() {}, Intl, Date,
  });
  vm.runInContext(fs.readFileSync(require.resolve("../static/dashboard.js"), "utf8"), context);
  const asset = (id, family, trend, finalist, rank) => ({
    id, name: id, family, finalist, final_rank: rank, eligible: true, score: -.1,
    preselection_score: .42, selection_rules: {trend, months: family === "index" ? [2, 3, 6, 12] : [6, 9, 12]},
    support_meta: {ticker: "support", currency: "EUR"}, signal_meta: {ticker: id, currency: "USD"},
    metrics: {raw: .2, volatility: .05, price: 150, mm21: 110, mm175: 100, mm15: 120, mm225: 100,
      returns: Object.fromEntries((family === "index" ? [2, 3, 6, 12] : [6, 9, 12]).map(month => [month, {
        target: "2026-06-29", start_date: "2026-06-26", start: 100.125,
        end_date: "2026-12-29", end: 160.20, value: .6,
      }])), intermediate: {start: 100, end: 90, value: -.1,
        start_target: "2025-12-29", end_target: "2026-06-29", start_date: "2025-12-26", end_date: "2026-06-29"}},
    reasons: finalist ? [] : ["Indice admissible non retenu à la présélection"],
    issues: [], support_issues: [], components: [], chart_ids: {signal: id},
  });
  const index = asset("indice", "index", [21, 175], false, null);
  const sector = asset("or", "sector", [15, 225], true, 1);
  const result = {rules: {PER: {months: [2, 3, 6, 9, 12]}}, envelopes: {
    PER: {winner: "or", rows: [sector, index], reason: "Meilleur momentum intermédiaire"}},
    charts: {indice: {points: [], meta: {}}, or: {points: [], meta: {}}}};
  context.input = result;
  vm.runInContext("result = input; envelope = 'PER';", context);
  return {context, get, chartCalls};
}

test("PER table exposes family rules, final ranking and unselected admissible index", () => {
  const {context, get} = fixture();
  vm.runInContext("renderTable(result.envelopes.PER.rows[0]); renderCards();", context);
  const headings = get("rank-head").text;
  for (const text of ["2 mois", "3 mois", "6 mois", "9 mois", "12 mois", "Score ajusté (indices)",
    "Momentum t−12 → t−6", "Rang final", "MM courte", "MM longue"]) assert.ok(headings.includes(text), text);
  const rows = get("rank-body").children;
  assert.ok(rows[0].text.includes("Secteur · 6/9/12 mois"));
  assert.ok(rows[0].text.includes("MM15") && rows[0].text.includes("MM225"));
  assert.ok(rows[1].text.includes("Indice · 2/3/6/12 mois"));
  assert.ok(rows[1].text.includes("MM21") && rows[1].text.includes("MM175"));
  assert.ok(rows[1].text.includes("Admissible · non présélectionné"));
  assert.ok(!rows[1].text.includes("Non admissible"));
  assert.equal(rows[0].children.length, get("rank-head").children[0].children.length);
  assert.equal(rows[1].children.length, rows[0].children.length);
  assert.match(rows[0].children[5].title, /Départ le 26 juin 2026 · 100,125 USD \(cible 29 juin 2026\)/);
  assert.match(rows[0].children[5].title, /Arrivée le 29 déc\. 2026 · 160,2 USD/);
  assert.match(rows[0].children[5].title, /160,2 \/ 100,125 − 1 = 60/);
  assert.equal(rows[0].children[3].title, "Rendement indisponible.");
  assert.match(rows[0].children[10].title, /90 \/ 100 − 1 = -10/);
  assert.match(get("cards").text, /Momentum t−12 → t−6 -10/);
  assert.ok(get("threshold").text.includes("même négatif"));
});

test("CTO vote tooltips expose the two calendar returns and their average", () => {
  const {context, get} = fixture();
  vm.runInContext(`
    envelope = "CTO";
    result.rules.CTO = {voters: [8, 9, 10], trend: [40, 275]};
    const oil = {...result.envelopes.PER.rows[0], votes: 2, ranks: {9: 1}, scores: {9: .0309}};
    oil.metrics.returns = {
      1: {start_date: "2026-11-30", start: 137.47, end_date: "2026-12-31", end: 136.25, value: -.0089},
      9: {start_date: "2026-03-31", start: 127.25, end_date: "2026-12-31", end: 136.25, value: .0707}
    };
    result.envelopes.CTO = {rows: [oil], winner: oil.id, thresholds: {8: 0, 9: 0, 10: 0}};
    renderTable(oil);
  `, context);
  const cells = get("rank-body").children[0].children;
  assert.match(cells[8].title, /\/ 2 ≈ 3,09/);
  assert.match(cells[8].title, /136,25 \/ 137,47 − 1/);
  assert.match(cells[8].title, /136,25 \/ 127,25 − 1/);
  assert.match(cells[7].title, /Composite indisponible/);
});

test("PER details expose exact intermediate anchors and family chart defaults", () => {
  const {context, get, chartCalls} = fixture();
  vm.runInContext("renderDetails(result.envelopes.PER.rows[1]);", context);
  assert.deepEqual(Array.from(chartCalls.at(-1)[1]), [21, 175]);
  assert.ok(get("audit").text.includes("90 / 100 − 1"));
  assert.ok(get("audit").text.includes("Aucun filtre de positivité"));
  assert.ok(get("audit").text.includes("Devise native : USD"));
  assert.ok(get("audit").text.includes("63 rendements logarithmiques"));
  assert.ok(get("audit").text.includes("non retenu à la présélection"));
  vm.runInContext("renderDetails(result.envelopes.PER.rows[0]);", context);
  assert.deepEqual(Array.from(chartCalls.at(-1)[1]), [15, 225]);
  assert.ok(get("audit").text.includes("sans ajustement de volatilité"));
  assert.ok(!get("audit").text.includes("63 rendements logarithmiques"));
  vm.runInContext("chartPreferences['PER/or'] = []; applyChartPreference(result.envelopes.PER.rows[0]);", context);
  assert.equal(chartCalls.at(-1)[1].length, 0); // Une préférence vide reste prioritaire.
  vm.runInContext("delete chartPreferences['PER/or']; applyChartPreference(result.envelopes.PER.rows[0]);", context);
  assert.deepEqual(Array.from(chartCalls.at(-1)[1]), [15, 225]);
});
