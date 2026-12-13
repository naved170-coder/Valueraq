/* Progressive enhancement for valuation tools and calculators.
   Without JavaScript the form posts normally and the server renders a (noindex) result page. */
(function () {
  "use strict";
  /* Same reading of a typed figure as the server: "$5,000", "5 000", "USD 5000", "5k" and "1.2m" all work. */
  function num(v) {
    var s = String(v || "").replace(/[\s,$%]/g, "").toLowerCase().replace(/^usd|usd$/g, ""), m = 1;
    if (/[km]$/.test(s)) { m = s.slice(-1) === "k" ? 1e3 : 1e6; s = s.slice(0, -1); }
    if (!/^[-+]?(\d+\.?\d*|\.\d+)$/.test(s)) return null;
    return parseFloat(s) * m;
  }
  var forms = document.querySelectorAll("form[data-calc]");
  Array.prototype.forEach.call(forms, function (form) {
    var out = document.getElementById(form.getAttribute("data-out"));
    var btn = form.querySelector("button[type=submit]");
    var started = false, initial = out ? out.innerHTML : "";
    var rows = form.querySelector("[data-src-rows]"), tpl = form.querySelector("template[data-src-template]");
    var startRows = rows ? rows.children.length : 0;
    function total() {
      if (!rows) return;
      var sum = 0;
      Array.prototype.forEach.call(rows.querySelectorAll("input[name=src_amount]"), function (i) {
        var v = num(i.value); if (v !== null && v > 0) sum += v;
      });
      form.querySelector("[data-src-total]").textContent = "$" + Math.round(sum).toLocaleString("en-US");
      var n = rows.children.length;
      Array.prototype.forEach.call(rows.querySelectorAll("[data-src-del]"), function (b) { b.hidden = n < 2; });
    }
    if (rows) {
      form.querySelector("[data-src-add]").addEventListener("click", function () {
        rows.appendChild(tpl.content.cloneNode(true));
        var amount = rows.lastElementChild.querySelector("input"); if (amount) amount.focus();
        total();
      });
      rows.addEventListener("click", function (e) {
        var b = e.target.closest("[data-src-del]"); if (!b) return;
        var r = b.closest(".src-row"), next = r.nextElementSibling || r.previousElementSibling;
        r.remove(); total();
        if (next) next.querySelector("input").focus();
      });
      rows.addEventListener("input", total);
      total();
    }
    /* "Don't know your profit?": costs box fills in profit = revenue - costs. Typing profit yourself stops the auto-fill. */
    var costs = form.querySelector("[name=monthly_costs]"), profit = form.querySelector("[name=monthly_profit]");
    if (costs && profit) {
      var note = form.querySelector("[data-costs-note]"), noteText = note ? note.textContent : "", manual = false;
      var money = function (x) { return (x < 0 ? "−$" : "$") + Math.abs(Math.round(x)).toLocaleString("en-US"); };
      var revenue = function () {
        var el = form.querySelector("[name=monthly_revenue]") || form.querySelector("[name=mrr]");
        if (el) return num(el.value);
        if (!rows) return null;
        var sum = 0, any = false;
        Array.prototype.forEach.call(rows.querySelectorAll("input[name=src_amount]"), function (i) { var v = num(i.value); if (v !== null && v > 0) { sum += v; any = true; } });
        return any ? sum : null;
      };
      var calc = function () {
        var c = num(costs.value), r = revenue();
        if (c === null || r === null || manual) { if (c === null && note) note.textContent = noteText; return; }
        profit.value = String(Math.round(r - c));
        if (note) note.textContent = "Profit worked out for you: " + money(r) + " revenue minus " + money(c) + " costs = " + money(r - c) + ".";
      };
      costs.addEventListener("input", function () { manual = false; calc(); });
      profit.addEventListener("input", function () { manual = true; });
      form.addEventListener("input", function (e) { if (e.target !== costs && e.target !== profit && costs.value) calc(); });
    }
    form.addEventListener("reset", function () {
      clearErrors(form);
      if (rows) { while (rows.children.length > startRows) rows.lastElementChild.remove(); setTimeout(total, 0); }
      if (out) out.innerHTML = initial;
      setTimeout(function () { var f = form.querySelector("input, select"); if (f) f.focus(); }, 0);
    });
    form.addEventListener("input", function () {
      if (!started && window.vqTrack) { started = true; window.vqTrack("tool_started", { tool: form.getAttribute("data-calc") }); }
    });
    form.addEventListener("submit", function (e) {
      e.preventDefault();
      clearErrors(form);
      btn.disabled = true; var label = btn.textContent; btn.textContent = "Calculating…";
      fetch(form.action, { method: "POST", body: new FormData(form), headers: { "Accept": "application/json" }, credentials: "same-origin" })
        .then(function (r) { return r.json().then(function (j) { return { status: r.status, body: j }; }); })
        .then(function (res) {
          var j = res.body;
          if (j.ok) {
            out.innerHTML = j.html; out.hidden = false;
            out.setAttribute("tabindex", "-1"); out.focus({ preventScroll: true });
            out.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
          } else {
            showErrors(form, j.fields || {}, j.error || "Please check your inputs.");
          }
        })
        .catch(function () { form.submit(); })
        .then(function () { btn.disabled = false; btn.textContent = label; });
    });
  });
  /* "Value another business": clear the form and go back to it. */
  document.addEventListener("click", function (e) {
    var a = e.target.closest && e.target.closest("[data-new-valuation]"); if (!a) return;
    var form = document.querySelector("form[data-calc]"); if (!form) return;
    e.preventDefault();
    form.reset();
    form.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  });
  function clearErrors(form) {
    Array.prototype.forEach.call(form.querySelectorAll(".field.error"), function (f) { f.classList.remove("error"); });
    Array.prototype.forEach.call(form.querySelectorAll(".err.js"), function (e) { e.remove(); });
    var g = form.querySelector(".form-error"); if (g) g.hidden = true;
  }
  function showErrors(form, fields, msg) {
    var g = form.querySelector(".form-error"); if (g) { g.textContent = msg; g.hidden = false; }
    Object.keys(fields).forEach(function (k) {
      var input = form.querySelector("[name='" + k + "']") || form.querySelector("[data-fields~='" + k + "']");
      if (!input) return;
      var field = input.closest(".field"); field.classList.add("error");
      var dt = field.closest("details"); if (dt) dt.open = true;   // an error inside a fold-out must be visible
      var p = document.createElement("p"); p.className = "err js"; p.textContent = fields[k]; field.appendChild(p);
    });
    /* On a phone the message is often off screen: go to the first box that needs fixing. */
    var bad = form.querySelector(".field.error"), to = bad || g;
    if (!to) return;
    to.scrollIntoView({ block: "start" });
    var box = bad && (bad.querySelector("input") || bad.querySelector("select"));
    if (box) box.focus({ preventScroll: true });
  }
})();
