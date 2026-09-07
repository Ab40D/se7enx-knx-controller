"""Inline dashboard HTML. Kept as a self-contained string with inline CSS/JS (no CDN, no external fonts) so it
renders correctly even inside the sandboxed preview iframe. It talks to the same origin via relative fetch
/WebSocket URLs. The controls mirror the REAL physical KNX controls: Light : [ ON ] [ OFF ] Dimming : [ + ]
[ STOP ] [ − ] (relative DPT 3.007 - no percentage slider) Shutter : [ UP ] [ STOP ] [ DOWN ]

VOICE PANEL: an additive card (mic / listening status / last recognized command / detected language / last
action / verification result / TTS status). It calls /api/voice/* which runs the SAME Action Engine as the
buttons - no second KNX implementation.
"""

HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SE7ENX · KNX Test Dashboard</title>
<style>
  :root {
    --bg: #0d1117; --panel: #161b22; --panel2: #1c2330; --line: #2d3646;
    --txt: #e6edf3; --dim: #8b98a9; --accent: #f5a623; --ok: #3fb950;
    --warn: #d29922; --bad: #f85149; --blue: #58a6ff;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: var(--bg); color: var(--txt);
    font: 14px/1.45 -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    padding: 18px; max-width: 1180px; margin: 0 auto;
  }
  header { display: flex; align-items: baseline; gap: 14px; flex-wrap: wrap; margin-bottom: 16px; }
  header h1 { font-size: 20px; letter-spacing: .5px; }
  header h1 b { color: var(--accent); }
  header .sub { color: var(--dim); font-size: 12px; }
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 14px; }
  .card { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 14px 16px; }
  .card h2 { font-size: 11px; letter-spacing: 1.4px; color: var(--dim); text-transform: uppercase; margin-bottom: 10px; }
  .kv { display: flex; justify-content: space-between; gap: 8px; padding: 3px 0; font-size: 13px; }
  .kv .k { color: var(--dim); }
  .kv .v { font-weight: 600; text-align: right; }
  .badge { display: inline-block; padding: 2px 10px; border-radius: 20px; font-size: 12px; font-weight: 700; border: 1px solid var(--line); }
  .b-ok { color: var(--ok); border-color: var(--ok); }
  .b-warn { color: var(--warn); border-color: var(--warn); }
  .b-bad { color: var(--bad); border-color: var(--bad); }
  .b-dim { color: var(--dim); }
  .btnrow { display: flex; gap: 8px; margin: 8px 0 12px; }
  button.ctl {
    flex: 1; padding: 10px 6px; font-size: 14px; font-weight: 700; letter-spacing: .4px;
    background: var(--panel2); color: var(--txt); border: 1px solid var(--line);
    border-radius: 8px; cursor: pointer;
  }
  button.ctl:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
  button.ctl:disabled { opacity: .38; cursor: not-allowed; }
  button.ctl.on { border-color: var(--ok); color: var(--ok); }
  button.ctl.off { border-color: var(--bad); color: var(--bad); }
  .lstate { border-top: 1px dashed var(--line); padding-top: 8px; margin-top: 4px; }
  .lstate .t { font-size: 11px; color: var(--dim); letter-spacing: 1px; text-transform: uppercase; margin-bottom: 4px; }
  .ga { font-size: 11px; color: var(--dim); margin-top: 4px; }
  #log {
    background: #0a0e14; border: 1px solid var(--line); border-radius: 8px;
    padding: 10px; height: 190px; overflow-y: auto; margin-top: 14px;
    font: 12px/1.5 ui-monospace, "SF Mono", Consolas, monospace; white-space: pre-wrap;
  }
  #log .knx { color: var(--blue); }
  #log .voice { color: var(--accent); }
  /* ---- voice card ---- */
  .voice-card { grid-column: 1 / -1; border-color: #6d4c15; }
  .voice-top { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
  #micBtn {
    width: 52px; height: 52px; border-radius: 50%; font-size: 22px; cursor: pointer;
    background: var(--panel2); color: var(--accent); border: 2px solid var(--accent);
  }
  #micBtn.listening { background: var(--accent); color: #111; animation: pulse 1s infinite; }
  #micBtn:disabled { opacity: .4; cursor: not-allowed; }
  @keyframes pulse { 50% { box-shadow: 0 0 0 8px rgba(245,166,35,.18); } }
  .voice-fields { flex: 1; display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 4px 14px; }
  #cmdInput { flex: 1; min-width: 180px; padding: 9px 12px; border-radius: 8px; border: 1px solid var(--line); background: var(--panel2); color: var(--txt); }
  .hint { font-size: 11px; color: var(--dim); margin-top: 8px; }
</style>
</head>
<body>
<header>
  <h1><b>SE7ENX</b> · KNX Test Dashboard</h1>
  <span class="sub">Direct KNX communication · relative dimming (DPT 3.007) · Digital Twin state feedback</span>
</header>

<div class="grid">
  <div class="card">
    <h2>KNX Connection</h2>
    <div class="kv"><span class="k">Status</span><span class="v"><span id="connBadge" class="badge b-dim">—</span></span></div>
    <div class="kv"><span class="k">router</span><span class="v" id="routerIp">—</span></div>
  </div>

  <div class="card">
    <h2>Digital Twin</h2>
    <div class="kv"><span class="k">Light</span><span class="v" id="twinLight">—</span></div>
    <div class="kv"><span class="k">Dimming</span><span class="v" id="twinDim">—</span></div>
    <div class="kv"><span class="k">Shutter</span><span class="v" id="twinShutter">—</span></div>
    <div class="kv"><span class="k">Revision</span><span class="v" id="twinRev">0</span></div>
  </div>

  <div class="card">
    <h2>Light</h2>
    <div class="btnrow">
      <button class="ctl on" id="btnOn" onclick="postAction('LIGHT_ON')">ON</button>
      <button class="ctl off" id="btnOff" onclick="postAction('LIGHT_OFF')">OFF</button>
    </div>
    <div class="lstate">
      <div class="t">Live state</div>
      <div class="kv"><span class="k">State</span><span class="v" id="lightState">—</span></div>
      <div class="ga" id="lightGa">GA 0/0/1 · DPT 1.001</div>
    </div>
  </div>

  <div class="card">
    <h2>Dimming (relative)</h2>
    <div class="btnrow">
      <button class="ctl" onclick="postAction('DIMMING_INCREASE')">+</button>
      <button class="ctl" onclick="postAction('DIMMING_STOP')">STOP</button>
      <button class="ctl" onclick="postAction('DIMMING_DECREASE')">−</button>
    </div>
    <div class="lstate">
      <div class="t">Live state</div>
      <div class="kv"><span class="k">Activity</span><span class="v" id="dimState">—</span></div>
      <div class="ga" id="dimGa">GA · DPT 3.007 (relative, no %)</div>
    </div>
  </div>

  <div class="card">
    <h2>Shutters / Blinds</h2>
    <div class="btnrow">
      <button class="ctl" id="btnShutUp" onclick="postAction('SHUTTER_UP')">UP</button>
      <button class="ctl" id="btnShutStop" onclick="postAction('SHUTTER_STOP')">STOP</button>
      <button class="ctl" id="btnShutDown" onclick="postAction('SHUTTER_DOWN')">DOWN</button>
    </div>
    <div class="lstate">
      <div class="t">Live state</div>
      <div class="kv"><span class="k">Movement</span><span class="v" id="shutterState">—</span></div>
      <div class="ga">UP/DOWN · DPT 1.008 · STOP · DPT 1.010</div>
    </div>
  </div>

  <!-- ================= VOICE (additive) ================= -->
  <div class="card voice-card">
    <h2>Voice · Darija / العربية / Français / English</h2>
    <div class="voice-top">
      <button id="micBtn" title="Hold a conversation: click to start / stop listening">🎤</button>
      <div class="voice-fields">
        <div class="kv"><span class="k">Status</span><span class="v" id="vStatus">idle</span></div>
        <div class="kv"><span class="k">Language</span><span class="v" id="vLang">—</span></div>
        <div class="kv"><span class="k">Intent</span><span class="v" id="vIntent">—</span></div>
        <div class="kv"><span class="k">Verification</span><span class="v" id="vVerified">—</span></div>
        <div class="kv"><span class="k">TTS</span><span class="v" id="vTts">—</span></div>
        <div class="kv"><span class="k">Last command</span><span class="v" id="vLast">—</span></div>
      </div>
    </div>
    <div class="btnrow" style="margin-top:12px">
      <input id="cmdInput" placeholder="Type a command (mic blocked in the embedded preview? use this) — e.g. شعل الضو / Allume la lumière / Turn on the light" onkeydown="if(event.key==='Enter')sendText()">
      <button class="ctl" style="flex:0 0 auto;padding:9px 18px" onclick="sendText()">SEND</button>
    </div>
    <div class="hint" id="vHint">Mic → VAD → Faster-Whisper → intent → ActionEngine → KNX feedback → Piper TTS. Only whitelisted commands are accepted.</div>
  </div>
</div>

<h2 style="font-size:11px;letter-spacing:1.4px;color:var(--dim);margin:16px 0 0">LIVE [KNX] LOG</h2>
<div id="log"></div>

<script>
"use strict";
const $ = id => document.getElementById(id);
let ws = null;

function logLine(line, cls) {
  const el = $("log");
  const row = document.createElement("div");
  row.className = cls || "";
  row.textContent = line;
  el.appendChild(row);
  while (el.childNodes.length > 300) el.removeChild(el.firstChild);
  el.scrollTop = el.scrollHeight;
}

function badge(el, text, cls) { el.textContent = text; el.className = "badge " + (cls || "b-dim"); }

/* ---------------- state ---------------- */
function applyState(s) {
  const conn = s.connection || "disconnected";
  const connCls = conn === "connected" ? "b-ok" : conn === "mock" ? "b-warn"
                : conn === "connecting" ? "b-warn" : "b-bad";
  badge($("connBadge"), conn.toUpperCase(), connCls);
  $("routerIp").textContent = s.mock ? (s.router_ip ? s.router_ip + " (mock)" : "mock bus") : (s.router_ip || "—");

  const L = s.light || {}, S = s.shutter || {};
  $("twinLight").textContent = L.on === null || L.on === undefined ? "—" : (L.on ? "ON" : "OFF") + (L.on_confirmed ? " ✔" : " ?");
  $("twinDim").textContent = L.dimming_activity ? L.dimming_activity + (L.dimming_activity_confirmed ? " ✔" : " ?") : "—";
  $("twinShutter").textContent = S.movement ? S.movement + (S.movement_confirmed ? " ✔" : " ?") : "—";
  $("twinRev").textContent = s.revision || 0;

  $("lightState").textContent = L.on === null || L.on === undefined ? "—"
      : (L.on ? "ON" : "OFF") + (L.on_confirmed ? " (confirmed)" : " (unconfirmed)");
  $("dimState").textContent = L.dimming_activity
      ? L.dimming_activity + (L.dimming_activity_confirmed ? " (confirmed)" : " (unconfirmed)") : "—";
  $("shutterState").textContent = S.movement
      ? S.movement + (S.movement_confirmed ? " (confirmed)" : " (unconfirmed)") : "—";
}

/* ---------------- actions ---------------- */
async function postAction(action) {
  try {
    const r = await fetch("/api/action", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ action }) });
    const j = await r.json();
    if (!j.success) logLine("[UI] action " + action + " failed: " + (j.error || j.message), "voice");
  } catch (e) { logLine("[UI] action error: " + e, "voice"); }
}

/* ---------------- config (GA labels / shutter stop availability) ---------------- */
async function loadConfig() {
  try {
    const j = await (await fetch("/api/config")).json();
    if (j.light_switch) $("lightGa").textContent = "GA " + j.light_switch + " · DPT 1.001";
    if (j.light_dimming) $("dimGa").textContent = "GA " + j.light_dimming + " · DPT " + (j.dimming_dpt || "3.007") + " (relative, no %)";
    if (!j.shutter_stop_configured) {
      const b = $("btnShutStop");
      b.disabled = true;
      b.title = "Shutter STOP is disabled: shutter.stop is null in config/knx.yaml (real ETS group address required).";
    }
    if (!j.voice_enabled) { $("micBtn").disabled = true; $("vStatus").textContent = "disabled"; }
  } catch (e) { /* dashboard still works without it */ }
}

/* ---------------- voice result rendering ---------------- */
function showVoiceResult(r) {
  $("vLang").textContent = r.language || "—";
  $("vIntent").textContent = r.intent || "—";
  $("vLast").textContent = r.transcript ? (r.transcript.length > 44 ? r.transcript.slice(0, 44) + "…" : r.transcript) : "—";
  const v = $("vVerified");
  if (r.verified === true) badge(v, "✔ CONFIRMED", "b-ok");
  else if (r.verified === false) badge(v, "⚠ " + (r.executed ? "SENT · NO CONFIRMATION" : "NOT SENT"), "b-warn");
  else v.textContent = "—";
  $("vTts").textContent = r.audio_b64 ? "spoken ✔" : (r.response_text ? "text only" : "—");
  if (r.response_text) logLine("[VOICE] → " + r.response_text, "voice");
  if (r.audio_b64) {
    try { new Audio("data:audio/wav;base64," + r.audio_b64).play(); } catch (e) {}
  }
}

async function sendText() {
  const input = $("cmdInput");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  $("vStatus").textContent = "thinking…";
  logLine("[VOICE] ← " + text, "voice");
  try {
    const r = await fetch("/api/voice/text", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
    const j = await r.json();
    $("vStatus").textContent = "idle";
    if (j.error && !j.response_text) { logLine("[VOICE] error: " + j.error, "voice"); }
    else showVoiceResult(j);
  } catch (e) { $("vStatus").textContent = "idle"; logLine("[VOICE] error: " + e, "voice"); }
}

/* ---------------- microphone + energy VAD (browser side) ---------------- */
let audioCtx = null, micStream = null, processor = null;
let listening = false, speaking = false, chunks = [], noiseFloor = 0.004;
let lastVoiceMs = 0, startedAtMs = 0;
const SILENCE_END_MS = 1200, MIN_SPEECH_MS = 350, MAX_REC_MS = 10000;

async function toggleMic() {
  if (listening) { stopListening(false); return; }
  try {
    micStream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
  } catch (e) {
    $("vHint").textContent = "Microphone unavailable here (" + e.name + "). Open the dashboard URL in its own browser tab, or use the text box above.";
    return;
  }
  audioCtx = new (window.AudioContext || window.webkitAudioContext)();
  const src = audioCtx.createMediaStreamSource(micStream);
  processor = audioCtx.createScriptProcessor(4096, 1, 1);
  listening = true; speaking = false; chunks = [];
  $("micBtn").classList.add("listening");
  $("vStatus").textContent = "listening…";
  processor.onaudioprocess = onAudio;
  src.connect(processor); processor.connect(audioCtx.destination);
}

function onAudio(e) {
  const data = e.inputBuffer.getChannelData(0);
  let sum = 0;
  for (let i = 0; i < data.length; i++) sum += data[i] * data[i];
  const rms = Math.sqrt(sum / data.length);
  const now = performance.now();
  const threshold = Math.max(0.012, noiseFloor * 3.5);
  if (!speaking) {
    noiseFloor = Math.min(0.05, noiseFloor * 0.999 + rms * 0.001);
    if (rms > threshold) { speaking = true; startedAtMs = now; chunks = []; $("vStatus").textContent = "speaking…"; }
    return;
  }
  chunks.push(new Float32Array(data));
  if (rms > threshold) lastVoiceMs = now;
  else if (!lastVoiceMs) lastVoiceMs = now;
  const voicedMs = lastVoiceMs - startedAtMs;
  const silentMs = now - lastVoiceMs;
  if ((silentMs > SILENCE_END_MS && voicedMs > MIN_SPEECH_MS) || (now - startedAtMs) > MAX_REC_MS) {
    stopListening(true);
  }
}

function stopListening(process) {
  listening = false;
  $("micBtn").classList.remove("listening");
  $("vStatus").textContent = "idle";
  try { if (processor) processor.disconnect(); } catch (e) {}
  try { if (micStream) micStream.getTracks().forEach(t => t.stop()); } catch (e) {}
  try { if (audioCtx) audioCtx.close(); } catch (e) {}
  processor = null; micStream = null; audioCtx = null;
  const rec = chunks; chunks = []; speaking = false;
  if (process && rec.length) uploadUtterance(encodeWav(rec));
}

function encodeWav(floatChunks) {
  let total = 0; for (const c of floatChunks) total += c.length;
  // faster-whisper decodes (PyAV) and resamples internally, so the browser's
  // native capture rate is fine - the header just has to be truthful.
  const sampleRate = window.__micRate || 48000;
  const buf = new ArrayBuffer(44 + total * 2);
  const view = new DataView(buf);
  const wstr = (off, s) => { for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)); };
  wstr(0, "RIFF"); view.setUint32(4, 36 + total * 2, true); wstr(8, "WAVE");
  wstr(12, "fmt "); view.setUint32(16, 16, true); view.setUint16(20, 1, true);
  view.setUint16(22, 1, true); view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * 2, true); view.setUint16(32, 2, true); view.setUint16(34, 16, true);
  wstr(36, "data"); view.setUint32(40, total * 2, true);
  let off = 44;
  for (const c of floatChunks) {
    for (let i = 0; i < c.length; i++) {
      const s = Math.max(-1, Math.min(1, c[i]));
      view.setInt16(off, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
      off += 2;
    }
  }
  return new Blob([buf], { type: "audio/wav" });
}

async function uploadUtterance(blob) {
  $("vStatus").textContent = "transcribing…";
  logLine("[VOICE] ↑ utterance (" + Math.round(blob.size / 1024) + " KB)", "voice");
  try {
    const r = await fetch("/api/voice/utterance", { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: blob });
    const j = await r.json();
    $("vStatus").textContent = "idle";
    if (j.error && !j.response_text) logLine("[VOICE] error: " + j.error, "voice");
    else showVoiceResult(j);
  } catch (e) { $("vStatus").textContent = "idle"; logLine("[VOICE] error: " + e, "voice"); }
}

$("micBtn").addEventListener("click", toggleMic);
window.addEventListener("DOMContentLoaded", () => {
  try {
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    window.__micRate = ctx.sampleRate; ctx.close();
  } catch (e) { window.__micRate = 48000; }
});

/* ---------------- websocket ---------------- */
function connectWs() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(proto + "://" + location.host + "/ws");
  ws.onmessage = (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.kind === "state") applyState(msg.state);
    else if (msg.kind === "log") logLine(msg.line, msg.line.startsWith("[VOICE]") ? "voice" : "knx");
    else if (msg.kind === "voice") {
      if (msg.stage && msg.stage !== "idle" && !listening) $("vStatus").textContent = msg.stage + "…";
      if (msg.stage === "idle" && msg.result) showVoiceResult(msg.result);
    }
  };
  ws.onclose = () => setTimeout(connectWs, 2000);
  ws.onerror = () => { try { ws.close(); } catch (e) {} };
}

loadConfig();
connectWs();
fetch("/api/state").then(r => r.json()).then(applyState).catch(() => {});
</script>
</body>
</html>"""
