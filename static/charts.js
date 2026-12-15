"use strict";

function measurePrices(first, last) {
  return {start: first, end: last, absolute: last.value - first.value,
          relative: last.value / first.value - 1};
}

if (typeof module !== "undefined") module.exports = {measurePrices, createMomentumChart};

function createMomentumChart(elements, format) {
  const box = elements.chart;
  const empty = elements.empty;
  if (!window.LightweightCharts) {
    empty.textContent = "Le fichier Lightweight Charts est introuvable.";
    empty.hidden = false;
    return {setData() {}, setEnvelope() {}, visibleAverages() { return []; }};
  }
  const lib = window.LightweightCharts;
  const chart = lib.createChart(box, {
    autoSize: true,
    layout: {background: {color: "#121b26"}, textColor: "#a6b6cc", attributionLogo: false},
    grid: {vertLines: {color: "#1d2b3b"}, horzLines: {color: "#1d2b3b"}},
    rightPriceScale: {borderColor: "#2b3c50"},
    timeScale: {borderColor: "#2b3c50", rightOffset: 1},
    localization: {locale: "fr-FR"},
    handleScroll: false, handleScale: false,
  });
  const priceColor = "#91beff";
  const price = chart.addSeries(lib.AreaSeries, {
    lineColor: priceColor, topColor: "rgba(120,176,255,.32)", bottomColor: "rgba(120,176,255,.015)",
    lineWidth: 2, priceLineVisible: false,
  });
  const colors = {15: "#f7e478", 21: "#ffab91", 40: "#f58ed3", 175: "#b894ff",
                  200: "#ffcb81", 225: "#73d9b3", 250: "#80d9ee", 275: "#a9da7f"};
  const averages = Array.from(elements.averages, input => {
    const period = input.dataset.average;
    const series = chart.addSeries(lib.LineSeries, {
      color: colors[period], lineWidth: 1, priceLineVisible: false, lastValueVisible: false,
      visible: input.checked,
    });
    input.addEventListener("change", () => {
      series.applyOptions({visible: input.checked});
      describe(quotePoint);
      renderLegend();
    });
    return {input, series, key: "mm" + period, color: colors[period], hasPoints: false};
  });
  const scale = chart.timeScale();
  const overlay = document.createElement("div");
  overlay.className = "measure-window";
  overlay.hidden = true;
  box.parentNode.append(overlay);
  let points = [];
  let byDate = new Map();
  let selected = null;
  let pointer = null;
  let initialX = 0;
  let measure = true;
  let range = "1y";
  let currency = "";
  let quotePoint = null;

  function describe(point) {
    quotePoint = point;
    if (!point) {
      elements.quote.textContent = "—";
      return;
    }
    const units = currency ? " " + currency : "";
    const levels = averages.filter(({input}) => input.checked).map(({key}) =>
      key.toUpperCase() + " " + format.number(point[key]) + (point[key] == null ? "" : units));
    elements.quote.textContent = [format.date(point.time), format.number(point.value) + units, ...levels].join(" · ");
  }

  function renderLegend() {
    const legend = elements.legend;
    if (!legend) return;
    legend.hidden = points.length === 0;
    const entries = [{label: "Cours", color: priceColor}, ...averages
      .filter(({input, hasPoints}) => input.checked && hasPoints)
      .map(({key, color}) => ({label: key.toUpperCase(), color}))];
    legend.replaceChildren(...entries.map(({label, color}) => {
      const item = document.createElement("li");
      item.textContent = label;
      item.style.setProperty("--series-color", color);
      return item;
    }));
  }

  function signed(value, formatter) {
    return (value > 0 ? "+" : "") + formatter(value);
  }

  function renderSelection() {
    if (!selected) {
      overlay.hidden = true;
      elements.measurement.textContent = "";
      return;
    }
    const [start, end] = [...selected].sort((a, b) => a - b);
    const result = measurePrices(points[start], points[end]);
    const x1 = scale.logicalToCoordinate(start);
    const x2 = scale.logicalToCoordinate(end);
    const width = scale.width();
    overlay.hidden = x1 === null || x2 === null || x2 < 0 || x1 > width || start === end;
    overlay.style.left = Math.max(0, x1) + "px";
    overlay.style.width = Math.max(0, Math.min(width, x2) - Math.max(0, x1)) + "px";
    overlay.style.height = (box.clientHeight - scale.height()) + "px";
    elements.measurement.className = result.relative > 0 ? "up" : result.relative < 0 ? "down" : "";
    const units = currency ? " " + currency : "";
    elements.measurement.textContent = format.date(result.start.time) + " (" + format.number(result.start.value) +
      units + ") → " + format.date(result.end.time) + " (" + format.number(result.end.value) + units + ") · " +
      signed(result.absolute, format.number) + units + " · " + signed(result.relative, format.percent);
  }

  function renderVisible() {
    const visible = scale.getVisibleLogicalRange();
    const first = visible ? points[Math.max(Math.ceil(visible.from), 0)] : null;
    const last = visible ? points[Math.min(Math.floor(visible.to), points.length - 1)] : null;
    elements.visible.textContent = first && last
      ? "Période visible " + signed(measurePrices(first, last).relative, format.percent) : "";
    renderSelection();
  }

  function setRange(name) {
    range = name;
    if (points.length < 2 || name === "all") {
      scale.fitContent();
    } else {
      const last = new Date(points.at(-1).time + "T00:00:00Z");
      const months = {"1m": 1, "3m": 3, "6m": 6, "1y": 12, "2y": 24, "5y": 60};
      const start = new Date(last);
      if (name === "ytd") {
        start.setUTCMonth(0, 1);
      } else {
        const day = start.getUTCDate();
        start.setUTCMonth(start.getUTCMonth() - months[name], 1);
        const limit = new Date(Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 0)).getUTCDate();
        start.setUTCDate(Math.min(day, limit));
      }
      const iso = start.toISOString().slice(0, 10);
      const index = points.findIndex(point => point.time >= iso);
      scale.setVisibleLogicalRange({from: Math.max(0, Math.min(index, points.length - 2)),
                                    to: points.length - 1 + .6});
    }
    document.querySelectorAll("[data-range]").forEach(button => {
      button.setAttribute("aria-pressed", String(button.dataset.range === range));
    });
    renderVisible();
  }

  function clear() {
    selected = null;
    renderSelection();
  }

  function pointerIndex(event) {
    const x = event.clientX - box.getBoundingClientRect().left;
    if (event.type === "pointerdown" && (x < 0 || x > scale.width() ||
        event.clientY - box.getBoundingClientRect().top > box.clientHeight - scale.height())) return null;
    const logical = scale.coordinateToLogical(Math.min(Math.max(0, x), scale.width()));
    return logical === null ? null : Math.max(0, Math.min(points.length - 1, Math.round(logical)));
  }

  box.addEventListener("pointerdown", event => {
    if (!measure || event.button !== 0 || !points.length) return;
    const index = pointerIndex(event);
    if (index === null) return;
    event.preventDefault();
    initialX = event.clientX;
    pointer = {id: event.pointerId, start: index};
    box.setPointerCapture(event.pointerId);
  });
  box.addEventListener("pointermove", event => {
    if (pointer?.id !== event.pointerId || Math.abs(event.clientX - initialX) < 3) return;
    event.preventDefault();
    const end = pointerIndex(event);
    if (end === null) return;
    selected = [pointer.start, end];
    renderSelection();
  });
  for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
    box.addEventListener(type, event => {
      if (pointer?.id === event.pointerId) pointer = null;
    });
  }
  box.addEventListener("dblclick", clear);
  document.addEventListener("keydown", event => { if (event.key === "Escape") clear(); });
  chart.subscribeCrosshairMove(event => describe(byDate.get(event.time) || points.at(-1)));
  scale.subscribeVisibleLogicalRangeChange(renderVisible);
  const resize = new ResizeObserver(renderVisible);
  resize.observe(box);
  document.querySelectorAll("[data-range]").forEach(button => {
    button.addEventListener("click", () => setRange(button.dataset.range));
  });
  function mode(value) {
    measure = value;
    chart.applyOptions({handleScroll: !value, handleScale: !value});
    elements.measure.setAttribute("aria-pressed", String(value));
    elements.move.setAttribute("aria-pressed", String(!value));
    box.style.cursor = value ? "crosshair" : "grab";
  }
  elements.measure.addEventListener("click", () => mode(true));
  elements.move.addEventListener("click", () => mode(false));
  mode(true);

  return {
    visibleAverages() {
      return averages.filter(({input}) => input.checked).map(({input}) => Number(input.dataset.average));
    },
    setEnvelope(name, periods) {
      for (const {input, series} of averages) {
        input.checked = periods == null ? input.dataset.defaultEnvelopes.trim().split(/\s+/).includes(name) :
          periods.includes(Number(input.dataset.average));
        series.applyOptions({visible: input.checked});
      }
      describe(quotePoint);
      renderLegend();
    },
    setData(data) {
      clear();
      currency = data.meta.adjustment === "Indice de portefeuille" ? "pts" :
        ["Total Return", "Net Total Return"].includes(data.meta.adjustment) ? "pts (" + data.meta.currency + ")" : data.meta.currency;
      points = data.points;
      byDate = new Map(points.map(point => [point.time, point]));
      price.setData(points.map(({time, value}) => ({time, value})));
      for (const average of averages) {
        const {series, key} = average;
        const values = points.filter(point => point[key] != null).map(point => ({time: point.time, value: point[key]}));
        series.setData(values);
        average.hasPoints = values.length > 0;
      }
      renderLegend();
      empty.hidden = Boolean(points.length);
      empty.textContent = "Aucun cours exploitable pour cette série à la date choisie.";
      describe(points.at(-1));
      setRange(range);
    },
  };
}

