/* Listing page: tap a question to add it to the message box. No libraries. */
(function () {
  "use strict";
  var box = document.getElementById("i-msg");
  if (!box) return;
  var chips = document.querySelectorAll(".ask-chips [data-ask]");
  for (var i = 0; i < chips.length; i++) {
    chips[i].addEventListener("click", function () {
      var q = this.getAttribute("data-ask");
      var v = box.value;
      if (v.indexOf(q) !== -1) { box.focus(); return; }
      box.value = v + (v && !/\s$/.test(v) ? "\n" : "") + q;
      box.focus();
      box.setSelectionRange(box.value.length, box.value.length);
    });
  }
})();
