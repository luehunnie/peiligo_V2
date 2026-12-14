// 外链 defer 脚本，保留首页严格 CSP 下的无 JS 阅读路径。
(function () {
  "use strict";

  const AUTOPLAY_INTERVAL_MS = 5500;

  function initCarousel(carousel) {
    const slides = Array.from(carousel.querySelectorAll("[data-carousel-item]"));
    const count = slides.length;
    if (count < 2 || carousel.hasAttribute("data-carousel-enhanced")) return;

    // 推移时两端同时露出下一张和上一张，需要至少四个卡位。
    if (count < 4) {
      const copies = slides.map((slide) => slide.cloneNode(true));
      carousel.append(...copies);
      slides.push(...copies);
    }
    carousel.append(carousel.querySelector("template").content);
    const prev = carousel.querySelector(".carousel-prev");
    const next = carousel.querySelector(".carousel-next");
    const dots = carousel.querySelectorAll(".carousel-dot");
    const track = carousel.querySelector(".carousel-progress");
    const progress = track.firstElementChild.animate(
      { transform: ["scaleX(0)", "scaleX(1)"] },
      AUTOPLAY_INTERVAL_MS,
    );
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    const wrap = (value, size = count) => ((value % size) + size) % size;
    let position = 0;
    let target = 0;
    let index;
    let frame;
    let hovering = false;
    let focused = false;
    let touch = null;

    function syncPlayback() {
      if (frame || hovering || focused || touch || document.hidden || motion.matches) {
        progress.pause();
      } else {
        progress.play();
      }
    }

    function render() {
      const half = slides.length / 2;
      slides.forEach((slide, i) => {
        const offset = wrap(i - position + half, slides.length) - half;
        slide.style.setProperty("--offset", offset);
      });

      const page = Math.round(position);
      if (index === wrap(page)) return;
      const onCard = carousel.querySelector(".hero-card:focus");
      const active = slides[wrap(page, slides.length)];
      slides.forEach((slide) => {
        slide.inert = slide !== active;
      });
      if (onCard) active.querySelector("a").focus({ preventScroll: true });
      dots[index]?.removeAttribute("aria-current");
      index = wrap(page);
      dots[index].setAttribute("aria-current", "true");
      dots[index].append(track);
    }

    function goTo(page) {
      cancelAnimationFrame(frame);
      target = page;
      progress.pause();
      progress.currentTime = 0;
      const start = position;
      const distance = target - start;
      const duration = Math.min(600, 240 + Math.abs(distance) * 110);
      const started = performance.now();

      function move(now) {
        const t = Math.min(1, (now - started) / duration);
        if (motion.matches || !distance || t >= 1) {
          position = target;
          frame = null;
          render();
          syncPlayback();
          return;
        }
        const fraction = Math.abs(distance) > 1 ? t : 1 - (1 - t) ** 3;
        position = start + distance * fraction;
        render();
        frame = requestAnimationFrame(move);
      }
      move(started);
    }

    progress.onfinish = () => goTo(target + 1);
    prev.addEventListener("click", () => goTo(target - 1));
    next.addEventListener("click", () => goTo(target + 1));
    dots.forEach((dot, i) => {
      dot.addEventListener("click", () => goTo(Math.round(position) + i - index));
    });

    carousel.addEventListener("keydown", (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
      event.preventDefault();
      focused = true;
      goTo(target + (event.key === "ArrowRight" ? 1 : -1));
      if (event.target.matches(".carousel-dot")) {
        dots[wrap(target)].focus({ preventScroll: true });
      }
    });
    carousel.addEventListener("pointerenter", (event) => {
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
        hovering = focused = false;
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
        goTo(target + (dx < 0 ? 1 : -1));
      } else {
        syncPlayback();
      }
    });

    document.addEventListener("visibilitychange", syncPlayback);
    motion.addEventListener("change", syncPlayback);
    carousel.setAttribute("data-carousel-enhanced", "");
    goTo(0);
  }

  document.querySelectorAll("[data-carousel]").forEach(initCarousel);
})();
