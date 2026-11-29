"use strict";

const $ = (id) => document.getElementById(id);

// The key is after the #, which browsers never send when they load a page.
// It's kept for this tab only, and removed from the address bar.
let key = location.hash.slice(1);
try {
  if (key) sessionStorage.setItem("setup-key", key);
  else key = sessionStorage.getItem("setup-key") || "";
} catch { /* the page still works until it's reloaded */ }
if (location.hash) history.replaceState(null, "", location.pathname);

async function call(path, body) {
  let response;
  try {
    response = await fetch(path, body
      ? { method: "POST", headers: { "Content-Type": "application/json", "X-Setup-Key": key }, body: JSON.stringify(body) }
      : { headers: { "X-Setup-Key": key } });
  } catch {
    throw new Error("Can't reach your Ulysses. Check your internet connection and try again.");
  }
  if (response.status === 404) {
    const error = new Error("This setup link has expired or isn't complete. Send /setup to your Ulysses in Telegram, or run install.sh again, to get a new one.");
    error.expired = true;
    throw error;
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || "Something went wrong. Please try again.");
  return data;
}

function show(state) {
  $("steps").hidden = false;
  for (const node of document.querySelectorAll(".sprite")) node.textContent = state.sprite;
  const done = {
    gemini: state.gemini, telegram: state.telegram && state.owner,
    email: Boolean(state.inbox) && state.bell_rang, calendar: state.calendar, bank: state.bank,
  };
  for (const [name, isDone] of Object.entries(done)) $(`step-${name}`).classList.toggle("done", isDone);
  $("pair").hidden = !state.start_link;
  if (state.start_link) $("start").href = state.start_link;
  $("email-more").hidden = !state.inbox;
  document.querySelector('[data-step="email"]').hidden = Boolean(state.inbox);
  if (state.inbox) {
    $("inbox").textContent = state.inbox;
    $("bell").value = state.bell;
    $("rang").textContent = state.bell_rang ? "The wake-up signal works." : "No wake-up signal yet.";
  }
  $("finish").hidden = !(done.gemini && done.telegram);
}

function problem(button, message) {
  let node = button.nextElementSibling;
  if (!node || !node.classList.contains("step-problem")) {
    node = document.createElement("p");
    node.className = "problem step-problem";
    node.setAttribute("role", "alert");
    button.after(node);
  }
  node.textContent = message;
  node.hidden = !message;
}

async function refresh() {
  try {
    show(await call("/api/setup"));
    $("problem").hidden = true;
  } catch (error) {
    $("problem").textContent = error.message;
    $("problem").hidden = false;
    if (error.expired) $("steps").hidden = true;
  }
}

for (const button of document.querySelectorAll("[data-step]")) {
  button.addEventListener("click", async () => {
    const label = button.textContent;
    button.disabled = true;
    button.textContent = "Checking…";
    problem(button, "");
    try {
      const { result, state } = await call(`/api/setup/${button.dataset.step}`, {});
      if (result.code) {
        $("code").textContent = result.code;
        $("code").hidden = false;
      }
      if ("upcoming" in result) {
        $("events").textContent = result.upcoming === 1
          ? "Ulysses can see 1 event: it's either coming up in the next 14 days or repeats."
          : `Ulysses can see ${result.upcoming} events that are coming up in the next 14 days or repeat.`;
      }
      show(state);
    } catch (error) {
      problem(button, error.message);
    } finally {
      button.disabled = false;
      button.textContent = label;
    }
  });
}

for (const button of document.querySelectorAll("[data-refresh]")) button.addEventListener("click", refresh);

for (const button of document.querySelectorAll(".copy")) {
  button.addEventListener("click", async () => {
    const from = button.dataset.from;
    const text = from ? $(from).value : button.previousElementSibling.textContent;
    try {
      await navigator.clipboard.writeText(text);
      button.textContent = "Copied";
    } catch {
      button.textContent = "Couldn't copy";
    }
    setTimeout(() => { button.textContent = "Copy"; }, 1600);
  });
}

// Split Google's secret address right here in the browser. Nothing is sent or saved.
$("ical").addEventListener("input", () => {
  const text = $("ical").value.trim();
  const match = text.match(/^(https:\/\/calendar\.google\.com\/calendar\/ical\/[^/\s]+)\/private-([A-Za-z0-9]+)\/basic\.ics$/);
  $("ical-base").value = match ? match[1] : "";
  $("ical-token").value = match ? match[2] : "";
  $("ical-parts").hidden = !match;
  $("ical-problem").hidden = Boolean(match) || !text;
  $("ical-problem").textContent = text.includes("/public/")
    ? "That's the public address. Copy the one called “Secret address in iCal format.”"
    : "That doesn't look like Google's secret address. It should end with /basic.ics.";
});

// Notice when the person presses Start in Telegram and comes back to this page.
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && !$("steps").hidden) refresh();
});

(async () => {
  await refresh();
  if ($("steps").hidden) return;
  const name = Intl.DateTimeFormat().resolvedOptions().timeZone;
  if (name) await call("/api/setup/timezone", { name }).catch(() => {});
})();
