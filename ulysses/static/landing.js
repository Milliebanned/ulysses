"use strict";

// The page is complete without this file. It only adds motion, and adds none for
// people who've asked their device to reduce it.
(() => {
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  if (calm.matches || !("IntersectionObserver" in window)) return;
  const root = document.documentElement;
  root.classList.add("motion");

  // Start each animation when its part of the page appears.
  const watcher = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add("seen");
      watcher.unobserve(entry.target);
    }
  }, { threshold: 0.35 });
  for (const node of document.querySelectorAll(".scene, .sirens li, .log, .reasons")) watcher.observe(node);

  // Scrolling through the story moves it from one moment to the next.
  const story = document.querySelector(".story");
  const scene = story.querySelector(".scene");
  const beats = [...story.querySelectorAll(".beats li")];
  const clamp = (n) => Math.min(1, Math.max(0, n));
  let queued = false;
  let shown = -1;

  function draw() {
    queued = false;
    const box = story.getBoundingClientRect();
    const progress = clamp(-box.top / (box.height - innerHeight));
    const beat = Math.min(beats.length - 1, Math.floor(progress * beats.length));
    // The rope ties the email back to the rule, then on to the phone.
    const rope = clamp((progress - 0.56) / 0.28);
    scene.style.setProperty("--rope", rope.toFixed(3));
    scene.style.setProperty("--rope-on", rope > 0 ? 1 : 0);
    if (beat === shown) return;
    shown = beat;
    scene.dataset.beat = beat;
    beats.forEach((item, i) => {
      item.classList.toggle("now", i === beat);
      item.classList.toggle("past", i < beat);
    });
  }

  function queue() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(draw);
  }

  addEventListener("scroll", queue, { passive: true });
  addEventListener("resize", queue);
  calm.addEventListener("change", () => location.reload());
  draw();
})();
