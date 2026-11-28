"use strict";

// Highlight the section being read in the side menu.
const menu = document.querySelector(".side");
const links = [...menu.querySelectorAll("a")];
const sections = links.map((link) => document.querySelector(link.getAttribute("href")));
let current = null;
let queued = false;

function update() {
  queued = false;
  const line = innerHeight * 0.3;
  let index = 0;
  sections.forEach((section, i) => {
    if (section.getBoundingClientRect().top <= line) index = i;
  });
  if (innerHeight + scrollY >= document.documentElement.scrollHeight - 4) index = sections.length - 1;
  if (links[index] === current) return;
  if (current) current.removeAttribute("aria-current");
  current = links[index];
  current.setAttribute("aria-current", "location");
  // On phones the menu scrolls sideways, so keep the current link in view.
  if (menu.scrollWidth > menu.clientWidth) menu.scrollLeft = current.offsetLeft - menu.offsetLeft - 16;
}

addEventListener("scroll", () => {
  if (!queued) {
    queued = true;
    requestAnimationFrame(update);
  }
}, { passive: true });
addEventListener("resize", update);
update();
