/* Keeps a copy of the unsent new-listing form in this browser (localStorage). It is never sent anywhere.
   Only the boxes named below are kept: never passwords, email, phone, website address, pasted text or hidden fields. */
(function () {
  "use strict";
  var KEY = "vq_listing_draft";
  function get() { try { return JSON.parse(window.localStorage.getItem(KEY) || "null"); } catch (e) { return null; } }
  function put(d) { try { window.localStorage.setItem(KEY, JSON.stringify(d)); return true; } catch (e) { return false; } }
  function drop() { try { window.localStorage.removeItem(KEY); } catch (e) {} }

  /* The page shown after a successful submit or save. */
  if (document.currentScript && document.currentScript.hasAttribute("data-saved")) { drop(); return; }

  var f = document.querySelector("form[data-listing-form][data-draft]");
  if (!f) return;
  var FIGURES = /^(category|asking_price|age_years|seg_(name|amount)_\d|costs_total|exp_[a-z_]+|monthly_profit)$/;
  var OTHER = /^(title|description|presence|owner_hours|monthly_traffic|roas|business_model|headline|industry|country|growth_note|assets_included|reason_for_sale)$/;
  var note = f.querySelector("[data-draft-note]"), text = f.querySelector("[data-draft-text]");
  var timer, quiet = false, dirty = false;

  function fields() {
    return Array.prototype.filter.call(f.elements, function (el) {
      return el.name && el.type !== "hidden" && el.type !== "password" && (FIGURES.test(el.name) || OTHER.test(el.name));
    });
  }
  /* The description starts with template headings and hints: on their own they count as empty. */
  function blank(el) {
    var v = el.value;
    if (el.name === "description") {
      var strip = [];
      try { strip = JSON.parse(el.getAttribute("data-strip") || "[]"); } catch (e) {}
      strip.forEach(function (s) { if (s) v = v.split(s).join(""); });
    }
    return !v.trim();
  }
  function collect() {
    var d = {};
    fields().forEach(function (el) {
      if (el.type === "radio") { if (el.checked) d[el.name] = el.value; }
      else if (!blank(el)) d[el.name] = el.value;
    });
    return d;
  }
  function say(msg) { if (note) { text.textContent = msg; note.hidden = !msg; } }
  function save() {
    clearTimeout(timer);
    if (!dirty) return;
    dirty = false;
    var d = collect();
    if (!Object.keys(d).length) { drop(); say(""); }
    else if (put(d)) say("What you type is saved in this browser until you send it.");
  }
  function poke(el) { el.dispatchEvent(new Event("input", { bubbles: true })); }   /* totals and word count */

  /* Fill only empty boxes. Figures come back only if the server provided none, so old and new are never mixed. */
  function restore(d) {
    var els = fields(), cat = f.elements.category.value;
    if (cat && d.category && d.category !== cat) return 0;   /* a different business */
    var hasFigures = els.some(function (el) { return el.name !== "category" && FIGURES.test(el.name) && el.value; });
    var picked = !!f.querySelector("input[name=presence]:checked"), done = [];
    els.forEach(function (el) {
      var v = d[el.name];
      if (typeof v !== "string" || (hasFigures && FIGURES.test(el.name))) return;
      if (el.type === "radio") { if (picked || el.value !== v) return; el.checked = true; }
      else { if (!blank(el)) return; el.value = v; if (el.value !== v) return; }
      done.push(el);
      for (var p = el.closest("details"); p && f.contains(p); p = p.parentElement.closest("details")) p.open = true;
    });
    quiet = true;
    done.forEach(poke);
    quiet = false;
    return done.length;
  }

  var stored = get();
  if (stored && f.hasAttribute("data-restore")) {
    if (restore(stored)) say("We put back what you typed last time, saved in this browser.");
  } else if (!f.hasAttribute("data-restore")) {
    dirty = true; if (Object.keys(collect()).length) save(); dirty = false;   /* keep what the server sent back */
  }

  function changed() { if (quiet) return; dirty = true; clearTimeout(timer); timer = setTimeout(save, 400); }
  f.addEventListener("input", changed);
  f.addEventListener("change", changed);
  window.addEventListener("pagehide", save);

  var clear = f.querySelector("[data-draft-clear]");
  if (clear) clear.addEventListener("click", function () {
    if (!window.confirm("Clear the saved copy and reset the form?")) return;
    clearTimeout(timer);
    dirty = false;
    drop();
    quiet = true;
    f.reset();
    fields().forEach(poke);
    quiet = false;
    say("");
  });
})();
