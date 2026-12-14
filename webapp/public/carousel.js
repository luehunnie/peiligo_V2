// 外链 defer 脚本，保留首页严格 CSP 下的无 JS 阅读路径。
(function () {
  "use strict";

  const AUTOPLAY_INTERVAL_MS = 5500;

  function initCarousel(carousel) {
    const slides = Array.from(carousel.querySelectorAll("[data-carousel-item]"));
    const count = slides.length;
    if (count < 2 || carousel.hasAttribute("data-carousel-enhanced")) return;

    carousel.append(carousel.querySelector("template").content);
    const prev = carousel.querySelector(".carousel-prev");
    const next = carousel.querySelector(".carousel-next");
    const dots = carousel.querySelectorAll(".carousel-dot");
    const progress = carousel.querySelector(".carousel-progress span").animate(
      { transform: ["scaleX(0)", "scaleX(1)"] },
      AUTOPLAY_INTERVAL_MS,
    );
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let index = 0;
    let active = slides[0];
    let direction;
    let moving;
    let hovering = false;
    let focused = false;
    let touch = null;

    function syncPlayback() {
      if (hovering || focused || touch || document.hidden || motion.matches) {
        progress.pause();
      } else {
        progress.play();
      }
    }

    function preview(offset) {
      const slide = slides[(index + offset + count) % count];
      return slide.querySelector(".hero-art").cloneNode(true);
    }

    function showSlide() {
      const outgoing = active.querySelector("a");
      const onCard = outgoing === document.activeElement;
      active = slides[index];
      const incoming = active.querySelector("a");
      slides.forEach((slide) => {
        slide.inert = slide !== active;
      });
      prev.replaceChildren(preview(-1));
      next.replaceChildren(preview(1));
      if (onCard) incoming.focus({ preventScroll: true });
      if (outgoing === incoming || motion.matches) return;

      const timing = { duration: 400, easing: "cubic-bezier(0.22, 0.7, 0.28, 1)" };
      const exit = outgoing.animate(
        {
          visibility: ["visible", "visible"],
          transform: ["none", `translateX(${-direction * 100}%)`],
        },
        timing,
      );
      const enter = incoming.animate(
        { transform: [`translateX(${direction * 100}%)`, "none"] },
        timing,
      );
      moving = [exit, enter];
      enter.onfinish = () => {
        moving = null;
        if (active !== slides[index]) showSlide();
      };
    }

    function goTo(target) {
      if (target !== index) direction = Math.sign(target - index);
      index = (target + count) % count;
      dots.forEach((dot, i) => {
        if (i === index) dot.setAttribute("aria-current", "true");
        else dot.removeAttribute("aria-current");
      });
      // 连点时加快当前过渡，只接续最后选中的一张。
      if (moving) moving.forEach((animation) => animation.updatePlaybackRate(3));
      else showSlide();
      progress.currentTime = 0;
      syncPlayback();
    }

    progress.onfinish = () => goTo(index + 1);
    prev.addEventListener("click", () => goTo(index - 1));
    next.addEventListener("click", () => goTo(index + 1));
    dots.forEach((dot, i) => dot.addEventListener("click", () => goTo(i)));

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
    carousel.setAttribute("data-carousel-enhanced", "");
    goTo(0);
  }

  document.querySelectorAll("[data-carousel]").forEach(initCarousel);
})();
