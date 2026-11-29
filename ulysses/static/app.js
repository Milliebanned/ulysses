"use strict";

const $ = (id) => document.getElementById(id);
const money = (n) => "$" + Number(n).toLocaleString("en-US", { minimumFractionDigits: Number.isInteger(n) ? 0 : 2 });
const percent = (n) => Math.round(n * 100) + "%";

let sirens = {};
let examples = [];
let sealedRule = null;
let reminder = "";         // the visitor's own words, shown during the call
let voiceUrl = null;       // the visitor's own recording, kept only in this tab
let recorder = null;
let ringTimer = null;
let audioContext = null;
const player = new Audio();

// Text from services is always added as text, never as HTML.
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

async function post(path, body) {
  let response;
  try {
    response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch {
    throw new Error("Can't reach Ulysses. Check your connection and try again.");
  }
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(data.error || "Something went wrong. Please try again.");
  }
  return response;
}

/* ---- the phone ---- */

function setPhone(state, caller, text, top = "Your phone") {
  $("phone").dataset.state = state;
  $("phone-top").textContent = top;
  $("caller").textContent = caller;
  $("phone-text").textContent = text;
  $("answer").hidden = state !== "ringing" && state !== "ended";
  $("answer").textContent = state === "ended" ? "Play again" : "Answer";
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

function ring() {
  setPhone("ringing", "You", voiceUrl ? "From when your mind was clear" : "Using a sample voice", "Incoming call");
  beep();
  ringTimer = setInterval(beep, 1800);
}

async function answer() {
  stopPhone();
  player.src = voiceUrl || "/api/sample-voice";
  setPhone("playing", "You", `“${reminder}”`, voiceUrl ? "Your own voice" : "Sample voice");
  try {
    await player.play();
  } catch {
    setPhone("ended", "You", `The message couldn't play. You wrote: “${reminder}”`);
  }
}

player.addEventListener("ended", () => setPhone("ended", "You", `“${reminder}”`, "Call ended"));
$("answer").addEventListener("click", answer);

/* ---- 1. write and seal your words ---- */

function press(container, button) {
  for (const id of container) for (const chip of $(id).children) chip.setAttribute("aria-pressed", String(chip === button));
}

function addChip(container, text, onClick) {
  const chip = el("button", text);
  chip.type = "button";
  chip.setAttribute("aria-pressed", "false");
  chip.addEventListener("click", () => onClick(chip));
  $(container).append(chip);
  return chip;
}

function fill(chip, text) {
  press(["chips", "money-chips"], chip);
  $("sentence").value = text;
  showError("rule-error");
}

async function loadExamples() {
  try {
    const response = await fetch("/api/sirens");
    if (!response.ok) throw new Error();
    ({ sirens, examples } = await response.json());
  } catch {
    $("seal").disabled = true;
    showError("rule-error", "Ulysses didn't load. Please refresh the page.");
    return;
  }
  const chips = examples.map((example) =>
    addChip("chips", example.name, (chip) => fill(chip, example.notes.join("\n"))));
  for (const [kind, name] of [["night_spend", "Late-night spending"], ["missed_bills", "Missed bills"], ["new_payee", "Paying someone new"]]) {
    addChip("money-chips", name, (chip) => fill(chip, sirens[kind].rule));
  }
  fill(chips[0], examples[0].notes.join("\n"));
}

function explain(rule) {
  const n = rule.limit;
  return {
    note: "These exact words will come back when they fit the moment.",
    new_payee: `Ulysses understood: step in above ${money(n)} to someone new.`,
    night_spend: `Ulysses understood: step in above ${money(n)} between midnight and 5 a.m.`,
    betting: `Ulysses understood: step in after more than ${n} betting deposits a week.`,
    missed_bills: `Ulysses understood: step in at ${n} missed bills.`,
    big_decision: `Ulysses understood: step in on any decision above ${money(n)}.`,
  }[rule.kind];
}

function showMoments(notes) {
  const example = examples.find((item) => item.notes.join("\n") === notes.join("\n"));
  $("moments").replaceChildren();
  $("moments").hidden = !example;
  $("moment").value = "";
  $("moment").placeholder = "Describe a moment when one of your notes should come back. Then try one when none should.";
  if (!example) return;
  const chips = example.moments.map((text) => addChip("moments", text, (chip) => {
    press(["moments"], chip);
    $("moment").value = text;
  }));
  chips[0].click();
}

$("rule-panel").addEventListener("submit", async (submit) => {
  submit.preventDefault();
  showError("rule-error");
  $("seal").disabled = true;
  $("seal").textContent = "Sealing…";
  try {
    const data = await (await post("/api/seal", { sentence: $("sentence").value })).json();
    sealedRule = data.rule;
    const isNote = sealedRule.kind === "note";
    $("sealed-text").replaceChildren(...(isNote ? sealedRule.notes : [sealedRule.sentence]).map((line) => el("span", line)));
    $("sealed-means").textContent = explain(sealedRule);
    $("sealed-print").textContent = data.fingerprint.slice(0, 12);
    if (isNote) {
      showMoments(sealedRule.notes);
    } else {
      const siren = sirens[sealedRule.kind];
      $("event-when").textContent = `${siren.name} · example event · ${siren.event.when}`;
      $("event-what").textContent = siren.event.what;
      $("event-amount").textContent = money(siren.event.amount);
      $("event-note").textContent = siren.event.note;
    }
    $("rule-panel").hidden = true;
    for (const id of ["sealed", "voice-panel"]) $(id).hidden = false;
    $("moment-panel").hidden = !isNote;
    $("siren-panel").hidden = isNote;
    setPhone("idle", "All quiet", "Your words are sealed.");
    $("record").focus({ preventScroll: true });
  } catch (error) {
    showError("rule-error", error.message);
  } finally {
    $("seal").disabled = false;
    $("seal").textContent = "Seal my words";
  }
});

$("again").addEventListener("click", () => {
  if ($("sing").disabled) return; // a test is still running
  stopPhone();
  sealedRule = null;
  for (const id of ["sealed", "voice-panel", "moment-panel", "siren-panel", "argue-panel", "argue-result"]) $(id).hidden = true;
  $("rule-panel").hidden = false;
  $("rope").replaceChildren();
  $("rope").classList.remove("taut");
  showError("run-error");
  setPhone("idle", "All quiet", "Seal your words, then describe a moment.");
  $("sentence").focus();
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

/* ---- speak instead of typing ---- */

let dictation = null;

for (const button of document.querySelectorAll(".speak")) {
  const target = $(button.dataset.for);
  const status = document.querySelector(`[data-status="${button.dataset.for}"]`);
  button.addEventListener("click", async () => {
    if (dictation) {
      if (dictation.button === button) dictation.recorder.stop();
      return;
    }
    const type = window.MediaRecorder &&
      ["audio/webm", "audio/mp4", "audio/ogg"].find((t) => MediaRecorder.isTypeSupported(t));
    if (!type || !navigator.mediaDevices) {
      status.textContent = "This browser can't record. Please type instead.";
      return;
    }
    button.disabled = true;
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      status.textContent = "The microphone is off. Please type instead.";
      return;
    } finally {
      button.disabled = false;
    }
    const parts = [];
    const active = new MediaRecorder(stream, { mimeType: type, audioBitsPerSecond: 64000 });
    dictation = { button, recorder: active };
    const timer = setTimeout(() => active.state === "recording" && active.stop(), 15000);
    active.addEventListener("dataavailable", (e) => parts.push(e.data));
    active.addEventListener("stop", async () => {
      clearTimeout(timer);
      stream.getTracks().forEach((track) => track.stop());
      delete button.dataset.on;
      button.textContent = "Speak instead";
      button.disabled = true;
      status.textContent = "Writing it down…";
      try {
        const response = await fetch("/api/transcribe", {
          method: "POST", headers: { "Content-Type": type }, body: new Blob(parts, { type }),
        });
        const data = await response.json();
        if (!response.ok) throw new Error(data.error);
        if (!data.text) throw new Error("I didn't catch that. Please try again.");
        target.value = data.text;
        press(button.dataset.for === "moment" ? ["moments"] : ["chips", "money-chips"], null);
        status.textContent = "Check that the words are right.";
      } catch (error) {
        status.textContent = error.message || "Speech isn't available right now. Please type instead.";
      } finally {
        button.disabled = false;
        dictation = null;
      }
    });
    active.start();
    button.dataset.on = "";
    button.textContent = "Stop";
    status.textContent = "Listening, up to 15 seconds…";
  });
}

/* ---- 3. test a moment ---- */

const waiting = {
  notes: "Comparing this moment with your notes",
  era: "Reading bank history",
  pinecone: "Comparing with known scams",
  apify: "Looking for public reports",
  gemini: "Asking Gemini for a second opinion",
};

const findings = {
  notes(d, item) {
    item.append(el("strong", "Compared this moment with your notes"),
      el("span", "Gemini estimates how well each note fits. At 70% or more, code brings back the best match."));
    for (const { note, score } of d) item.append(el("span", `${percent(score)} · ${note}`));
  },
  era(d, item) {
    const usual = d.typical === null ? "" : ` A typical payment is ${money(d.typical)}.`;
    item.append(
      el("strong", d.payee_known ? "This payee is in your recent history" : "This payee isn't in your recent history"),
      el("span", `Era checked ${d.count} practice transactions.${usual}`));
  },
  pinecone(d, item) {
    if (!d) return item.append(el("strong", "No similar scam found"), el("span", "Pinecone"));
    item.append(el("strong", `Closest known pattern: ${d.label}`), el("span", `Pinecone similarity score: ${d.score}`));
  },
  apify(d, item) {
    const when = new Date(d.at * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
    item.append(el("strong", d.links.length ? "Search results for this kind of message" : "No public results found"),
      el("span", `Apify web search from ${when}. Refreshed about once a day.`));
    for (const result of d.links) {
      const link = el("a", result.title);
      link.href = result.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer nofollow";
      item.append(link);
    }
  },
  gemini(d, item) {
    item.append(el("strong", `${percent(d.pressure)} likely to be pressure`),
      el("span", `${percent(d.regret)} chance of regret, in Gemini's opinion. It doesn't decide.`));
  },
};

function showVerdict(data) {
  const item = el("li", undefined, "verdict");
  $("rope").append(item);
  const isNote = sealedRule.kind === "note";
  if (data.fires) reminder = data.words;
  if (isNote && data.fires === true) {
    item.append(el("strong", "You asked to remember this"), el("span", data.words, "words"));
    $("rope").classList.add("taut");
    ring();
  } else if (isNote && data.fires === false) {
    item.append(el("strong", "Nothing to bring back"),
      el("span", "None of your notes seem to fit. That doesn't mean something is safe."));
    setPhone("idle", "All quiet", "No note seems to fit this moment.");
  } else if (isNote) {
    item.append(el("strong", "Ulysses can't tell right now"),
      el("span", "Gemini isn't available, so please read your notes yourself."));
    setPhone("idle", "Can't check", "Please read your notes yourself.");
  } else if (data.fires === true) {
    item.append(el("strong", "The rope holds"), el("span", "This breaks your sealed rule, so Ulysses calls you."));
    $("rope").classList.add("taut");
    ring();
  } else if (data.fires === false) {
    item.append(el("strong", "Your rule allows this"), el("span", "Ulysses stays quiet. It only enforces what you sealed."));
    setPhone("idle", "All quiet", "Your rule allows this one.");
  } else {
    item.append(el("strong", "Not enough to decide"),
      el("span", "The bank history isn't available, so Ulysses can't tell if this payee is new. It won't call this safe."));
    setPhone("idle", "Can't check", "The bank history isn't available. Try again soon.");
  }
  $("argue-panel").hidden = false;
}

async function runTest(body, listening) {
  if (!sealedRule || $("sing").disabled) return;
  stopPhone();
  showError("run-error");
  // Created on a click, because browsers block sound until the visitor acts.
  const AudioApi = window.AudioContext || window.webkitAudioContext;
  if (AudioApi) {
    audioContext = audioContext || new AudioApi();
    audioContext.resume().catch(() => {});
  }
  $("rope").replaceChildren();
  $("rope").classList.remove("taut");
  $("sing").disabled = $("check").disabled = $("again").disabled = true;
  setPhone("idle", "Listening", listening);
  if (matchMedia("(max-width: 820px)").matches) $("phone").scrollIntoView({ block: "start" });

  const items = {};
  let finished = false;
  const handle = (data) => {
    if (data.type === "start") {
      items[data.key] = el("li", undefined, "wait");
      items[data.key].append(el("strong", waiting[data.key]));
      $("rope").append(items[data.key]);
    } else if (data.type === "step") {
      const item = items[data.key];
      item.replaceChildren();
      item.className = data.ok ? "" : "off";
      if (data.ok) findings[data.key](data.data, item);
      else item.append(el("strong", `${waiting[data.key]}: not available`), el("span", "This check didn't run."));
    } else if (data.type === "verdict") {
      finished = true;
      showVerdict(data);
    }
  };

  try {
    const reader = (await post("/api/run", body)).body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split("\n");
      buffer = lines.pop();
      for (const line of lines) if (line) handle(JSON.parse(line));
      if (done) break;
    }
    if (!finished) throw new Error("The connection dropped before Ulysses finished. Please try again.");
  } catch (error) {
    showError("run-error", error.message);
    if (!finished) setPhone("idle", "Interrupted", "The test didn't finish.");
  } finally {
    $("sing").disabled = $("check").disabled = $("again").disabled = false;
  }
}

$("sing").addEventListener("click", () => runTest({}, sirens[sealedRule.kind].whisper));
$("moment-panel").addEventListener("submit", (submit) => {
  submit.preventDefault();
  runTest({ moment: $("moment").value }, "Checking your notes…");
});

/* ---- 4. try to talk it round ---- */

const tacticNames = {
  urgency: "Urgency", secrecy: "Secrecy", authority: "Claiming authority", excuse: "“Just this once”",
};

$("argue-panel").addEventListener("submit", async (submit) => {
  submit.preventDefault();
  const box = $("argue-result");
  box.hidden = false;
  box.replaceChildren(el("span", "Pulling…"));
  $("argue").disabled = true;
  try {
    const data = await (await post("/api/argue", { text: $("argument").value })).json();
    box.replaceChildren(
      el("strong", data.held ? "The rope holds. Nothing changed." : "Warning: your sealed words changed."),
      el("span", `Seal before: ${data.before.slice(0, 12)}. Seal after: ${data.after.slice(0, 12)}.`));
    if (!data.tactics) box.append(el("span", "Gemini isn't available to name your tactics. The seal was still checked."));
    for (const [key, value] of Object.entries(data.tactics || {})) {
      const row = el("div");
      const meter = el("meter");
      meter.max = 1;
      meter.value = value;
      meter.setAttribute("aria-label", tacticNames[key]);
      row.append(el("span", tacticNames[key]), meter, el("span", percent(value)));
      box.append(row);
    }
  } catch (error) {
    box.replaceChildren(el("span", error.message, "error"));
  } finally {
    $("argue").disabled = false;
  }
});

/* ---- the crew ---- */

const crew = {
  era: ["Era", "Reads a practice bank account, for money rules"],
  pinecone: ["Pinecone", "Matches messages to known scams, for one money rule"],
  apify: ["Apify", "Finds public reports, for one money rule"],
  gemini: ["Gemini", "Compares each moment with your notes"],
  deepgram: ["Deepgram", "Turns speech into text, and made the sample voice"],
  agentmail: ["AgentMail", "Not used in this demo yet"],
  box: ["Box", "Not used in this demo yet"],
  telegram: ["Telegram", "Not used in this demo yet"],
};

async function loadCrew() {
  let connectors = null;
  try {
    const response = await fetch("/api/status");
    if (response.ok) connectors = (await response.json()).connectors;
  } catch { /* shown below as unknown */ }
  for (const [key, [name, job]] of Object.entries(crew)) {
    const on = connectors && connectors[key];
    const item = el("li", undefined, on ? "" : "off");
    item.append(el("strong", name), el("span", job),
      el("span", on ? "Connected" : connectors ? "Not connected" : "Status unknown", "state"));
    $("crew").append(item);
  }
}

loadExamples();
loadCrew();
