const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
let play = 0;

for (const logo of document.querySelectorAll(".brand-logo[data-animated-src]")) {
  const staticSrc = logo.src;
  const restore = () => {
    logo.src = staticSrc;
  };

  logo.addEventListener("pointerenter", (event) => {
    if (event.pointerType !== "mouse" || reducedMotion.matches) return;
    // Chrome can reuse the animation timeline when the SVG URL is unchanged.
    logo.src = `${logo.dataset.animatedSrc}?play=${++play}`;
  });
  logo.addEventListener("pointerleave", restore);
  reducedMotion.addEventListener("change", restore);
}
