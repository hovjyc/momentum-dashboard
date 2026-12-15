"use strict";

const assert = require("node:assert/strict");
const test = require("node:test");
const {createMomentumChart} = require("../static/charts.js");

test("envelope defaults and independent chart-only toggles", () => {
  const scale = {
    subscribeVisibleLogicalRangeChange() {}, fitContent() {},
    getVisibleLogicalRange() { return null; },
  };
  const series = [];
  global.window = {LightweightCharts: {createChart() {
    return {
      addSeries(type, options) {
        const line = {
          options, writes: 0,
          applyOptions(next) { Object.assign(this.options, next); },
          setData() { this.writes++; },
        };
        series.push(line);
        return line;
      },
      timeScale() { return scale; },
      subscribeCrosshairMove() {}, applyOptions() {},
    };
  }}};
  global.document = {createElement: () => ({}), addEventListener() {}, querySelectorAll: () => []};
  global.ResizeObserver = class { observe() {} };
  const controls = [[15, "PER"], [21, "PEA"], [40, "CTO"], [175, "PEA"], [200, ""], [225, "PER"], [250, ""], [275, "CTO"]]
    .map(([period, name]) => ({
      dataset: {average: String(period), defaultEnvelopes: name}, checked: name === "PEA",
      addEventListener(type, handler) { this[type] = handler; },
    }));
  const button = {addEventListener() {}, setAttribute() {}};
  const chart = createMomentumChart({
    chart: {addEventListener() {}, style: {}, parentNode: {append() {}}},
    empty: {}, quote: {}, visible: {}, measurement: {}, averages: controls, measure: button, move: button,
  }, {date: String, number: String, percent: String});
  const visible = () => controls.filter((_, index) => series[index + 1].options.visible)
    .map(input => Number(input.dataset.average));
  assert.deepEqual(visible(), [21, 175]);
  chart.setEnvelope("PER");
  assert.deepEqual(visible(), [15, 225]);
  chart.setEnvelope("CTO");
  assert.deepEqual(visible(), [40, 275]);
  chart.setEnvelope("CTO", [200]); // Préférence de l'actif A.
  assert.deepEqual(chart.visibleAverages(), [200]);
  chart.setEnvelope("CTO", []); // Préférence de l'actif B, toutes les courbes sont masquées.
  assert.deepEqual(visible(), []);
  chart.setEnvelope("CTO", [200]);
  assert.deepEqual(visible(), [200]);
  const points = Object.freeze([Object.freeze({time: "2026-12-11", value: 120, mm15: 110, mm200: 95})]);
  chart.setData({meta: {currency: "EUR"}, points});
  controls[0].checked = true;
  controls[0].change();
  assert.deepEqual(visible(), [15, 200]);
  controls[4].checked = false;
  controls[4].change();
  assert.deepEqual(visible(), [15]);
  assert.ok(series.every(line => line.writes === 1));
  assert.equal(points[0].mm200, 95);
});
