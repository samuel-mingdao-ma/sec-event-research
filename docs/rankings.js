(() => {
  "use strict";

  const find = id => document.getElementById(id);
  const board = find("rank-board");
  const filter = find("rank-filter");
  const sourceFilter = find("rank-source-filter");
  const refresh = find("rank-refresh");
  const pageSize = 6;
  const eventLabels = {
    buyback: "Share repurchase", dividend_up: "Dividend increase", dividend_down: "Dividend cut",
    guidance_up: "Revenue guidance raised", guidance_down: "Revenue guidance lowered",
    contract_award: "Contract award", fda_approval: "FDA approval", fda_rejection: "FDA rejection",
    bankruptcy: "Bankruptcy filing", default: "Debt default", delisting: "Delisting determination"
  };
  const refreshPeriod = 15 * 60 * 1000;
  const eastern = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", month: "short", day: "numeric", year: "numeric",
    hour: "numeric", minute: "2-digit", timeZoneName: "short"
  });
  const pointsFormat = new Intl.NumberFormat("en-US", {
    signDisplay: "exceptZero", minimumFractionDigits: 2, maximumFractionDigits: 2
  });
  const openedSymbols = new Set();
  let missingRank = "";
  let snapshot;
  let page = 0;
  let inFlight = false;
  let lastRequested = 0;

  function node(tag, text, className) {
    const item = document.createElement(tag);
    if (text != null) item.textContent = text;
    if (className) item.className = className;
    return item;
  }

  function formattedTime(value) {
    const millis = Date.parse(value);
    return Number.isFinite(millis) ? eastern.format(millis) : "unavailable";
  }

  function timeLabel(label, value) {
    const wrap = node("span", label + " ");
    const time = node("time", formattedTime(value));
    time.dateTime = value;
    wrap.append(time);
    return wrap;
  }

  function safeLink(value, label) {
    if (typeof value !== "string" || !value) return null;
    try {
      const url = new URL(value);
      if (!["https:", "http:"].includes(url.protocol) || url.username || url.password) return null;
      const link = node("a", label);
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      return link;
    } catch {
      return null;
    }
  }

  function sourceLink(parent, url, label) {
    const link = safeLink(url, label);
    if (link) parent.append(link);
  }

  function points(value, withUnit = false) {
    const className = value > 0 ? "rank-positive" : value < 0 ? "rank-negative" : "";
    const label = pointsFormat.format(value) + (withUnit ? " pts" : "");
    const item = node("span", label, withUnit ? "rank-event-points" : "rank-points");
    if (className) item.classList.add(className);
    return item;
  }

  function renderEvidence(event) {
    const item = node("li");
    const top = node("div", null, "rank-event-top");
    top.append(node("h3", eventLabels[event.category] || event.title), points(event.points, true));
    const meta = node("p", null, "rank-meta");
    const source = event.kind === "sec" ? "SEC filing" : "Press release";
    meta.append(node("span", event.publisher ? source + " · " + event.publisher : source));
    if (Number.isFinite(event.base_points)) meta.append(node("span", "Base weight " + pointsFormat.format(event.base_points) + " pts"));
    if (event.published_at) meta.append(timeLabel("Published", event.published_at));
    if (event.available_at) meta.append(timeLabel("First available to Filing Desk", event.available_at));
    const links = node("p", null, "rank-source-links");
    if (event.kind === "sec") sourceLink(links, event.url, "Read SEC filing");
    if (event.original_url && event.original_url !== event.url) sourceLink(links, event.original_url, "Publisher’s copy");
    if (event.prior_url && event.prior_url !== event.url) sourceLink(links, event.prior_url, "Prior filing");
    item.append(top);
    if (event.kind === "news") {
      const headline = safeLink(event.url, event.title);
      if (headline) {
        const line = node("p", null, "rank-event-headline");
        line.append(headline);
        item.append(line);
      }
    }
    item.append(node("p", event.reason), meta, links);
    if (event.corroboration?.length) {
      const sources = node("ul", null, "rank-corroboration");
      for (const other of event.corroboration) {
        const link = safeLink(other.url, other.title || other.publisher || "Source");
        if (!link) continue;
        const li = node("li");
        li.append(link);
        if (other.publisher) li.append(" · " + other.publisher);
        if (other.published_at) li.append(" · ", timeLabel("Published", other.published_at));
        sources.append(li);
      }
      if (sources.childElementCount) {
        item.append(node("p", "Other reports on this topic · no additional points", "rank-meta"), sources);
      }
    }
    return item;
  }

  function profileLink(symbol, label) {
    const link = node("a", label);
    link.href = "./stocks.html?" + new URLSearchParams({symbol});
    return link;
  }

  function sourceKinds(row) {
    const kinds = new Set();
    for (const event of row.events) {
      kinds.add(event.kind);
      for (const other of event.corroboration || []) kinds.add(other.kind);
    }
    return kinds;
  }

  function driver(row) {
    const lead = row.events.reduce((best, event) => Math.abs(event.points) > Math.abs(best.points) ? event : best);
    const labels = [...new Set([lead, ...row.events].map(event => eventLabels[event.category]).filter(Boolean))];
    const kinds = sourceKinds(row);
    const sources = [["sec", "SEC filing"], ["news", "Company news"]]
      .filter(([kind]) => kinds.has(kind)).map(([, label]) => label);
    const box = node("span", null, "rank-driver");
    const meta = node("span", null, "rank-driver-meta");
    if (labels.length) {
      const visible = labels.slice(0, 2).join(" · ");
      meta.append(node("strong", visible + (labels.length > 2 ? " +" + (labels.length - 2) : ""), "rank-signal"));
    }
    if (sources.length) meta.append(node("span", sources.join(" + "), "rank-driver-sources"));
    const explanation = lead.kind === "sec" ? lead.reason || lead.title : lead.title;
    box.append(meta, node("span", explanation, "rank-driver-text"));
    return box;
  }

  function renderRow(row, opened) {
    const details = node("details", null, "rank-row");
    details.dataset.symbol = row.symbol;
    details.open = opened;
    const summary = node("summary", null, "rank-grid");
    const issuer = node("span", null, "rank-issuer");
    issuer.append(node("strong", row.symbol, "rank-ticker"), node("span", row.name, "rank-company"));
    const caret = node("span", null, "rank-caret");
    caret.setAttribute("aria-hidden", "true");
    summary.append(node("span", row.rank, "rank-position"), issuer, driver(row),
      points(row.score), caret, node("span", ". Score breakdown and sources.", "sr-only"));
    const detail = node("div", null, "rank-detail");
    const profiles = node("div", null, "rank-profile-links");
    profiles.append(profileLink(row.symbol, row.symbol + " market data and news"));
    for (const other of row.other_symbols || []) {
      if (typeof other === "string" && other !== row.symbol) profiles.append(profileLink(other, other + " share class"));
    }
    const permalink = node("a", "Link to " + row.symbol + " ranking");
    permalink.href = "./?" + new URLSearchParams({rank:row.symbol}) + "#rankings";
    profiles.append(permalink);
    const events = node("ul", null, "rank-evidence");
    events.setAttribute("aria-label", "Scored events for " + row.symbol);
    for (const event of row.events) events.append(renderEvidence(event));
    detail.append(profiles, events);
    details.append(summary, detail);
    return details;
  }

  function filtered() {
    const kind = sourceFilter?.value || "all";
    return snapshot.rows.filter(row => {
      if (filter.value === "positive" && row.score <= 0) return false;
      if (filter.value === "negative" && row.score >= 0) return false;
      return kind === "all" || sourceKinds(row).has(kind);
    });
  }

  function renderBoard() {
    for (const item of board.querySelectorAll(".rank-row")) {
      if (item.open) openedSymbols.add(item.dataset.symbol);
      else openedSymbols.delete(item.dataset.symbol);
    }
    const rows = filtered();
    const count = rows.length;
    page = Math.min(page, Math.max(0, Math.ceil(count / pageSize) - 1));
    const start = page * pageSize;
    const visible = rows.slice(start, start + pageSize);
    if (visible.length) {
      const columns = node("div", null, "rank-grid rank-columns");
      columns.setAttribute("aria-hidden", "true");
      columns.append(node("span", "Rank"), node("span", "Stock"), node("span", "Why it ranks", "rank-driver-label"),
        node("span", "Score", "rank-score-label"));
      board.replaceChildren(columns, ...visible.map(row => renderRow(row, openedSymbols.has(row.symbol))));
    } else {
      const empty = node("div", null, "empty rank-empty");
      const hasFilters = filter.value !== "all" || (sourceFilter && sourceFilter.value !== "all");
      empty.append(node("p", hasFilters ? "No ranked stocks match these filters." : "No qualifying stock signals in this window."));
      if (hasFilters) {
        const clear = node("button", "Clear filters", "rank-clear");
        clear.type = "button";
        clear.addEventListener("click", () => {
          filter.value = "all";
          if (sourceFilter) sourceFilter.value = "all";
          page = 0;
          renderBoard();
          filter.focus();
        });
        empty.append(clear);
      }
      board.replaceChildren(empty);
    }
    find("rank-count").textContent = count
      ? (start + 1) + "–" + (start + visible.length) + " of " + count + " ranked " + (count === 1 ? "issuer" : "issuers")
      : "0 ranked issuers";
    find("rank-pagination").hidden = !count;
    find("rank-prev").disabled = page === 0;
    find("rank-next").disabled = start + visible.length >= count;
  }

  function notice(message) {
    const notes = [];
    if (message) notes.push(message);
    if (missingRank) notes.push(missingRank + " has no qualifying entry in this ranking.");
    if (snapshot) {
      if (Date.now() - Date.parse(snapshot.as_of) > refreshPeriod * 4) notes.push("These rankings are over an hour old.");
      if (snapshot.news.status === "cached") notes.push("The latest news request failed. Scores use previously collected releases.");
      if (snapshot.news.status === "unavailable") notes.push("News data is unavailable for this snapshot.");
      if (snapshot.news.truncated) notes.push("News coverage is partial for this window.");
      const poll = Date.parse(snapshot.coverage.latest_sec_poll_at);
      if (!Number.isFinite(poll)) notes.push("The last successful SEC poll time is unavailable.");
      else if (Date.parse(snapshot.as_of) - poll > refreshPeriod * 4) notes.push("The last successful SEC poll was over an hour before scoring.");
    }
    const area = find("rank-notice");
    area.textContent = notes.join(" ");
    area.hidden = !notes.length;
  }

  function renderSummary() {
    const at = find("rank-asof");
    at.dateTime = snapshot.as_of;
    at.textContent = formattedTime(snapshot.as_of);
    find("rank-method-text").textContent =
      "One row represents one issuer. Events observed by the scoring time qualify if published in the previous " +
      snapshot.lookback_days + " days. Positive points reflect favorable developments and negative points reflect adverse ones. " +
      "Each topic contributes once, using its latest clear direction. Age runs from the first report in that direction within the window. " +
      "Points = base weight × 2^(−age in days / " + snapshot.half_life_days + "). Weight halves every " + snapshot.half_life_days +
      " days. The score adds the displayed contributions.";
    const coverage = snapshot.coverage;
    const sourceInfo = find("rank-source-info");
    sourceInfo.replaceChildren();
    if (Number.isInteger(coverage.eligible_listings)) {
      sourceInfo.append("Listing directory · " + coverage.eligible_listings.toLocaleString("en-US") + " securities. ");
    }
    if (Number.isInteger(coverage.observed_current_reports)) {
      sourceInfo.append(coverage.observed_current_reports.toLocaleString("en-US") + " SEC current reports in the journal for this window");
      if (coverage.earliest_observed_report_at) {
        sourceInfo.append(" (", timeLabel("earliest", coverage.earliest_observed_report_at), ")");
      }
      sourceInfo.append(". ");
    }
    if (Number.isInteger(snapshot.news.releases_seen) && snapshot.news.status !== "unavailable") {
      sourceInfo.append(snapshot.news.releases_seen.toLocaleString("en-US") + " English press releases scanned. ");
    }
    if (Number.isInteger(coverage.sec_scored) && Number.isInteger(coverage.news_scored)) {
      sourceInfo.append("Matching source events · " + coverage.sec_scored + " from SEC filings, " + coverage.news_scored + " from press releases. ");
    }
    if (coverage.latest_sec_poll_at) sourceInfo.append(timeLabel("Latest successful SEC poll", coverage.latest_sec_poll_at), ". ");
    if (snapshot.news.last_success_at) sourceInfo.append(timeLabel("Latest successful press release check", snapshot.news.last_success_at), ".");
    window.FilingDeskScoreOverview?.render(snapshot);
  }

  function supported(data) {
    return data?.schema_version === 1 && Number.isFinite(Date.parse(data.as_of)) &&
      data.news && data.coverage && Number.isFinite(data.lookback_days) && Number.isFinite(data.half_life_days) &&
      Array.isArray(data.rows) && data.rows.every(row =>
        typeof row?.symbol === "string" && typeof row.name === "string" && Number.isFinite(row.score) &&
        Number.isInteger(row.rank) && Array.isArray(row.events) && row.events.length &&
        row.events.every(event => typeof event?.title === "string" && typeof event.reason === "string" && Number.isFinite(event.points)));
  }

  function includesSymbol(row, symbol) {
    return row.symbol === symbol || row.other_symbols?.includes(symbol);
  }

  function selectLinkedRank(rows) {
    const value = new URL(location.href).searchParams.get("rank");
    if (!value) return false;
    const symbol = value.trim().toUpperCase().replace(/[-/]/g, ".");
    const index = rows.findIndex(row => includesSymbol(row, symbol));
    if (index < 0) {
      missingRank = /^[A-Z0-9.]{1,16}$/.test(symbol) ? symbol : "This ticker";
      return false;
    }
    page = Math.floor(index / pageSize);
    openedSymbols.add(rows[index].symbol);
    return true;
  }

  function revealLinkedRow() {
    const summary = board.querySelector(".rank-row[open] > summary");
    if (!summary || ![document.body, find("rankings")].includes(document.activeElement)) return;
    const rect = summary.getBoundingClientRect();
    if (rect.top < 0 || rect.bottom > window.innerHeight) summary.scrollIntoView({block:"start"});
    summary.focus({preventScroll:true});
  }

  async function load() {
    if (inFlight) return;
    inFlight = true;
    lastRequested = Date.now();
    refresh.disabled = true;
    board.setAttribute("aria-busy", "true");
    try {
      const response = await fetch("./data/v1/rankings.json", {cache:"no-cache"});
      if (!response.ok) throw new Error("Rankings unavailable");
      const result = await response.json();
      if (!supported(result)) throw new Error("Unsupported ranking format");
      if (!snapshot || result.as_of !== snapshot.as_of) {
        const linked = !snapshot && selectLinkedRank(result.rows);
        snapshot = result;
        if (missingRank && result.rows.some(row => includesSymbol(row, missingRank))) missingRank = "";
        renderSummary();
        renderBoard();
        if (linked) requestAnimationFrame(revealLinkedRow);
      }
      filter.disabled = false;
      if (sourceFilter) sourceFilter.disabled = false;
      notice();
    } catch {
      if (!snapshot) {
        board.replaceChildren(node("p", "Stock rankings are unavailable. Use the refresh button to try again.", "empty"));
        find("rank-asof").textContent = "Unavailable";
        window.FilingDeskScoreOverview?.unavailable();
      }
      notice(snapshot ? "Refresh failed. Showing the last loaded rankings." : "");
    } finally {
      board.setAttribute("aria-busy", "false");
      inFlight = false;
      refresh.disabled = false;
    }
  }

  function refreshIfDue() {
    if (!document.hidden && Date.now() - lastRequested >= refreshPeriod) load();
  }
  find("rank-prev").addEventListener("click", () => { page--; renderBoard(); });
  find("rank-next").addEventListener("click", () => { page++; renderBoard(); });
  for (const control of [filter, sourceFilter]) {
    control?.addEventListener("change", () => { page = 0; renderBoard(); });
  }
  refresh.addEventListener("click", load);
  document.addEventListener("visibilitychange", refreshIfDue);
  setInterval(refreshIfDue, refreshPeriod);
  load();
})();
