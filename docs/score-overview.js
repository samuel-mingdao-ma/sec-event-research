/* Explore the scores in the published ranking snapshot. */
(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const panel = byId("score-overview");
  const bars = byId("score-bars");
  const axis = byId("score-axis");
  const cursor = byId("score-cursor");
  const evidence = byId("score-evidence");
  const compact = matchMedia("(max-width: 720px)");
  const points = new Intl.NumberFormat("en-US", {signDisplay:"exceptZero", minimumFractionDigits:2, maximumFractionDigits:2});
  let rows = [], activeIndex = 0;

  panel.open = !compact.matches;
  compact.addEventListener("change", e => { panel.open = !e.matches; });

  function choose(index) {
    if (!rows.length) return;
    bars.children[activeIndex]?.classList.remove("chosen");
    activeIndex = index;
    const row = rows[index];
    bars.children[index].classList.add("chosen");
    cursor.value = String(index + 1);
    cursor.setAttribute("aria-valuetext", "Rank " + row.rank + ", " + row.symbol + ", " + points.format(row.score) + " points");
    byId("score-position").textContent = "Rank " + row.rank + " of " + rows.length;
    evidence.textContent = row.symbol + "  " + points.format(row.score) + " pts →";
    evidence.setAttribute("aria-label", "View ranking evidence for " + row.symbol + ", score " + points.format(row.score));
    evidence.href = "./?" + new URLSearchParams({rank:row.symbol}) + "#rankings";
  }

  function message(population, text) {
    rows = [];
    byId("score-population").textContent = population;
    byId("score-placeholder").textContent = text;
    byId("score-placeholder").hidden = false;
    byId("score-explorer").hidden = true;
  }

  function render(snapshot) {
    const selected = rows[activeIndex]?.symbol;
    rows = snapshot.rows;
    if (!rows.length) {
      message("0 issuers", "No stocks have qualifying scores in this snapshot.");
      return;
    }
    // Include the zero line for one-sided and flat samples.
    const high = Math.ceil(rows.reduce((n, r) => Math.max(n, r.score), 0));
    const low = Math.floor(rows.reduce((n, r) => Math.min(n, r.score), 0));
    const max = high || (low === 0 ? 1 : 0);
    const span = max - low;
    const y = value => (max - value) / span * 100;
    bars.style.setProperty("--zero", y(0) + "%");
    // Keep the range thumb aligned with the center of the first and last bars.
    cursor.style.setProperty("--band", (100 / rows.length) + "%");
    const fragment = document.createDocumentFragment();
    for (const row of rows) {
      const band = document.createElement("i");
      band.className = row.score < 0 ? "negative" : "positive";
      band.style.setProperty("--top", y(Math.max(0, row.score)) + "%");
      band.style.setProperty("--length", (Math.abs(row.score) / span * 100) + "%");
      fragment.append(band);
    }
    bars.replaceChildren(fragment);
    axis.replaceChildren();
    for (const tick of new Set([max, 0, low])) {
      if (tick !== 0 && Math.abs(y(tick) - y(0)) < 15) continue;
      const label = document.createElement("span");
      label.textContent = tick > 0 ? "+" + tick : String(tick).replace("-", "−");
      label.style.top = y(tick) + "%";
      axis.append(label);
    }
    byId("score-population").textContent = rows.length === 1 ? "1 issuer" : "All " + rows.length + " issuers";
    byId("score-placeholder").hidden = true;
    byId("score-explorer").hidden = false;
    cursor.max = String(rows.length);
    cursor.disabled = rows.length === 1;
    choose(Math.max(0, rows.findIndex(r => r.symbol === selected)));
  }

  cursor.addEventListener("input", () => choose(Number(cursor.value) - 1));
  window.FilingDeskScoreOverview = {render, unavailable: () => message("Unavailable", "The score chart will appear when rankings are available.")};
})();
