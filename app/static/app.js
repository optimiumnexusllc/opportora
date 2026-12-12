/* Opportora — petites améliorations progressives. Tout fonctionne aussi sans JavaScript. */
(function () {
  "use strict";

  // Filtres : envoi automatique au changement de sélection
  document.querySelectorAll("select[data-autosubmit]").forEach(function (el) {
    el.addEventListener("change", function () { if (el.form) el.form.submit(); });
  });

  // Confirmation avant une action irréversible
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.confirm(form.getAttribute("data-confirm"))) e.preventDefault();
    });
  });

  // Impression de la fiche
  document.querySelectorAll("[data-print]").forEach(function (b) {
    b.addEventListener("click", function () { window.print(); });
  });

  // Check-list du dossier : coche en arrière-plan, sans recharger la page
  var list = document.querySelector("[data-checklist]");
  if (list && window.fetch) {
    var total = parseInt(list.getAttribute("data-total"), 10) || 0;
    var label = list.getAttribute("data-label") || "";
    var bar = document.querySelector("[data-progress]");
    var text = document.querySelector("[data-progress-label]");
    list.addEventListener("submit", function (e) {
      var form = e.target;
      e.preventDefault();
      var li = form.closest("li");
      var input = form.querySelector("input[name=done]");
      var button = form.querySelector("button");
      button.disabled = true;
      fetch(form.action, { method: "POST", body: new FormData(form), credentials: "same-origin",
                           headers: { "X-Requested-With": "fetch", "Accept": "application/json" } })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (data) {
          var nowDone = input.value === "1";
          li.classList.toggle("done", nowDone);
          button.setAttribute("aria-checked", nowDone ? "true" : "false");
          input.value = nowDone ? "" : "1";
          if (bar) bar.style.width = Math.round(100 * data.done / Math.max(1, data.total || total)) + "%";
          if (text) text.textContent = label.replace("{done}", data.done).replace("{total}", data.total || total);
        })
        .catch(function () { form.submit(); })
        .finally(function () { button.disabled = false; });
    });
  }

  // Couleurs : le sélecteur et le champ texte restent synchronisés
  document.querySelectorAll("input[data-color-for]").forEach(function (picker) {
    var text = document.getElementById(picker.getAttribute("data-color-for"));
    if (!text) return;
    picker.addEventListener("input", function () { text.value = picker.value.toUpperCase(); text.dispatchEvent(new Event("input", { bubbles: true })); });
    text.addEventListener("input", function () { if (/^#[0-9a-fA-F]{6}$/.test(text.value)) picker.value = text.value; });
  });

  // Aperçu en direct du thème de la marque
  var form = document.querySelector("[data-theme-form]");
  var pv = document.querySelector("[data-preview]");
  if (form && pv) {
    var fonts = { "public-sans": "Public Sans", "ibm-plex-sans": "IBM Plex Sans", "manrope": "Manrope",
                  "source-serif-4": "Source Serif 4", "atkinson-hyperlegible": "Atkinson Hyperlegible" };
    var lum = function (hex) {
      var c = [1, 3, 5].map(function (i) {
        var v = parseInt(hex.substr(i, 2), 16) / 255;
        return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
      });
      return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
    };
    var readable = function (bg) {
      var l = lum(bg), white = 1.05 / (l + 0.05), dark = (l + 0.05) / (lum("#14213D") + 0.05);
      return white >= dark ? "#FFFFFF" : "#14213D";
    };
    var val = function (name) { var el = form.querySelector("[name=" + name + "]"); return el ? el.value : ""; };
    var ok = function (v) { return /^#[0-9a-fA-F]{6}$/.test(v); };
    var update = function () {
      ["ink", "paper", "surface", "primary", "accent", "danger"].forEach(function (k) {
        var v = val(k); if (ok(v)) pv.style.setProperty("--pv-" + k, v);
      });
      if (ok(val("primary"))) pv.style.setProperty("--pv-on-primary", readable(val("primary")));
      var r = parseInt(val("radius"), 10); if (!isNaN(r)) pv.style.setProperty("--pv-radius", r + "px");
      var header = { light: val("surface"), ink: val("ink"), primary: val("primary") }[val("header_style")];
      if (ok(header)) { pv.style.setProperty("--pv-header", header); pv.style.setProperty("--pv-header-fg", readable(header)); }
      var f = fonts[val("font")]; if (f) pv.style.setProperty("--pv-font", "'" + f + "',system-ui,sans-serif");
      var h = val("heading_font"); h = h === "same" ? f : fonts[h];
      if (h) pv.style.setProperty("--pv-heading", "'" + h + "',system-ui,sans-serif");
      var logo = pv.querySelector("[data-preview-logo]"), acc = val("logo_accent");
      if (logo && logo.dataset.name === undefined) logo.dataset.name = logo.textContent;
      if (logo) {
        var name = logo.dataset.name, i = acc ? name.toLowerCase().indexOf(acc.toLowerCase()) : -1;
        logo.textContent = "";
        if (i < 0) { logo.textContent = name; }
        else {
          logo.appendChild(document.createTextNode(name.slice(0, i)));
          var s = document.createElement("span"); s.textContent = name.slice(i, i + acc.length); logo.appendChild(s);
          logo.appendChild(document.createTextNode(name.slice(i + acc.length)));
        }
      }
    };
    form.addEventListener("input", update);
    form.addEventListener("change", update);
  }
})();
