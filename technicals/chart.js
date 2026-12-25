/* SAlgo technical chart. Draws technicals/data/<TICKER>.json (written daily on GitHub by
   tools/technicals/run_daily.py) on a <canvas>: candles, market structure (BOS / CHoCH), Strong / Weak
   High and Low, equal highs / lows, support / resistance with test counts, channel, trendlines, chart
   patterns and Fibonacci. Daily / Weekly switch and layer switches. Plain JavaScript, no libraries.
   Use:  <div class="tchart" data-ticker="AAPL" data-base="../technicals/"></div>
         <script src="../technicals/chart.js"></script>                                         */
(function () {
  var C = {
    up: "#16a34a", down: "#dc2626", bull: "#15803d", bear: "#b91c1c", sup: "#2563eb", res: "#ea580c",
    eq: "#7c3aed", ch: "#1d4ed8", tlS: "#0d9488", tlR: "#be185d", fib: "#a16207", pat: "#0f766e",
    grid: "#efe7da", ink: "#1f2937", muted: "#64748b", bg: "#fffdf9"
  };
  var VCOL = {"STRONG BUY": "#166534", "BUY": "#15803d", "NEUTRAL": "#64748b", "SELL": "#b91c1c", "STRONG SELL": "#7f1d1d"};
  var DEFAULT_VIEW = {"1d": 252, "1wk": 261};   // bars shown when a chart opens: daily = last 1 year, weekly = 5 years
  var MIN_VIEW = 20;                             // most zoomed-in view
  var LAYERS = [["structure", "Structure"], ["levels", "Support / Resistance"], ["channel", "Channel & trendlines"],
                ["patterns", "Patterns"], ["fib", "Fibonacci"]];

  function el(tag, cls, txt) { var e = document.createElement(tag); if (cls) e.className = cls; if (txt != null) e.textContent = txt; return e; }

  function css() {
    if (document.getElementById("tchart-css")) return;
    var s = el("style"); s.id = "tchart-css";
    s.textContent = ".tchart{background:#fff;border:1px solid #e7dcc8;border-radius:12px;padding:12px;margin:0 0 16px}" +
      ".tchart .tc-head{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;margin-bottom:8px}" +
      ".tchart .tc-title{font-weight:700;font-size:.95rem}.tchart .tc-sub{color:#64748b;font-size:.8rem}" +
      ".tchart .tc-btns button{border:1px solid #e7dcc8;background:#f6ecdc;border-radius:7px;padding:3px 10px;margin-left:4px;cursor:pointer;font-size:.8rem}" +
      ".tchart .tc-btns button[aria-pressed=true]{background:#1f2937;color:#fff;border-color:#1f2937}" +
      ".tchart .tc-layers{font-size:.78rem;color:#475569;margin:4px 0 6px}.tchart .tc-layers label{margin-right:12px;cursor:pointer}" +
      ".tchart canvas{width:100%;height:520px;display:block;cursor:grab;touch-action:pan-y}.tchart canvas.drag{cursor:grabbing}" +
      ".tchart .tc-zoom{margin-left:10px}.tchart .tc-zoom button{min-width:30px}.tchart .tc-hint{color:#94a3b8;font-size:.72rem;margin-left:8px}" +
      ".tchart .tc-tip{font-size:.78rem;color:#334155;min-height:1.2em;margin-top:4px}" +
      ".tchart .tc-v{display:inline-block;padding:1px 8px;border-radius:6px;color:#fff;font-weight:700;font-size:.75rem;margin-left:6px}" +
      ".tchart .tc-notes{font-size:.8rem;color:#334155;margin-top:6px;line-height:1.45}";
    document.head.appendChild(s);
  }

  function init(box) {
    var t = box.getAttribute("data-ticker"), base = box.getAttribute("data-base") || "technicals/";
    css();
    box.textContent = "Loading technical chart…";
    fetch(base + "data/" + t + ".json", {cache: "no-cache"}).then(function (r) {
      if (!r.ok) throw new Error(r.status); return r.json();
    }).then(function (d) { build(box, d); }).catch(function () {
      box.textContent = "Technical chart not available yet for " + t + ".";
    });
  }

  function build(box, d) {
    box.textContent = "";
    var st = {tf: "1d", view: {}, on: {structure: true, levels: true, channel: true, patterns: true, fib: true}};
    var head = el("div", "tc-head"), left = el("div");
    var title = el("div", "tc-title"), sub = el("div", "tc-sub");
    left.appendChild(title); left.appendChild(sub); head.appendChild(left);
    var btns = el("div", "tc-btns"), bD = el("button", null, "Daily"), bW = el("button", null, "Weekly");
    bD.type = bW.type = "button"; btns.appendChild(bD); btns.appendChild(bW);
    var zb = el("span", "tc-zoom"), bIn = el("button", null, "+"), bOut = el("button", null, "\u2212"), bReset = el("button", null, "Reset");
    bIn.type = bOut.type = bReset.type = "button"; bIn.title = "Zoom in"; bOut.title = "Zoom out"; bReset.title = "Back to the default view";
    zb.appendChild(bIn); zb.appendChild(bOut); zb.appendChild(bReset); btns.appendChild(zb); head.appendChild(btns);
    box.appendChild(head);
    var lay = el("div", "tc-layers");
    LAYERS.forEach(function (L) {
      var lb = el("label"), cb = el("input"); cb.type = "checkbox"; cb.checked = true;
      cb.addEventListener("change", function () { st.on[L[0]] = cb.checked; draw(); });
      lb.appendChild(cb); lb.appendChild(document.createTextNode(" " + L[1])); lay.appendChild(lb);
    });
    lay.appendChild(el("span", "tc-hint", "Scroll to zoom · drag to move · double-click to reset"));
    box.appendChild(lay);
    var cv = el("canvas"); box.appendChild(cv);
    var tip = el("div", "tc-tip"); box.appendChild(tip);
    var notes = el("div", "tc-notes"); box.appendChild(notes);
    var geo = null;

    function setTf(tf) { st.tf = tf; bD.setAttribute("aria-pressed", tf === "1d"); bW.setAttribute("aria-pressed", tf === "1wk"); draw(); }
    bD.addEventListener("click", function () { setTf("1d"); });
    bW.addEventListener("click", function () { setTf("1wk"); });
    window.addEventListener("resize", function () { draw(); });
    function setView(vs, n) {
      var N = d[st.tf].bars.length;
      n = Math.max(Math.min(MIN_VIEW, N), Math.min(N, Math.round(n)));
      vs = Math.max(0, Math.min(N - n, Math.round(vs)));
      st.view[st.tf] = [vs, vs + n - 1]; draw();
    }
    function zoom(f, anchor) {               // f < 1 zooms in; anchor = bar index kept in place
      if (!geo) return;
      var n2 = geo.n * f; if (anchor == null) anchor = geo.vs + geo.n - 1;
      setView(anchor - (anchor - geo.vs) * n2 / geo.n, n2);
    }
    bIn.addEventListener("click", function () { zoom(1 / 1.5); });
    bOut.addEventListener("click", function () { zoom(1.5); });
    bReset.addEventListener("click", function () { delete st.view[st.tf]; draw(); });
    cv.addEventListener("dblclick", function () { delete st.view[st.tf]; draw(); });
    cv.addEventListener("wheel", function (ev) {
      if (!geo) return; ev.preventDefault();
      var r = cv.getBoundingClientRect();
      zoom(ev.deltaY < 0 ? 1 / 1.2 : 1.2, geo.xi(ev.clientX - r.left));
    }, {passive: false});
    var drag = null;
    function dragStart(x) { if (geo) drag = {x: x, vs: geo.vs, n: geo.n, w: geo.pw / geo.n}; }
    function dragMove(x) { if (drag) setView(drag.vs + (drag.x - x) / drag.w, drag.n); }
    cv.addEventListener("mousedown", function (ev) { dragStart(ev.clientX); cv.classList.add("drag"); ev.preventDefault(); });
    window.addEventListener("mouseup", function () { drag = null; cv.classList.remove("drag"); });
    cv.addEventListener("touchstart", function (ev) { if (ev.touches.length === 1) dragStart(ev.touches[0].clientX); }, {passive: true});
    cv.addEventListener("touchmove", function (ev) { if (drag && ev.touches.length === 1) dragMove(ev.touches[0].clientX); }, {passive: true});
    cv.addEventListener("touchend", function () { drag = null; });
    cv.addEventListener("mousemove", function (ev) {
      if (!geo) return;
      if (drag) { dragMove(ev.clientX); return; }
      var r = cv.getBoundingClientRect(), i = Math.round(geo.xi(ev.clientX - r.left));
      if (i < geo.vs || i > geo.vs + geo.n - 1) { tip.textContent = ""; return; }
      var b = geo.all[i];
      tip.textContent = b[0] + "   O " + b[1] + "   H " + b[2] + "   L " + b[3] + "   C " + b[4];
    });

    function draw() {
      var tfd = d[st.tf], a = tfd.a, bars = tfd.bars, N = bars.length, tfName = st.tf === "1d" ? "Daily" : "Weekly";
      if (!st.view[st.tf]) st.view[st.tf] = [Math.max(0, N - DEFAULT_VIEW[st.tf]), N - 1];
      var vs = st.view[st.tf][0], ve = st.view[st.tf][1], n = ve - vs + 1;
      var v = a.verdict || {};
      title.textContent = d.t + " · " + tfName + " technical chart";
      if (v.verdict) {
        var vb = el("span", "tc-v", (v.words || v.verdict)); vb.style.background = VCOL[v.verdict] || C.muted; title.appendChild(vb);
      }
      sub.textContent = "As of " + a.last_date + " · close " + a.last_close + (v.tech_score != null ? " · Tech Score " + v.tech_score + "/100" : "") +
        (a.swing_trend ? " · swing trend " + a.swing_trend : "") + (a.internal_trend ? " · internal " + a.internal_trend : "");
      var dpr = window.devicePixelRatio || 1, W = cv.clientWidth || 900, H = 520;
      cv.width = W * dpr; cv.height = H * dpr;
      var g = cv.getContext("2d"); g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.fillStyle = C.bg; g.fillRect(0, 0, W, H);
      var padL = 8, padR = 118, padT = 14, padB = 24, pw = W - padL - padR, ph = H - padT - padB;
      var idx = {}; bars.forEach(function (b, i) { idx[b[0]] = i; });
      var first = bars[vs][0];
      var lo = Infinity, hi = -Infinity;
      for (var k = vs; k <= ve; k++) { if (bars[k][3] < lo) lo = bars[k][3]; if (bars[k][2] > hi) hi = bars[k][2]; }
      var span0 = hi - lo;
      function widen(y) { if (y != null && y > lo - 0.3 * span0 && y < hi + 0.3 * span0) { if (y < lo) lo = y; if (y > hi) hi = y; } }
      if (st.on.levels && a.strong_weak) { if (a.strong_weak.top) widen(a.strong_weak.top.level); if (a.strong_weak.bottom) widen(a.strong_weak.bottom.level); }
      if (st.on.patterns) (a.patterns || []).forEach(function (p) { widen(p.target); });
      var pad = (hi - lo) * 0.04; lo -= pad; hi += pad;
      var xs = function (i) { return padL + (i - vs + 0.5) * pw / n; };
      var ys = function (y) { return padT + (hi - y) / (hi - lo) * ph; };
      geo = {all: bars, vs: vs, n: n, pw: pw, xi: function (px) { return (px - padL) / (pw / n) - 0.5 + vs; }};
      // x of a date: exact bar, or the nearest later bar; dates before the stored bars sit just off the left
      // edge (drawing is clipped to the plot, so anything outside the visible window is simply cut off)
      function xd(date) {
        if (date in idx) return xs(idx[date]);
        if (date < bars[0][0]) return xs(-1);
        for (var i = 0; i < N; i++) if (bars[i][0] >= date) return xs(i);
        return xs(N - 1);
      }
      // grid + price axis
      g.font = "11px Segoe UI, system-ui, sans-serif"; g.textBaseline = "middle";
      var step = niceStep((hi - lo) / 6);
      for (var y = Math.ceil(lo / step) * step; y <= hi; y += step) {
        g.strokeStyle = C.grid; g.lineWidth = 1; line(g, padL, ys(y), padL + pw, ys(y));
        g.fillStyle = C.muted; g.textAlign = "left"; g.fillText(fmt(y), padL + pw + 62, ys(y));
      }
      // date axis
      g.fillStyle = C.muted; g.textAlign = "center"; g.textBaseline = "top";
      var lastLab = "";
      for (var i = vs; i <= ve; i += Math.max(1, Math.floor(n / 8))) {
        var lab = bars[i][0].slice(0, 7); if (lab !== lastLab) { g.fillText(lab, xs(i), padT + ph + 6); lastLab = lab; }
      }
      g.save(); g.beginPath(); g.rect(padL, padT, pw + padR, ph); g.clip();
      // candles
      var cw = Math.max(1, pw / n * 0.6);
      bars.forEach(function (b, i) {
        if (i < vs || i > ve) return;
        var col = b[4] >= b[1] ? C.up : C.down, x = xs(i);
        g.strokeStyle = col; g.lineWidth = 1; line(g, x, ys(b[2]), x, ys(b[3]));
        g.fillStyle = col; var y1 = ys(Math.max(b[1], b[4])), y2 = ys(Math.min(b[1], b[4]));
        g.fillRect(x - cw / 2, y1, cw, Math.max(1, y2 - y1));
      });
      var right = padL + pw;
      function rlabel(txt, yv, col) { g.fillStyle = col; g.textAlign = "left"; g.textBaseline = "middle"; g.fillText(txt, right + 4, ys(yv)); }
      // support / resistance + strong / weak
      if (st.on.levels) {
        g.setLineDash([2, 3]);
        (a.levels.support || []).forEach(function (l) { g.strokeStyle = C.sup; g.lineWidth = 1; line(g, padL, ys(l.level), right, ys(l.level)); rlabel(l.name + " · " + l.tests + " tests", l.level, C.sup); });
        (a.levels.resistance || []).forEach(function (l) { g.strokeStyle = C.res; g.lineWidth = 1; line(g, padL, ys(l.level), right, ys(l.level)); rlabel(l.name + " · " + l.tests + " tests", l.level, C.res); });
        g.setLineDash([]);
        var sw = a.strong_weak || {};
        [["top", C.bear], ["bottom", C.bull]].forEach(function (k) {
          var s = sw[k[0]]; if (!s) return;
          g.strokeStyle = k[1]; g.lineWidth = 1.2; line(g, Math.max(padL, xd(s.date)), ys(s.level), right, ys(s.level));
          g.fillStyle = k[1]; g.textAlign = "right"; g.textBaseline = k[0] === "top" ? "bottom" : "top"; g.fillText(s.label, right - 4, ys(s.level) + (k[0] === "top" ? -2 : 2));
        });
        (a.equal_highs_lows || []).forEach(function (e) {
          if (e.date2 < first) return;
          g.strokeStyle = C.eq; g.setLineDash([2, 2]); g.lineWidth = 1; line(g, xd(e.date1), ys(e.level), xd(e.date2), ys(e.level)); g.setLineDash([]);
          g.fillStyle = C.eq; g.textAlign = "left"; g.textBaseline = "bottom"; g.font = "9px Segoe UI, sans-serif"; g.fillText(e.type, xd(e.date2) + 2, ys(e.level)); g.font = "11px Segoe UI, system-ui, sans-serif";
        });
      }
      // market structure
      if (st.on.structure) {
        [["internal_structure", 0.6, "9px", [3, 2]], ["swing_structure", 1.4, "12px", []]].forEach(function (S) {
          (a[S[0]] || []).forEach(function (e) {
            if (e.date < first) return;
            var col = e.dir === "bullish" ? C.bull : C.bear, x0 = xd(e.from), x1 = xd(e.date), yy = ys(e.level);
            g.strokeStyle = col; g.lineWidth = S[1]; g.setLineDash(S[3]); line(g, x0, yy, x1, yy); g.setLineDash([]);
            g.fillStyle = col; g.font = S[2] + " Segoe UI, sans-serif"; g.textAlign = "center"; g.textBaseline = e.dir === "bullish" ? "bottom" : "top";
            g.fillText(e.type, (x0 + x1) / 2, yy + (e.dir === "bullish" ? -1 : 1));
          });
        });
        g.font = "11px Segoe UI, system-ui, sans-serif";
      }
      // channel + trendlines
      if (st.on.channel) {
        var ch = a.channel;
        if (ch) {
          var x0 = xd(ch.start), x1 = xs(N - 1);
          g.strokeStyle = C.ch; g.lineWidth = 1.8; line(g, x0, ys(ch.upper[0]), x1, ys(ch.upper[1])); line(g, x0, ys(ch.lower[0]), x1, ys(ch.lower[1]));
          g.lineWidth = 0.9; g.setLineDash([5, 4]); line(g, x0, ys(ch.mid[0]), x1, ys(ch.mid[1])); g.setLineDash([]);
          g.fillStyle = C.ch; g.textAlign = "left"; g.textBaseline = "bottom";
          g.fillText(cap(ch.type) + (ch.position_pct != null ? " · price at " + Math.round(ch.position_pct) + "%" : ""), x0 + 4, ys(ch.upper[0]) - 3);
        }
        (a.trendlines || []).forEach(function (tl) {
          if (tl.end < first) return;
          var col = tl.type.indexOf("support") === 0 ? C.tlS : C.tlR;
          g.strokeStyle = col; g.lineWidth = 1.3; line(g, xd(tl.start), ys(tl.y_start), xs(N - 1), ys(tl.y_end));
          var sup = tl.type.indexOf("support") === 0;
          g.fillStyle = col; g.textAlign = "left"; g.textBaseline = sup ? "top" : "bottom";
          g.fillText((sup ? "Support" : "Resistance") + " trendline · " + tl.status, xd(tl.start) + 4, ys(tl.y_start) + (sup ? 4 : -4));
        });
      }
      // Fibonacci
      if (st.on.fib && a.fibonacci) {
        var f = a.fibonacci, fx = Math.max(padL, xd(f.from.date));
        Object.keys(f.levels).forEach(function (k) {
          var yv = f.levels[k]; if (yv < lo || yv > hi) return;
          g.strokeStyle = C.fib; g.lineWidth = k === f.on_level ? 1.4 : 0.7; g.setLineDash(k === "0" || k === "1" ? [] : [1, 3]);
          line(g, fx, ys(yv), right, ys(yv)); g.setLineDash([]);
          g.fillStyle = C.fib; g.textAlign = "left"; g.textBaseline = "bottom"; g.font = "9px Segoe UI, sans-serif";
          g.fillText(k, fx + 2, ys(yv) - 1); g.font = "11px Segoe UI, system-ui, sans-serif";
        });
      }
      // chart patterns
      if (st.on.patterns) {
        (a.patterns || []).forEach(function (p) {
          var col = p.direction === "bullish" ? C.bull : C.bear, pts = p.points;
          if (pts.length < 2) return;
          g.strokeStyle = col; g.lineWidth = 2; g.beginPath();
          pts.forEach(function (q, j) { var x = xd(q.date), yy = ys(q.price); if (j) g.lineTo(x, yy); else g.moveTo(x, yy); });
          g.stroke();
          var nk = p.neckline; g.lineWidth = 1.2; g.setLineDash([6, 3]); line(g, xd(nk[0].date), ys(nk[0].price), xs(N - 1), ys(nk[1].price)); g.setLineDash([]);
          if (p.target != null && p.target > lo && p.target < hi) {
            g.strokeStyle = col; g.lineWidth = 1; g.setLineDash([2, 2]); line(g, xd(pts[pts.length - 1].date), ys(p.target), right, ys(p.target)); g.setLineDash([]);
            g.fillStyle = col; g.textAlign = "right"; g.textBaseline = "bottom"; g.fillText("Target " + fmt(p.target), right - 4, ys(p.target) - 2);
          }
          var top = pts.reduce(function (m, q) { return p.direction === "bullish" ? (q.price < m.price ? q : m) : (q.price > m.price ? q : m); }, pts[0]);
          g.fillStyle = col; g.font = "bold 11px Segoe UI, sans-serif"; g.textAlign = "center"; g.textBaseline = p.direction === "bullish" ? "top" : "bottom";
          g.fillText(p.name + " · " + p.state, xd(top.date), ys(top.price) + (p.direction === "bullish" ? 6 : -6)); g.font = "11px Segoe UI, system-ui, sans-serif";
        });
      }
      g.restore();
      // last close marker
      var lc = bars[N - 1][4];
      if (lc >= lo && lc <= hi) {
        g.fillStyle = lc >= bars[N - 1][1] ? C.up : C.down;
        g.fillRect(right + 60, ys(lc) - 8, 56, 16); g.fillStyle = "#fff"; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(fmt(lc), right + 88, ys(lc));
      }
      notesFor(a, tfName);
    }

    function notesFor(a, tfName) {
      var v = a.verdict || {}, parts = [];
      if (v.verdict) parts.push("<b>" + tfName + " reading:</b> " + esc(v.words) + (v.regime ? " (" + v.regime.toLowerCase() + " market)" : "") +
        (v.failure_level ? " · fails on a " + tfName.toLowerCase() + " close " + (v.failure_level.name === "S1" ? "below" : "above") + " " + v.failure_level.name + " " + v.failure_level.level : "") +
        (v.failure_broken ? " · " + v.failure_broken.name + " " + v.failure_broken.level + " broken, read set to Neutral" : ""));
      (a.patterns || []).forEach(function (p) {
        parts.push("<b>" + esc(p.name) + "</b> · " + esc(p.state) + " · key level " + p.key_level + (p.target != null ? " · target " + p.target : "") +
          (p.confirmed_on ? " · confirmed " + p.confirmed_on : ""));
      });
      if (a.fibonacci && a.fibonacci.on_level) parts.push("Price is on the " + (parseFloat(a.fibonacci.on_level) * 100).toFixed(1) + "% Fibonacci retracement.");
      notes.innerHTML = parts.join("<br>");
    }

    setTf("1d");
  }

  function line(g, x1, y1, x2, y2) { g.beginPath(); g.moveTo(x1, y1); g.lineTo(x2, y2); g.stroke(); }
  function niceStep(r) { var p = Math.pow(10, Math.floor(Math.log10(r))), m = r / p; return (m < 1.5 ? 1 : m < 3 ? 2 : m < 7 ? 5 : 10) * p; }
  function fmt(v) { return Math.abs(v) >= 1000 ? v.toFixed(0) : Math.abs(v) >= 100 ? v.toFixed(1) : v.toFixed(2); }
  function cap(s) { return s.charAt(0).toUpperCase() + s.slice(1); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]; }); }

  function start() { document.querySelectorAll(".tchart[data-ticker]").forEach(init); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();
