"use strict";

const $ = (id) => document.getElementById(id);
const percent = (n) => Math.round(n * 100) + "%";
const THRESHOLD = 0.7; // the same as REMIND_AT in engine.py

let sealed = null;         // { rules, fingerprint }
let words = "";            // the rule shown on the phone
let voiceUrl = null;       // the visitor's own recording, kept only in this tab
let recorder = null;
let ringTimer = null;
let mailTimer = null;
let busy = false;
let audioContext = null;
const player = new Audio();

// Text is always added as text, never as HTML.
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function showError(id, message) {
  $(id).textContent = message || "";
  $(id).hidden = !message;
}

async function request(path, body) {
  let response;
  try {
    response = await fetch(path, body && {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Can't reach Ulysses. Check your connection and try again.");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(data.error || "Something went wrong. Please try again.");
    error.status = response.status;
    throw error;
  }
  return data;
}

/* ---- the phone ---- */

function setPhone(state, caller, text, top = "Your phone") {
  $("phone").dataset.state = state;
  $("phone-top").textContent = top;
  $("caller").textContent = caller;
  $("phone-text").textContent = text;
  $("answer").hidden = state !== "ringing" && state !== "ended";
  $("answer").textContent = state === "ended" ? "Play again" : "Listen";
}

function beep() {
  if (!audioContext) return;
  for (const [offset, pitch] of [[0, 440], [0.22, 554]]) {
    const tone = audioContext.createOscillator();
    const volume = audioContext.createGain();
    const at = audioContext.currentTime + offset;
    tone.frequency.value = pitch;
    volume.gain.setValueAtTime(0.0001, at);
    volume.gain.exponentialRampToValueAtTime(0.12, at + 0.02);
    volume.gain.exponentialRampToValueAtTime(0.0001, at + 0.2);
    tone.connect(volume).connect(audioContext.destination);
    tone.start(at);
    tone.stop(at + 0.21);
  }
}

function stopPhone() {
  clearInterval(ringTimer);
  player.pause();
}

// Created on a click, because browsers block sound until the visitor does something.
function allowSound() {
  const AudioApi = window.AudioContext || window.webkitAudioContext;
  if (!AudioApi) return;
  audioContext = audioContext || new AudioApi();
  audioContext.resume().catch(() => {});
}

function buzz() {
  setPhone("ringing", "You", voiceUrl ? "From when your mind was clear" : "A sample voice, standing in for yours", "New voice message");
  beep();
  ringTimer = setInterval(beep, 1800);
}

$("answer").addEventListener("click", async () => {
  stopPhone();
  player.src = voiceUrl || "/api/voice";
  setPhone("playing", "You", `“${words}”`, voiceUrl ? "Your own voice" : "Sample voice");
  try {
    await player.play();
  } catch {
    setPhone("ended", "You", `“${words}” The recording couldn't play.`);
  }
});

player.addEventListener("ended", () => setPhone("ended", "You", `“${words}”`));

/* ---- 1. seal rules ---- */

const lines = () => $("rules").value.split("\n").map((line) => line.trim()).filter(Boolean);

function markChips() {
  const chosen = lines();
  for (const chip of $("chips").children) chip.setAttribute("aria-pressed", String(chosen.includes(chip.textContent)));
}

async function load() {
  let data;
  try {
    data = await request("/api/demo");
  } catch {
    $("seal").disabled = true;
    showError("rule-error", "Ulysses didn't load. Please refresh the page.");
    return;
  }
  for (const rule of data.rules) {
    const chip = el("button", rule);
    chip.type = "button";
    chip.addEventListener("click", () => {
      const now = lines();
      if (!now.includes(rule) && now.length >= 5) {
        showError("rule-error", "That's five rules. Remove one to add another.");
        return;
      }
      showError("rule-error");
      $("rules").value = (now.includes(rule) ? now.filter((line) => line !== rule) : [...now, rule]).join("\n");
      markChips();
    });
    $("chips").append(chip);
  }
  for (const event of data.events) {
    const button = el("button");
    button.type = "button";
    button.append(el("span", {
      Email: "This email arrives", Calendar: "This is in your calendar", Bank: "Your bank shows this",
    }[event.source]), el("strong", event.title));
    button.addEventListener("click", () => runEvent(event, button));
    const item = el("li");
    item.append(button);
    $("events").append(item);
  }
  $("rules").value = data.rules.slice(0, 4).join("\n");
  $("rules").addEventListener("input", markChips);
  markChips();
}

$("rule-panel").addEventListener("submit", async (submit) => {
  submit.preventDefault();
  showError("rule-error");
  $("seal").disabled = true;
  $("seal").textContent = "Sealing…";
  try {
    sealed = await request("/api/seal", { rules: lines() });
    $("sealed-rules").replaceChildren(...sealed.rules.map((rule) => el("p", rule)));
    $("seal-print").textContent = sealed.fingerprint.slice(0, 12);
    $("rule-panel").hidden = true;
    for (const id of ["sealed", "voice-panel", "life-panel"]) $(id).hidden = false;
    setPhone("idle", "All quiet", "Your rules are sealed.");
    $("record").focus({ preventScroll: true });
    startMail();
  } catch (error) {
    showError("rule-error", error.message);
  } finally {
    $("seal").disabled = false;
    $("seal").textContent = "Seal my rules";
  }
});

$("again").addEventListener("click", () => {
  if (busy) return;
  stopPhone();
  clearTimeout(mailTimer);
  sealed = null;
  for (const id of ["sealed", "voice-panel", "life-panel", "mail-panel"]) $(id).hidden = true;
  $("rule-panel").hidden = false;
  clearRope();
  setPhone("idle", "All quiet", "Seal your rules, then choose something to happen.");
  $("rules").focus();
});

/* ---- 2. record your voice (never uploaded) ---- */

$("record").addEventListener("click", async () => {
  if (recorder && recorder.state === "recording") return recorder.stop();
  if (!navigator.mediaDevices || !window.MediaRecorder) {
    $("voice-state").textContent = "This browser can't record, so the sample voice will play.";
    return;
  }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch {
    $("voice-state").textContent = "The microphone is off, so the sample voice will play.";
    return;
  }
  const parts = [];
  recorder = new MediaRecorder(stream);
  const current = recorder;
  const timer = setTimeout(() => current.state === "recording" && current.stop(), 15000);
  current.addEventListener("dataavailable", (e) => parts.push(e.data));
  current.addEventListener("stop", () => {
    clearTimeout(timer);
    stream.getTracks().forEach((track) => track.stop());
    if (voiceUrl) URL.revokeObjectURL(voiceUrl);
    voiceUrl = URL.createObjectURL(new Blob(parts, { type: current.mimeType }));
    $("preview").src = voiceUrl;
    $("preview").hidden = false;
    $("record").textContent = "Record again";
    $("voice-state").textContent = "Saved in this browser tab.";
  });
  current.start();
  $("record").textContent = "Stop recording";
  $("voice-state").textContent = "Recording, up to 15 seconds…";
});

/* ---- 3. life happens ---- */

function clearRope() {
  $("rope").replaceChildren();
  $("rope").classList.remove("taut");
}

function knot(title, detail, className = "") {
  const item = el("li", undefined, className);
  item.append(el("strong", title));
  if (detail) item.append(el("span", detail));
  $("rope").append(item);
  return item;
}

function showResult(result) {
  const item = knot(`Checked against ${result.scores.length === 1 ? "your rule" : `all ${result.scores.length} of your rules`}`,
    `Gemini's estimates, in ${(result.ms / 1000).toFixed(1)} seconds. At ${percent(THRESHOLD)} or more, code says the rule is at risk.`);
  for (const { rule, score } of result.scores) {
    item.append(el("span", `${percent(score)} · ${rule}`, score >= THRESHOLD ? "over" : ""));
  }
  if (result.hit) {
    words = result.hit;
    knot("The rope pulls tight", "You're about to break this rule, or already are, so Ulysses sends your voice.", "verdict")
      .append(el("span", `“${result.hit}”`, "words"));
    $("rope").classList.add("taut");
    buzz();
  } else {
    knot("Ulysses stays quiet", "Nothing here seems to break your rules. It can miss things, so silence never means something is safe.", "verdict");
    setPhone("idle", "All quiet", "Nothing seems to break your rules.");
  }
}

function watchFromTop() {
  stopPhone();
  clearRope();
  if (matchMedia("(max-width: 820px)").matches) $("phone").scrollIntoView({ block: "start" });
}

async function runEvent(event, button) {
  if (busy || !sealed) return;
  busy = true;
  allowSound();
  showError("event-error");
  watchFromTop();
  const buttons = [...$("events").querySelectorAll("button"), $("again")];
  for (const other of buttons) other.disabled = true;
  for (const other of buttons) other.removeAttribute("aria-current");
  button.setAttribute("aria-current", "true");
  setPhone("idle", "All quiet", "You haven't told Ulysses anything.");
  knot(event.title, {
    Email: "Pretend this email just arrived.", Calendar: "Pretend this is now in your calendar.",
    Bank: "Pretend your bank now shows this payment.",
  }[event.source]);
  const waiting = knot("Checking your rules", "", "wait");
  try {
    const result = await request("/api/event", { event: event.id });
    waiting.remove();
    showResult(result);
  } catch (error) {
    waiting.remove();
    knot("Ulysses couldn't check this", "It never treats a failed check as safe.", "off");
    showError("event-error", error.message);
    setPhone("idle", "Couldn't check", "That doesn't mean it's safe.");
  } finally {
    busy = false;
    for (const other of buttons) other.disabled = false;
  }
}

/* ---- 4. a real email ---- */

const clock = (seconds) => new Date(seconds * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" });

async function startMail() {
  const mine = sealed;
  let status;
  try {
    status = await request("/api/mail");
  } catch {
    return; // the example events still work
  }
  if (!status.inbox || mine !== sealed) return;
  $("mail-to").textContent = status.inbox;
  $("mail-code").textContent = status.code;
  $("mail-link").href = `mailto:${status.inbox}?subject=${encodeURIComponent(`Your order is confirmed [${status.code}]`)}` +
    `&body=${encodeURIComponent("Delivery today, 5-6 pm: honey almond granola x2, milk, bananas, bread.")}`;
  $("mail-state").textContent = "";
  $("mail-panel").hidden = false;
}

function watchForMail() {
  allowSound();
  $("mail-state").textContent = "Once you've sent it, keep this page open. While you wait, it has Ulysses check the demo inbox every few seconds. Your own Ulysses doesn't need a page open.";
  clearTimeout(mailTimer);
  waitForMail(sealed, Date.now());
}

$("mail-link").addEventListener("click", watchForMail);
$("mail-sent").addEventListener("click", watchForMail);

// While a visitor waits, the page has the demo check its inbox every few seconds.
// The private agent doesn't need a page open: new email wakes it.
async function waitForMail(mine, started) {
  if (!mine || mine !== sealed) return;
  const elapsed = Date.now() - started;
  let problem = "";
  try {
    const { result } = await request("/api/mail?check");
    if (mine !== sealed) return;
    if (result && !busy) return showMail(result);
  } catch (error) {
    if (error.status === 409) {
      $("mail-state").textContent = error.message;
      return;
    }
    problem = error.message;
  }
  if (elapsed > 5 * 60 * 1000) {
    $("mail-state").textContent = "Nothing has arrived after 5 minutes. Check the address and the code, or use one of the events above.";
    return;
  }
  if (problem) $("mail-state").textContent = `${problem} Still trying…`;
  mailTimer = setTimeout(() => waitForMail(mine, started), 3000);
}

function showMail(result) {
  $("mail-state").textContent = "Your email arrived. To try another one, start over and use the new code.";
  watchFromTop();
  knot("Your real email arrived", `AgentMail received it at ${clock(result.arrived)}.`);
  knot("Ulysses read it", result.signaled
    ? `AgentMail's signal reached Ulysses, and it finished checking ${Math.max(0, result.checked - result.arrived).toFixed(1)} seconds after the email arrived.`
    : `It finished checking ${Math.max(0, result.checked - result.arrived).toFixed(1)} seconds after the email arrived. This page had it check the demo inbox. Your own Ulysses can be woken by new email, with no page open.`);
  showResult(result);
}

load();
