/* VALUERAQ first-party analytics + Core Web Vitals beacon (~2 KB). No third parties. */
(function () {
  "use strict";
  var d = document, w = window, tpl = d.body.getAttribute("data-template") || "";
  function ck(n) { var m = d.cookie.match("(?:^|; )" + n + "=([^;]*)"); return m ? decodeURIComponent(m[1]) : null; }
  function setck(n, v) { d.cookie = n + "=" + encodeURIComponent(v) + "; path=/; max-age=1800; SameSite=Lax" + (location.protocol === "https:" ? "; Secure" : ""); }
  function send(url, obj) {
    var body = JSON.stringify(obj);
    try { if (navigator.sendBeacon && navigator.sendBeacon(url, new Blob([body], { type: "application/json" }))) return; } catch (e) {}
    try { fetch(url, { method: "POST", body: body, keepalive: true, headers: { "Content-Type": "application/json" } }); } catch (e) {}
  }
  var sid = ck("vq_sid"), first = !sid, path = location.pathname;
  if (first) { sid = Math.random().toString(36).slice(2) + Date.now().toString(36); setck("vq_lp", path); }
  setck("vq_sid", sid);
  var um = (location.search.match(/[?&]utm_medium=([^&]+)/) || [])[1];
  var ev = { n: "page_view", p: path, sid: sid, lp: ck("vq_lp") || path, ch: ck("vq_ch"), t: tpl };
  if (first) {
    ev.first = 1; ev.ref = d.referrer; ev.um = um;
    fetch("/api/events/", { method: "POST", body: JSON.stringify(ev), headers: { "Content-Type": "application/json" }, keepalive: true })
      .then(function (r) { return r.json(); }).then(function (j) { if (j && j.ch) setck("vq_ch", j.ch); }).catch(function () {});
  } else { setck("vq_ch", ck("vq_ch") || "direct"); send("/api/events/", ev); }
  w.vqTrack = function (name, props) { send("/api/events/", { n: name, p: path, sid: sid, lp: ck("vq_lp"), ch: ck("vq_ch"), x: props }); };

  /* Core Web Vitals (field data), sent once when the page is hidden. */
  if (!("PerformanceObserver" in w)) return;
  var v = { LCP: 0, CLS: 0, INP: 0 }, sent = false, sess = 0, sessVal = 0, last = 0;
  function obs(type, cb) { try { new PerformanceObserver(function (l) { l.getEntries().forEach(cb); }).observe({ type: type, buffered: true }); } catch (e) {} }
  obs("largest-contentful-paint", function (e) { v.LCP = e.startTime; });
  obs("layout-shift", function (e) {
    if (e.hadRecentInput) return;
    if (e.startTime - last > 1000 || e.startTime - sess > 5000) { sess = e.startTime; sessVal = 0; }
    last = e.startTime; sessVal += e.value; if (sessVal > v.CLS) v.CLS = sessVal;
  });
  try { new PerformanceObserver(function (l) { l.getEntries().forEach(function (e) { if (e.interactionId && e.duration > v.INP) v.INP = e.duration; }); })
    .observe({ type: "event", buffered: true, durationThreshold: 40 }); } catch (e) {}
  function flush() {
    if (sent) return; sent = true;
    var nav = performance.getEntriesByType && performance.getEntriesByType("navigation")[0];
    if (nav) send("/api/vitals/", { m: "TTFB", v: Math.round(nav.responseStart), t: tpl, p: path });
    if (v.LCP) send("/api/vitals/", { m: "LCP", v: Math.round(v.LCP), t: tpl, p: path });
    send("/api/vitals/", { m: "CLS", v: Math.round(v.CLS * 1000) / 1000, t: tpl, p: path });
    if (v.INP) send("/api/vitals/", { m: "INP", v: Math.round(v.INP), t: tpl, p: path });
  }
  d.addEventListener("visibilitychange", function () { if (d.visibilityState === "hidden") flush(); });
  w.addEventListener("pagehide", flush);
})();
/* Show/hide password buttons */
document.addEventListener("click", function (e) {
  var b = e.target.closest && e.target.closest("[data-pw-toggle]");
  if (!b) return;
  var i = document.getElementById(b.getAttribute("data-pw-toggle"));
  if (!i) return;
  var show = i.type === "password";
  i.type = show ? "text" : "password";
  b.setAttribute("aria-pressed", show ? "true" : "false");
  b.setAttribute("aria-label", show ? "Hide password" : "Show password");
});
/* Monthly / Yearly switch on plan cards */
document.addEventListener("click", function (e) {
  var b = e.target.closest && e.target.closest(".period button[data-period]");
  if (!b) return;
  var card = b.closest("[data-period]:not(button)");
  if (!card) return;
  card.setAttribute("data-period", b.getAttribute("data-period"));
  Array.prototype.forEach.call(b.parentNode.querySelectorAll("button"), function (x) {
    x.setAttribute("aria-pressed", x === b ? "true" : "false");
  });
});
/* Live word count under a textarea: data-wordcount="<id of the hint>" data-wordgoal="120".
   data-strip is a JSON list of template headings and hints that are not the writer's own words and are not counted. */
(function () {
  function typed(t) {
    var v = t.value, strip = [];
    try { strip = JSON.parse(t.getAttribute("data-strip") || "[]"); } catch (e) {}
    strip.forEach(function (s) { if (s) v = v.split(s).join(" "); });
    return (v.match(/[A-Za-z0-9']+/g) || []).length;
  }
  function update(t) {
    var out = document.getElementById(t.getAttribute("data-wordcount"));
    if (!out) return;
    var n = typed(t);
    var goal = parseInt(t.getAttribute("data-wordgoal"), 10) || 0;
    var min = parseInt(t.getAttribute("data-wordmin"), 10) || 0;
    var extra = "";
    if (min && n < min) extra = " · " + (min - n) + " more needed to submit";
    else if (goal) extra = n >= goal ? " · long enough for search engines" : " · " + (goal - n) + " more to reach " + goal;
    out.textContent = n + " word" + (n === 1 ? "" : "s") + " of your own" + extra;
  }
  Array.prototype.forEach.call(document.querySelectorAll("textarea[data-wordcount]"), function (t) {
    update(t);
    t.addEventListener("input", function () { update(t); });
  });
})();
/* Seller form: live revenue, cost and profit totals; hide online-only fields for physical businesses.
   Costs: one total box; if any line of the breakdown is filled the total is the sum of the lines.
   Profit = revenue - costs once costs are known; otherwise the seller can type it. */
(function () {
  var f = document.querySelector("form[data-listing-form]");
  if (!f) return;
  function n(v) { v = (v || "").replace(/[$,\s]/g, ""); var x = parseFloat(v); return isNaN(x) ? null : x; }
  function money(x) { return (x < 0 ? "−$" : "$") + Math.abs(Math.round(x)).toLocaleString("en-US"); }
  function online() { var r = f.querySelector("input[name=presence]:checked"); return !r || r.value !== "physical"; }
  function sum(kind) {
    var t = 0, any = false;
    Array.prototype.forEach.call(f.querySelectorAll("input[data-sum='" + kind + "']"), function (i) {
      if (i.closest("[data-online]") && !online()) return;
      var v = n(i.value); if (v !== null) { t += v; any = true; }
    });
    return any ? t : null;
  }
  var total = f.querySelector("[data-costs-total]"), profit = f.querySelector("[data-profit]");
  var hint = f.querySelector("[data-profit-hint]"), hintText = hint ? hint.textContent : "";
  function update() {
    Array.prototype.forEach.call(f.querySelectorAll("[data-online]"), function (el) { el.hidden = !online(); });
    var r = sum("revenue"), lines = sum("costs");
    var rv = f.querySelector("[data-total=revenue]");
    if (rv) rv.textContent = r === null ? "—" : money(r);
    var c = null;
    if (total) {
      if (lines !== null) { total.value = String(Math.round(lines)); total.readOnly = true; } else { total.readOnly = false; }
      c = n(total.value);
    }
    if (profit) {
      if (r !== null && c !== null) {
        profit.value = String(Math.round(r - c)); profit.readOnly = true;
        if (hint) hint.textContent = "Worked out for you: " + money(r) + " revenue minus " + money(c) + " costs.";
      } else {
        profit.readOnly = false;
        if (hint) hint.textContent = hintText;
      }
    }
  }
  f.addEventListener("input", update);
  f.addEventListener("change", update);
  update();
})();
/* Click tracking: any element with data-track="<button name>" (and optional data-tool) sends one result_click event.
   A block with data-track-once="<event>" sends that event the first time someone types in it.
   A form that is, or holds, a block with data-track-submit="<event>" sends that event each time it is submitted. */
(function () {
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("[data-track]");
    if (!a || !window.vqTrack) return;
    var p = { button: a.getAttribute("data-track") };
    var t = a.getAttribute("data-tool"); if (t) p.tool = t;
    window.vqTrack("result_click", p);
  }, true);
  var seen = {};
  function typed(e) {
    var b = e.isTrusted && e.target.closest && e.target.closest("[data-track-once]");
    if (!b || !window.vqTrack) return;
    var name = b.getAttribute("data-track-once");
    if (seen[name]) return;
    seen[name] = 1;
    var p = {}, t = b.getAttribute("data-tool"); if (t) p.tool = t;
    window.vqTrack(name, p);
  }
  /* Typing or choosing something, not just tapping into a box: the counts should mean a real start. */
  document.addEventListener("input", typed);
  document.addEventListener("change", typed);
  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (!f || !f.matches || !window.vqTrack) return;
    var b = f.matches("[data-track-submit]") ? f : f.querySelector("[data-track-submit]");
    if (!b) return;
    var p = {}, t = b.getAttribute("data-tool"); if (t) p.tool = t;
    window.vqTrack(b.getAttribute("data-track-submit"), p);
  }, true);
})();
