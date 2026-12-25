/* SAlgo TECHNICAL column. Fills every <td class="tech" data-t="TICKER"> on the Strategy 1-4 and
   Preferred pages from technicals/summary.json, which the GitHub workflow "Daily technicals"
   refreshes every weekday after the US close. The column is the DAILY reading.
   Use: <script src="technicals/column.js"></script>  (path relative to the page)            */
(function () {
  var COL = {"STRONG BUY": "#166534", "BUY": "#15803d", "NEUTRAL": "#64748b", "SELL": "#b91c1c", "STRONG SELL": "#7f1d1d"};
  var LEVEL = {"STRONG BUY": 2, "BUY": 1, "NEUTRAL": 0, "SELL": -1, "STRONG SELL": -2};
  var me = document.currentScript, base = me ? me.src.replace(/column\.js(\?.*)?$/, "") : "technicals/";

  function css() {
    var s = document.createElement("style");
    s.textContent = "td.tech{white-space:nowrap}td.tech .tv{display:inline-block;padding:1px 8px;border-radius:6px;color:#fff;font-weight:700;font-size:.72rem}" +
      "td.tech .ts{display:block;color:#6b7280;font-size:.68rem;margin-top:2px}";
    document.head.appendChild(s);
  }

  function fill(sum) {
    var stocks = (sum && sum.stocks) || {};
    document.querySelectorAll("td.tech[data-t]").forEach(function (td) {
      var r = stocks[td.getAttribute("data-t")];
      if (!r || !r.verdict) { td.textContent = "-"; td.setAttribute("data-sort", ""); return; }
      td.textContent = "";
      var b = document.createElement("span"); b.className = "tv"; b.textContent = r.verdict;
      b.style.background = COL[r.verdict] || "#64748b";
      td.appendChild(b);
      var s = document.createElement("span"); s.className = "ts";
      s.textContent = (r.tech_score != null ? "Tech Score " + r.tech_score : "") + (r.date ? " · " + r.date : "");
      td.appendChild(s);
      td.setAttribute("data-sort", LEVEL[r.verdict]);
      td.title = (r.words || r.verdict) + " (Daily, as of " + (r.date || "?") + ")" +
        (r.patterns && r.patterns.length ? "\n" + r.patterns.map(function (p) { return p.name + ": " + p.state; }).join("\n") : "");
    });
    // tell the page the readings are in (Strategy 5 / 6 use this to show only today's qualifying stocks)
    document.dispatchEvent(new CustomEvent("tech:filled", {detail: sum && sum.stocks ? sum : null}));
  }

  function start() {
    if (!document.querySelector("td.tech[data-t]")) return;
    css();
    fetch(base + "summary.json", {cache: "no-cache"}).then(function (r) { return r.ok ? r.json() : null; })
      .then(fill).catch(function () { fill(null); });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
