"use strict";

const byId = id => document.getElementById(id);
const form = byId("stock-form");
const input = byId("stock-input");
const options = byId("stock-options");
const submit = form.querySelector("button");
const message = byId("search-message");
const profile = byId("stock-profile");
let directory = [];
const shortlist = byId("ranked-shortlist");
const rankedSymbols = new Map();
const easternTime = new Intl.DateTimeFormat("en-US", {
  timeZone: "America/New_York", month: "short", day: "numeric", year: "numeric",
  hour: "numeric", minute: "2-digit", timeZoneName: "short"
});
const scoreFormat = new Intl.NumberFormat("en-US", {
  signDisplay: "exceptZero", minimumFractionDigits: 2, maximumFractionDigits: 2
});
let rankings;
let rankingState = "loading";
let suggestions = [];
let activeIndex = -1;
let unmount = [];

function words(value) {
  return value.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, " ").trim();
}

function tickerKey(value) {
  return value.toUpperCase().replace(/^\$/, "").replace(/[.\s/\-]/g, "");
}

function matches(query) {
  const term = query.trim();
  if (!term) return [];
  const key = tickerKey(term);
  const name = words(term);
  if (!name) return [];
  const joined = name.replaceAll(" ", "");
  const ranked = [];
  for (const entry of directory) {
    let rank;
    if (entry.key === key || entry.stock.tv_symbol === term.toUpperCase()) rank = 0;
    else if (entry.name === name) rank = 1;
    else if (entry.name.startsWith(name + " ")) rank = 2;
    else if (entry.key.startsWith(key)) rank = 3;
    else if (entry.name.startsWith(name) || entry.joined.startsWith(joined)) rank = 4;
    else if (entry.name.includes(" " + name)) rank = 5;
    else if (joined.length >= 3 && entry.joined.includes(joined)) rank = 6;
    else continue;
    ranked.push({ entry, rank });
  }
  ranked.sort((a, b) => a.rank - b.rank || a.entry.name.length - b.entry.name.length ||
    a.entry.stock.symbol.localeCompare(b.entry.stock.symbol));
  return ranked.slice(0, 12).map(row => row.entry.stock);
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function stockLabel(stock) {
  return [element("strong", stock.symbol), element("span", stock.name), element("span", stock.exchange, "match-exchange")];
}

function closeOptions() {
  options.hidden = true;
  input.setAttribute("aria-expanded", "false");
  input.removeAttribute("aria-activedescendant");
  byId("match-count").textContent = "";
  activeIndex = -1;
}

function suggest() {
  suggestions = matches(input.value);
  closeOptions();
  options.replaceChildren();
  if (!input.value.trim()) return;
  suggestions.forEach((stock, i) => {
    const row = document.createElement("li");
    row.id = "stock-option-" + i;
    row.setAttribute("role", "option");
    row.setAttribute("aria-selected", "false");
    row.append(...stockLabel(stock));
    row.addEventListener("mousedown", event => event.preventDefault());
    row.addEventListener("click", () => choose(stock));
    options.append(row);
  });
  if (!suggestions.length) {
    const empty = element("li", "No matching stocks", "no-match");
    empty.setAttribute("role", "option");
    empty.setAttribute("aria-disabled", "true");
    options.append(empty);
  }
  options.hidden = false;
  input.setAttribute("aria-expanded", "true");
  byId("match-count").textContent = suggestions.length ? suggestions.length + " suggestions shown." : "No matching stocks.";
}

function clearProfile() {
  unmount.forEach(cleanup => cleanup());
  unmount = [];
  profile.hidden = true;
  shortlist.hidden = true;
  message.hidden = true;
  message.replaceChildren();
}

function showMessage(title, detail) {
  clearProfile();
  message.append(element("h2", title), element("p", detail));
  message.hidden = false;
  document.title = "Stock search · Filing Desk";
}

function rankingClock(container) {
  container.replaceChildren();
  if (!rankings) return;
  const time = element("time", easternTime.format(new Date(rankings.as_of)));
  time.dateTime = rankings.as_of;
  container.append("Scored ", time);
}

function unavailableRanking(container) {
  const note = element("p", rankingState === "loading" ? "Loading rankings…" : "The rankings could not load.", "signal-note");
  if (rankingState === "error") {
    const retry = element("button", "Retry rankings", "inline-action");
    retry.type = "button";
    retry.addEventListener("click", loadRankings, {once: true});
    note.append(" ", retry);
  }
  container.replaceChildren(note);
}

function renderShortlist() {
  if (shortlist.hidden) return;
  const container = byId("shortlist-content");
  rankingClock(byId("shortlist-clock"));
  if (!rankings) { unavailableRanking(container); return; }
  const list = element("ol", "", "shortlist");
  for (const row of rankings.rows.slice(0, 5)) {
    const item = element("li", "");
    const link = element("a", "", "shortlist-stock");
    link.href = "./stocks.html?" + new URLSearchParams({symbol: row.symbol});
    const arrow = element("span", "→", "shortlist-arrow");
    arrow.setAttribute("aria-hidden", "true");
    const position = element("span", "", "shortlist-rank");
    position.append(element("span", "Rank ", "sr-only"), String(row.rank));
    link.append(position, element("strong", row.symbol), element("span", row.name, "shortlist-name"), arrow);
    link.addEventListener("click", event => {
      if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const entry = directory.find(entry => entry.stock.symbol === row.symbol);
      if (entry) { event.preventDefault(); choose(entry.stock); }
    });
    item.append(link);
    list.append(item);
  }
  container.replaceChildren(list.childElementCount ? list : element("p", "No stocks qualified in this ranking.", "signal-note"));
}

function disclosureURL(event) {
  for (const value of [event.original_url, event.url]) {
    try {
      const url = new URL(value);
      if (["http:", "https:"].includes(url.protocol) && !url.username && !url.password) return url.href;
    } catch { /* Some events have only an archived source URL. */ }
  }
  return null;
}

function renderStockSignal() {
  if (profile.hidden) return;
  const container = byId("signal-content");
  rankingClock(byId("signal-clock"));
  if (!rankings) { unavailableRanking(container); return; }
  const symbol = byId("stock-ticker").textContent;
  const row = rankedSymbols.get(symbol);
  if (!row) {
    container.replaceChildren(element("p", symbol + " has no qualifying entry in this ranking.", "signal-note"));
    return;
  }
  const summary = element("div", "", "signal-summary");
  summary.append(element("span", "Rank #" + row.rank, "signal-rank"),
    element("span", "Score " + scoreFormat.format(row.score), "signal-score"));
  if (row.symbol !== symbol) summary.append(element("span", "Issuer ranked under " + row.symbol, "signal-alias"));
  const full = element("a", "Full score breakdown and sources →", "issuer-filings");
  full.id = "issuer-ranking";
  full.href = "./?" + new URLSearchParams({rank: row.symbol}) + "#rankings";
  const lead = row.events.reduce((best, event) => Math.abs(event.points) > Math.abs(best.points) ? event : best);
  const source = element("p", "", "signal-source");
  const href = disclosureURL(lead);
  if (href) {
    const link = element("a", lead.kind === "sec" ? "Read SEC filing ↗" : "Read press release ↗");
    link.href = href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    source.append(link);
  }
  if (Number.isFinite(Date.parse(lead.published_at))) {
    const time = element("time", easternTime.format(new Date(lead.published_at)));
    time.dateTime = lead.published_at;
    source.append((href ? " · " : "") + "Published ", time);
  }
  const detail = element("div", "", "signal-evidence");
  detail.append(element("p", lead.reason), source, full);
  const body = element("div", "", "signal-body");
  body.append(summary, detail);
  container.replaceChildren(body);
}

async function loadRankings() {
  rankingState = "loading";
  renderShortlist();
  renderStockSignal();
  try {
    const response = await fetch("./data/v1/rankings.json", {cache:"no-cache"});
    if (!response.ok) throw new Error("Rankings unavailable");
    const data = await response.json();
    if (data.schema_version !== 1 || !Number.isFinite(Date.parse(data.as_of)) || !Array.isArray(data.rows) ||
        !data.rows.every(row => row && typeof row.symbol === "string" && typeof row.name === "string" &&
          Number.isInteger(row.rank) && Number.isFinite(row.score) && Array.isArray(row.events) && row.events.length &&
          row.events.every(event => event && typeof event.reason === "string" && Number.isFinite(event.points)))) {
      throw new Error("Unsupported ranking snapshot");
    }
    for (const row of data.rows) {
      for (const symbol of [row.symbol, ...(row.other_symbols || [])]) rankedSymbols.set(symbol, row);
    }
    rankings = data;
    rankingState = "ready";
  } catch {
    rankingState = "error";
  }
  renderShortlist();
  renderStockSignal();
}

function showStock(stock) {
  clearProfile();
  closeOptions();
  input.value = stock.symbol;
  byId("stock-ticker").textContent = stock.symbol;
  byId("stock-exchange").textContent = stock.exchange;
  byId("stock-name").textContent = stock.name;
  const filings = byId("issuer-filings");
  filings.hidden = !Number(stock.cik);
  if (!filings.hidden) filings.href = "https://www.sec.gov/edgar/browse/?CIK=" + encodeURIComponent(stock.cik);
  document.title = stock.symbol + " · " + stock.name + " · Filing Desk";
  profile.hidden = false;
  renderStockSignal();
  unmount = [FilingDeskMarket.render(byId("market-panel"), stock), FilingDeskNews.render(byId("news-panel"), stock)];
  byId("match-count").textContent = "Showing " + stock.name + ", " + stock.symbol + ".";
}

function setQuery(key, value, replace = false) {
  const url = new URL(location.href);
  url.search = "";
  url.hash = "";
  url.searchParams.set(key, value);
  if (url.href !== location.href) history[replace ? "replaceState" : "pushState"](null, "", url);
}

function choose(stock, replace = false) {
  setQuery("symbol", stock.symbol, replace);
  showStock(stock);
  if (!replace) byId("stock-name").focus({preventScroll: true});
}

function noMatch(query) {
  closeOptions();
  input.value = query;
  showMessage("No matching stock", "Try another ticker or company name in the US listing directory.");
}

function showChoices(stocks, query) {
  closeOptions();
  input.value = query;
  showMessage("Choose a listing", "Select a ticker to see its market data and news.");
  for (const stock of stocks) {
    const button = element("button", "", "issuer-choice");
    button.type = "button";
    button.append(...stockLabel(stock));
    button.addEventListener("click", () => choose(stock));
    message.append(button);
  }
}

function search(query, replace = false) {
  const results = matches(query);
  if (results.length === 1 || (results.length && tickerKey(results[0].symbol) === tickerKey(query.trim()))) {
    choose(results[0], replace);
    return;
  }
  setQuery("q", query, replace);
  if (results.length) showChoices(results, query);
  else noMatch(query);
}

function followLocation() {
  closeOptions();
  const params = new URLSearchParams(location.search);
  const symbol = params.get("symbol");
  if (symbol !== null) {
    const entry = directory.find(item => item.key === tickerKey(symbol.trim()) || item.stock.tv_symbol === symbol.toUpperCase());
    if (entry) showStock(entry.stock);
    else noMatch(symbol);
  } else if (params.has("cik")) {
    const cik = params.get("cik");
    const stocks = directory.filter(item => Number(cik) && Number(item.stock.cik) === Number(cik)).map(item => item.stock);
    const company = params.get("q") || "";
    if (stocks.length === 1) choose(stocks[0], true);
    else if (stocks.length) showChoices(stocks, company);
    else {
      input.value = company;
      showMessage("No linked listing", "This SEC issuer has no matched stock in the directory. You can search by ticker or company name above.");
    }
  } else if (params.has("q")) {
    search(params.get("q").trim(), true);
  } else {
    clearProfile();
    input.value = "";
    document.title = "Stock search · Filing Desk";
    shortlist.hidden = false;
    renderShortlist();
  }
}

input.addEventListener("input", suggest);
input.addEventListener("keydown", event => {
  if (event.key === "Escape") { closeOptions(); return; }
  if (!["ArrowDown", "ArrowUp"].includes(event.key)) return;
  event.preventDefault();
  if (options.hidden) suggest();
  if (!suggestions.length) return;
  const delta = event.key === "ArrowDown" ? 1 : -1;
  activeIndex = activeIndex < 0 && delta < 0 ? suggestions.length - 1 :
    (activeIndex + delta + suggestions.length) % suggestions.length;
  for (const [i, row] of Array.from(options.children).entries()) row.setAttribute("aria-selected", String(i === activeIndex));
  const active = options.children[activeIndex];
  input.setAttribute("aria-activedescendant", active.id);
  active.scrollIntoView({block:"nearest"});
});
form.addEventListener("focusout", event => { if (!form.contains(event.relatedTarget)) closeOptions(); });
document.addEventListener("pointerdown", event => { if (!form.contains(event.target)) closeOptions(); });
form.addEventListener("submit", event => {
  event.preventDefault();
  if (activeIndex >= 0 && !options.hidden) choose(suggestions[activeIndex]);
  else if (input.value.trim()) search(input.value.trim());
  else { closeOptions(); input.focus(); }
});
window.addEventListener("popstate", () => { if (directory.length) followLocation(); });

async function loadDirectory() {
  try {
    const response = await fetch("./data/v1/stocks.json");
    if (!response.ok) throw new Error("Directory unavailable");
    const data = await response.json();
    directory = data.stocks.map(stock => {
      const name = words(stock.name);
      return {stock, key:tickerKey(stock.symbol), name, joined:name.replaceAll(" ", "")};
    });
    if (!directory.length) throw new Error("Directory empty");
    const updated = easternTime.format(new Date(data.as_of));
    byId("directory-note").textContent = directory.length.toLocaleString("en-US") + " listings · Directory as of " + updated;
    input.disabled = false;
    submit.disabled = false;
    followLocation();
  } catch {
    byId("directory-note").textContent = "Stock directory unavailable.";
    showMessage("The stock directory could not load", "Check your connection and reload this page.");
    const retry = element("button", "Retry", "source-btn");
    retry.type = "button";
    retry.addEventListener("click", loadDirectory, {once:true});
    message.append(retry);
  }
}

loadDirectory();
loadRankings();
