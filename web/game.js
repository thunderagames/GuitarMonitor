"use strict";

const ACTIONS = [
  { id: "jump", label: "Saltar", tone: "jump" },
  { id: "dash", label: "Dash", tone: "dash" },
  { id: "double", label: "Doble salto", tone: "double" },
  { id: "left", label: "Mover izquierda", tone: "left" },
  { id: "right", label: "Mover derecha", tone: "right" },
];
const ACTION_LABELS = Object.fromEntries(ACTIONS.map((action) => [action.id, action.label]));
const DEFAULT_DEGREES = {
  jump: "0, 5, 10…",
  dash: "1, 6, 11…",
  double: "2, 7, 12…",
  left: "3, 8, 13…",
  right: "4, 9, 14…",
};

const COMBO_WINDOW_MS = 2500;
const COMBO_COOLDOWN_MS = 1800;
const NOTE_NAMES = ["Do", "Do#", "Re", "Re#", "Mi", "Fa", "Fa#", "Sol", "Sol#", "La", "La#", "Si"];

const state = {
  scales: {},
  scale: "chromatic",
  rootMidi: 60,
  mode: null,
  health: null,
  es: null,
  recent: [],
  lastComboAt: 0,
  selectedMidi: null,
  assignments: {},
  assignAction: null,
  jump: {
    mode: "duration",
    fixedHeight: 152,
    minHeight: 40,
    maxHeight: 160,
    fullHold: 0.30,
    fallbackTimer: null,
  },
  jumpActive: false,
  jumpNoteId: null,
  jumpStartedAt: 0,
  jumpStartY: 0,
  jumpApexY: 0,
  jumpHeld: false,
  keys: new Map(),
  scene: null,
};

const $ = (id) => document.getElementById(id);

function noteName(midi) {
  const step = ((midi % 12) + 12) % 12;
  return `${NOTE_NAMES[step]}${Math.floor(midi / 12) - 1}`;
}

function actionForDegree(degree) {
  const index = ((Math.round(degree) % ACTIONS.length) + ACTIONS.length) % ACTIONS.length;
  return ACTIONS[index];
}

async function api(path, { method = "GET", body } = {}) {
  const options = { method, headers: {} };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok || data.ok === false) {
    throw new Error(data.error || `HTTP ${response.status}`);
  }
  return data;
}

function setConnection(text, live = false, isError = false) {
  const el = $("connection");
  el.textContent = text;
  el.className = "pill";
  if (isError) el.classList.add("error");
  else if (live) el.classList.add(state.mode === "simulate" ? "sim" : "live");
}

function updateModeUI() {
  $("mode-simulate").classList.toggle("primary", state.mode === "simulate");
  $("mode-guitar").classList.toggle("primary", state.mode === "guitar");
  $("mode-status").textContent =
    state.mode === "simulate"
      ? "Simulación: usa el teclado para sonar notas por el sintetizador del servidor."
      : "Guitarra: toca el instrumento real. El teclado solo selecciona una nota de referencia.";
}

function updateKeyboardHighlight() {
  const scale = state.scales[state.scale];
  if (!scale) return;
  const rootPc = state.rootMidi % 12;
  for (const [midiText, button] of state.keys) {
    const midi = Number(midiText);
    const relative = ((midi - rootPc) % 12 + 12) % 12;
    const inScale = scale.semitones.includes(relative);
    button.classList.toggle("in-scale", inScale);
    button.classList.toggle("out-scale", !inScale);
    button.classList.toggle("selected", midi === state.selectedMidi);
  }
}

function buildCommandList() {
  const list = $("command-list");
  list.innerHTML = "";
  for (const action of ACTIONS) {
    const row = document.createElement("button");
    row.type = "button";
    row.className = "command-row";
    row.dataset.action = action.id;
    row.innerHTML = `
      <span class="command-name">
        <i class="command-dot ${action.tone}"></i>
        ${action.label}
      </span>
      <span class="command-value">Automático</span>
    `;
    row.addEventListener("click", () => startAssignment(action.id));
    list.appendChild(row);
  }
  updateAssignmentsUI();
}

function updateAssignmentsUI() {
  document.querySelectorAll(".command-row").forEach((row) => {
    const actionId = row.dataset.action;
    const assigned = state.assignments[actionId];
    row.querySelector(".command-value").textContent = assigned
      ? `${noteName(assigned)} · MIDI ${assigned}`
      : `Automático · grados ${DEFAULT_DEGREES[actionId] || "—"}`;
    row.classList.toggle("assigning", state.assignAction === actionId);
  });
  document.body.classList.toggle("assigning", Boolean(state.assignAction));
}

function startAssignment(actionId) {
  if (state.assignAction === actionId) {
    state.assignAction = null;
    $("assignment-status").textContent = "Asignación cancelada.";
  } else {
    state.assignAction = actionId;
    $("assignment-status").textContent =
      `Asignando ${ACTION_LABELS[actionId]}: toca una nota de la escala (teclado o guitarra).`;
  }
  updateAssignmentsUI();
}

function commitAssignment(midi, data) {
  const actionId = state.assignAction;
  if (!actionId) return;
  state.assignments[actionId] = midi;
  state.assignAction = null;
  updateAssignmentsUI();
  const label = ACTION_LABELS[actionId];
  $("assignment-status").textContent = `${label} asignado a ${data.note} (grado ${data.degree}).`;
  state.scene.floatText(state.scene.player.x, state.scene.player.y - 70, `${label}: ${data.note}`, "#fde68a");
}

function validateAssignments() {
  const scale = state.scales[state.scale];
  if (!scale) return;
  const rootPc = state.rootMidi % 12;
  const removed = [];
  for (const [actionId, midi] of Object.entries(state.assignments)) {
    const relative = ((midi - rootPc) % 12 + 12) % 12;
    if (!scale.semitones.includes(relative)) {
      delete state.assignments[actionId];
      removed.push(ACTION_LABELS[actionId]);
    }
  }
  updateAssignmentsUI();
  if (removed.length) {
    $("assignment-status").textContent =
      `Asignaciones fuera de la escala eliminadas: ${removed.join(", ")}.`;
  }
}

async function assignFromReference(midi) {
  if (!state.assignAction) return;
  try {
    const data = await api("/api/game/interval", {
      method: "POST",
      body: { scale: state.scale, root: state.rootMidi, midi },
    });
    if (!data.in_scale) {
      $("assignment-status").textContent =
        `La nota ${data.note} no está en la escala ${data.scale_name}; prueba otra.`;
      return;
    }
    commitAssignment(data.midi, data);
  } catch (err) {
    $("assignment-status").textContent = `No se pudo asignar: ${err.message}`;
  }
}

function buildRootSelect() {
  const select = $("root");
  for (let midi = 60; midi <= 71; midi += 1) {
    const option = document.createElement("option");
    option.value = String(midi);
    option.textContent = `${noteName(midi)} (MIDI ${midi})`;
    select.appendChild(option);
  }
  select.value = String(state.rootMidi);
}

function buildKeyboard() {
  const keyboard = $("keyboard");
  for (let row = 0; row < 2; row += 1) {
    for (let step = 0; step < 12; step += 1) {
      const midi = 60 + row * 12 + step;
      const button = document.createElement("button");
      button.type = "button";
      button.className = "key";
      button.dataset.midi = String(midi);
      button.innerHTML = `<span class="key-note">${noteName(midi)}</span><span class="key-midi">${midi}</span>`;
      button.addEventListener("click", () => onKeyClick(midi));
      keyboard.appendChild(button);
      state.keys.set(midi, button);
    }
  }
}

async function loadScales() {
  const fallback = {
    chromatic: { id: "chromatic", name: "Cromática", semitones: Array.from({ length: 12 }, (_, i) => i) },
  };
  try {
    const data = await api("/api/scales");
    state.scales = Object.fromEntries(data.scales.map((scale) => [scale.id, scale]));
    if (!state.scales.chromatic) state.scale = data.scales[0].id;
  } catch (err) {
    state.scales = fallback;
  }

  const select = $("scale");
  select.innerHTML = "";
  for (const scale of Object.values(state.scales)) {
    const option = document.createElement("option");
    option.value = scale.id;
    option.textContent = scale.name;
    select.appendChild(option);
  }
  select.value = state.scale;
}

function addLog(text, kind = "") {
  const empty = document.getElementById("action-empty");
  if (empty) empty.remove();
  const log = $("action-log");
  const line = document.createElement("div");
  line.className = `log-line ${kind}`.trim();
  line.textContent = text;
  log.prepend(line);
  while (log.children.length > 30) log.lastElementChild.remove();
}

function setActionReadout(text, tone = "") {
  const el = $("action-readout");
  el.textContent = text;
  el.className = `action-readout ${tone}`.trim();
}

function showInterval(data) {
  if (data.in_scale) {
    const action = actionForDegree(data.degree);
    const octaveLabel = data.octave_offset > 0 ? `+${data.octave_offset}` : String(data.octave_offset);
    $("interval-readout").textContent =
      `Grado ${data.degree} · ${data.semitones} semitonos · ${octaveLabel} octava(s)`;
    setActionReadout(`Acción: ${action.label}`, action.tone);
  } else {
    $("interval-readout").textContent =
      `Fuera de la escala ${data.scale_name}. Más cercano: ${data.nearest_note} (grado ${data.nearest_degree})`;
    setActionReadout("Acción: — (fuera de escala)", "");
  }
}

function findCombo(recent, now) {
  if (now - state.lastComboAt < COMBO_COOLDOWN_MS) return null;
  const valid = recent.filter((item) => item.degree !== null && now - item.t <= COMBO_WINDOW_MS);
  if (valid.length < 3) return null;
  const lastThree = valid.slice(-3);
  const degrees = lastThree.map((item) => item.degree);
  const distinct = new Set(degrees).size === 3;
  const ascending = degrees[0] < degrees[1] && degrees[1] < degrees[2];
  if (distinct && ascending) return lastThree;
  return null;
}

function triggerActionById(actionId, data, noteEvent = null) {
  const action = ACTIONS.find((item) => item.id === actionId) || actionForDegree(data.degree);
  const unavailable =
    action.id === "double" &&
    (state.scene.player.body.touching.down || !state.scene.canDoubleJump);
  const suffix = unavailable ? " (no disponible ahora)" : "";
  state.scene.triggerAction(action.id, data, noteEvent);
  addLog(`${data.note} · grado ${data.degree} · ${action.label}${suffix}`);
  setActionReadout(`Acción: ${action.label}${suffix}`, action.tone);
  if (action.id === "jump") {
    $("jump-readout").textContent =
      state.jump.mode === "duration"
        ? "Salto: en curso (sostén la nota para subir)."
        : `Salto fijo: ~${state.jump.fixedHeight} px.`;
  }
}

function triggerAction(data, noteEvent = null) {
  triggerActionById(actionForDegree(data.degree).id, data, noteEvent);
}

let noteQueue = Promise.resolve();

function enqueueNoteOn(event) {
  noteQueue = noteQueue
    .then(() => handleNoteOn(event))
    .catch((err) => setConnection(`Error API: ${err.message}`, false, true));
}

async function handleNoteOn(event) {
  const midi = Number(event.midi);
  if (!Number.isFinite(midi)) return;
  const name = event.name || noteName(midi);
  $("note-readout").textContent = `${name} · ${midi}`;

  try {
    const data = await api("/api/game/interval", {
      method: "POST",
      body: { scale: state.scale, root: state.rootMidi, midi },
    });
    showInterval(data);

    if (state.assignAction) {
      if (!data.in_scale) {
        $("assignment-status").textContent =
          `La nota ${data.note} no está en la escala ${data.scale_name}; no se asignó.`;
        return;
      }
      commitAssignment(data.midi, data);
      return;
    }

    if (!data.in_scale) {
      addLog(`${data.note} · fuera de la escala (${data.scale_name})`, "out");
      return;
    }

    const assigned = Object.entries(state.assignments).find(([, midi]) => midi === data.midi);
    if (assigned) {
      triggerActionById(assigned[0], data, event);
      return;
    }

    const now = performance.now();
    state.recent = state.recent.filter((item) => now - item.t <= COMBO_WINDOW_MS);
    state.recent.push({ midi, degree: data.degree, t: now });

    const combo = findCombo(state.recent, now);
    if (combo) {
      state.lastComboAt = now;
      addLog(`COMBO · ${combo.map((item) => item.midi).join(" → ")} · Impulso`, "combo");
      setActionReadout("Acción: ¡Impulso! (combo)", "combo");
      state.scene.triggerCombo();
    } else {
      triggerAction(data, event);
    }
  } catch (err) {
    setConnection(`Error API: ${err.message}`, false, true);
  }
}

function handleNoteOff(event) {
  if (!state.jumpActive || state.jumpNoteId === null || event.note_id !== state.jumpNoteId) return;
  const info = state.scene.endJump(event);
  if (info) {
    const modeLabel = info.mode === "duration" ? "duración" : "fijo";
    $("jump-readout").textContent =
      `Salto: sostén ${(info.holdMs / 1000).toFixed(2)}s · altura ~${Math.round(info.heightPx)} px · ${modeLabel}.`;
  }
}

function enqueueNoteOff(event) {
  noteQueue = noteQueue
    .then(() => handleNoteOff(event))
    .catch((err) => setConnection(`Error API: ${err.message}`, false, true));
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
    for (const noteEvent of message.events || []) {
      if (noteEvent.type === "note_on") enqueueNoteOn(noteEvent);
      else if (noteEvent.type === "note_off") enqueueNoteOff(noteEvent);
    }
  };
  state.es.onerror = () => setConnection("Reconectando...", false, false);
}

async function ensureRunning() {
  const health = await api("/api/health");
  state.health = health;
  if (!health.running) {
    const data = await api("/api/start", { method: "POST" });
    state.health = data.runtime || health;
  }
  return state.health;
}

async function refreshHealth() {
  try {
    const health = await api("/api/health");
    state.health = health;
    if (state.mode === null) {
      state.mode = health.source === "simulate" ? "simulate" : "guitar";
    }
    updateModeUI();
    setConnection(
      health.running ? (health.source === "simulate" ? "Simulación" : "En vivo") : "Parado",
      health.running
    );
    return health;
  } catch (err) {
    setConnection("Sin servidor", false, true);
    return null;
  }
}

async function setMode(mode) {
  try {
    await api("/api/config", { method: "POST", body: { source: mode } });
    if (mode === "simulate") await ensureRunning();
    state.mode = mode;
    updateModeUI();
    await refreshHealth();
  } catch (err) {
    const health = await refreshHealth();
    state.mode = health?.source === "simulate" ? "simulate" : "guitar";
    updateModeUI();
    setConnection(`No se pudo cambiar: ${err.message}`, false, true);
  }
}

async function onKeyClick(midi) {
  state.selectedMidi = midi;
  updateKeyboardHighlight();
  if (state.assignAction && state.mode === "guitar") {
    await assignFromReference(midi);
    return;
  }
  if (state.mode === "simulate") {
    try {
      await ensureRunning();
      const duration = Math.max(0.05, Number($("sim-duration").value) / 1000);
      await api("/api/simulate", {
        method: "POST",
        body: { midi, velocity: 0.9, duration },
      });
      setConnection("Simulación", true);
    } catch (err) {
      setConnection(`Error: ${err.message}`, false, true);
      if (state.mode !== "simulate") await setMode("simulate");
    }
  } else {
    $("note-readout").textContent = `${noteName(midi)} · ${midi} (referencia)`;
    $("mode-status").textContent = `Referencia: ${noteName(midi)} (MIDI ${midi}). Toca esa nota en la guitarra.`;
  }
}

function bindJumpControls() {
  const mode = $("jump-mode");
  const fixed = $("fixed-height");
  const min = $("min-height");
  const max = $("max-height");
  const fullHold = $("full-hold");

  const sync = () => {
    state.jump.mode = mode.value;
    state.jump.fixedHeight = Number(fixed.value);
    state.jump.minHeight = Number(min.value);
    state.jump.maxHeight = Number(max.value);
    state.jump.fullHold = Number(fullHold.value);
    $("fixed-height-val").textContent = fixed.value;
    $("min-height-val").textContent = min.value;
    $("max-height-val").textContent = max.value;
    $("full-hold-val").textContent = Number(fullHold.value).toFixed(2);
    const durationMode = state.jump.mode === "duration";
    fixed.disabled = durationMode;
    min.disabled = !durationMode;
    max.disabled = !durationMode;
    fullHold.disabled = !durationMode;
  };

  [fixed, min, max, fullHold].forEach((element) => element.addEventListener("input", sync));
  mode.addEventListener("change", sync);
  sync();
}

function bindSimulationControls() {
  const duration = $("sim-duration");
  const sync = () => {
    $("sim-duration-val").textContent = duration.value;
  };
  duration.addEventListener("input", sync);
  document.querySelectorAll("[data-sim-duration]").forEach((button) => {
    button.addEventListener("click", () => {
      duration.value = button.dataset.simDuration;
      sync();
    });
  });
  sync();
}

function bindUI() {
  $("scale").addEventListener("change", (event) => {
    state.scale = event.target.value;
    if (state.assignAction) {
      state.assignAction = null;
      $("assignment-status").textContent = "Asignación cancelada por cambio de escala o raíz.";
    }
    updateKeyboardHighlight();
    updateAssignmentsUI();
    validateAssignments();
  });
  $("root").addEventListener("change", (event) => {
    state.rootMidi = Number(event.target.value);
    if (state.assignAction) {
      state.assignAction = null;
      $("assignment-status").textContent = "Asignación cancelada por cambio de escala o raíz.";
    }
    updateKeyboardHighlight();
    updateAssignmentsUI();
    validateAssignments();
  });
  $("clear-assignments").addEventListener("click", () => {
    state.assignments = {};
    state.assignAction = null;
    updateAssignmentsUI();
    $("assignment-status").textContent = "Asignaciones limpiadas.";
  });
  $("mode-simulate").addEventListener("click", () => setMode("simulate"));
  $("mode-guitar").addEventListener("click", () => setMode("guitar"));
  bindJumpControls();
  bindSimulationControls();
}

function createGame() {
  if (typeof Phaser === "undefined") {
    $("mode-status").textContent = "No se pudo cargar Phaser. Revisa /vendor/phaser.min.js.";
    return;
  }

  class ArenaScene extends Phaser.Scene {
    constructor() {
      super("Arena");
    }

    create() {
      this.canDoubleJump = true;
      this.jumpVelocity = -760;
      this.doubleJumpVelocity = -620;
      this.moveSpeed = 330;
      this.dashSpeed = 760;
      this.dashTimer = 0;
      this.dashCooldown = 0;
      this.dashDirection = 1;
      this.lastDirection = 1;
      this.stepTimer = 0;
      this.stepDirection = 1;
      this.stepSpeed = 320;
      this.won = false;
      this.winText = null;

      this.add.rectangle(640, 360, 1280, 720, 0x0b1118).setDepth(0);
      this.add.circle(1110, 130, 64, 0xfde68a, 0.10).setDepth(0);
      this.add.circle(1110, 130, 46, 0xfde68a, 0.16).setDepth(0);

      for (let index = 0; index < 70; index += 1) {
        const x = Math.random() * 1280;
        const y = Math.random() * 420;
        const radius = 0.6 + Math.random() * 1.6;
        this.add.circle(x, y, radius, 0xffffff, 0.15 + Math.random() * 0.5).setDepth(0);
      }

      this.add.rectangle(0, 620, 1280, 220, 0x0f1b26).setDepth(0);
      this.add.rectangle(1350, 650, 520, 220, 0x0c141b).setDepth(0);

      const platforms = this.physics.add.staticGroup();
      const platformDefs = [
        { x: 640, y: 668, w: 1600, h: 120, color: 0x172534, edge: 0x2b4154 },
        { x: 300, y: 570, w: 220, h: 22, color: 0x152230, edge: 0x2b4154 },
        { x: 610, y: 480, w: 250, h: 22, color: 0x152230, edge: 0x2b4154 },
        { x: 930, y: 390, w: 220, h: 22, color: 0x152230, edge: 0x2b4154 },
        { x: 1120, y: 300, w: 210, h: 22, color: 0x152230, edge: 0x2b4154 },
        { x: 760, y: 330, w: 170, h: 22, color: 0x12202c, edge: 0x24384a },
      ];
      for (const def of platformDefs) {
        const rect = this.add
          .rectangle(def.x, def.y + def.h / 2, def.w, def.h, def.color)
          .setStrokeStyle(2, def.edge)
          .setDepth(1);
        platforms.add(rect);
      }

      this.player = this.add.rectangle(140, 610, 36, 50, 0xfbbf24).setStrokeStyle(2, 0x7c4a12).setDepth(10);
      this.physics.add.existing(this.player);
      this.player.body.setMaxVelocity(this.moveSpeed * 2, 1400);
      this.physics.add.collider(this.player, platforms);

      this.eyeLeft = this.add.circle(0, 0, 3.5, 0x111827).setDepth(11);
      this.eyeRight = this.add.circle(0, 0, 3.5, 0x111827).setDepth(11);

      this.add.rectangle(1120, 240, 8, 120, 0x94a3b8).setDepth(2);
      this.add.rectangle(1120, 232, 50, 28, 0xf43f5e).setDepth(2);
      this.add.text(1120, 190, "META", {
        fontFamily: "ui-monospace, monospace",
        fontSize: "16px",
        color: "#fda4af",
        fontStyle: "bold",
      }).setOrigin(0.5).setDepth(2);

      this.keys = this.input.keyboard.addKeys("R");
      this.input.keyboard.on("keydown-R", () => this.reset());

      this.events.once(Phaser.Scenes.Events.SHUTDOWN, () => {
        window.__game = null;
      });

      state.scene = this;
      window.__game = { scene: this, state };
      window.__gameReady = true;

      this.floatText(140, 555, "Listo", "#ffb454");
    }

    reset() {
      this.player.setPosition(140, 610);
      this.player.body.setVelocity(0, 0);
      this.canDoubleJump = true;
      this.dashTimer = 0;
      this.dashCooldown = 0;
      state.jumpActive = false;
      state.jumpHeld = false;
      state.jumpNoteId = null;
      if (state.jump.fallbackTimer) {
        window.clearTimeout(state.jump.fallbackTimer);
        state.jump.fallbackTimer = null;
      }
      this.won = false;
      if (this.winText) this.winText.setVisible(false);
      this.floatText(140, 555, "Listo", "#ffb454");
    }

    jump(noteEvent) {
      if (!this.player.body.touching.down) return;
      if (state.jump.fallbackTimer) {
        window.clearTimeout(state.jump.fallbackTimer);
        state.jump.fallbackTimer = null;
      }
      const cfg = state.jump;
      const gravity = this.physics.world.gravity.y;
      const velocityFor = (height) => -Math.sqrt(2 * gravity * Math.max(0, height));
      if (cfg.mode === "fixed") {
        this.player.body.setVelocityY(velocityFor(cfg.fixedHeight));
        state.jumpActive = false;
        state.jumpHeld = false;
        state.jumpNoteId = null;
        state.jumpStartY = this.player.y;
        state.jumpApexY = this.player.y;
      } else {
        this.player.body.setVelocityY(velocityFor(cfg.minHeight));
        state.jumpActive = true;
        state.jumpHeld = true;
        state.jumpNoteId = noteEvent?.note_id ?? null;
        state.jumpStartedAt = performance.now();
        state.jumpStartY = this.player.y;
        state.jumpApexY = this.player.y;
        const simDuration = Number($("sim-duration")?.value ?? 400);
        const fallbackDelay =
          state.mode === "simulate" ? simDuration + 1500 : 10000;
        state.jump.fallbackTimer = window.setTimeout(() => {
          state.jump.fallbackTimer = null;
          if (!state.jumpActive || state.jumpNoteId === null) return;
          const info = this.endJump({
            note_id: state.jumpNoteId,
            duration_ms: null,
          });
          if (info) {
            $("jump-readout").textContent =
              `Salto: finalizado por tiempo máximo (sin note_off) · ~${Math.round(info.heightPx)} px.`;
          }
        }, fallbackDelay);
      }
      this.canDoubleJump = true;
      this.burst(0x6ee7b7, 10);
      this.floatText(this.player.x, this.player.y - 50, "SALTAR", "#6ee7b7");
    }

    dash() {
      if (this.dashCooldown > 0 || this.dashTimer > 0) return;
      const direction = this.lastDirection || (this.player.x < 1120 ? 1 : -1);
      this.dashDirection = direction;
      this.dashTimer = 0.18;
      this.dashCooldown = 0.65;
      this.player.body.setVelocityX(direction * this.dashSpeed);
      if (this.player.body.touching.down) this.player.body.setVelocityY(0);
      this.burst(0x60a5fa, 14);
      this.cameras.main.shake(110, 0.004);
      this.floatText(this.player.x, this.player.y - 48, "DASH", "#93c5fd");
    }

    doubleJump() {
      if (this.player.body.touching.down || !this.canDoubleJump) return;
      state.jumpActive = false;
      state.jumpHeld = false;
      this.player.body.setVelocityY(this.doubleJumpVelocity);
      this.canDoubleJump = false;
      this.burst(0xf472b6, 16);
      this.floatText(this.player.x, this.player.y - 50, "DOBLE SALTO", "#f9a8d4");
    }

    triggerAction(actionId, data, noteEvent) {
      if (actionId === "jump") this.jump(noteEvent);
      else if (actionId === "dash") this.dash();
      else if (actionId === "double") this.doubleJump();
      else if (actionId === "left") this.moveLeft();
      else if (actionId === "right") this.moveRight();
    }

    endJump(noteEvent) {
      if (!state.jumpActive || state.jumpNoteId === null) return null;
      if (state.jump.fallbackTimer) {
        window.clearTimeout(state.jump.fallbackTimer);
        state.jump.fallbackTimer = null;
      }
      const holdMs = performance.now() - state.jumpStartedAt;
      const heightPx = Math.max(0, state.jumpStartY - state.jumpApexY);
      const info = {
        holdMs,
        heightPx,
        mode: state.jump.mode,
        noteId: state.jumpNoteId,
        durationMs: noteEvent?.duration_ms ?? null,
      };
      state.jumpActive = false;
      state.jumpHeld = false;
      state.jumpNoteId = null;
      if (this.player.body.velocity.y < 0) {
        this.player.body.setVelocityY(0);
      }
      return info;
    }

    moveLeft() {
      this.stepX(-1);
    }

    moveRight() {
      this.stepX(1);
    }

    stepX(direction) {
      this.stepDirection = direction;
      this.stepTimer = 0.09;
      this.lastDirection = direction;
      this.burst(direction > 0 ? 0x93c5fd : 0xfca5a5, 6);
      this.floatText(
        this.player.x,
        this.player.y - 45,
        direction > 0 ? "DERECHA" : "IZQUIERDA",
        direction > 0 ? "#93c5fd" : "#fca5a5"
      );
    }

    triggerCombo() {
      const direction = this.lastDirection || (this.player.x < 1120 ? 1 : -1);
      this.player.body.setVelocityY(-980);
      this.dashDirection = direction;
      this.dashTimer = 0.22;
      this.dashCooldown = Math.max(this.dashCooldown, 0.35);
      this.canDoubleJump = true;
      this.burst(0xfacc15, 34);
      this.cameras.main.shake(180, 0.006);
      this.cameras.main.flash(120, 255, 240, 180, false);
      this.floatText(this.player.x, this.player.y - 82, "¡IMPULSO!", "#fde68a");
    }

    burst(color, count = 12) {
      for (let index = 0; index < count; index += 1) {
        const x = this.player.x + (Math.random() - 0.5) * 24;
        const y = this.player.y + (Math.random() - 0.5) * 24;
        const circle = this.add.circle(x, y, 1.5 + Math.random() * 3, color).setDepth(90);
        const angle = Math.random() * Math.PI * 2;
        const speed = 60 + Math.random() * 220;
        this.tweens.add({
          targets: circle,
          x: x + Math.cos(angle) * speed,
          y: y + Math.sin(angle) * speed - 50,
          alpha: 0,
          duration: 450 + Math.random() * 350,
          onComplete: () => circle.destroy(),
        });
      }
    }

    floatText(x, y, text, color) {
      const label = this.add
        .text(x, y, text, {
          fontFamily: "ui-monospace, monospace",
          fontSize: "20px",
          color,
          fontStyle: "bold",
        })
        .setOrigin(0.5)
        .setDepth(200);
      this.tweens.add({
        targets: label,
        y: y - 58,
        alpha: 0,
        duration: 900,
        onComplete: () => label.destroy(),
      });
    }

    update(time, delta) {
      const dt = Math.min(delta / 1000, 0.05);
      this.dashCooldown = Math.max(0, this.dashCooldown - dt);

      if (this.dashTimer > 0) {
        this.dashTimer -= dt;
        this.player.body.setVelocityX(this.dashDirection * this.dashSpeed);
        if (this.dashTimer <= 0) {
          this.dashTimer = 0;
          this.player.body.setVelocityX(0);
        }
      } else if (this.stepTimer > 0) {
        this.stepTimer -= dt;
        this.player.body.setVelocityX(this.stepDirection * this.stepSpeed);
        if (this.stepTimer <= 0) {
          this.stepTimer = 0;
          this.player.body.setVelocityX(0);
        }
      }

      if (state.jumpActive && state.jumpHeld) {
        const elapsed = (performance.now() - state.jumpStartedAt) / 1000;
        const progress = Math.min(1, elapsed / Math.max(0.01, state.jump.fullHold));
        const gravity = this.physics.world.gravity.y;
        const targetHeight =
          state.jump.minHeight +
          (state.jump.maxHeight - state.jump.minHeight) * progress;
        const currentHeight = Math.max(0, state.jumpStartY - this.player.y);
        const vy = this.player.body.velocity.y;
        if (currentHeight < targetHeight) {
          const remaining = targetHeight - currentHeight;
          const targetVy = -Math.sqrt(2 * gravity * Math.max(0, remaining));
          this.player.body.setVelocityY(targetVy);
        } else if (vy < 0) {
          this.player.body.setVelocityY(0);
        }
        state.jumpApexY = Math.min(state.jumpApexY, this.player.y);
      }

      if (this.player.body.touching.down) this.canDoubleJump = true;

      const halfW = this.player.displayWidth / 2;
      const halfH = this.player.displayHeight / 2;
      if (this.player.x <= halfW) {
        this.player.x = halfW + 0.5;
        if (this.player.body.velocity.x < 0) {
          this.player.body.setVelocityX(-this.player.body.velocity.x * 0.72);
        }
      } else if (this.player.x >= this.game.config.width - halfW) {
        this.player.x = this.game.config.width - halfW - 0.5;
        if (this.player.body.velocity.x > 0) {
          this.player.body.setVelocityX(-this.player.body.velocity.x * 0.72);
        }
      }
      if (this.player.y <= halfH) {
        this.player.y = halfH + 0.5;
        if (this.player.body.velocity.y < 0) {
          this.player.body.setVelocityY(-this.player.body.velocity.y * 0.65);
        }
      } else if (this.player.y >= this.game.config.height - halfH) {
        this.player.y = this.game.config.height - halfH - 0.5;
        if (this.player.body.velocity.y > 0) {
          this.player.body.setVelocityY(-this.player.body.velocity.y * 0.65);
        }
      }

      if (!this.won && this.player.x > 1040 && this.player.y < 350) {
        this.won = true;
        this.winText = this.add
          .text(640, 130, "¡META!  Presiona R para reiniciar", {
            fontFamily: "ui-monospace, monospace",
            fontSize: "28px",
            color: "#fde68a",
            fontStyle: "bold",
          })
          .setOrigin(0.5)
          .setDepth(300);
        this.cameras.main.flash(220, 255, 240, 180, false);
      }

      const directionSign = this.lastDirection || 1;
      this.eyeLeft.setPosition(this.player.x - 8 * directionSign, this.player.y - 8);
      this.eyeRight.setPosition(this.player.x + 8 * directionSign, this.player.y - 8);
    }
  }

  const game = new Phaser.Game({
    type: Phaser.AUTO,
    parent: "game-root",
    width: 1280,
    height: 720,
    backgroundColor: "#080c11",
    physics: { default: "arcade", arcade: { gravity: { y: 1900 }, debug: false } },
    scale: { mode: Phaser.Scale.FIT, autoCenter: Phaser.Scale.CENTER_BOTH },
    scene: [ArenaScene],
  });

  state.scene = game.scene.getScene("Arena");
}

async function init() {
  buildRootSelect();
  buildKeyboard();
  buildCommandList();
  bindUI();
  createGame();

  try {
    await loadScales();
  } catch (err) {
    $("mode-status").textContent = `No se pudo cargar las escalas: ${err.message}`;
  }
  updateKeyboardHighlight();
  updateModeUI();
  connectStream();

  const health = await refreshHealth();
  if (health && health.source === "simulate" && !health.running) {
    try {
      await ensureRunning();
    } catch (err) {
      setConnection(`Error: ${err.message}`, false, true);
    }
  }
}

window.addEventListener("DOMContentLoaded", init);