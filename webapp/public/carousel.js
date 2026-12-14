// 外链 defer 脚本，保留首页严格 CSP 下的无 JS 阅读路径。
(function () {
  "use strict";

  const AUTOPLAY_INTERVAL_MS = 5500;

  function initCarousel(carousel) {
    const slides = Array.from(carousel.querySelectorAll("[data-carousel-item]"));
    const count = slides.length;
    if (count < 2 || carousel.hasAttribute("data-carousel-enhanced")) return;

    const controls = carousel.querySelector("template").content;
    const prev = controls.querySelector(".carousel-prev");
    const next = controls.querySelector(".carousel-next");
    const dots = controls.querySelectorAll(".carousel-dot");
    const toggle = controls.querySelector(".carousel-toggle");
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let index = 0;
    let progress;
    let paused = false;
    let hovering = false;
    let focused = false;
    let touch = null;

    function syncPlayback() {
      if (
        paused ||
        hovering ||
        focused ||
        touch ||
        document.hidden ||
        motion.matches
      ) {
        progress.pause();
      } else {
        progress.play();
      }
    }

    function preview(offset) {
      const slide = slides[(index + offset + count) % count];
      return slide.querySelector(".hero-art").cloneNode(true);
    }

    function goTo(target) {
      const onCard = slides[index].contains(document.activeElement);
      index = (target + count) % count;
      slides.forEach((slide, i) => {
        slide.hidden = i !== index;
        slide.classList.toggle("is-active", i === index);
        if (i === index) dots[i].setAttribute("aria-current", "true");
        else dots[i].removeAttribute("aria-current");
      });
      prev.replaceChildren(preview(-1));
      next.replaceChildren(preview(1));
      if (onCard) slides[index].querySelector("a").focus({ preventScroll: true });

      // 由进度动画本身触发翻页，暂停和恢复时共用同一段剩余时间。
      progress?.cancel();
      progress = dots[index].querySelector(".carousel-progress").animate(
        { transform: ["scaleX(0)", "scaleX(1)"] },
        AUTOPLAY_INTERVAL_MS,
      );
      progress.onfinish = () => goTo(index + 1);
      syncPlayback();
    }

    prev.addEventListener("click", () => goTo(index - 1));
    next.addEventListener("click", () => goTo(index + 1));
    dots.forEach((dot, i) => dot.addEventListener("click", () => goTo(i)));
    toggle.addEventListener("click", () => {
      paused = !paused;
      toggle.classList.toggle("is-paused", paused);
      toggle.setAttribute("aria-label", paused ? "继续轮播" : "暂停轮播");
      if (!paused) {
        hovering = false;
        focused = false;
      }
      syncPlayback();
    });

    carousel.addEventListener("keydown", (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      focused = true;
      goTo(index + (event.key === "ArrowRight" ? 1 : -1));
      if (event.target.matches(".carousel-dot")) {
        dots[index].focus({ preventScroll: true });
      }
    });
    carousel.addEventListener("pointerover", (event) => {
      if (event.pointerType !== "mouse") return;
      hovering = true;
      syncPlayback();
    });
    carousel.addEventListener("pointerleave", () => {
      hovering = false;
      syncPlayback();
    });
    carousel.addEventListener("focusin", (event) => {
      focused = event.target.matches(":focus-visible");
      syncPlayback();
    });
    carousel.addEventListener("focusout", () => {
      focused = false;
      syncPlayback();
    });

    carousel.addEventListener(
      "touchstart",
      (event) => {
        touch = event.touches.length === 1 ? event.touches[0] : null;
        syncPlayback();
      },
      { passive: true },
    );
    carousel.addEventListener("touchcancel", () => {
      touch = null;
      syncPlayback();
    });
    carousel.addEventListener("touchend", (event) => {
      if (!touch) return;
      const end = event.changedTouches[0];
      const dx = end.clientX - touch.clientX;
      const dy = end.clientY - touch.clientY;
      touch = null;
      if (Math.abs(dx) > Math.max(40, Math.abs(dy))) {
        event.preventDefault();
        goTo(index + (dx < 0 ? 1 : -1));
      } else {
        syncPlayback();
      }
    });

    document.addEventListener("visibilitychange", syncPlayback);
    motion.addEventListener("change", syncPlayback);
    carousel.append(controls);
    carousel.setAttribute("data-carousel-enhanced", "");
    goTo(0);
  }

  document.querySelectorAll("[data-carousel]").forEach(initCarousel);
})();
