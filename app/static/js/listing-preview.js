/* Live preview of the marketplace card inside the sell form. Reads the boxes on the page; sends and stores nothing.
   Figures are worked out as the server does: revenue is the sum of the income sources, and once costs are known
   profit is revenue minus costs (the breakdown lines win over the total box). Never reads website, email or phone. */
(function () {
  "use strict";
  var f = document.querySelector("form[data-listing-form]"), box = document.querySelector("[data-listing-preview]");
  if (!f || !box) return;
  var timer;

  function el(k) { return box.querySelector("[data-lp='" + k + "']"); }
  function set(k, v) { var e = el(k); if (e) e.textContent = v; }
  /* Same as the server: commas, $ and spaces are ignored; a negative or unreadable number counts as empty. */
  function n(v) {
    v = String(v || "").replace(/[$,\s]/g, "");
    if (!v || !/^\d*\.?\d+$|^\d+\.$/.test(v)) return null;
    var x = parseFloat(v);
    return isNaN(x) || x < 0 ? null : x;
  }
  function val(name) { var e = f.elements[name]; return e && e.value !== undefined ? e.value : ""; }
  function sum(kind) {
    var t = 0, any = false;
    Array.prototype.forEach.call(f.querySelectorAll("input[data-sum='" + kind + "']"), function (i) {
      var v = n(i.value); if (v !== null) { t += Math.round(v); any = true; }
    });
    return any ? t : null;
  }
  /* The site's money filter, compact form used on the marketplace cards: $9,500, $12K, $1.25M. */
  function money(x) {
    if (x === null) return "—";
    var a = Math.abs(x), s;
    if (a >= 1000000) s = "$" + (a / 1000000).toFixed(2).replace(/\.00$/, "") + "M";
    else if (a >= 10000) s = "$" + Math.round(a / 1000) + "K";
    else s = "$" + Math.round(a).toLocaleString("en-US");
    return (x < 0 ? "−" : "") + s;
  }

  function render() {
    var cat = f.elements.category, opt = cat && cat.selectedIndex >= 0 ? cat.options[cat.selectedIndex] : null;
    set("category", opt && opt.value ? opt.text : "Category");

    var title = val("title").trim(), h = el("title");
    set("title", title || "Your listing title");
    if (h) h.classList.toggle("lp-empty", !title);

    var head = val("headline").trim(), hp = el("headline");
    if (hp) { hp.textContent = head; hp.hidden = !head; }

    var asking = n(val("asking_price")), revenue = sum("revenue"), lines = sum("costs");
    var costs = lines !== null ? lines : n(val("costs_total"));
    if (costs !== null) costs = Math.round(costs);
    var profit = revenue !== null && costs !== null ? revenue - costs : n(val("monthly_profit"));
    var age = n(val("age_years"));

    set("asking", money(asking));
    set("revenue", revenue ? money(revenue) : "—");
    set("profit", money(profit));
    set("multiple", asking && profit && profit > 0 ? (asking / (profit * 12)).toFixed(1) + "×" : "—");
    set("age", age ? age.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + " yr" : "—");
  }
  /* Wait a tick so the totals script has finished filling in costs and profit. */
  function soon() { clearTimeout(timer); timer = setTimeout(render, 0); }

  f.addEventListener("input", soon);
  f.addEventListener("change", soon);
  f.addEventListener("reset", function () { setTimeout(render, 0); });
  box.hidden = false;
  render();
})();
