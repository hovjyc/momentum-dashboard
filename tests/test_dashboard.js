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
      returns: {6: {value: .6}}, intermediate: {start: 100, end: 90, value: -.1,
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
  assert.match(get("cards").text, /Momentum t−12 → t−6 -10/);
  assert.ok(get("threshold").text.includes("même négatif"));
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
