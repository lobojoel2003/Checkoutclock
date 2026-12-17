// Checkoutclock: chart tooltips and one-click selection tags. No dependencies.
(function () {
  "use strict";

  // ------------------------------------------------------------ tooltips
  // Any element with data-tip shows it on hover and keyboard focus.
  // The first line is the heading; tip text is inserted with textContent.
  var tip = document.createElement("div");
  tip.className = "tooltip";
  tip.setAttribute("role", "tooltip");
  document.body.appendChild(tip);

  function render(text) {
    tip.textContent = "";
    var lines = String(text).split("\n");
    var head = document.createElement("strong");
    head.textContent = lines.shift();
    tip.appendChild(head);
    lines.forEach(function (line) {
      var row = document.createElement("div");
      row.className = "row";
      row.textContent = line;
      tip.appendChild(row);
    });
  }

  function place(x, y) {
    var pad = 14;
    var rect = tip.getBoundingClientRect();
    var left = x + pad;
    var top = y + pad;
    if (left + rect.width > window.innerWidth - 8) left = x - rect.width - pad;
    if (top + rect.height > window.innerHeight - 8) top = y - rect.height - pad;
    tip.style.left = Math.max(8, left) + "px";
    tip.style.top = Math.max(8, top) + "px";
  }

  function show(target, x, y) {
    render(target.getAttribute("data-tip"));
    tip.classList.add("show");
    place(x, y);
  }

  function hide() { tip.classList.remove("show"); }

  document.addEventListener("pointermove", function (event) {
    var target = event.target.closest && event.target.closest("[data-tip]");
    if (target) show(target, event.clientX, event.clientY);
    else hide();
  });
  document.addEventListener("focusin", function (event) {
    var target = event.target.closest && event.target.closest("[data-tip]");
    if (!target) return;
    var r = target.getBoundingClientRect();
    show(target, r.left + r.width / 2, r.top);
  });
  document.addEventListener("focusout", hide);
  document.addEventListener("scroll", hide, { passive: true });

  // ---------------------------------------------------------------- toast
  var toast = document.createElement("div");
  toast.className = "toast";
  toast.setAttribute("role", "status");
  toast.setAttribute("aria-live", "polite");
  document.body.appendChild(toast);
  var toastTimer;
  function say(message) {
    toast.textContent = message;
    toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toast.classList.remove("show"); }, 2400);
  }

  // ------------------------------------------------------- selection tags
  // Forms with class js-tag post without a page load; without JS they post normally.
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (!form.classList || !form.classList.contains("js-tag")) return;
    event.preventDefault();
    var row = form.closest("[data-title-row]");
    var data = new FormData(form);
    if (event.submitter && event.submitter.name) data.set(event.submitter.name, event.submitter.value);
    fetch(form.action, {
      method: "POST",
      body: data,
      headers: { Accept: "application/json", "X-Requested-With": "fetch" },
      credentials: "same-origin",
    })
      .then(function (response) {
        return response.json().then(function (body) { return { ok: response.ok, body: body }; });
      })
      .then(function (result) {
        if (!result.ok) {
          say("Not saved. Open the title to fix it.");
          return;
        }
        var action = result.body.action;
        if (row) {
          row.classList.toggle("is-decided", Boolean(action));
          row.querySelectorAll(".tag").forEach(function (button) {
            button.setAttribute("aria-pressed", String(button.value === action));
          });
          var label = row.querySelector("[data-decision-label]");
          if (label) label.textContent = action ? "Decided by " + result.body.decided_by : "Suggested";
        }
        say(action ? "Tagged: " + result.body.action_label : "Decision cleared");
      })
      .catch(function () { form.submit(); });
  });
})();
