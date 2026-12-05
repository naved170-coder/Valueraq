/* Rough price check inside the sell form. Sends category, price, revenue, profit and age; the check stores nothing. */
(function () {
  "use strict";
  var f = document.querySelector("form[data-listing-form]"), box = document.querySelector("[data-price-check]");
  if (!f || !box || !window.fetch) return;
  var timer, last = "", seq = 0;
  function val(name) { var el = f.elements[name]; return el ? String(el.value).replace(/[$,\s]/g, "") : ""; }
  function revenue() {
    var t = 0, any = false;
    Array.prototype.forEach.call(f.querySelectorAll("input[data-sum='revenue']"), function (i) {
      var v = parseFloat(i.value.replace(/[$,\s]/g, ""));
      if (!isNaN(v)) { t += v; any = true; }
    });
    return any ? String(t) : "";
  }
  function add(tag, text, cls) {
    var el = document.createElement(tag);
    el.textContent = text;
    if (cls) el.className = cls;
    box.appendChild(el);
    return el;
  }
  function show(j) {
    box.textContent = "";
    if (!j || !j.position) { box.hidden = true; return; }
    add("p", "Rough price check: your asking price of " + j.price + " is " + j.position + " our rough range of " + j.low + " to " + j.high + ".");
    add("p", "A rough estimate from category, price, revenue, profit and age only. It is not a valuation." +
      (j.recurring ? " It treats all your monthly revenue as recurring." : "") + " The check does not store them.", "hint");
    var a = add("p", "", "hint").appendChild(document.createElement("a"));
    a.href = j.tool_path; a.target = "_blank"; a.rel = "noopener";
    a.textContent = "Check it with the full free " + j.tool_name + " (opens in a new tab)";
    box.hidden = false;
  }
  function run() {
    var d = { category: val("category"), asking_price: val("asking_price"), monthly_revenue: revenue(),
              monthly_profit: val("monthly_profit"), age_years: val("age_years") };
    if (!d.category || !d.asking_price || !d.monthly_revenue || !d.monthly_profit) { last = ""; seq++; show(null); return; }
    var key = JSON.stringify(d);
    if (key === last) return;
    last = key;
    var mine = ++seq, body = new URLSearchParams(d);
    body.set("csrf", f.elements.csrf.value);
    fetch("/sell/price-check/", { method: "POST", body: body, credentials: "same-origin" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (j) { if (mine === seq) show(j); })
      .catch(function () { if (mine === seq) { last = ""; show(null); } });
  }
  function soon() { clearTimeout(timer); timer = setTimeout(run, 700); }
  f.addEventListener("input", soon);
  f.addEventListener("change", soon);
  soon();
})();
