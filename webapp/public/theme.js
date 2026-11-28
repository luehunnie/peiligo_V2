(function () {
  var STORAGE_KEY = "peiligo:theme";
  var root = document.documentElement;
  var darkMedia = window.matchMedia("(prefers-color-scheme: dark)");

  function readSaved() {
    var v = localStorage.getItem(STORAGE_KEY);
    return v === "light" || v === "dark" ? v : null;
  }

  function isDarkActive() {
    if (root.dataset.theme === "dark") return true;
    if (root.dataset.theme === "light") return false;
    return darkMedia.matches;
  }

  function syncMeta() {
    var meta = document.querySelector('meta[name="color-scheme"]');
    if (!meta) return;
    meta.setAttribute(
      "content",
      root.dataset.theme === "dark" || root.dataset.theme === "light"
        ? root.dataset.theme
        : "light dark",
    );
  }

  function applyInitial() {
    var saved = readSaved();
    if (saved) {
      root.dataset.theme = saved;
    } else {
      delete root.dataset.theme;
    }
    syncMeta();
  }

  function syncButton(btn) {
    var dark = isDarkActive();
    var label = dark ? "切换到浅色模式" : "切换到深色模式";
    btn.setAttribute("aria-label", label);
    btn.title = label;
  }

  function bindToggle() {
    var btn = document.querySelector("[data-theme-toggle]");
    if (!btn) return;
    syncButton(btn);

    btn.addEventListener("click", function () {
      var next = isDarkActive() ? "light" : "dark";
      root.classList.add("theme-switching");
      root.dataset.theme = next;
      localStorage.setItem(STORAGE_KEY, next);
      syncMeta();
      syncButton(btn);
      window.setTimeout(function () {
        root.classList.remove("theme-switching");
      }, 220);
    });

    darkMedia.addEventListener("change", function () {
      if (!readSaved()) {
        syncButton(btn);
      }
    });
  }

  applyInitial();
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindToggle, { once: true });
  } else {
    bindToggle();
  }
})();
