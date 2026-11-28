const root = document.documentElement;
const splash = document.querySelector("[data-plg-splash]");

if (splash && splash.classList.contains("plg-splash--active")) {
    const main = document.querySelector(".plg-main");
    const isHandoff = splash.classList.contains("plg-splash--handoff");
    const leaveDuration = isHandoff ? 300 : 350;
    let dismissed = false;

    function dismissSplash() {
        if (dismissed) return;
        dismissed = true;
        splash.classList.add("plg-splash--leaving");
        root.classList.remove("plg-has-splash");
        if (main) {
            main.classList.add(isHandoff ? "plg-main--reveal-handoff" : "plg-main--reveal");
        }
        window.setTimeout(() => {
            splash.classList.remove("plg-splash--active", "plg-splash--leaving", "plg-splash--handoff");
        }, leaveDuration);
    }

    let timer = null;
    if (isHandoff) {
        requestAnimationFrame(() => requestAnimationFrame(dismissSplash));
    } else {
        timer = window.setTimeout(dismissSplash, 820);
    }

    splash.addEventListener("click", () => {
        if (timer !== null) window.clearTimeout(timer);
        dismissSplash();
    });
    window.addEventListener(
        "keydown",
        (event) => {
            if (event.key === "Escape") {
                if (timer !== null) window.clearTimeout(timer);
                dismissSplash();
            }
        },
        { once: true }
    );
}

const shell = document.querySelector("[data-sidebar-user]");

if (shell) {
    const toggle = shell.querySelector(".plg-sidebar-toggle");
    const sidebarKey = `peiligo:workbench:sidebar:${shell.dataset.sidebarUser}`;

    function setSidebarCollapsed(collapsed) {
        shell.classList.toggle("plg-shell--collapsed", collapsed);
        const label = collapsed ? "展开侧栏" : "折叠侧栏";
        toggle.setAttribute("aria-expanded", String(!collapsed));
        toggle.setAttribute("aria-label", label);
        toggle.title = label;
    }

    setSidebarCollapsed(localStorage.getItem(sidebarKey) === "collapsed");
    requestAnimationFrame(() => shell.classList.add("plg-shell--ready"));

    toggle.addEventListener("click", () => {
        const collapsed = toggle.getAttribute("aria-expanded") === "true";
        setSidebarCollapsed(collapsed);
        localStorage.setItem(sidebarKey, collapsed ? "collapsed" : "expanded");
    });
}

const themeForm = document.querySelector("[data-theme-toggle-form]");

if (themeForm) {
    const themeButton = themeForm.querySelector("[data-theme-toggle]");
    const themeInput = themeForm.querySelector("[data-theme-input]");
    const colorSchemeMeta = document.querySelector('meta[name="color-scheme"]');
    const darkMedia = window.matchMedia("(prefers-color-scheme: dark)");
    let themeRequestId = 0;

    function currentThemeClass() {
        if (root.classList.contains("w-theme-dark")) return "w-theme-dark";
        if (root.classList.contains("w-theme-light")) return "w-theme-light";
        return "w-theme-system";
    }

    function isDarkActive() {
        const cls = currentThemeClass();
        if (cls === "w-theme-dark") return true;
        if (cls === "w-theme-light") return false;
        return darkMedia.matches;
    }

    function applyThemeClass(themeClass) {
        root.classList.remove("w-theme-system", "w-theme-light", "w-theme-dark");
        root.classList.add(themeClass);
        if (colorSchemeMeta) {
            const scheme =
                themeClass === "w-theme-dark"
                    ? "dark"
                    : themeClass === "w-theme-light"
                        ? "light"
                        : "light dark";
            colorSchemeMeta.setAttribute("content", scheme);
        }
    }

    function syncThemeToggle() {
        const dark = isDarkActive();
        const nextTheme = dark ? "light" : "dark";
        const label = dark ? "切换到浅色模式" : "切换到深色模式";
        themeInput.value = nextTheme;
        themeButton.setAttribute("aria-label", label);
        themeButton.title = label;
    }

    syncThemeToggle();
    darkMedia.addEventListener("change", syncThemeToggle);

    themeForm.addEventListener("submit", async (event) => {
        event.preventDefault();
        const previousClass = currentThemeClass();
        const nextTheme = isDarkActive() ? "light" : "dark";
        const requestId = ++themeRequestId;

        root.classList.add("plg-theme-transitioning");
        applyThemeClass(`w-theme-${nextTheme}`);
        syncThemeToggle();
        window.setTimeout(() => {
            if (requestId === themeRequestId) {
                root.classList.remove("plg-theme-transitioning");
            }
        }, 240);

        const body = new FormData(themeForm);
        body.set("theme", nextTheme);

        try {
            const response = await fetch(themeForm.action, {
                method: "POST",
                body,
                credentials: "same-origin",
                headers: { Accept: "application/json" },
            });
            if (!response.ok && requestId === themeRequestId) {
                applyThemeClass(previousClass);
                syncThemeToggle();
            }
        } catch {
            if (requestId === themeRequestId) {
                applyThemeClass(previousClass);
                syncThemeToggle();
            }
        }
    });
}
