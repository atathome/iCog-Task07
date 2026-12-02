/*
 * Canvas + controls only. This file never implements world rules.
 * It selects/edits a state, POSTs it to Python, and renders the state
 * snapshots and trace that Python sends back.
 */
const canvas = document.getElementById("map");
const ctx = canvas.getContext("2d");
const W = canvas.width;
const H = canvas.height;

const ui = {
  scenario: document.getElementById("scenarioSelect"),
  mission: document.getElementById("missionSelect"),
  greedy: document.getElementById("greedyToggle"),
  location: document.getElementById("locationInput"),
  raft: document.getElementById("raftInput"),
  wood: document.getElementById("woodInput"),
  rope: document.getElementById("ropeInput"),
  storeWood: document.getElementById("storeWoodInput"),
  storeRope: document.getElementById("storeRopeInput"),
  bridge: document.getElementById("bridgeInput"),
  supplies: document.getElementById("suppliesInput"),
  replan: document.getElementById("replanBtn"),
  status: document.getElementById("status"),
  plan: document.getElementById("planList"),
  trace: document.getElementById("trace"),
  reset: document.getElementById("resetBtn"),
  prev: document.getElementById("prevBtn"),
  next: document.getElementById("nextBtn"),
  play: document.getElementById("playBtn"),
  step: document.getElementById("stepLabel"),
  action: document.getElementById("actionLabel"),
};

const BRIDGE_RECT = { x: 512, y: 330, w: 220, h: 92 };
const SUPPLIES_RECT = { x: 750, y: 292, w: 88, h: 70 };

const RAFT_ZONES = {
  riverbank: { x: 528, y: 438, w: 100, h: 66 },
  island: { x: 624, y: 438, w: 100, h: 66 },
};

let state = null;
let scenarios = [];
let missions = [];
let planData = null;
let snapshots = [];
let stepIndex = 0;
let playTimer = null;
let requestSeq = 0;

/* ------------------------------------------------------------------ boot */

async function boot() {
  try {
    const response = await fetch("/api/scenarios");
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "could not load scenarios");
    scenarios = data.scenarios || [];
    missions = data.missions || [];

    ui.mission.innerHTML = missions
      .map((m) => `<option value="${escapeHtml(m.id)}">${escapeHtml(m.id)}</option>`)
      .join("");

    ui.scenario.innerHTML = scenarios
      .map((s) => `<option value="${escapeHtml(s.file)}">${escapeHtml(s.name)} ${s.expected_solvable ? "· solvable" : "· impossible"}</option>`)
      .join("");

    if (scenarios.length > 0) {
      loadScenario(scenarios[0]);
    } else {
      setStatus("No scenarios found in scenarios/.", "bad");
    }
  } catch (error) {
    setStatus(`Could not reach the Python server. Start it with: python3 -m htn_starter.web — ${error.message}`, "bad");
  }
}

function loadScenario(scenario) {
  stopPlayback();
  state = clone(scenario.state);
  ui.scenario.value = scenario.file;
  syncInputs();
  draw(state);
  replan();
}

/* --------------------------------------------------------------- state UI */

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function clampCount(value) {
  const number = Number.parseInt(value, 10);
  return Number.isFinite(number) && number >= 0 ? number : 0;
}

function syncInputs() {
  if (!state) return;
  ui.location.value = state.location;
  ui.raft.value = state.raft_location || "";
  ui.wood.value = state.wood;
  ui.rope.value = state.rope;
  ui.storeWood.value = state.store_wood;
  ui.storeRope.value = state.store_rope;
  ui.bridge.checked = Boolean(state.bridge_usable);
  ui.supplies.checked = Boolean(state.supplies_collected);
}

function readInputs() {
  state = {
    location: ui.location.value,
    wood: clampCount(ui.wood.value),
    rope: clampCount(ui.rope.value),
    store_wood: clampCount(ui.storeWood.value),
    store_rope: clampCount(ui.storeRope.value),
    bridge_usable: ui.bridge.checked,
    raft_location: ui.raft.value || null,
    supplies_collected: ui.supplies.checked,
  };
  syncInputs();
}

function edited() {
  stopPlayback();
  readInputs();
  draw(state);
  replan();
}

/* ---------------------------------------------------------------- planning */

async function replan() {
  if (!state) return;
  stopPlayback();
  const seq = ++requestSeq;
  setStatus("Asking Python for a plan…", "pending");
  try {
    const response = await fetch("/api/plan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        state,
        mission: ui.mission.value,
        greedy: ui.greedy.checked,
      }),
    });
    const data = await response.json();
    if (seq !== requestSeq) return;
    if (!response.ok) {
      planData = null;
      snapshots = [];
      stepIndex = 0;
      setStatus(`Python rejected the state: ${data.error || response.statusText}`, "bad");
      renderPlan();
      draw(state);
      updatePlayback();
      return;
    }
    planData = data;
    snapshots = [data.initial_state, ...data.steps.map((step) => step.after)];
    stepIndex = 0;
    renderResult();
    draw(snapshots[0]);
    updatePlayback();
  } catch (error) {
    if (seq !== requestSeq) return;
    setStatus(`Planning request failed: ${error.message}`, "bad");
  }
}

function renderResult() {
  renderPlan();
  ui.trace.textContent = planData.trace || "(no trace)";
  const root = ui.scenario.selectedOptions[0];
  const expectation = root ? root.textContent : "";

  if (planData.valid) {
    const count = planData.plan.length;
    setStatus(`Solved with ${count} action${count === 1 ? "" : "s"}${planData.greedy ? " (greedy)" : " (HTN with backtracking)"} — goal satisfied. ${expectation}`, "ok");
  } else if (!planData.solved) {
    setStatus(`Planner returned None: no valid decomposition. ${planData.error || ""} ${expectation}`, "bad");
  } else {
    setStatus(`Python rejected the plan: ${planData.error || "unknown validation error"}`, "bad");
  }
}

function renderPlan() {
  ui.plan.innerHTML = "";
  if (!planData || planData.plan === null) {
    const item = document.createElement("li");
    item.className = "empty";
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "No primitive plan was produced.";
    item.appendChild(button);
    ui.plan.appendChild(item);
    return;
  }
  if (planData.plan.length === 0) {
    const item = document.createElement("li");
    item.className = "empty";
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "Empty plan: the goal is already satisfied.";
    item.appendChild(button);
    ui.plan.appendChild(item);
    return;
  }
  planData.plan.forEach((action, index) => {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = `${index + 1}. ${action}`;
    button.title = "Jump to this step";
    button.addEventListener("click", () => {
      stopPlayback();
      stepIndex = index + 1;
      drawCurrent();
      updatePlayback();
    });
    item.appendChild(button);
    ui.plan.appendChild(item);
  });
}

function setStatus(text, kind) {
  ui.status.textContent = text;
  ui.status.className = `status ${kind || ""}`.trim();
}

/* --------------------------------------------------------------- playback */

function updatePlayback() {
  const total = Math.max(0, snapshots.length - 1);
  ui.step.textContent = `Step ${stepIndex} / ${total}`;
  ui.prev.disabled = stepIndex <= 0;
  ui.next.disabled = stepIndex >= total;
  ui.reset.disabled = stepIndex <= 0;
  ui.play.disabled = total <= 0;
  ui.play.textContent = playTimer ? "⏸ Pause" : "▶ Play plan";

  if (stepIndex > 0 && planData && planData.steps[stepIndex - 1]) {
    ui.action.textContent = planData.steps[stepIndex - 1].action;
  } else {
    ui.action.textContent = planData && planData.valid ? "initial state" : "";
  }
}

function drawCurrent() {
  const snapshot = snapshots[stepIndex] || state;
  if (snapshot) draw(snapshot);
}

function stopPlayback() {
  if (playTimer) {
    clearInterval(playTimer);
    playTimer = null;
  }
  updatePlayback();
}

function togglePlay() {
  if (playTimer) {
    stopPlayback();
    return;
  }
  if (snapshots.length <= 1) return;
  if (stepIndex >= snapshots.length - 1) stepIndex = 0;
  drawCurrent();
  playTimer = setInterval(() => {
    if (stepIndex < snapshots.length - 1) {
      stepIndex += 1;
      drawCurrent();
      updatePlayback();
    } else {
      stopPlayback();
    }
  }, 800);
  updatePlayback();
}

/* -------------------------------------------------------------- map paint */

function draw(s) {
  ctx.clearRect(0, 0, W, H);

  const sky = ctx.createLinearGradient(0, 0, 0, H);
  sky.addColorStop(0, "#dff3ff");
  sky.addColorStop(1, "#c6e9f7");
  ctx.fillStyle = sky;
  ctx.fillRect(0, 0, W, H);

  // River
  const water = ctx.createLinearGradient(520, 0, 720, 0);
  water.addColorStop(0, "#58b8dd");
  water.addColorStop(0.5, "#369bc8");
  water.addColorStop(1, "#58b8dd");
  ctx.fillStyle = water;
  roundRect(518, 54, 204, 470, 72);
  ctx.fill();

  ctx.strokeStyle = "rgba(255,255,255,0.55)";
  ctx.lineWidth = 2;
  for (let y = 110; y < 500; y += 48) {
    ctx.beginPath();
    ctx.moveTo(545, y);
    ctx.bezierCurveTo(580, y - 10, 610, y + 12, 650, y);
    ctx.bezierCurveTo(675, y - 8, 690, y + 6, 705, y);
    ctx.stroke();
  }

  // Land masses
  land(32, 292, 210, 218, 28);
  land(300, 300, 236, 202, 28);
  land(700, 274, 226, 232, 34);

  // Camp-to-riverbank path
  ctx.fillStyle = "#d9c28e";
  roundRect(214, 364, 120, 54, 18);
  ctx.fill();
  ctx.strokeStyle = "rgba(126, 96, 47, 0.25)";
  ctx.lineWidth = 2;
  ctx.setLineDash([8, 8]);
  ctx.beginPath();
  ctx.moveTo(222, 391);
  ctx.lineTo(326, 391);
  ctx.stroke();
  ctx.setLineDash([]);

  drawCampStore(s);
  drawBridge(s);
  drawRaft(s);
  drawSupplies(s);
  drawCharacter(s);

  // Location labels
  label("CAMP", 136, 502, 16, "#2d5a37", "center");
  label("RIVERBANK", 418, 502, 16, "#2d5a37", "center");
  label("ISLAND", 812, 502, 16, "#2d5a37", "center");
  label("RIVER", 620, 88, 14, "rgba(255,255,255,0.85)", "center");

  drawHud(s);
}

function roundRect(x, y, width, height, radius) {
  const r = Math.min(radius, width / 2, height / 2);
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + width, y, x + width, y + height, r);
  ctx.arcTo(x + width, y + height, x, y + height, r);
  ctx.arcTo(x, y + height, x, y, r);
  ctx.arcTo(x, y, x + width, y, r);
  ctx.closePath();
}

function land(x, y, width, height, radius) {
  ctx.save();
  ctx.shadowColor = "rgba(31, 88, 52, 0.18)";
  ctx.shadowBlur = 18;
  ctx.shadowOffsetY = 8;
  ctx.fillStyle = "#a9d37c";
  roundRect(x, y, width, height, radius);
  ctx.fill();
  ctx.restore();

  ctx.strokeStyle = "rgba(44, 113, 62, 0.28)";
  ctx.lineWidth = 2;
  roundRect(x, y, width, height, radius);
  ctx.stroke();
}

function label(text, x, y, size, color, align) {
  ctx.save();
  ctx.font = `700 ${size}px "Avenir Next", "Segoe UI", system-ui, sans-serif`;
  ctx.textAlign = align || "left";
  ctx.textBaseline = "middle";
  ctx.fillStyle = color;
  ctx.fillText(text, x, y);
  ctx.restore();
}

function drawHud(s) {
  ctx.save();
  ctx.fillStyle = "rgba(12, 39, 54, 0.80)";
  roundRect(22, 20, 300, 92, 16);
  ctx.fill();

  ctx.fillStyle = "#f3fbff";
  ctx.font = '700 15px "Avenir Next", "Segoe UI", system-ui, sans-serif';
  ctx.textAlign = "left";
  ctx.textBaseline = "alphabetic";
  ctx.fillText(`Inventory: ${s.wood} wood · ${s.rope} rope`, 40, 48);
  ctx.fillText(`Camp store: ${s.store_wood} wood · ${s.store_rope} rope`, 40, 72);
  ctx.fillStyle = s.bridge_usable ? "#a6f0c8" : "#ffd3a1";
  ctx.fillText(`Bridge: ${s.bridge_usable ? "repaired / usable" : "broken"}`, 40, 96);
  ctx.restore();
}

function drawCampStore(s) {
  ctx.save();
  ctx.fillStyle = "#8f6a3f";
  roundRect(68, 410, 112, 68, 10);
  ctx.fill();
  ctx.fillStyle = "#b08a58";
  roundRect(76, 418, 96, 30, 7);
  ctx.fill();

  ctx.fillStyle = "#f8e9c9";
  ctx.font = '700 11px "Avenir Next", "Segoe UI", system-ui, sans-serif';
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("CAMP STORE", 124, 433);
  ctx.font = '600 11px "Avenir Next", "Segoe UI", system-ui, sans-serif';
  ctx.fillText(`${s.store_wood}w · ${s.store_rope}r`, 124, 462);
  ctx.restore();
}

function drawBridge(s) {
  ctx.save();
  const x = 536;
  const y = 350;
  const width = 172;
  const height = 52;

  // Supports
  ctx.strokeStyle = "#78532e";
  ctx.lineWidth = 8;
  ctx.beginPath();
  ctx.moveTo(x + 8, y + height + 6);
  ctx.lineTo(x + 8, y + height + 34);
  ctx.moveTo(x + width - 8, y + height + 6);
  ctx.lineTo(x + width - 8, y + height + 34);
  ctx.stroke();

  if (s.bridge_usable) {
    ctx.fillStyle = "#b07b42";
    roundRect(x, y, width, height, 8);
    ctx.fill();
    ctx.strokeStyle = "#7c5127";
    ctx.lineWidth = 2;
    for (let i = 1; i < 10; i += 1) {
      const px = x + (width / 10) * i;
      ctx.beginPath();
      ctx.moveTo(px, y + 2);
      ctx.lineTo(px, y + height - 2);
      ctx.stroke();
    }
    ctx.strokeStyle = "#68411d";
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(x, y + 6);
    ctx.lineTo(x + width, y + 6);
    ctx.moveTo(x, y + height - 6);
    ctx.lineTo(x + width, y + height - 6);
    ctx.stroke();
  } else {
    // Broken bridge: two stubs with a gap in the middle.
    ctx.fillStyle = "#9b7345";
    roundRect(x, y, 54, height, 7);
    ctx.fill();
    roundRect(x + width - 54, y, 54, height, 7);
    ctx.fill();
    ctx.strokeStyle = "#7c5127";
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(x + 18, y + 4);
    ctx.lineTo(x + 18, y + height - 4);
    ctx.moveTo(x + 36, y + 4);
    ctx.lineTo(x + 36, y + height - 4);
    ctx.moveTo(x + width - 36, y + 4);
    ctx.lineTo(x + width - 36, y + height - 4);
    ctx.moveTo(x + width - 18, y + 4);
    ctx.lineTo(x + width - 18, y + height - 4);
    ctx.stroke();

    ctx.strokeStyle = "#b23a48";
    ctx.lineWidth = 3;
    ctx.setLineDash([7, 6]);
    ctx.beginPath();
    ctx.moveTo(x + 54, y + height / 2);
    ctx.lineTo(x + width - 54, y + height / 2);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  ctx.fillStyle = s.bridge_usable ? "#1c6d48" : "#9c2f3c";
  ctx.font = '700 12px "Avenir Next", "Segoe UI", system-ui, sans-serif';
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(s.bridge_usable ? "REPAIRED" : "BROKEN", x + width / 2, y + height + 24);
  ctx.restore();
}

function drawRaft(s) {
  if (!s.raft_location) return;
  const onLeft = s.raft_location === "riverbank";
  const x = onLeft ? 542 : 638;
  const y = 454;
  ctx.save();
  ctx.shadowColor = "rgba(0, 0, 0, 0.20)";
  ctx.shadowBlur = 9;
  ctx.shadowOffsetY = 4;
  ctx.fillStyle = "#8a5a2e";
  for (let i = 0; i < 4; i += 1) {
    roundRect(x, y + i * 9, 78, 7, 4);
    ctx.fill();
  }
  ctx.restore();

  ctx.strokeStyle = "#5d3a1c";
  ctx.lineWidth = 2;
  for (let i = 0; i < 4; i += 1) {
    ctx.beginPath();
    ctx.moveTo(x + 6, y + i * 9 + 3);
    ctx.lineTo(x + 72, y + i * 9 + 3);
    ctx.stroke();
  }

  label("raft", x + 39, y + 48, 12, "#374f5b", "center");
}

function drawSupplies(s) {
  ctx.save();
  const x = 765;
  const y = 302;
  ctx.fillStyle = s.supplies_collected ? "rgba(173, 133, 64, 0.45)" : "#c98e32";
  roundRect(x, y, 70, 50, 7);
  ctx.fill();
  ctx.strokeStyle = s.supplies_collected ? "rgba(112, 82, 35, 0.45)" : "#7e571e";
  ctx.lineWidth = 2;
  roundRect(x, y, 70, 50, 7);
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(x, y + 14);
  ctx.lineTo(x + 70, y + 14);
  ctx.moveTo(x + 35, y);
  ctx.lineTo(x + 35, y + 50);
  ctx.stroke();

  ctx.fillStyle = s.supplies_collected ? "rgba(255,255,255,0.65)" : "#fff5d8";
  ctx.font = '700 10px "Avenir Next", "Segoe UI", system-ui, sans-serif';
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(s.supplies_collected ? "COLLECTED" : "SUPPLIES", x + 35, y + 34);
  ctx.restore();
}

function drawCharacter(s) {
  const spots = {
    camp: { x: 174, y: 348 },
    riverbank: { x: 410, y: 348 },
    island: { x: 862, y: 388 },
  };
  const spot = spots[s.location] || spots.camp;
  const x = spot.x;
  const y = spot.y;

  ctx.save();
  ctx.fillStyle = "rgba(16, 51, 35, 0.22)";
  ctx.beginPath();
  ctx.ellipse(x, y + 28, 18, 6, 0, 0, Math.PI * 2);
  ctx.fill();

  // Body
  ctx.fillStyle = "#1d7aa8";
  roundRect(x - 12, y - 2, 24, 26, 9);
  ctx.fill();

  // Head
  ctx.fillStyle = "#f1c27d";
  ctx.beginPath();
  ctx.arc(x, y - 14, 11, 0, Math.PI * 2);
  ctx.fill();

  // Backpack
  ctx.fillStyle = "#84552c";
  roundRect(x + 10, y + 1, 9, 17, 4);
  ctx.fill();

  // Label
  ctx.fillStyle = "#173747";
  ctx.font = '700 11px "Avenir Next", "Segoe UI", system-ui, sans-serif';
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText("you", x, y + 40);
  ctx.restore();
}

/* -------------------------------------------------------------- interactions */

function pointInRect(x, y, rect) {
  return x >= rect.x && x <= rect.x + rect.w && y >= rect.y && y <= rect.y + rect.h;
}

function canvasPoint(event) {
  const rect = canvas.getBoundingClientRect();
  return {
    x: (event.clientX - rect.left) * (canvas.width / rect.width),
    y: (event.clientY - rect.top) * (canvas.height / rect.height),
  };
}

canvas.addEventListener("click", (event) => {
  if (!state) return;
  const point = canvasPoint(event);

  if (pointInRect(point.x, point.y, BRIDGE_RECT)) {
    state.bridge_usable = !state.bridge_usable;
    syncInputs();
    edited();
    return;
  }

  if (pointInRect(point.x, point.y, SUPPLIES_RECT)) {
    state.supplies_collected = !state.supplies_collected;
    syncInputs();
    edited();
    return;
  }

  const raftZone = RAFT_ZONES[state.raft_location];
  if (raftZone && pointInRect(point.x, point.y, raftZone)) {
    const order = ["riverbank", "island", null];
    const nextIndex = (order.indexOf(state.raft_location) + 1) % order.length;
    state.raft_location = order[nextIndex];
    syncInputs();
    edited();
  }
});

/* ----------------------------------------------------------------- controls */

ui.scenario.addEventListener("change", () => {
  const chosen = scenarios.find((scenario) => scenario.file === ui.scenario.value);
  if (chosen) loadScenario(chosen);
});

ui.mission.addEventListener("change", replan);
ui.greedy.addEventListener("change", replan);
ui.replan.addEventListener("click", edited);

[ui.location, ui.raft, ui.wood, ui.rope, ui.storeWood, ui.storeRope,
 ui.bridge, ui.supplies].forEach((element) => {
  element.addEventListener("change", edited);
});

ui.reset.addEventListener("click", () => {
  stopPlayback();
  stepIndex = 0;
  drawCurrent();
  updatePlayback();
});

ui.prev.addEventListener("click", () => {
  stopPlayback();
  if (stepIndex > 0) stepIndex -= 1;
  drawCurrent();
  updatePlayback();
});

ui.next.addEventListener("click", () => {
  stopPlayback();
  if (stepIndex < snapshots.length - 1) stepIndex += 1;
  drawCurrent();
  updatePlayback();
});

ui.play.addEventListener("click", togglePlay);

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

boot();
