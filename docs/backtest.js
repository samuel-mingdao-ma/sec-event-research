(() => {
  "use strict";

  const byId = id => document.getElementById(id);
  const empty = "—";
  const zone = "America/New_York";
  const timestamp = new Intl.DateTimeFormat("en-US", {
    timeZone: zone, month: "short", day: "numeric", year: "numeric",
    hour: "numeric", minute: "2-digit", timeZoneName: "short"
  });
  const entryStatus = {
    formed: "Selected", provisional: "Provisional", no_snapshot: "No eligible ranking",
    insufficient_names: "Fewer than ten names"
  };
  const exitStatus = {
    complete: "Complete", pending: "Pending", missing_prices: "Missing prices", ineligible: "Ineligible"
  };

  function el(tag, text, className) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function link(label, href) {
    if (typeof href !== "string" || !href) return null;
    const url = new URL(href, document.baseURI);
    if (url.protocol !== "https:" && url.origin !== location.origin) return null;
    const node = el("a", label);
    node.href = url.href;
    return node;
  }

  function returns(value, unit = "%") {
    if (!Number.isFinite(value)) return empty;
    const display = (value * 100).toFixed(2);
    return (display.startsWith("-") ? "−" + display.slice(1) : display) + unit;
  }

  function matrix(captionText, horizons, rows, className = "") {
    const table = el("table", null, "bt-table " + className);
    table.append(el("caption", captionText, "sr-only"));
    const header = table.createTHead().insertRow();
    for (const label of ["Holding period", ...horizons.map(h => h + (h === 1 ? " day" : " days"))]) {
      const th = el("th", label);
      th.scope = "col";
      header.append(th);
    }
    const body = table.createTBody();
    for (const [label, values, style] of rows) {
      const row = body.insertRow();
      row.className = style || "";
      const th = el("th", label);
      th.scope = "row";
      row.append(th);
      for (const value of values) row.append(el("td", value));
    }
    return table;
  }

  function disclosure(title, className) {
    const detail = el("details", null, className);
    detail.append(el("summary", title));
    return detail;
  }

  // Use one zero-centered scale per study, including when the holding period changes.
  function comparison(study, id, title) {
    const horizons = study.horizons;
    const measured = horizon => horizon.completed > 0 &&
      Number.isFinite(horizon.mean_net_return) && Number.isFinite(horizon.mean_spy_return);
    const complete = horizons.filter(measured);
    const largest = Math.max(0, ...complete.flatMap(h => [
      Math.abs(h.mean_net_return), Math.abs(h.mean_spy_return)
    ])) * 100;
    const magnitude = 10 ** Math.floor(Math.log10(largest || 1));
    const multiple = [1, 2, 4, 5, 8, 10].find(n => n * magnitude >= largest);
    const bound = (multiple || 10) * magnitude;
    const axisLabel = new Intl.NumberFormat("en-US", {maximumSignificantDigits: 3}).format(bound) + "%";
    const signed = (value, unit = "%") => (value >= 0.00005 ? "+" : "") + returns(value, unit);

    const figure = el("figure", null, "bt-comparison");
    const header = el("div", null, "bt-chart-header");
    const heading = el("h3", "Return comparison");
    heading.id = id + "-chart-title";
    figure.setAttribute("aria-labelledby", heading.id);
    const controls = el("fieldset", null, "bt-horizons");
    controls.append(el("legend", "Holding period for " + title, "sr-only"));
    header.append(heading, controls);

    const layout = el("div", null, "bt-comparison-body");
    const metric = el("div", null, "bt-comparison-metric");
    const excess = el("strong", empty, "bt-excess");
    const sample = el("p", null, "bt-chart-count");
    metric.append(el("p", "Mean excess vs. SPY", "bt-metric-label"), excess, sample);

    const plot = el("div", null, "bt-plot");
    const series = [
      {label: "Top 10 after costs", key: "mean_net_return"},
      {label: "SPY before costs", key: "mean_spy_return"}
    ].map(({label, key}, index) => {
      const row = el("div", null, "bt-plot-row");
      const track = el("div", null, "bt-track");
      track.setAttribute("aria-hidden", "true");
      const bar = el("span", null, index === 0 ? "bt-return-bar" : "bt-return-bar bt-benchmark");
      const value = el("strong", null, "bt-chart-value");
      track.append(bar);
      row.append(el("span", label, "bt-series-name"), value, track);
      plot.append(row);
      return {key, bar, value};
    });
    const axis = el("div", null, "bt-axis");
    axis.setAttribute("aria-hidden", "true");
    axis.append(el("span", "−" + axisLabel), el("span", "0%"), el("span", "+" + axisLabel));
    plot.append(axis);

    const unmeasured = el("p", null, "bt-chart-empty");
    const description = el("p", null, "sr-only");
    description.setAttribute("aria-live", "polite");
    description.setAttribute("aria-atomic", "true");
    layout.append(metric, plot, unmeasured);
    figure.append(header, layout, description);

    function select(horizon) {
      const available = measured(horizon);
      const period = horizon.sessions + (horizon.sessions === 1 ? " session" : " sessions");
      const count = horizon.completed + (horizon.completed === 1 ? " completed entry" : " completed entries");
      sample.textContent = count;
      plot.hidden = !available;
      unmeasured.hidden = available;
      if (!available) {
        excess.textContent = empty;
        const states = [];
        if (horizon.pending) states.push(horizon.pending + " pending");
        if (horizon.missing_prices) states.push(horizon.missing_prices + " missing prices");
        if (horizon.ineligible) states.push(horizon.ineligible + " ineligible");
        unmeasured.textContent = "No measured returns for this holding period." +
          (states.length ? " Entry status · " + states.join(" · ") + "." : "");
        description.textContent = period + ". " + unmeasured.textContent;
        return;
      }
      excess.replaceChildren(signed(horizon.mean_excess, ""), el("small", "pp"));
      for (const {key, bar, value} of series) {
        const result = horizon[key];
        const width = Math.min(50, Math.abs(result) * 100 / bound * 50);
        bar.style.width = width + "%";
        bar.style.left = (result < 0 ? 50 - width : 50) + "%";
        value.textContent = signed(result);
      }
      description.textContent = period + ". " + count + ". Top 10 after costs " +
        signed(horizon.mean_net_return) + ". SPY before costs " + signed(horizon.mean_spy_return) +
        ". Mean excess " + signed(horizon.mean_excess, " percentage points") + ".";
    }

    const initial = complete.length ? complete[complete.length - 1] : horizons[0];
    for (const horizon of horizons) {
      const choice = el("label");
      const radio = el("input");
      radio.type = "radio";
      radio.name = id + "-holding-period";
      radio.value = horizon.sessions;
      radio.checked = horizon === initial;
      radio.addEventListener("change", () => { if (radio.checked) select(horizon); });
      choice.append(radio, el("span", horizon.sessions + (horizon.sessions === 1 ? " session" : " sessions")));
      controls.append(choice);
    }
    select(initial);
    return figure;
  }

  function overview(study, title) {
    const panel = el("div", null, "bt-panel");
    const data = study.horizons;
    const horizons = data.map(h => h.sessions);
    const values = (key, unit) => data.map(h => returns(h[key], unit));
    panel.append(el("h3", "Mean return per entry"), matrix(title + " mean returns", horizons, [
      ["Top 10 after costs", values("mean_net_return")],
      ["SPY before costs", values("mean_spy_return")],
      ["Excess vs. SPY", values("mean_excess", " pp"), "bt-emphasis"],
      ["Beat rate", values("win_rate")],
      ["SPY after costs", values("mean_spy_net_return")],
      ["Completed entries", data.map(h => h.completed)]
    ]));
    const measured = data.filter(h => h.completed > 0);
    if (!measured.length) {
      panel.append(el("p", "No completed entries are available to measure outperformance.", "bt-note"));
    } else {
      const outcomes = measured.map(h => {
        const result = h.mean_excess > 0 ? "ahead of SPY" : h.mean_excess < 0 ? "behind SPY" : "level with SPY";
        return result + " at " + h.sessions + (h.sessions === 1 ? " session" : " sessions");
      });
      let result = "After costs, the average basket finished " + outcomes.join(", ") + ".";
      for (const horizon of measured.filter(h => h.mean_excess > 0 && h.mean_net_return < 0)) {
        result += " At " + horizon.sessions + (horizon.sessions === 1 ? " session" : " sessions") +
          ", both the basket and SPY lost value on average.";
      }
      panel.append(el("p", result, "bt-note"));
    }
    const coverage = disclosure("Entry counts by status", "bt-coverage");
    coverage.append(matrix(title + " entry counts", horizons, [
      ["Completed", data.map(h => h.completed)], ["Pending", data.map(h => h.pending)],
      ["Missing prices", data.map(h => h.missing_prices)], ["Ineligible", data.map(h => h.ineligible)]
    ]));
    panel.append(coverage);
    return panel;
  }

  function cohortDetail(cohort, horizons, historical) {
    const view = document.createDocumentFragment();
    const reasons = {
      provisional: "The selection can change until the entry cutoff.",
      no_snapshot: "No fresh ranking qualified by this session’s cutoff.",
      insufficient_names: cohort.holdings.length === 0 ? "No stocks qualified. This entry was skipped." :
        cohort.holdings.length + (cohort.holdings.length === 1 ? " stock qualified." : " stocks qualified.") + " This entry was skipped."
    };
    if (reasons[cohort.status]) view.append(el("p", reasons[cohort.status], "bt-cohort-note"));
    if (cohort.holdings.length) {
      const holdings = el("p", null, "bt-holdings");
      holdings.append(el("strong", "Rank order  "), cohort.holdings.map(h => h.symbol).join(" · "));
      view.append(holdings);
    }
    if (historical && cohort.holdings.some(h => h.evidence?.length)) {
      const evidence = disclosure("Disclosures behind this ranking", "bt-coverage");
      const list = el("ol");
      for (const holding of cohort.holdings) {
        const row = el("li");
        row.append(el("strong", holding.symbol + " "));
        for (const [i, event] of (holding.evidence || []).entries()) {
          const original = link(event.title, event.url);
          if (original) {
            if (i) row.append(" · ");
            row.append(original);
            const observed = el("time", " · " + timestamp.format(new Date(event.available_at)), "bt-evidence-time");
            observed.dateTime = event.available_at;
            row.append(observed);
          }
        }
        list.append(row);
      }
      evidence.append(list);
      view.append(evidence);
    }
    const clocks = [];
    if (cohort.ranking_as_of) clocks.push((historical ? "Signals as of " : "Scored ") + timestamp.format(new Date(cohort.ranking_as_of)));
    if (!historical && cohort.published_at) clocks.push("published " + timestamp.format(new Date(cohort.published_at)));
    clocks.push("cutoff " + timestamp.format(new Date(cohort.cutoff_at)));
    view.append(el("p", clocks.join(" · "), "bt-clock"));
    const refs = el("div", null, "bt-links");
    const evidence = link(historical ? "Reconstruction source" : "Archived ranking", cohort.source_url);
    const receipt = link("Publication receipt", cohort.proof_url);
    if (evidence) refs.append(evidence);
    if (receipt) refs.append(receipt);
    if (refs.childElementCount) view.append(refs);

    const outcomes = horizons.map(h => cohort.outcomes[h]);
    const rows = [
      ["Status", outcomes.map(o => exitStatus[o.status]), "bt-status-row"],
      ["Exit session", outcomes.map(o => o.status === "ineligible" ? empty : o.exit_date || empty)],
      ["Top 10 after costs", outcomes.map(o => returns(o.net_return))],
      ["SPY before costs", outcomes.map(o => returns(o.spy_return))],
      ["Excess vs. SPY", outcomes.map(o => returns(o.excess, " pp"))]
    ];
    if (outcomes.some(o => o.missing_symbols.length)) {
      rows.push(["Missing prices", outcomes.map(o => o.missing_symbols.join(", ") || empty)]);
    }
    view.append(matrix("Results for the " + cohort.entry_date + " entry", horizons, rows, "bt-cohort-table"));
    return view;
  }

  function history(study, id, historical) {
    const panel = el("div", null, "bt-panel");
    panel.append(el("h3", "Entry history"));
    if (!study.cohorts.length) {
      panel.append(el("p", "No entry dates are available.", "bt-note"));
      return panel;
    }
    const cohorts = [...study.cohorts].reverse();
    const horizons = study.horizons.map(h => h.sessions);
    const control = el("div", null, "bt-control");
    const label = el("label", "Entry session");
    const select = el("select");
    select.id = id + "-session";
    label.htmlFor = select.id;
    for (const [i, cohort] of cohorts.entries()) {
      const option = el("option", cohort.entry_date + " · " + entryStatus[cohort.status]);
      option.value = String(i);
      select.append(option);
    }
    control.append(label, select);
    const detail = el("div");
    detail.setAttribute("aria-live", "polite");
    const show = () => detail.replaceChildren(cohortDetail(cohorts[Number(select.value)], horizons, historical));
    select.addEventListener("change", show);
    show();
    panel.append(control, detail);
    return panel;
  }

  function provenance(study, priceSource) {
    const detail = disclosure(study.scope ? "Coverage and data sources" : "Data sources", "bt-source-details");
    if (study.scope) detail.append(el("p", study.scope, "bt-scope"));
    if (study.universe) detail.append(el("p", study.universe, "bt-scope"));
    const refs = el("div", null, "bt-links");
    for (const source of study.sources || []) {
      const a = link(source.label, source.url);
      if (a) refs.append(a);
    }
    if (priceSource) {
      if (priceSource.source_through) {
        detail.append(el("p", "Price source coverage through " + priceSource.source_through + ".", "bt-source"));
      }
      const a = link("Price source", priceSource.source_url);
      if (a) refs.append(a);
      if (priceSource.revision) detail.append(el("p", "Price data revision " + priceSource.revision, "bt-source"));
    }
    if (refs.childElementCount) detail.append(refs);
    return detail.childElementCount > 1 ? detail : null;
  }

  function renderStudy(id, study, priceSource) {
    const root = byId(id + "-results");
    const historical = id === "historical";
    const title = historical ? "Historical reconstruction" : "Published rankings";
    if (!study) {
      root.replaceChildren(el("p", "Results for this study are currently unavailable.", "bt-note"));
      return;
    }
    const fragment = document.createDocumentFragment();
    if (study.horizons.length) fragment.append(comparison(study, id, title));
    if (historical) fragment.append(el("p", study.coverage_summary || study.scope, "bt-scope"));
    if (study.cohorts.length || (study.first_session && study.last_session)) {
      const first = study.first_session || study.cohorts[0].entry_date;
      const last = study.last_session || study.cohorts[study.cohorts.length - 1].entry_date;
      const dates = first === last ? "Entry session " + first : "Entry sessions " + first + " – " + last;
      fragment.append(el("p", dates, "bt-period"));
      if (historical) {
        const formed = study.cohorts.filter(c => c.status === "formed");
        const unique = new Set(formed.flatMap(c => c.holdings.map(h => h.symbol))).size;
        let sample = formed.length + " of " + study.cohorts.length + " entry dates produced a full basket.";
        if (formed.length) {
          sample += " The baskets held " + unique + " distinct stocks";
          sample += formed.length > 1 ? " and entered between " + formed[0].entry_date + " and " +
            formed[formed.length - 1].entry_date + "." : ".";
        }
        fragment.append(el("p", sample, "bt-scope"));
      }
    }
    const grid = el("div", null, "bt-study-grid");
    grid.append(overview(study, title), history(study, id, historical));
    fragment.append(grid);
    const sourceInfo = provenance(study, priceSource);
    if (sourceInfo) fragment.append(sourceInfo);
    root.replaceChildren(fragment);
  }

  async function loadReport() {
    const status = byId("report-status");
    try {
      const response = await fetch("./data/v1/backtest.json", {cache: "no-cache"});
      if (!response.ok) throw new Error("Report unavailable");
      const report = await response.json();
      if (report.schema_version !== 1 || !report.live) throw new Error("Unsupported report");
      const clock = byId("report-time");
      clock.dateTime = report.as_of;
      clock.textContent = timestamp.format(new Date(report.as_of));
      byId("cost-bps").textContent = report.live.method.cost_bps_per_side;
      renderStudy("live", report.live, report.price_source);
      renderStudy("historical", report.historical, report.historical?.price_source);
      status.hidden = true;
    } catch {
      status.textContent = "The backtest report could not be loaded. Reload the page to try again.";
    }
  }

  loadReport();
})();
