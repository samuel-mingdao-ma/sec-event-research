(() => {
  "use strict";

  const releasesOrigin = "https://pressreleasefeed.org";
  const timeline = "https://s3.tradingview.com/external-embedding/embed-widget-timeline.js";
  const displayTime = new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York", month: "short", day: "numeric", year: "numeric",
    hour: "numeric", minute: "2-digit", timeZoneName: "short"
  });

  function externalLink(url, title) {
    const link = document.createElement("a");
    link.href = url;
    link.textContent = title;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
  }

  function editorialFeed(qualified) {
    const details = document.createElement("details");
    details.className = "news-editorial";
    const summary = document.createElement("summary");
    summary.textContent = "TradingView Top Stories";
    details.append(summary);
    details.addEventListener("toggle", function mount() {
      if (!details.open) return;
      details.removeEventListener("toggle", mount);
      const note = document.createElement("p");
      note.className = "widget-source";
      note.textContent = "TradingView selects these stories. Coverage varies by company.";
      const frame = document.createElement("div");
      frame.className = "tradingview-widget-container";
      frame.style.cssText = "width:100%;min-width:0;height:350px";
      const widget = document.createElement("div");
      widget.className = "tradingview-widget-container__widget";
      widget.style.cssText = "width:100%;height:100%";
      frame.append(widget);
      details.append(note, frame);
      const script = document.createElement("script");
      script.src = timeline;
      script.async = true;
      script.textContent = JSON.stringify({feedMode: "symbol", symbol: qualified, colorTheme: "light",
        isTransparent: true, displayMode: "regular", width: "100%", height: 350, locale: "en"});
      script.addEventListener("error", () => {
        frame.remove();
        note.textContent = "TradingView Top Stories could not load.";
      }, { once: true });
      frame.append(script);
    });
    return details;
  }

  function releaseItem(release) {
    if (!release || typeof release.title !== "string" || !release.title.trim()) return null;
    let url;
    try { url = new URL(release.page_url); } catch { return null; }
    if (url.origin !== releasesOrigin || !url.pathname.startsWith("/releases/")) return null;
    const item = document.createElement("li");
    item.append(externalLink(url.href, release.title));
    const meta = document.createElement("div");
    meta.className = "release-meta";
    if (release.publisher?.name) meta.append(release.publisher.name);
    const published = Date.parse(release.published_at);
    if (Number.isFinite(published)) {
      const time = document.createElement("time");
      time.dateTime = new Date(published).toISOString();
      time.textContent = displayTime.format(published);
      if (meta.hasChildNodes()) meta.append(" · ");
      meta.append(time);
    }
    item.append(meta);
    return item;
  }

  function render(container, stock) {
    const section = document.createElement("div");
    section.className = "company-news-panel";
    container.replaceChildren(section);
    const symbol = String(stock.symbol || "").toUpperCase();
    const qualified = String(stock.tv_symbol || "").toUpperCase();
    const match = /^([A-Z0-9_]+):([A-Z0-9._-]+)$/.exec(qualified);
    const fullLink = match
      ? externalLink("https://www.tradingview.com/symbols/" + match[1] + "-" + match[2] + "/news/", "More " + symbol + " news on TradingView")
      : externalLink("https://finance.yahoo.com/quote/" + encodeURIComponent(symbol.replaceAll(".", "-")) + "/news/", "More " + symbol + " news on Yahoo Finance");
    fullLink.className = "news-full-link";
    const feed = document.createElement("div");
    feed.className = "press-releases";
    const heading = document.createElement("h4");
    heading.className = "press-releases-heading";
    heading.textContent = "Related press releases";
    const status = document.createElement("p");
    status.className = "news-status";
    status.setAttribute("role", "status");
    status.textContent = "Loading releases…";
    const source = document.createElement("p");
    source.className = "widget-source";
    source.append("Via ", externalLink(releasesOrigin, "Press Release Feed"));
    feed.append(heading, status, source);
    section.append(feed, fullLink);
    const editorial = match ? editorialFeed(qualified) : null;
    if (editorial) section.append(editorial);

    const controller = new AbortController();
    let disposed = false;
    const timer = setTimeout(() => controller.abort(), 8000);
    function showFallback(message) {
      if (disposed) return;
      status.textContent = message;
      if (editorial) editorial.open = true;
    }
    async function loadReleases() {
      const url = new URL("/api/v1/releases", releasesOrigin);
      url.search = new URLSearchParams({ticker: symbol, per_page: "3", language: "en"}).toString();
      try {
        const response = await fetch(url, {signal: controller.signal, credentials: "omit"});
        if (response.status === 400) {
          const reason = await response.json();
          if (typeof reason.error === "string" && reason.error.startsWith("Unknown ticker")) {
            showFallback("Press release coverage is unavailable for " + symbol + ".");
            return;
          }
        }
        if (!response.ok) throw Error("Feed request failed");
        const result = await response.json();
        if (disposed) return;
        if (!Array.isArray(result.data)) throw Error("Invalid release feed");
        const items = result.data.map(releaseItem).filter(Boolean);
        if (!items.length) {
          showFallback("No releases for " + symbol + " were returned by this source.");
          return;
        }
        const list = document.createElement("ul");
        list.className = "release-list";
        list.append(...items);
        status.replaceWith(list);
      } catch {
        showFallback("The press release feed could not load.");
      } finally {
        clearTimeout(timer);
      }
    }
    loadReleases();
    return () => {
      disposed = true;
      clearTimeout(timer);
      controller.abort();
      section.remove();
    };
  }

  window.FilingDeskNews = { render };
})();
