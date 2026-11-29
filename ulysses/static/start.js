"use strict";

// Copy buttons, and ticks that this browser remembers. The guide works without both.
for (const button of document.querySelectorAll(".copy")) {
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(document.getElementById(button.dataset.copy).textContent);
      button.textContent = "Copied";
    } catch {
      button.textContent = "Select it, then copy";
    }
    setTimeout(() => { button.textContent = "Copy"; }, 2000);
  });
}

const KEY = "ulysses-guide";
const boxes = [...document.querySelectorAll("[data-step]")];
let done = [];
try {
  const saved = JSON.parse(localStorage.getItem(KEY));
  if (Array.isArray(saved)) done = saved;
} catch { /* nothing saved, or storage is off */ }

function show() {
  const count = boxes.filter((box) => box.checked).length;
  for (const box of boxes) box.closest(".step").classList.toggle("finished", box.checked);
  const progress = document.getElementById("progress");
  progress.hidden = count === 0;
  progress.textContent = count === boxes.length
    ? `All ${boxes.length} steps are ticked. If your tests worked, you can close everything.`
    : `${count} of ${boxes.length} steps done`;
}

for (const box of boxes) {
  box.checked = done.includes(box.dataset.step);
  box.addEventListener("change", () => {
    try {
      localStorage.setItem(KEY, JSON.stringify(boxes.filter((b) => b.checked).map((b) => b.dataset.step)));
    } catch { /* the ticks still work until the page is closed */ }
    show();
  });
}
show();
