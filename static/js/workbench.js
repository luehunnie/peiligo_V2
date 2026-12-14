const root = document.documentElement;
const darkMedia = window.matchMedia("(prefers-color-scheme: dark)");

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
    const workspace = shell.querySelector(".plg-workspace");
    const mobile = window.matchMedia("(max-width: 760px)");
    const sidebarKey = `peiligo:workbench:sidebar:${shell.dataset.sidebarUser}`;

    function setSidebar(expanded) {
        const drawerOpen = mobile.matches && expanded;
        shell.classList.toggle("plg-shell--collapsed", !mobile.matches && !expanded);
        shell.classList.toggle("plg-shell--drawer-open", drawerOpen);
        workspace.inert = drawerOpen;
        const label = expanded ? (mobile.matches ? "关闭侧栏" : "折叠侧栏") : "展开侧栏";
        toggle.setAttribute("aria-expanded", String(expanded));
        toggle.setAttribute("aria-label", label);
        toggle.title = label;
    }

    function syncSidebar() {
        setSidebar(!mobile.matches && localStorage.getItem(sidebarKey) !== "collapsed");
    }

    function closeDrawer() {
        setSidebar(false);
        toggle.focus();
    }

    syncSidebar();
    mobile.addEventListener("change", syncSidebar);
    window.addEventListener("pageshow", syncSidebar);
    requestAnimationFrame(() => shell.classList.add("plg-shell--ready"));

    toggle.addEventListener("click", () => {
        const expanded = toggle.getAttribute("aria-expanded") !== "true";
        setSidebar(expanded);
        if (!mobile.matches) localStorage.setItem(sidebarKey, expanded ? "expanded" : "collapsed");
    });
    shell.querySelector(".plg-sidebar-backdrop").addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape" && shell.classList.contains("plg-shell--drawer-open")) {
            closeDrawer();
        }
    });
}

const admin = document.querySelector(".plg-admin");

if (admin) {
    function labelListingRows() {
        const tables = admin.querySelectorAll("#listing-results > table.listing, .govaudit-filters + table");
        for (const table of tables) {
            const headers = table.querySelectorAll("thead th");
            if (headers.length < 3) continue;
            table.classList.add("plg-stacked");
            for (const cell of table.querySelectorAll("tbody td")) {
                cell.dataset.label = headers[cell.cellIndex].textContent.trim();
            }
        }
    }

    labelListingRows();
    document.addEventListener("w-swap:success", labelListingRows);
}

const themeForm = document.querySelector("[data-theme-toggle-form]");

if (themeForm) {
    const themeButton = themeForm.querySelector("[data-theme-toggle]");
    const themeInput = themeForm.querySelector("[data-theme-input]");
    const colorSchemeMeta = document.querySelector('meta[name="color-scheme"]');
    let themeRequestId = 0;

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
        root.dispatchEvent(new CustomEvent("plg:themechange"));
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

const credit = document.querySelector("[data-plg-credit]");

if (credit) {
    const animHost = credit.querySelector("[data-plg-credit-anim]");
    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const shadow = animHost.attachShadow({ mode: "open" });
    const shadowStyle = document.createElement("style");
    shadowStyle.textContent = ":host{display:block;width:100%;height:100%}svg{display:block;width:100%;height:100%}";
    shadow.appendChild(shadowStyle);

    const svgCache = new Map();
    let hovering = false;
    let playSession = 0;
    let playingUrl = null;

    function activeAnimUrl() {
        return isDarkActive() ? credit.dataset.animDark : credit.dataset.animLight;
    }

    function loadAnimatedSvg(url) {
        let entry = svgCache.get(url);
        if (!entry) {
            entry = fetch(url, { credentials: "same-origin" })
                .then((response) => {
                    if (!response.ok) {
                        throw new Error(`Animated SVG request failed: ${response.status}`);
                    }
                    return response.text();
                })
                .then((markup) => {
                    const doc = new DOMParser().parseFromString(markup, "image/svg+xml");
                    return document.importNode(doc.documentElement, true);
                });
            svgCache.set(url, entry);
        }
        return entry;
    }

    function startAnim() {
        if (reducedMotion.matches) return;
        hovering = true;
        const session = ++playSession;
        const url = activeAnimUrl();
        playingUrl = url;
        credit.classList.remove("plg-credit--playing");
        shadow.replaceChildren(shadowStyle);
        loadAnimatedSvg(url).then((svg) => {
            if (!hovering || session !== playSession || reducedMotion.matches) return;
            shadow.replaceChildren(shadowStyle, svg.cloneNode(true));
            credit.classList.add("plg-credit--playing");
        });
    }

    function stopAnim() {
        hovering = false;
        playSession += 1;
        playingUrl = null;
        credit.classList.remove("plg-credit--playing");
        shadow.replaceChildren(shadowStyle);
    }

    function syncCreditTheme() {
        if (reducedMotion.matches) return;
        const url = activeAnimUrl();
        if (hovering && url !== playingUrl) {
            startAnim();
            return;
        }
        loadAnimatedSvg(url);
    }

    syncCreditTheme();
    darkMedia.addEventListener("change", syncCreditTheme);
    root.addEventListener("plg:themechange", syncCreditTheme);
    reducedMotion.addEventListener("change", () => {
        if (reducedMotion.matches) {
            stopAnim();
        } else {
            syncCreditTheme();
        }
    });

    credit.addEventListener("pointerenter", startAnim);
    credit.addEventListener("focus", startAnim);
    credit.addEventListener("pointerleave", stopAnim);
    credit.addEventListener("blur", stopAnim);
}
