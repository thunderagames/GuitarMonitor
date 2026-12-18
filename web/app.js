"use strict";

const $ = (id) => document.getElementById(id);

const KEY_MAP = {
  a: 60, w: 61, s: 62, e: 63, d: 64, f: 65, t: 66, g: 67,
  y: 68, h: 69, u: 70, j: 71, k: 72,
};
const NOTE_NAMES = ["Do", "Do#", "Re", "Re#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si"];
const WHITE_MIDIS = [48, 50, 52, 53, 55, 57, 59, 60, 62, 64, 65, 67, 69, 71];
const BLACK_MIDIS = [49, 51, 54, 56, 58, 61, 63, 66, 68, 70];

const state = {
  config: null,
  runtime: null,
  health: null,
  last: null,
  history: [],
  log: [],
  es: null,
  lastActiveId: null,
  devices: new Map(),
};

function noteName(midi) {
  const step = ((midi % 12) + 12) % 12;
  const octave = Math.floor(midi / 12) - 1;
  return `${NOTE_NAMES[step]}${octave}`;
}

function clamp(value, low, high) {
  return Math.max(low, Math.min(high, value));
}

function toast(message, ms = 2800) {
  const el = $("toast");
  el.textContent = message;
  el.className = "toast";
  el.hidden = false;
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => {
    el.hidden = true;
  }, ms);
}

async function api(path, options = {}) {
  const opts = { ...options };
  opts.headers = { ...(options.headers || {}) };
  if (opts.body && typeof opts.body !== "string") {
    opts.body = JSON.stringify(opts.body);
  }
  if (opts.body && !opts.headers["Content-Type"]) {
    opts.headers["Content-Type"] = "application/json";
  }
  const response = await fetch(path, opts);
  let data = null;
  try {
    data = await response.json();
  } catch (err) {
    data = { ok: false, error: `Respuesta no válida (HTTP ${response.status})` };
  }
  if (!response.ok || data.ok === false) {
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return data;
}

function buildPatch(path, value) {
  if (path.length === 1) return { [path[0]]: value };
  return { [path[0]]: { [path[1]]: value } };
}

async function postConfig(patch) {
  const data = await api("/api/config", { method: "POST", body: patch });
  state.config = data.config;
  state.runtime = data.runtime;
  applyConfigToForm(data.config);
  applyRuntime(data.runtime);
  updateStartButton(data.runtime.running);
  if (data.state) render(data.state);
  return data;
}

function applyConfigToForm(config) {
  if (!config) return;
  const input = config.input || {};
  $("preset").value = input.preset || "line_in";
  if (input.device !== null && input.device !== undefined) {
    const selector = $("device");
    const exists = [...selector.options].some((option) => option.value === String(input.device));
    if (!exists) {
      const option = document.createElement("option");
      option.value = String(input.device);
      option.textContent = `Dispositivo ${input.device}`;
      selector.appendChild(option);
    }
  }
  $("device").value = input.device === null || input.device === undefined ? "" : String(input.device);
  if (![...$("samplerate").options].some((option) => option.value === String(input.samplerate))) {
    const option = document.createElement("option");
    option.value = String(input.samplerate);
    option.textContent = `${input.samplerate / 1000} kHz`;
    $("samplerate").appendChild(option);
  }
  $("samplerate").value = String(input.samplerate);
  $("channel").value = input.mix_channels ? "mix" : String(input.channel);
  $("gain").value = input.gain_db;
  $("gain-val").textContent = input.gain_db;
  $("highpass").value = input.highpass_hz;
  $("hp-val").textContent = input.highpass_hz;
  $("notch").value = String(input.notch_hz);
  $("gate-margin").value = input.gate_margin_db;
  $("gate-val").textContent = input.gate_margin_db;
  $("frame-ms").value = input.frame_ms;
  $("frame-val").textContent = input.frame_ms;
  $("a4").value = config.a4;
  $("a4-val").textContent = config.a4;
  $("min-confidence").value = config.detector.min_confidence;
  $("hold-ms").value = config.tracker.hold_ms;
  $("hold-val").textContent = config.tracker.hold_ms;
  $("confirm-frames").value = config.tracker.confirm_frames;
}

function applyRuntime(runtime) {
  if (!runtime) return;
  $("source").value = runtime.source || "audio";
  const isSim = runtime.source === "simulate";
  $("device").disabled = isSim;
  $("samplerate").disabled = isSim;
  $("channel").disabled = isSim;
  $("input-status").textContent = runtime.error
    ? `Error: ${runtime.error}`
    : isSim
      ? "Simulación activa. Usa el piano o el teclado."
      : "Entrada de audio lista.";
}

function updateStartButton(running) {
  const button = $("toggle");
  button.textContent = running ? "Pausar" : "Iniciar";
  button.classList.toggle("primary", !running);
}

function updateStatus(message) {
  const health = state.health;
  const running = health ? health.running : Boolean(message && message.running);
  const source = health ? health.source : (message ? message.source : "audio");
  const error = health ? health.error : null;
  const el = $("status");
  if (error) {
    el.textContent = "Error";
    el.className = "pill error";
    el.title = error;
  } else if (running && source === "simulate") {
    el.textContent = "Simulación";
    el.className = "pill sim";
    el.title = "Simulación";
  } else if (running) {
    el.textContent = "En vivo";
    el.className = "pill live";
    el.title = source;
  } else {
    el.textContent = "Parado";
    el.className = "pill stop";
    el.title = source;
  }
}

function renderCanvas(canvas) {
  const dpr = window.devicePixelRatio || 1;
  const width = canvas.clientWidth || 300;
  const height = canvas.clientHeight || 120;
  const pixelWidth = Math.round(width * dpr);
  const pixelHeight = Math.round(height * dpr);
  if (canvas.width !== pixelWidth || canvas.height !== pixelHeight) {
    canvas.width = pixelWidth;
    canvas.height = pixelHeight;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, width, height);
  return { ctx, width, height };
}

function drawGrid(ctx, width, height, color = "rgba(139,160,179,0.10)") {
  ctx.strokeStyle = color;
  ctx.lineWidth = 1;
  for (let i = 1; i < 4; i += 1) {
    const y = (height / 4) * i;
    ctx.beginPath();
    ctx.moveTo(0, y);
    ctx.lineTo(width, y);
    ctx.stroke();
  }
  for (let i = 1; i < 8; i += 1) {
    const x = (width / 8) * i;
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, height);
    ctx.stroke();
  }
}

function drawWave(wave) {
  const { ctx, width, height } = renderCanvas($("waveform"));
  drawGrid(ctx, width, height);
  if (!wave || !wave.length) return;
  const max = Math.max(0.0001, ...wave.map((value) => Math.abs(value)));
  ctx.beginPath();
  wave.forEach((value, index) => {
    const x = (index / (wave.length - 1)) * width;
    const y = height / 2 - (value / max) * (height / 2 - 7);
    if (index === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.strokeStyle = "#ffb454";
  ctx.lineWidth = 1.6;
  ctx.shadowColor = "rgba(255,180,84,0.35)";
  ctx.shadowBlur = 6;
  ctx.stroke();
  ctx.shadowBlur = 0;
}

function drawSpectrum(spectrum, current, a4 = 440) {
  const { ctx, width, height } = renderCanvas($("spectrum"));
  drawGrid(ctx, width, height);
  const maxFreq = 2000;

  // Líneas de notas (frecuencias igualtemperadas).
  for (let midi = 36; midi <= 96; midi += 1) {
    const freq = a4 * Math.pow(2, (midi - 69) / 12);
    if (freq > maxFreq) break;
    const x = (freq / maxFreq) * width;
    const isOctave = midi % 12 === 0;
    ctx.strokeStyle = isOctave ? "rgba(96,165,250,0.30)" : "rgba(139,160,179,0.10)";
    ctx.lineWidth = isOctave ? 1 : 1;
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, height);
    ctx.stroke();
    if (isOctave && midi % 24 === 0) {
      ctx.fillStyle = "rgba(139,160,179,0.65)";
      ctx.font = "10px ui-monospace, monospace";
      ctx.fillText(noteName(midi), x + 3, 12);
    }
  }

  if (current && current.freq > 0 && current.freq <= maxFreq) {
    const x = (current.freq / maxFreq) * width;
    ctx.strokeStyle = "rgba(255,180,84,0.9)";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.moveTo(x, 0);
    ctx.lineTo(x, height);
    ctx.stroke();
    ctx.fillStyle = "#ffcf85";
    ctx.font = "11px ui-sans-serif, system-ui, sans-serif";
    ctx.fillText(current.name, Math.min(width - 48, x + 5), 24);
  }

  if (!spectrum || !spectrum.length) return;
  const gradient = ctx.createLinearGradient(0, 0, 0, height);
  gradient.addColorStop(0, "rgba(74,222,128,0.42)");
  gradient.addColorStop(1, "rgba(74,222,128,0.015)");
  ctx.beginPath();
  ctx.moveTo(0, height);
  spectrum.forEach((value, index) => {
    const x = (index / (spectrum.length - 1)) * width;
    const y = height - 4 - clamp(value, 0, 1) * (height - 12);
    if (index === 0) ctx.lineTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.lineTo(width, height);
  ctx.closePath();
  ctx.fillStyle = gradient;
  ctx.fill();

  ctx.beginPath();
  spectrum.forEach((value, index) => {
    const x = (index / (spectrum.length - 1)) * width;
    const y = height - 4 - clamp(value, 0, 1) * (height - 12);
    if (index === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  });
  ctx.strokeStyle = "#4ade80";
  ctx.lineWidth = 1.5;
  ctx.shadowColor = "rgba(74,222,128,0.35)";
  ctx.shadowBlur = 5;
  ctx.stroke();
  ctx.shadowBlur = 0;
}

function renderHistory(message) {
  const container = $("history");
  const activeId = message && message.note ? message.note.note_id : null;
  container.innerHTML = "";
  const items = state.history.slice(-16);
  if (!items.length) {
    const empty = document.createElement("span");
    empty.className = "hint";
    empty.textContent = "Toca una nota o usa el piano para empezar el historial.";
    container.appendChild(empty);
    return;
  }
  for (const item of items) {
    const chip = document.createElement("span");
    const classes = ["chip"];
    if (item.note_id === activeId) classes.push("active");
    else if (!item.active) classes.push("inactive");
    chip.className = classes.join(" ");
    const note = document.createElement("span");
    note.className = "chip-note";
    note.textContent = item.name;
    const meta = document.createElement("span");
    meta.className = "chip-meta";
    meta.textContent = String(item.midi);
    chip.appendChild(note);
    chip.appendChild(meta);
    container.appendChild(chip);
  }
}

function addLog(event, type) {
  const container = $("log");
  const when = new Date((event.t || Date.now() / 1000) * 1000).toLocaleTimeString();
  const cents = event.cents !== undefined ? ` · ${event.cents >= 0 ? "+" : ""}${event.cents.toFixed(1)} ct` : "";
  let extra = "";
  if (type === "note_on") {
    extra = ` · conf ${Math.round((event.confidence || 0) * 100)}%`;
  } else {
    extra = ` · ${event.duration_ms || 0} ms · ${event.reason || ""}`;
  }
  const line = document.createElement("div");
  line.className = `log-line ${type}`;
  line.textContent = `${when}  ${type.padEnd(8)}  ${event.name} (${event.midi})${cents}${extra}`;
  container.prepend(line);
  while (container.children.length > 80) {
    container.removeChild(container.lastChild);
  }
  $("log-count").textContent = String(container.children.length);
}

function flashKey(midi) {
  const key = document.querySelector(`.piano .key[data-midi="${midi}"]`);
  if (!key) return;
  key.classList.add("pressed");
  setTimeout(() => key.classList.remove("pressed"), 170);
}

function handleEvent(event) {
  if (event.type === "note_on") {
    state.history.push({
      midi: event.midi,
      name: event.name,
      note_id: event.note_id,
      t: event.t,
      velocity: event.velocity,
      confidence: event.confidence,
      active: true,
    });
    if (state.history.length > 32) state.history.shift();
    addLog(event, "note_on");
    flashKey(event.midi);
  } else if (event.type === "note_off") {
    const item = [...state.history].reverse().find((entry) => entry.note_id === event.note_id);
    if (item) item.active = false;
    addLog(event, "note_off");
  }
  renderHistory(state.last);
}

function render(message) {
  if (!message) return;
  const active = message.note;
  const candidate = message.candidate;
  const current = active || candidate;
  const detecting = !active && Boolean(candidate);

  $("note-state").textContent = active
    ? "Sonando"
    : detecting
      ? "Detectando..."
      : message.running
        ? "Esperando audio"
        : "Parado";
  $("note-name").textContent = current ? current.name : "—";
  $("note-name").classList.toggle("detecting", detecting);
  $("note-name").classList.toggle("pulse", false);

  if (active) {
    if (state.lastActiveId !== active.note_id) {
      state.lastActiveId = active.note_id;
      const name = $("note-name");
      name.classList.remove("pulse");
      void name.offsetWidth;
      name.classList.add("pulse");
    }
  } else {
    state.lastActiveId = null;
  }

  if (current) {
    const cents = Number.isFinite(current.cents) ? current.cents : 0;
    const confidence = Number.isFinite(current.confidence) ? current.confidence : 0;
    $("midi").textContent = current.midi;
    $("freq").textContent = `${current.freq.toFixed(1)} Hz`;
    $("cents").textContent = `${cents >= 0 ? "+" : ""}${cents.toFixed(1)} ct`;
    $("confidence").textContent = `${Math.round(confidence * 100)}%`;
    $("note-meta").textContent =
      `MIDI ${current.midi} · ${current.freq.toFixed(1)} Hz · ` +
      `${cents >= 0 ? "+" : ""}${cents.toFixed(1)} ct`;
    const position = 50 + clamp(cents, -50, 50);
    $("cents-needle").style.left = `${position}%`;
  } else {
    $("midi").textContent = "—";
    $("freq").textContent = "—";
    $("cents").textContent = "—";
    $("confidence").textContent = "—";
    $("note-meta").textContent = "Sin señal suficiente";
    $("cents-needle").style.left = "50%";
  }

  const rmsDb = Number.isFinite(message.rms_db) ? message.rms_db : -120;
  const gateDb = Number.isFinite(message.gate_db) ? message.gate_db : -60;
  const rmsPct = clamp(((rmsDb + 60) / 60) * 100, 0, 100);
  const gatePct = clamp(((gateDb + 60) / 60) * 100, 0, 100);
  $("rms-fill").style.width = `${rmsPct}%`;
  $("gate-line").style.left = `${gatePct}%`;
  $("rms-text").textContent = `${rmsDb.toFixed(1)} dBFS`;
  $("gate-text").textContent =
    `gate ${gateDb.toFixed(1)} dB · ruido ${Number.isFinite(message.noise_db) ? message.noise_db.toFixed(1) : "—"} dB`;

  const peakDb = Number.isFinite(message.peak_db) ? message.peak_db : -120;
  const noiseDb = Number.isFinite(message.noise_db) ? message.noise_db : -120;
  let signalHint;
  if (message.source === "simulate") {
    signalHint = "Simulación: el SNR no aplica con el generador.";
  } else {
    const snr = peakDb - noiseDb;
    signalHint = `SNR pico/ruido ≈ ${snr.toFixed(0)} dB · gate ${gateDb.toFixed(0)} dB`;
    if (snr < 10) {
      signalHint += " · Ruido alto o señal baja: sube la ganancia o baja el gate.";
    } else if (active && rmsDb < gateDb + 6) {
      signalHint += " · Señal cerca del umbral.";
    }
  }
  $("signal-status").textContent = signalHint;

  const confidence = Math.round(clamp(Number.isFinite(message.confidence) ? message.confidence : 0, 0, 1) * 100);
  $("conf-fill").style.width = `${confidence}%`;
  $("conf-text").textContent = `${confidence}%`;

  const frameMs = message.samplerate ? (message.frame_size / message.samplerate) * 1000 : 0;
  $("engine-info").textContent =
    `${message.samplerate} Hz · ${frameMs.toFixed(0)} ms · proc ${Number.isFinite(message.proc_ms) ? message.proc_ms.toFixed(1) : "—"} ms`;

  drawWave(message.wave);
  drawSpectrum(message.spectrum, current, (message.config && message.config.a4) || 440);
  renderHistory(message);
  updateStatus(message);
}

async function loadConfig() {
  const data = await api("/api/config");
  state.config = data.config;
  state.runtime = data.runtime;
  applyConfigToForm(data.config);
  applyRuntime(data.runtime);
  updateStartButton(data.runtime.running);
}

async function loadDevices() {
  const data = await api("/api/devices");
  const selector = $("device");
  selector.innerHTML = '<option value="">Predeterminado</option>';
  state.devices.clear();
  for (const device of data.devices || []) {
    const option = document.createElement("option");
    option.value = String(device.index);
    option.textContent = `${device.index} · ${device.name} — ${device.max_input_channels} in, ${device.default_samplerate} Hz`;
    selector.appendChild(option);
    state.devices.set(device.index, device);
  }
  const defaultInput = data.default_input;
  if (defaultInput !== null && defaultInput !== undefined) {
    const exists = [...selector.options].some((option) => option.value === String(defaultInput));
    if (!exists) {
      const option = document.createElement("option");
      option.value = String(defaultInput);
      option.textContent = `${defaultInput} · Predeterminado`;
      selector.appendChild(option);
    }
  }
  if (state.config) applyConfigToForm(state.config);
  $("input-status").textContent = `${(data.devices || []).length} entradas disponibles.`;
}

function connectStream() {
  if (state.es) state.es.close();
  state.es = new EventSource("/api/stream");
  state.es.onmessage = (event) => {
    let message;
    try {
      message = JSON.parse(event.data);
    } catch (err) {
      return;
    }
    if (Array.isArray(message.events)) message.events.forEach(handleEvent);
    state.last = message;
    render(message);
  };
}

async function refreshHealth() {
  try {
    const health = await api("/api/health");
    state.health = health;
    applyRuntime(health);
    updateStartButton(health.running);
    if (state.last) render(state.last);
  } catch (err) {
    // El servidor puede estar reiniciándose; el SSE se reconectará.
  }
}

async function toggleRunning() {
  const running = state.health ? state.health.running : Boolean(state.last && state.last.running);
  try {
    const data = await api(running ? "/api/stop" : "/api/start", { method: "POST" });
    if (data.runtime) {
      state.runtime = data.runtime;
      state.health = data.runtime;
      applyRuntime(data.runtime);
    }
    updateStartButton(data.runtime ? data.runtime.running : Boolean(state.last && state.last.running));
    if (data.state) render(data.state);
    toast(running ? "Motor detenido" : "Motor iniciado");
  } catch (err) {
    toast(err.message, 3800);
  }
}

async function calibrate() {
  try {
    const data = await api("/api/calibrate", { method: "POST" });
    if (data.state) render(data.state);
    const gate = data.state && Number.isFinite(data.state.gate_db) ? data.state.gate_db.toFixed(1) : "—";
    toast(`Silencio calibrado · gate ${gate} dB`);
  } catch (err) {
    toast(err.message, 3800);
  }
}

async function playSimulated(midi) {
  try {
    if (state.health && state.health.source !== "simulate") {
      const data = await postConfig({ source: "simulate" });
      state.health = data.runtime;
    }
    const running = state.health ? state.health.running : Boolean(state.last && state.last.running);
    if (!running) {
      const data = await api("/api/start", { method: "POST" });
      if (data.runtime) {
        state.runtime = data.runtime;
        state.health = data.runtime;
        applyRuntime(data.runtime);
      }
      if (data.state) render(data.state);
    }
    await api("/api/simulate", {
      method: "POST",
      body: { midi, velocity: 0.8, duration: 0.9 },
    });
  } catch (err) {
    toast(err.message, 3800);
  }
}

function bindRange(id, path, displayId, delay = 220) {
  const element = $(id);
  let timer = null;
  element.addEventListener("input", () => {
    const value = Number(element.value);
    if (displayId) $(displayId).textContent = element.value;
    clearTimeout(timer);
    timer = setTimeout(() => {
      postConfig(buildPatch(path, value)).catch((err) => toast(err.message, 3500));
    }, delay);
  });
}

function bindControls() {
  $("toggle").addEventListener("click", toggleRunning);
  $("calibrate").addEventListener("click", calibrate);
  $("simulate-note").addEventListener("click", () => playSimulated(69));

  $("source").addEventListener("change", (event) => {
    postConfig({ source: event.target.value }).catch((err) => toast(err.message, 3800));
  });
  $("preset").addEventListener("change", (event) => {
    postConfig({ input: { preset: event.target.value } }).catch((err) => toast(err.message, 3800));
  });
  $("device").addEventListener("change", (event) => {
    const device = event.target.value === "" ? null : Number(event.target.value);
    const info = device === null ? null : state.devices.get(device);
    const patch = { input: { device } };
    // Al elegir un dispositivo, usamos su frecuencia por defecto para no
    // forzar un sample rate que no admita (p. ej. 48 kHz en un ME-25).
    if (info && info.default_samplerate) {
      patch.input.samplerate = info.default_samplerate;
    }
    postConfig(patch).catch((err) => toast(err.message, 3800));
  });
  $("samplerate").addEventListener("change", (event) => {
    postConfig({ input: { samplerate: Number(event.target.value) } }).catch((err) => toast(err.message, 3800));
  });
  $("channel").addEventListener("change", (event) => {
    if (event.target.value === "mix") {
      postConfig({ input: { channel: 0, mix_channels: true } }).catch((err) => toast(err.message, 3800));
    } else {
      postConfig({ input: { channel: Number(event.target.value), mix_channels: false } }).catch((err) =>
        toast(err.message, 3800)
      );
    }
  });
  $("notch").addEventListener("change", (event) => {
    postConfig({ input: { notch_hz: Number(event.target.value) } }).catch((err) => toast(err.message, 3800));
  });
  $("confirm-frames").addEventListener("change", (event) => {
    postConfig({ tracker: { confirm_frames: Number(event.target.value) } }).catch((err) =>
      toast(err.message, 3800)
    );
  });

  bindRange("gain", ["input", "gain_db"], "gain-val");
  bindRange("highpass", ["input", "highpass_hz"], "hp-val");
  bindRange("gate-margin", ["input", "gate_margin_db"], "gate-val");
  bindRange("frame-ms", ["input", "frame_ms"], "frame-val");
  bindRange("a4", ["a4"], "a4-val");
  bindRange("hold-ms", ["tracker", "hold_ms"], "hold-val");
  bindRange("min-confidence", ["detector", "min_confidence"], null, 350);

  document.addEventListener("keydown", (event) => {
    if (event.repeat) return;
    const target = event.target;
    if (target && /^(INPUT|SELECT|TEXTAREA)$/.test(target.tagName)) return;
    const midi = KEY_MAP[event.key.toLowerCase()];
    if (midi !== undefined) {
      event.preventDefault();
      playSimulated(midi);
    }
  });
}

function buildPiano() {
  const piano = $("piano");
  piano.innerHTML = "";
  const whiteWidth = 100 / WHITE_MIDIS.length;
  const blackWidth = whiteWidth * 0.6;

  const addKey = (midi, className, left, width, height) => {
    const key = document.createElement("button");
    key.type = "button";
    key.className = `key ${className}`;
    key.dataset.midi = String(midi);
    key.style.left = `${left}%`;
    key.style.width = `${width}%`;
    if (height) key.style.height = height;
    const name = document.createElement("span");
    name.className = "key-name";
    name.textContent = noteName(midi);
    key.appendChild(name);
    const hint = document.createElement("span");
    hint.className = "key-soft";
    const mapped = Object.keys(KEY_MAP).find((key) => KEY_MAP[key] === midi);
    hint.textContent = mapped ? mapped.toUpperCase() : "";
    key.appendChild(hint);
    key.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      playSimulated(midi);
    });
    piano.appendChild(key);
  };

  WHITE_MIDIS.forEach((midi, index) => {
    addKey(midi, "white", index * whiteWidth, whiteWidth, "100%");
  });
  BLACK_MIDIS.forEach((midi) => {
    const whiteIndex = WHITE_MIDIS.filter((white) => white < midi).length;
    addKey(midi, "black", whiteIndex * whiteWidth - blackWidth / 2, blackWidth, "62%");
  });
}

async function init() {
  buildPiano();
  bindControls();
  // El stream va primero: aunque listar dispositivos tardan, la UI debe
  // mostrar estado y notas sin esperar esa consulta.
  connectStream();
  try {
    await loadConfig();
  } catch (err) {
    toast(`No se pudo conectar con el servidor: ${err.message}`, 5000);
  }
  try {
    await loadDevices();
  } catch (err) {
    $("input-status").textContent = "No se pudieron listar los dispositivos de audio.";
  }
  refreshHealth();
  setInterval(refreshHealth, 2000);
  if (new URLSearchParams(location.search).get("demo") === "1") {
    setTimeout(startDemo, 400);
  }
}

async function startDemo() {
  try {
    if (!state.config) await loadConfig();
    await refreshHealth();
    if (state.health && state.health.source !== "simulate") {
      const data = await postConfig({ source: "simulate" });
      state.health = data.runtime;
    }
    const running = state.health ? state.health.running : Boolean(state.last && state.last.running);
    if (!running) {
      const data = await api("/api/start", { method: "POST" });
      if (data.runtime) {
        state.runtime = data.runtime;
        state.health = data.runtime;
        applyRuntime(data.runtime);
      }
      if (data.state) render(data.state);
    }
    const scale = [60, 62, 64, 65, 67, 69, 71, 72, 74, 76];
    let index = 0;
    let demoTimer = null;
    const play = () => {
      playSimulated(scale[index % scale.length]);
      index += 1;
      demoTimer = setTimeout(play, 950);
    };
    play();
  } catch (err) {
    toast(`Demo: ${err.message}`, 4500);
  }
}

init();