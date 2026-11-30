(() => {
    const LOGIN_ENTERING_KEY = "peiligo:login-entering";
    const SUBMIT_DELAY_MS = 760;

    sessionStorage.removeItem(LOGIN_ENTERING_KEY);

    const form = document.querySelector(".login-form");
    const loader = document.querySelector("[data-plg-login-loader]");
    if (!form || !loader) return;

    const logos = loader.querySelectorAll("[data-animated-src]");
    let submitting = false;

    window.addEventListener("pageshow", (event) => {
        if (!event.persisted) return;
        submitting = false;
        loader.classList.remove("plg-login-loader--active");
        loader.setAttribute("aria-hidden", "true");
        logos.forEach((logo) => logo.removeAttribute("src"));
        sessionStorage.removeItem(LOGIN_ENTERING_KEY);
    });

    form.addEventListener("submit", (event) => {
        if (submitting) {
            event.preventDefault();
            return;
        }

        const username = form.elements.namedItem("username");
        const password = form.elements.namedItem("password");
        if (!username || !password || !username.value.trim() || !password.value) {
            return;
        }

        if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
            return;
        }

        event.preventDefault();
        submitting = true;
        sessionStorage.setItem(LOGIN_ENTERING_KEY, "1");
        loader.classList.add("plg-login-loader--active");
        loader.setAttribute("aria-hidden", "false");
        logos.forEach((logo) => {
            logo.src = logo.dataset.animatedSrc;
        });

        window.setTimeout(() => {
            HTMLFormElement.prototype.submit.call(form);
        }, SUBMIT_DELAY_MS);
    });
})();
