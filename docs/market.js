/* Public, display-only market data from TradingView and Quotelinks. */
(() => {
  "use strict";

  const widgetURL = "https://s3.tradingview.com/external-embedding/embed-widget-symbol-overview.js";
  const coverageURL = "https://www.tradingview.com/widget-docs/markets/north-america/";
  const endOfDayURL = "https://www.quotelinks.com/widgets/stockcard.js";
  let endOfDayLoader;
  const mounted = new WeakMap();

  function sourceLink(url, text) {
    const link = document.createElement("a");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = text;
    return link;
  }

  function loadEndOfDay() {
    if (!endOfDayLoader) {
      endOfDayLoader = new Promise((resolve, reject) => {
        const script = document.createElement("script");
        script.src = endOfDayURL;
        script.async = true;
        script.onload = () => resolve();
        script.onerror = () => {
          script.remove();
          endOfDayLoader = undefined;
          reject(new Error("Daily quote script unavailable"));
        };
        document.head.append(script);
      });
    }
    return endOfDayLoader;
  }

  function endOfDayPanel(stock, expanded) {
    const ticker = stock.symbol;
    const details = document.createElement("details");
    details.className = "market-eod";
    const summary = document.createElement("summary");
    summary.textContent = "End-of-day trading summary";
    const note = document.createElement("p");
    note.className = "market-feed-note";
    let dataNote = "Open, day range and volume are for the closing date shown on the card.";
    if (stock.exchange === "Texas Stock Exchange") {
      dataNote += " Quotelinks may show an earlier listing exchange for this Texas Stock Exchange stock.";
    }
    note.textContent = dataNote;
    const card = document.createElement("div");
    details.append(summary, note, card);
    const providerSymbol = ticker.replace(/\./g, "-");
    card.dataset.symbol = providerSymbol;
    card.dataset.size = "full";
    card.dataset.theme = "light";
    // Preserve Quotelinks' two attribution links, including in the script-free fallback.
    const link = document.createElement("a");
    link.href = "https://www.quotelinks.com/stocks/" + encodeURIComponent(providerSymbol.toLowerCase()) + ".html";
    link.textContent = ticker + " stock quote";
    const brand = document.createElement("a");
    brand.href = "https://www.quotelinks.com/";
    brand.textContent = "Quotelinks";
    card.append(link, " by ", brand);
    details.addEventListener("toggle", async () => {
      if (!details.open || card.classList.contains("ql-stockcard")) return;
      card.className = "ql-stockcard";
      note.textContent = dataNote;
      try {
        await loadEndOfDay();
        if (details.isConnected) window.qlStockcard.scan();
      } catch {
        card.classList.remove("ql-stockcard");
        note.textContent = "The daily summary is unavailable. Open the source quote below.";
      }
    });
    details.open = expanded;
    return details;
  }

  function renderChart(container, stock, symbol) {
    const quoteURL = "https://www.tradingview.com/symbols/" + encodeURIComponent(symbol.replace(":", "-")) + "/";
    const frameBox = document.createElement("div");
    frameBox.className = "tradingview-widget-container";
    frameBox.style.width = "100%";
    frameBox.style.height = "330px";
    const slot = document.createElement("div");
    slot.className = "tradingview-widget-container__widget";
    slot.style.height = "calc(100% - 32px)";
    slot.style.width = "100%";
    const credit = document.createElement("div");
    credit.className = "tradingview-widget-copyright";
    const attribution = sourceLink("https://www.tradingview.com/", "Track all markets");
    attribution.rel = "noopener nofollow";
    const trademark = document.createElement("span");
    trademark.className = "trademark";
    trademark.textContent = " on TradingView";
    credit.append(attribution, trademark);
    frameBox.append(slot, credit);

    const note = document.createElement("p");
    note.className = "market-feed-note";
    const coverage = stock.exchange === "Texas Stock Exchange" && symbol.startsWith("AMEX:")
      ? "Primary listing on the Texas Stock Exchange. Chart uses TradingView’s AMEX feed for this stock. "
      : "Nasdaq, NYSE and NYSE Arca quotes use delayed Cboe One data. ";
    note.append(coverage,
      sourceLink(coverageURL, "Market data coverage"), " · ", sourceLink(quoteURL, stock.symbol + " quote"));
    const help = document.createElement("p");
    help.className = "market-feed-status";
    help.setAttribute("role", "status");
    help.append("If the chart is unavailable, ", sourceLink(quoteURL, "open the source quote"), ".");
    help.hidden = true;
    container.append(frameBox, note, help);

    const script = document.createElement("script");
    script.src = widgetURL;
    script.async = true;
    script.textContent = JSON.stringify({
      symbols: [[stock.name || stock.symbol, symbol + "|1D"]],
      autosize: false,
      width: "100%",
      height: 330,
      locale: "en",
      colorTheme: "light",
      chartOnly: false,
      showVolume: true,
      hideMarketStatus: false,
      hideDateRanges: false,
      noTimeScale: false,
      changeMode: "price-and-percent",
      chartType: "area",
      lineColor: "#28563f",
      topColor: "rgba(40,86,63,0.18)",
      bottomColor: "rgba(40,86,63,0.02)",
      dateRanges: ["1d|1", "1m|30", "3m|60", "12m|1D", "60m|1W", "all|1M"]
    });
    function scriptFailure() {
      frameBox.style.height = "auto";
      slot.style.height = "0px";
      help.hidden = false;
    }
    script.addEventListener("error", scriptFailure, {once:true});
    const slowTimer = window.setTimeout(() => {
      if (!frameBox.querySelector("iframe")) help.hidden = false;
    }, 15000);
    frameBox.append(script);

    return () => {
      clearTimeout(slowTimer);
      script.removeEventListener("error", scriptFailure);
    };
  }

  function render(container, stock) {
    mounted.get(container)?.();
    container.replaceChildren();
    const symbol = stock.tv_symbol || "";
    const hasChart = /^[A-Z0-9_]+:[A-Z0-9][A-Z0-9._-]*$/i.test(symbol);
    let removeChart;
    if (hasChart) {
      removeChart = renderChart(container, stock, symbol);
    } else {
      const unavailable = document.createElement("p");
      unavailable.textContent = "TradingView has no matched chart for this listing.";
      container.append(unavailable);
    }
    container.append(endOfDayPanel(stock, !hasChart));
    const nodes = [...container.children];
    function cleanup() {
      removeChart?.();
      nodes.forEach(node => node.remove());
      if (mounted.get(container) === cleanup) mounted.delete(container);
    }
    mounted.set(container, cleanup);
    return cleanup;
  }

  window.FilingDeskMarket = { render };
})();
