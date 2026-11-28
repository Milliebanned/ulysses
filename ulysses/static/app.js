"use strict";

const $ = (id) => document.getElementById(id);
const money = (n) => "$" + Number(n).toLocaleString("en-US", { minimumFractionDigits: Number.isInteger(n) ? 0 : 2 });
const percent = (n) => Math.round(n * 100) + "%";

let sirens = {};
let sealedRule = null;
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
  setPhone("ringing", "You", voiceUrl ? "From when you made your rule" : "Using a sample voice", "Incoming call");
  beep();
  ringTimer = setInterval(beep, 1800);
}

async function answer() {
  stopPhone();
  player.src = voiceUrl || "/api/sample-voice";
  setPhone("playing", "You", `“${sealedRule.sentence}”`, voiceUrl ? "Your own voice" : "Sample voice");
  try {
    await player.play();
  } catch {
    setPhone("ended", "You", "The message couldn't play. Your rule still stands.");
  }
}

player.addEventListener("ended", () => setPhone("ended", "You", "Your rule still stands.", "Call ended"));
$("answer").addEventListener("click", answer);

/* ---- 1. make and seal a rule ---- */

function choose(kind) {
  for (const chip of $("chips").children) chip.setAttribute("aria-pressed", String(chip.dataset.kind === kind));
  $("sentence").value = sirens[kind].rule;
  showError("rule-error");
}

async function loadSirens() {
  try {
    const response = await fetch("/api/sirens");
    if (!response.ok) throw new Error();
    sirens = (await response.json()).sirens;
  } catch {
    $("seal").disabled = true;
    showError("rule-error", "Ulysses didn't load. Please refresh the page.");
    return;
  }
  for (const [kind, siren] of Object.entries(sirens)) {
    const chip = el("button", siren.name);
    chip.type = "button";
    chip.dataset.kind = kind;
    chip.addEventListener("click", () => choose(kind));
    $("chips").append(chip);
  }
  choose(Object.keys(sirens)[0]);
}

function explain(rule) {
  const n = rule.limit;
  return {
    new_payee: `Ulysses understood: step in above ${money(n)} to someone new.`,
    night_spend: `Ulysses understood: step in above ${money(n)} between midnight and 5 a.m.`,
    betting: `Ulysses understood: step in after more than ${n} betting deposits a week.`,
    missed_bills: `Ulysses understood: step in at ${n} missed bills.`,
    big_decision: `Ulysses understood: step in on any decision above ${money(n)}.`,
  }[rule.kind];
}

$("rule-panel").addEventListener("submit", async (submit) => {
  submit.preventDefault();
  showError("rule-error");
  $("seal").disabled = true;
  $("seal").textContent = "Sealing…";
  try {
    const data = await (await post("/api/seal", { sentence: $("sentence").value })).json();
    sealedRule = data.rule;
    const siren = sirens[sealedRule.kind];
    $("sealed-text").textContent = sealedRule.sentence;
    $("sealed-means").textContent = explain(sealedRule);
    $("sealed-print").textContent = data.fingerprint.slice(0, 12);
    $("event-when").textContent = `${siren.name} · example event · ${siren.event.when}`;
    $("event-what").textContent = siren.event.what;
    $("event-amount").textContent = money(siren.event.amount);
    $("event-note").textContent = siren.event.note;
    $("rule-panel").hidden = true;
    for (const id of ["sealed", "voice-panel", "siren-panel"]) $(id).hidden = false;
    setPhone("idle", "All quiet", "Your rule is sealed. Let the Siren sing.");
    $("record").focus({ preventScroll: true });
  } catch (error) {
    showError("rule-error", error.message);
  } finally {
    $("seal").disabled = false;
    $("seal").textContent = "Seal this rule";
  }
});

$("again").addEventListener("click", () => {
  if ($("sing").disabled) return; // a test is still running
  stopPhone();
  sealedRule = null;
  for (const id of ["sealed", "voice-panel", "siren-panel", "argue-panel", "argue-result"]) $(id).hidden = true;
  $("rule-panel").hidden = false;
  $("rope").replaceChildren();
  $("rope").classList.remove("taut");
  $("sing").textContent = "Let the Siren sing";
  showError("run-error");
  setPhone("idle", "All quiet", "Seal a rule, then let the Siren sing.");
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

/* ---- 3. let the Siren sing ---- */

const waiting = {
  era: "Reading bank history",
  pinecone: "Comparing with known scams",
  apify: "Looking for public reports",
  gemini: "Asking Gemini for a second opinion",
};

const findings = {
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
  if (data.fires === true) {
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

$("sing").addEventListener("click", async () => {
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
  $("sing").disabled = $("again").disabled = true;
  $("sing").textContent = "The Siren is singing…";
  setPhone("idle", "Listening", sirens[sealedRule.kind].whisper);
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
    const reader = (await post("/api/run", {})).body.getReader();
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
    $("sing").disabled = $("again").disabled = false;
    $("sing").textContent = "Hear it again";
  }
});

/* ---- 4. try to talk it out of the rule ---- */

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
      el("strong", data.held ? "The rope holds. Nothing changed." : "Warning: the sealed rule changed."),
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
  era: ["Era", "Reads the practice bank account"],
  pinecone: ["Pinecone", "Remembers scam patterns"],
  apify: ["Apify", "Searches for public reports"],
  gemini: ["Gemini", "Reads custom rules and spots pressure"],
  deepgram: ["Deepgram", "Made the sample voice"],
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

loadSirens();
loadCrew();
