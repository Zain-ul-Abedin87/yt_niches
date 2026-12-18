// YT Intelligence: small progressive enhancements. Every page works without this file;
// it only adds the theme switch, the mobile menu, tabs, confirmations, list filters and
// compare selection. It never fetches data and never changes stored values by itself.
(function () {
  "use strict";
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));

  // ---- theme ------------------------------------------------------------------
  const root = document.documentElement;
  function setThemeIcon() {
    $$("[data-theme-toggle] use").forEach(u => u.setAttribute("href", root.dataset.theme === "dark" ? "#i-sun" : "#i-moon"));
  }
  setThemeIcon();
  document.addEventListener("click", e => {
    if (!e.target.closest("[data-theme-toggle]")) return;
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("yti_theme", root.dataset.theme); } catch (_) {}
    setThemeIcon();
  });

  // ---- mobile menu and search -------------------------------------------------
  document.addEventListener("click", e => {
    const t = e.target.closest("[data-nav-toggle]");
    if (t) {
      const open = document.body.classList.toggle("nav-open");
      t.setAttribute("aria-expanded", open ? "true" : "false");
      return;
    }
    if (document.body.classList.contains("nav-open") && !e.target.closest("#side")) {
      document.body.classList.remove("nav-open");
      $$("[data-nav-toggle]").forEach(b => b.setAttribute("aria-expanded", "false"));
    }
    if (e.target.closest("[data-search-toggle]")) {
      const f = $("#top-search"); f.classList.toggle("open"); if (f.classList.contains("open")) $("#q").focus();
    }
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") document.body.classList.remove("nav-open");
    if (e.key === "/" && !e.target.closest("input,textarea,select")) { const q = $("#q"); if (q) { e.preventDefault(); q.focus(); } }
  });

  // ---- tabs (remember the last tab per page for this browser tab) ---------------
  $$("[data-tabs]").forEach(list => {
    const key = "tab:" + location.pathname + ":" + list.dataset.tabs;
    const tabs = $$("[role=tab]", list);
    const panels = tabs.map(t => document.getElementById(t.getAttribute("aria-controls")));
    panels.forEach((p, i) => { if (p) { p.setAttribute("role", "tabpanel"); p.setAttribute("aria-labelledby", tabs[i].id); } });
    function show(i, save) {
      tabs.forEach((t, j) => { t.setAttribute("aria-selected", i === j ? "true" : "false"); t.tabIndex = i === j ? 0 : -1; });
      panels.forEach((p, j) => { if (p) p.hidden = i !== j; });
      if (save) try { sessionStorage.setItem(key, tabs[i].id); } catch (_) {}
    }
    let start = 0;
    const want = location.hash ? location.hash.slice(1) : (function () { try { return sessionStorage.getItem(key); } catch (_) { return null; } })();
    tabs.forEach((t, i) => { if (want && (t.id === want || t.getAttribute("aria-controls") === want)) start = i; });
    // a panel that holds the target of the URL (e.g. #notes) wins
    if (location.hash) panels.forEach((p, i) => { if (p && p.querySelector(location.hash.replace(/[^#\w-]/g, ""))) start = i; });
    show(start, false);
    tabs.forEach((t, i) => {
      t.addEventListener("click", () => show(i, true));
      t.addEventListener("keydown", e => {
        const n = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
        if (!n) return;
        e.preventDefault(); const k = (i + n + tabs.length) % tabs.length; show(k, true); tabs[k].focus();
      });
    });
  });

  // ---- confirmation before destructive or quota-using actions ----------------------
  // <form data-confirm="What will happen"> opens a dialog first. Runs in the capture phase,
  // so the busy banner (a bubbling listener) only starts after the user says yes.
  const dlg = $("#confirm-dialog");
  document.addEventListener("submit", e => {
    const f = e.target;
    const text = f.dataset && f.dataset.confirm;
    if (!text || f.dataset.confirmed === "1") return;
    e.preventDefault(); e.stopPropagation();
    const submitter = e.submitter;
    const ok = $("#confirm-ok");
    ok.textContent = f.dataset.confirmOk || "Yes, go ahead";
    if (!dlg || typeof dlg.showModal !== "function") {
      if (window.confirm(text)) { f.dataset.confirmed = "1"; f.requestSubmit ? f.requestSubmit(submitter) : f.submit(); }
      return;
    }
    $("#confirm-text").textContent = text;
    dlg.returnValue = "";
    dlg.showModal();
    dlg.addEventListener("close", function once() {
      dlg.removeEventListener("close", once);
      if (dlg.returnValue !== "ok") return;
      f.dataset.confirmed = "1";
      if (f.requestSubmit) f.requestSubmit(submitter && submitter.form === f ? submitter : undefined); else f.submit();
      setTimeout(() => { delete f.dataset.confirmed; }, 0);
    });
  }, true);

  // ---- list filter: <input data-filter="#list"> filters [data-item] by data-text -----
  function applyFilter(scope) {
    const box = $(scope);
    if (!box) return;
    const input = $(`[data-filter="${scope}"]`);
    const sel = $(`[data-filter-class="${scope}"]`);
    const q = (input ? input.value : "").trim().toLowerCase();
    const cls = sel ? sel.value : "";
    let shown = 0;
    $$("[data-item]", box).forEach(el => {
      const ok = (!q || (el.dataset.text || "").includes(q)) && (!cls || el.dataset.class === cls);
      el.hidden = !ok; if (ok) shown++;
    });
    const out = $(`[data-filter-count="${scope}"]`);
    if (out) out.textContent = shown + (shown === 1 ? " channel" : " channels");
  }
  document.addEventListener("input", e => {
    const t = e.target.closest("[data-filter],[data-filter-class]");
    if (t) applyFilter(t.dataset.filter || t.dataset.filterClass);
  });
  document.addEventListener("change", e => {
    const t = e.target.closest("[data-filter-class]");
    if (t) applyFilter(t.dataset.filterClass);
  });

  // ---- cards / table view switch ---------------------------------------------------
  $$("[data-view]").forEach(group => {
    const key = "view:" + location.pathname + ":" + group.dataset.view;
    const buttons = $$("button[data-show]", group);
    function pick(name, save) {
      buttons.forEach(b => {
        const on = b.dataset.show === name;
        b.setAttribute("aria-pressed", on ? "true" : "false");
        $$(b.dataset.targets).forEach(t => { t.hidden = !on; });
      });
      if (save) try { localStorage.setItem(key, name); } catch (_) {}
    }
    let saved = null; try { saved = localStorage.getItem(key); } catch (_) {}
    pick(buttons.some(b => b.dataset.show === saved) ? saved : buttons[0].dataset.show, false);
    buttons.forEach(b => b.addEventListener("click", () => pick(b.dataset.show, true)));
  });

  // ---- compare selection: 2 to 5 channels, one research group per form ----------
  // Each research group has its own form[data-compare-form]; a checkbox belongs to the form its
  // form="" attribute names, so channels from two groups can never be picked together.
  $$("form[data-compare-form]").forEach(cform => {
    const btn = $("button[type=submit]", cform);
    const note = $("[data-compare-count]", cform);
    const boxes = () => $$(`input[data-compare][form="${cform.id}"]`);
    function sync() {
      const all = boxes();
      const picked = new Set(all.filter(b => b.checked).map(b => b.value));
      all.forEach(b => {
        b.disabled = !b.checked && picked.size >= 5;
        const card = b.closest(".ccard"); if (card) card.classList.toggle("selected", b.checked);
      });
      if (btn) btn.disabled = picked.size < 2;
      if (note) note.textContent = picked.size + " of 5 picked";
    }
    document.addEventListener("change", e => {
      const b = e.target.closest(`input[data-compare][form="${cform.id}"]`);
      if (!b) return;
      // the same channel can appear in a card and a table row: keep both in step
      boxes().filter(x => x.value === b.value).forEach(x => { x.checked = b.checked; });
      sync();
    });
    sync();
  });

  // ---- chart dots: show the exact raw value under the pointer --------------------
  ["mouseover", "focusin", "click"].forEach(ev => document.addEventListener(ev, e => {
    const g = e.target.closest && e.target.closest(".chart g[data-tip]"); if (!g) return;
    const tip = g.closest(".chart").querySelector(".tip"); if (tip) tip.textContent = g.dataset.tip;
  }));
  // ---- loading state for GET filters (the date range, list filters, the group picker) ------
  // POST forms get the busy banner in base.html; a GET filter only marks itself busy so a slow
  // page load shows that the click registered. The page that loads next resets everything.
  document.addEventListener("submit", e => {
    const f = e.target;
    if (e.defaultPrevented || (f.getAttribute("method") || "get").toLowerCase() !== "get") return;
    f.setAttribute("aria-busy", "true");
    const main = document.getElementById("content");
    if (main) main.setAttribute("aria-busy", "true");
    const b = e.submitter || f.querySelector("button");
    if (b && !b.dataset.html) { b.dataset.html = b.innerHTML; setTimeout(() => { b.textContent = "Loading…"; }, 0); }
  });
  window.addEventListener("pageshow", () => {
    $$("[aria-busy=true]").forEach(x => x.removeAttribute("aria-busy"));
    $$("button[data-html]").forEach(b => { b.innerHTML = b.dataset.html; delete b.dataset.html; });
  });

})();
