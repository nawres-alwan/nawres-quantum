/* Nawres Quantum: drag-and-drop circuit editor (no external libraries). */
"use strict";

const CW = 58, RH = 58, LABEL_W = 90, TOP = 22, MAX_Q = 10;
const $ = (id) => document.getElementById(id);
const GROUP_CLASS = { "Single-qubit": "g-single", "Rotations": "g-rot", "Multi-qubit": "g-multi", "Measure": "g-meas", "Controls": "g-ctrl" };
const LABEL_RE = /^[A-Za-z][A-Za-z0-9_]{0,15}$/;

let CAT = null;                 // gate catalogue from the server
let state = emptyCircuit(3);
let undoStack = [], redoStack = [];
let selected = null;            // {r, c}
let lastResult = null, lastImage = null, lastText = "", stale = false;
let activeTab = "circuit";

function emptyCircuit(n) {
  return { name: "Untitled circuit", num_qubits: n, labels: [...Array(n).keys()].map((i) => `q${i}`), columns: [], meta: {} };
}
const clone = (x) => JSON.parse(JSON.stringify(x));
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

/* ------------------------------------------------------------------ API */
async function api(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  let r;
  try { r = await fetch(path, opt); }
  catch (_) { throw new Error("Cannot reach the Nawres Quantum server (check the connection). Your circuit is saved in this browser."); }
  let data = null;
  try { data = await r.json(); } catch (_) { /* empty */ }
  if (!r.ok) {
    let msg = data && data.detail ? data.detail : r.statusText;
    if (Array.isArray(msg)) msg = msg.map((d) => d.msg).join("; ");
    throw new Error(msg);
  }
  return data;
}

function toast(msg, isError = false) {
  const t = $("toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " error" : "");
  t.hidden = false;
  clearTimeout(toast._t);
  toast._t = setTimeout(() => (t.hidden = true), isError ? 6000 : 2600);
}

/* ------------------------------------------------------------ history */
function commit(mutator) {
  undoStack.push(JSON.stringify(state));
  if (undoStack.length > 200) undoStack.shift();
  redoStack = [];
  mutator();
  afterChange();
}
function undo() {
  if (!undoStack.length) return;
  redoStack.push(JSON.stringify(state));
  state = JSON.parse(undoStack.pop());
  selected = null; afterChange();
}
function redo() {
  if (!redoStack.length) return;
  undoStack.push(JSON.stringify(state));
  state = JSON.parse(redoStack.pop());
  selected = null; afterChange();
}
function afterChange() {
  normaliseLocal();
  render();
  setStale(lastResult !== null || lastImage !== null);
  saveSession();
}
/* ------------------------------------------------- autosave (browser) */
const LS = {
  get(key, fallback = null) { try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); } catch (_) { return fallback; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch (_) { return false; } },
};
const SETTINGS = ["shots", "seed", "p1", "p2", "pr", "qirThreshold"];
let saveTimer = null;

function saveSession() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    const settings = {};
    SETTINGS.forEach((id) => { settings[id] = $(id).value; });
    settings.autoMeasure = $("autoMeasure").checked;
    const ok = LS.set("nq.circuit", state) && LS.set("nq.session", {
      settings, tab: activeTab,
      qir: { model: QIR.model, side: QIR.side, pixels: QIR.pixels, bits: $("qirBits").value },
      undo: undoStack.slice(-40), redo: redoStack.slice(-40), stale,
    });
    if (lastResult) {
      // results are optional: drop the PNG first if the browser storage is full
      if (!LS.set("nq.result", lastResult)) LS.set("nq.result", Object.assign({}, lastResult, { image: null }));
    } else localStorage.removeItem("nq.result");
    $("sbSaved").textContent = ok ? `Saved ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}` : "Not saved (browser storage blocked)";
  }, 250);
}

function restoreSession() {
  const saved = LS.get("nq.circuit");
  if (saved && saved.num_qubits && Array.isArray(saved.columns)) state = Object.assign(emptyCircuit(saved.num_qubits), saved);
  const sess = LS.get("nq.session", {});
  if (sess.settings) {
    SETTINGS.forEach((id) => { if (sess.settings[id] !== undefined) $(id).value = sess.settings[id]; });
    $("autoMeasure").checked = sess.settings.autoMeasure !== false;
    $("noiseBadge").hidden = !(+$("p1").value || +$("p2").value || +$("pr").value);
  }
  if (sess.qir && QIR.info[sess.qir.model]) {
    QIR.model = sess.qir.model; QIR.side = sess.qir.side || 2;
    if (Array.isArray(sess.qir.pixels)) QIR.pixels = sess.qir.pixels;
    if (sess.qir.bits) $("qirBits").innerHTML = `<option selected>${+sess.qir.bits}</option>`;
  }
  undoStack = Array.isArray(sess.undo) ? sess.undo : [];
  redoStack = Array.isArray(sess.redo) ? sess.redo : [];
  const res = LS.get("nq.result");
  return { res, tab: sess.tab, stale: !!sess.stale };
}

function setStale(v) { stale = v; $("staleNote").hidden = !v; }

function normaliseLocal() {
  const n = state.num_qubits;
  state.columns = state.columns.map((col) => {
    const c = col.slice(0, n);
    while (c.length < n) c.push(null);
    return c;
  });
  while (state.columns.length && state.columns[state.columns.length - 1].every((x) => !x)) state.columns.pop();
  state.labels = (state.labels || []).slice(0, n);
  for (let i = state.labels.length; i < n; i++) {
    let name = `q${i}`, j = i;
    while (state.labels.includes(name)) name = `q${++j}`;
    state.labels.push(name);
  }
  $("qCount").textContent = n;
  $("circuitName").value = state.name;
  $("btnUndo").disabled = !undoStack.length;
  $("btnRedo").disabled = !redoStack.length;
}

/* ------------------------------------------------------------ palette */
function buildPalette() {
  const groups = {};
  const add = (key, spec, composite) => {
    (groups[spec.group] = groups[spec.group] || []).push({ key, spec, composite });
  };
  for (const [k, spec] of Object.entries(CAT.gates)) add(k, spec, false);
  for (const [k, spec] of Object.entries(CAT.composites)) add(k, spec, true);
  const order = ["Single-qubit", "Rotations", "Controls", "Multi-qubit", "Measure"];
  let html = "";
  for (const g of order) {
    if (!groups[g]) continue;
    html += `<div class="grp">${g}</div><div class="tiles">`;
    for (const { key, spec, composite } of groups[g]) {
      if (key === "swap") continue;              // SWAP tile drops a pair
      let face = esc(spec.label);
      if (key === "ctrl") face = `<span style="font-size:22px">●</span>`;
      if (key === "actrl") face = `<span style="font-size:22px">○</span>`;
      if (key === "measure") face = meterSvg();
      html += `<div class="tile ${GROUP_CLASS[g]}${composite ? " wide" : ""}" draggable="true" data-g="${key}" data-composite="${composite ? 1 : 0}" data-tip="${esc(spec.doc || "")}">${face}</div>`;
    }
    html += "</div>";
  }
  $("paletteGroups").innerHTML = html;
  $("paletteGroups").querySelectorAll(".tile").forEach((t) => {
    t.addEventListener("dragstart", (e) => {
      e.dataTransfer.setData("text/plain", JSON.stringify({ from: "palette", g: t.dataset.g, composite: t.dataset.composite === "1" }));
      e.dataTransfer.effectAllowed = "copy";
    });
    t.addEventListener("dblclick", () => quickAdd(t.dataset.g, t.dataset.composite === "1"));
  });
}

function meterSvg(color = "#fff") {
  return `<svg viewBox="0 0 30 22" width="28" height="20"><path d="M3 19 A12 12 0 0 1 27 19" fill="none" stroke="${color}" stroke-width="2.2"/><line x1="15" y1="19" x2="23" y2="6" stroke="${color}" stroke-width="2.2"/></svg>`;
}

/* ------------------------------------------------------- placing gates */
function defaultCell(g) {
  const spec = CAT.gates[g];
  const cell = { g };
  if (spec.nparams) cell.p = [...spec.defaults];
  return cell;
}

function cellsFor(data) {
  if (data.composite) return CAT.composites[data.g].cells.map(([dr, cell]) => [dr, clone(cell)]);
  if (data.g === "barrier") return [...Array(state.num_qubits).keys()].map((q) => [q, { g: "barrier" }]);
  return [[0, defaultCell(data.g)]];
}

function columnFree(c, rows) {
  const col = state.columns[c];
  return !col || rows.every((r) => !col[r]);
}

function ensureColumn(c) {
  while (state.columns.length <= c) state.columns.push(Array(state.num_qubits).fill(null));
}

/** Put cells [[rowOffset, cell], ...] at (r, c); insert a new column if the spot is taken. */
function placeCells(cells, r, c, isBarrier = false) {
  const n = state.num_qubits;
  const span = Math.max(...cells.map(([dr]) => dr));
  if (span + 1 > n) { toast(`This gate needs ${span + 1} qubits. Add qubits first.`, true); return false; }
  const base = isBarrier ? 0 : Math.min(r, n - 1 - span);
  const rows = cells.map(([dr]) => base + dr);
  if (!columnFree(c, rows)) {
    ensureColumn(c - 1);
    state.columns.splice(c, 0, Array(n).fill(null));
  }
  ensureColumn(c);
  cells.forEach(([dr, cell]) => { state.columns[c][base + dr] = cell; });
  selected = { r: base + cells[cells.length - 1][0], c };
  return true;
}

function quickAdd(g, composite) {
  // double-click a palette tile: append at the end on the selected (or first) qubit
  const r = selected ? selected.r : 0;
  commit(() => placeCells(cellsFor({ g, composite }), r, state.columns.length, g === "barrier"));
}

function handleDrop(data, pos) {
  if (data.from === "palette") {
    commit(() => placeCells(cellsFor(data), pos.r, pos.c, data.g === "barrier"));
  } else if (data.from === "cell") {
    if (data.r === pos.r && data.c === pos.c) return;
    const cell = state.columns[data.c] && state.columns[data.c][data.r];
    if (!cell) return;
    commit(() => {
      state.columns[data.c][data.r] = null;
      placeCells([[0, cell]], pos.r, pos.c);
    });
  }
}

function deleteCell(r, c) {
  if (!state.columns[c] || !state.columns[c][r]) return;
  commit(() => { state.columns[c][r] = null; selected = null; });
}

/* ------------------------------------------------------------- render */
function fmtParam(p) {
  let s = String(p).replace(/\bpi\b/g, "π").replace(/\s+/g, "");
  return s.length > 7 ? s.slice(0, 6) + "…" : s;
}

function render() {
  const n = state.num_qubits;
  const ncols = Math.max(state.columns.length + 4, 14);
  const W = LABEL_W + ncols * CW + 16, H = TOP + n * RH + 4;
  const el = $("circuit");
  el.style.width = W + "px";
  el.style.height = H + "px";
  let html = "";

  for (let c = 0; c < ncols; c++) html += `<div class="colnum" style="left:${LABEL_W + c * CW}px">${c + 1}</div>`;

  // first measurement column for classical wires
  const firstMeas = Array(n).fill(-1);
  state.columns.forEach((col, c) => col.forEach((cell, r) => { if (cell && cell.g === "measure" && firstMeas[r] < 0) firstMeas[r] = c; }));

  for (let r = 0; r < n; r++) {
    const y = TOP + r * RH + RH / 2;
    const wireEnd = firstMeas[r] >= 0 ? LABEL_W + firstMeas[r] * CW + CW / 2 : W - 10;
    html += `<div class="qlabel" style="top:${TOP + r * RH}px;height:${RH}px"><span contenteditable="true" spellcheck="false" data-r="${r}">${esc(state.labels[r])}</span><span class="ket">|0⟩</span></div>`;
    html += `<div class="wire" style="left:${LABEL_W}px;width:${wireEnd - LABEL_W}px;top:${y - 1}px"></div>`;
    if (firstMeas[r] >= 0) html += `<div class="cwire" style="left:${wireEnd}px;width:${W - 10 - wireEnd}px;top:${y - 3}px"></div>`;
  }

  state.columns.forEach((col, c) => {
    const used = col.map((cell, r) => (cell && cell.g !== "measure" && cell.g !== "barrier" ? r : -1)).filter((r) => r >= 0);
    const hasLink = col.some((cell) => cell && ["ctrl", "actrl", "swap"].includes(cell.g));
    if (hasLink && used.length > 1) {
      const r0 = Math.min(...used), r1 = Math.max(...used);
      html += `<div class="connector" style="left:${LABEL_W + c * CW + CW / 2 - 1}px;top:${TOP + r0 * RH + RH / 2}px;height:${(r1 - r0) * RH}px"></div>`;
    }
    col.forEach((cell, r) => {
      if (!cell) return;
      const spec = CAT.gates[cell.g];
      const x = LABEL_W + c * CW + (CW - 44) / 2, y = TOP + r * RH + (RH - 44) / 2;
      const sel = selected && selected.r === r && selected.c === c ? " sel" : "";
      let cls = GROUP_CLASS[spec.group] || "g-single", face = esc(spec.label), style = `left:${x}px;top:${y}px`;
      if (cell.g === "ctrl") { cls += " dot"; face = ""; }
      else if (cell.g === "actrl") { cls += " dot adot"; face = ""; }
      else if (cell.g === "swap") { cls += " swapx"; }
      else if (cell.g === "barrier") { cls += " barrierg"; face = ""; style = `left:${LABEL_W + c * CW + CW / 2 - 2}px;top:${TOP + r * RH}px`; }
      else if (cell.g === "measure") { cls += " meas"; face = meterSvg(); }
      if (cell.p) face += `<span class="prm">${esc(cell.p.map(fmtParam).join(","))}</span>`;
      const title = spec.label + (cell.p ? "(" + cell.p.join(", ") + ")" : "") + " · double-click to edit, right-click to delete";
      html += `<div class="gate ${cls}${sel}" draggable="true" data-r="${r}" data-c="${c}" style="${style}" title="${esc(title)}">${face}</div>`;
    });
  });
  html += `<div class="col-hl" id="colHl" hidden></div><div class="slot-hl" id="slotHl" hidden></div>`;
  el.innerHTML = html;
  updateMeta();
}

/* ------------------------------------------------------ canvas events */
function cellAt(e) {
  const rect = $("circuit").getBoundingClientRect();
  const x = e.clientX - rect.left, y = e.clientY - rect.top;
  const c = Math.floor((x - LABEL_W) / CW), r = Math.floor((y - TOP) / RH);
  if (c < 0 || r < 0 || r >= state.num_qubits) return null;
  return { r, c };
}

function showHighlight(pos) {
  const s = $("slotHl"), col = $("colHl");
  if (!s) return;
  if (!pos) { s.hidden = true; col.hidden = true; return; }
  Object.assign(s.style, { left: LABEL_W + pos.c * CW + 3 + "px", top: TOP + pos.r * RH + 3 + "px", width: CW - 6 + "px", height: RH - 6 + "px" });
  Object.assign(col.style, { left: LABEL_W + pos.c * CW + "px", top: TOP + "px", width: CW + "px", height: state.num_qubits * RH + "px" });
  s.hidden = false; col.hidden = false;
}

function bindCanvas() {
  const el = $("circuit");
  el.addEventListener("dragover", (e) => { e.preventDefault(); showHighlight(cellAt(e)); });
  el.addEventListener("dragleave", (e) => { if (!el.contains(e.relatedTarget)) showHighlight(null); });
  el.addEventListener("drop", (e) => {
    e.preventDefault(); showHighlight(null);
    const pos = cellAt(e);
    let data;
    try { data = JSON.parse(e.dataTransfer.getData("text/plain")); } catch (_) { return; }
    if (pos) handleDrop(data, pos);
  });
  el.addEventListener("dragstart", (e) => {
    const g = e.target.closest && e.target.closest(".gate");
    if (!g) return;
    e.dataTransfer.setData("text/plain", JSON.stringify({ from: "cell", r: +g.dataset.r, c: +g.dataset.c }));
    e.dataTransfer.effectAllowed = "move";
  });
  el.addEventListener("click", (e) => {
    if (e.target.closest(".qlabel")) return;
    const g = e.target.closest(".gate");
    selected = g ? { r: +g.dataset.r, c: +g.dataset.c } : null;
    hidePopover();
    el.querySelectorAll(".gate.sel").forEach((x) => x.classList.remove("sel"));
    if (g) g.classList.add("sel");
  });
  el.addEventListener("dblclick", (e) => {
    const g = e.target.closest(".gate");
    if (!g) return;
    const r = +g.dataset.r, c = +g.dataset.c, cell = state.columns[c][r];
    if (cell.g === "ctrl" || cell.g === "actrl") {
      commit(() => { cell.g = cell.g === "ctrl" ? "actrl" : "ctrl"; });
    } else if (cell.p) {
      openParamEditor(r, c, g);
    }
  });
  el.addEventListener("contextmenu", (e) => {
    const g = e.target.closest(".gate");
    if (!g) return;
    e.preventDefault();
    deleteCell(+g.dataset.r, +g.dataset.c);
  });
  // wire labels
  el.addEventListener("keydown", (e) => {
    if (e.target.matches(".qlabel span[contenteditable]") && e.key === "Enter") { e.preventDefault(); e.target.blur(); }
  });
  el.addEventListener("focusout", (e) => {
    if (!e.target.matches(".qlabel span[contenteditable]")) return;
    const r = +e.target.dataset.r, name = e.target.textContent.trim();
    if (name === state.labels[r]) return;
    if (!LABEL_RE.test(name) || state.labels.some((l, i) => i !== r && l === name)) {
      toast("Wire names: letters, digits and _, start with a letter, unique.", true);
      e.target.textContent = state.labels[r];
      return;
    }
    commit(() => { state.labels[r] = name; });
  });

  const trash = $("trash");
  const dropDelete = (e) => {
    e.preventDefault(); trash.classList.remove("over");
    let data;
    try { data = JSON.parse(e.dataTransfer.getData("text/plain")); } catch (_) { return; }
    if (data.from === "cell") deleteCell(data.r, data.c);
  };
  trash.addEventListener("dragover", (e) => { e.preventDefault(); trash.classList.add("over"); });
  trash.addEventListener("dragleave", () => trash.classList.remove("over"));
  trash.addEventListener("drop", dropDelete);
  $("paletteGroups").addEventListener("dragover", (e) => e.preventDefault());
  $("paletteGroups").addEventListener("drop", dropDelete);
}

/* ---------------------------------------------------- parameter editor */
function openParamEditor(r, c, gateEl) {
  const cell = state.columns[c][r], spec = CAT.gates[cell.g];
  const pop = $("popover");
  pop.innerHTML = `<h4>${esc(spec.label)} on ${esc(state.labels[r])}</h4>` +
    spec.pnames.map((name, i) => `<label>${esc(name)} <input data-i="${i}" value="${esc(cell.p[i])}"></label>`).join("") +
    `<div class="muted small">e.g. pi/4, 2*pi/3, -0.5, sqrt(2)</div><div class="row"><button id="popCancel">Cancel</button><button id="popOk" class="primary">OK</button></div>`;
  const rect = gateEl.getBoundingClientRect();
  pop.style.left = Math.min(window.scrollX + rect.left, window.scrollX + window.innerWidth - 250) + "px";
  pop.style.top = window.scrollY + rect.bottom + 8 + "px";
  pop.hidden = false;
  const inputs = [...pop.querySelectorAll("input")];
  inputs[0].focus(); inputs[0].select();
  const ok = () => {
    const vals = inputs.map((i) => i.value.trim());
    if (vals.some((v) => !v || !/^[0-9a-zπ+\-*/().^\s]+$/i.test(v))) { toast("Use numbers, pi and + - * / ( ) only.", true); return; }
    commit(() => { cell.p = vals; });
    hidePopover();
  };
  $("popOk").onclick = ok;
  $("popCancel").onclick = hidePopover;
  pop.onkeydown = (e) => { if (e.key === "Enter") ok(); if (e.key === "Escape") hidePopover(); };
}
function hidePopover() { $("popover").hidden = true; }

/* ------------------------------------------------------------ toolbar */
function options() {
  const seed = $("seed").value.trim();
  return {
    shots: parseInt($("shots").value, 10) || 1024,
    seed: seed === "" ? null : parseInt(seed, 10),
    auto_measure: $("autoMeasure").checked,
    noise: { p1: +$("p1").value || 0, p2: +$("p2").value || 0, readout: +$("pr").value || 0 },
  };
}

async function runCircuit() {
  const btn = $("btnRun");
  btn.disabled = true; btn.textContent = "Running…";
  const busyTimer = setTimeout(() => ($("busy").hidden = false), 350);
  setStatus("Simulating…", "busy");
  try {
    const res = await api("/api/run", { circuit: state, options: options() });
    lastResult = res; lastImage = res.image; lastText = res.text || "";
    saveSession();
    setStale(false);
    renderResults();
    if (["circuit", "code"].includes(activeTab)) showTab("counts");
    const noisy = res.noise.p1 || res.noise.p2 || res.noise.readout;
    toast(`Done: ${res.shots} shots${noisy ? " with noise" : ""} in ${res.elapsed_ms} ms`);
    if (res.image_decode) { showTab("img"); }
    setStatus("Ready");
    $("sbRun").textContent = `Last run: ${res.shots} shots · ${res.elapsed_ms} ms${noisy ? " · noisy" : ""}`;
  } catch (err) {
    toast(err.message, true);
    setStatus("Error: " + err.message, "err");
  } finally {
    clearTimeout(busyTimer); $("busy").hidden = true;
    btn.disabled = false; btn.textContent = "▶ Run";
  }
}

async function drawCircuit() {
  try {
    const res = await api("/api/draw", { circuit: state, auto_measure: $("autoMeasure").checked });
    lastImage = res.image; lastText = res.text || "";
    renderCircuitImage(res.stats);
    showTab("circuit");
  } catch (err) { toast(err.message, true); }
}

function changeQubits(delta) {
  const n = state.num_qubits + delta;
  if (n < 1 || n > MAX_Q) { toast(`Qubits must be between 1 and ${MAX_Q}.`, true); return; }
  commit(() => {
    if (delta < 0) {
      // drop the last wire; remove control-only columns left without a target later on run
      state.columns.forEach((col) => col.pop());
      state.labels.pop();
    }
    state.num_qubits = n;
  });
}

function download(name, text, type = "text/plain") {
  const blob = text instanceof Blob ? text : new Blob([text], { type });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
const fileBase = () => (state.name || "circuit").replace(/[^A-Za-z0-9_-]+/g, "_").replace(/^_+|_+$/g, "") || "circuit";

function bindToolbar() {
  $("btnQMinus").onclick = () => changeQubits(-1);
  $("btnQPlus").onclick = () => changeQubits(+1);
  $("btnRun").onclick = runCircuit;
  $("btnDraw").onclick = drawCircuit;
  $("btnUndo").onclick = undo;
  $("btnRedo").onclick = redo;
  $("btnClear").onclick = () => commit(() => { state.columns = []; state.meta = {}; selected = null; });
  $("btnCompact").onclick = () => commit(() => { state.columns = state.columns.filter((col) => col.some((x) => x)); });
  $("circuitName").onchange = (e) => commit(() => { state.name = e.target.value.trim() || "Untitled circuit"; });

  $("btnSave").onclick = () => download(fileBase() + ".nq.json", JSON.stringify(state, null, 1), "application/json");
  $("btnOpen").onclick = () => $("fileInput").click();
  $("fileInput").onchange = async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    try {
      const data = JSON.parse(await f.text());
      if (!data.num_qubits || !Array.isArray(data.columns)) throw new Error("Not a Nawres Quantum circuit file");
      await api("/api/draw", { circuit: data, auto_measure: true });      // server-side validation
      commit(() => { state = Object.assign(emptyCircuit(data.num_qubits), data); selected = null; });
      toast(`Opened ${f.name}`);
    } catch (err) { toast("Could not open: " + err.message, true); }
    e.target.value = "";
  };
  $("btnPng").onclick = async () => {
    if (!lastImage || stale) await drawCircuit();
    if (!lastImage) { if (lastText) toast("PNG drawing needs matplotlib; this server shows the text drawing.", true); return; }
    const bin = atob(lastImage), buf = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) buf[i] = bin.charCodeAt(i);
    download(fileBase() + ".png", new Blob([buf], { type: "image/png" }));
  };

  $("btnLoadTemplate").onclick = async () => {
    try {
      const m = await api("/api/templates/" + $("templateSelect").value);
      commit(() => { state = m; selected = null; });
      toast(`Loaded: ${m.name}`);
    } catch (err) { toast(err.message, true); }
  };
  bindQir();
  const openModal = (id) => { $("modalBack").hidden = false; $(id).hidden = false; };
  const closeModals = () => { $("modalBack").hidden = true; $("helpBox").hidden = true; $("aboutBox").hidden = true; };
  $("btnHelp").onclick = () => openModal("helpBox");
  $("btnAbout").onclick = () => openModal("aboutBox");
  $("modalBack").onclick = closeModals;
  document.querySelectorAll(".modal-close").forEach((b) => (b.onclick = closeModals));
  closeModals.ref = closeModals; window.__closeModals = closeModals;
  $("btnTheme").onclick = () => {
    const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = t;
    try { localStorage.setItem("nq.theme", t); } catch (_) { /* ignore */ }
  };
  ["p1", "p2", "pr"].forEach((id) => $(id).addEventListener("input", () => {
    $("noiseBadge").hidden = !(+$("p1").value || +$("p2").value || +$("pr").value);
  }));

  $("tabs").addEventListener("click", (e) => { const b = e.target.closest("button[data-tab]"); if (b) showTab(b.dataset.tab); });
  $("btnCodeRefresh").onclick = loadCode;
  $("codeFormat").onchange = loadCode;
  $("btnCodeCopy").onclick = async () => {
    try { await navigator.clipboard.writeText($("codeText").value); toast("Copied"); }
    catch (_) { $("codeText").select(); document.execCommand("copy"); toast("Copied"); }
  };
  $("btnCodeDownload").onclick = () => {
    const fmt = $("codeFormat").value;
    download(fileBase() + (fmt === "python" ? ".py" : ".qasm"), $("codeText").value);
  };

  document.addEventListener("keydown", (e) => {
    const typing = e.target.matches("input, textarea, select, [contenteditable]");
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); runCircuit(); return; }
    if (typing) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); }
    else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "y") { e.preventDefault(); redo(); }
    else if ((e.key === "Delete" || e.key === "Backspace") && selected) { e.preventDefault(); deleteCell(selected.r, selected.c); }
    else if (e.key === "Escape") { hidePopover(); window.__closeModals(); }
  });
  document.addEventListener("click", (e) => {
    if (!$("popover").hidden && !e.target.closest("#popover") && !e.target.closest(".gate")) hidePopover();
    const nb = $("noiseBox");
    if (nb.open && !e.target.closest("#noiseBox")) nb.open = false;
  });
}

/* ------------------------------------------------------------ results */
function showTab(name) {
  activeTab = name;
  if (typeof saveSession === "function" && CAT) saveSession();
  document.querySelectorAll("#tabs button[data-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
  document.querySelectorAll(".panel").forEach((p) => (p.hidden = p.id !== "panel-" + name));
  if (name === "code" && !$("codeText").value) loadCode();
}

async function loadCode() {
  try {
    const res = await api("/api/export", { circuit: state, format: $("codeFormat").value, auto_measure: $("autoMeasure").checked, options: options() });
    $("codeText").value = res.text;
  } catch (err) { $("codeText").value = "# " + err.message; }
}

function card(k, v) { return `<div class="card"><div class="v">${esc(v)}</div><div class="k">${esc(k)}</div></div>`; }

function renderCircuitImage(stats) {
  const p = $("panel-circuit");
  let html = stats ? `<div class="cards">${card("qubits", stats.qubits)}${card("depth", stats.depth)}${card("gates", stats.gates)}${card("transpiled depth (u, cx)", stats.transpiled.depth)}${card("CX count", stats.transpiled.cx)}</div>` : "";
  html += lastImage ? `<img alt="circuit diagram" src="data:image/png;base64,${lastImage}">`
    : lastText ? `<pre class="mono" style="font-size:12px;line-height:1.15;overflow:auto">${esc(lastText)}</pre>` : "";
  p.innerHTML = html;
}

/** Vertical bar chart as SVG. items: [{label, value, value2?}] */
function barChart(items, { yMax = 1, fmt = (v) => v.toFixed(3), color = "#3b2fc9", color2 = "#00a6a6", height = 240, yLabel = "" } = {}) {
  const n = items.length;
  if (!n) return `<p class="muted">Nothing to show.</p>`;
  const maxLabel = Math.max(...items.map((i) => String(i.label).length));
  const rotate = maxLabel * 7 > 30;
  const bw = Math.max(18, Math.min(46, 720 / n)), pad = 44, bottom = rotate ? 18 + maxLabel * 6.5 : 26;
  const W = pad + n * (bw + 6) + 10, H = height + bottom + 12;
  const y = (v) => 10 + height - (v / yMax) * height;
  let s = `<svg class="chart" width="${W}" height="${H}">`;
  for (let t = 0; t <= 4; t++) {
    const v = (yMax * t) / 4, yy = y(v);
    s += `<line x1="${pad}" x2="${W - 4}" y1="${yy}" y2="${yy}" stroke="#e7eaf0"/><text x="${pad - 6}" y="${yy + 4}" text-anchor="end">${fmt(v)}</text>`;
  }
  if (yLabel) s += `<text x="12" y="${10 + height / 2}" transform="rotate(-90 12 ${10 + height / 2})" text-anchor="middle">${esc(yLabel)}</text>`;
  items.forEach((it, i) => {
    const x = pad + 4 + i * (bw + 6), h = Math.max(0, y(0) - y(it.value));
    s += `<rect x="${x}" y="${y(it.value)}" width="${bw}" height="${h}" rx="3" fill="${color}"><title>${esc(it.label)}: ${esc(it.tip || fmt(it.value))}</title></rect>`;
    if (it.value2 !== undefined) {
      const yy = y(it.value2);
      s += `<line x1="${x - 2}" x2="${x + bw + 2}" y1="${yy}" y2="${yy}" stroke="${color2}" stroke-width="3"><title>exact ${fmt(it.value2)}</title></line>`;
    }
    if (n <= 40) s += `<text x="${x + bw / 2}" y="${y(it.value) - 4}" text-anchor="middle" font-size="10">${esc(it.top !== undefined ? it.top : "")}</text>`;
    const lx = x + bw / 2, ly = 10 + height + 14;
    s += rotate
      ? `<text class="mono" x="${lx}" y="${ly}" transform="rotate(-60 ${lx} ${ly})" text-anchor="end">${esc(it.label)}</text>`
      : `<text class="mono" x="${lx}" y="${ly}" text-anchor="middle">${esc(it.label)}</text>`;
  });
  return s + "</svg>";
}

function bitOrderNote(res) {
  if (!res.measured.length) return "";
  const names = res.measured.map((q) => res.labels[q]).reverse();
  return `<p class="muted small">Bit order (left → right): <span class="mono">${esc(names.join(" "))}</span>${res.auto_measured ? " · all qubits measured automatically" : ""}</p>`;
}

function renderResults() {
  const res = lastResult;
  if (!res) return;
  renderCircuitImage(res.stats);

  // counts
  const entries = Object.entries(res.counts);
  const shots = res.shots;
  let top = entries;
  const many = entries.length > 64;
  if (many) top = [...entries].sort((a, b) => b[1] - a[1]).slice(0, 64);
  const yMax = Math.min(1, Math.max(0.05, ...top.map(([k, v]) => Math.max(v / shots, res.probabilities[k] || 0))) * 1.12);
  $("panel-counts").innerHTML = !entries.length
    ? `<p class="muted">No measurements in this circuit. Add M gates or tick Auto-measure.</p>`
    : `<div class="cards">${card("shots", shots)}${card("distinct outcomes", entries.length)}${card("seed", res.seed === null ? "random" : res.seed)}${card("time (ms)", res.elapsed_ms)}</div>
       <div class="legend"><span><i style="background:#3b2fc9"></i>measured frequency (counts / shots)</span><span><i style="background:#00a6a6"></i>exact probability</span>${many ? "<span>showing the 64 most frequent outcomes</span>" : ""}</div>
       ${barChart(top.map(([k, v]) => ({ label: k, value: v / shots, value2: res.probabilities[k] || 0, top: v, tip: `${v} counts (${(v / shots).toFixed(4)})` })), { yMax, fmt: (v) => v.toFixed(2), yLabel: "probability" })}
       ${bitOrderNote(res)}`;

  // probabilities table
  const keys = [...new Set([...Object.keys(res.probabilities), ...Object.keys(res.counts)])].sort();
  const rows = keys.slice(0, 256).map((k) => {
    const p = res.probabilities[k] || 0, c = res.counts[k] || 0;
    return `<tr><td class="k">${k}</td><td>${p.toFixed(6)}</td><td>${(c / shots).toFixed(6)}</td><td>${c}</td><td>${(c / shots - p >= 0 ? "+" : "") + (c / shots - p).toFixed(4)}</td></tr>`;
  }).join("");
  $("panel-probs").innerHTML = keys.length
    ? `${bitOrderNote(res)}<table class="data"><tr><th class="k">outcome</th><th>exact P</th><th>measured</th><th>counts</th><th>difference</th></tr>${rows}</table>${keys.length > 256 ? `<p class="muted">First 256 of ${keys.length} outcomes.</p>` : ""}`
    : `<p class="muted">No measured qubits.</p>`;

  // qubits & Bloch
  let bl = `<h4>P(qubit = 1), exact</h4>${barChart(res.qubit_p1.map((p, q) => ({ label: res.labels[q], value: p, top: p.toFixed(3) })), { color: "#00a6a6", height: 180 })}<h4>Bloch vectors (reduced single-qubit states)</h4><div class="bloch-row">`;
  res.bloch.forEach(([x, y, z], q) => { bl += blochSvg(res.labels[q], x, y, z); });
  bl += `</div><p class="muted small">The arrow shows the X–Z plane projection; length |r| &lt; 1 means the qubit is entangled or noisy.</p>`;
  $("panel-qubits").innerHTML = bl;

  // statevector
  if (!res.statevector) {
    $("panel-state").innerHTML = `<p>With noise the state is a density matrix. Purity Tr(ρ²) = <b>${res.purity.toFixed(4)}</b> (1 = pure).</p>`;
  } else {
    const sv = res.statevector;
    const order = res.labels.slice().reverse().join(" ");
    $("panel-state").innerHTML = `<p class="muted small">Basis order |${esc(order)}⟩ ${sv.complete ? "" : "· showing the 32 largest amplitudes"} · state before measurement</p>
      <table class="data"><tr><th class="k">basis</th><th>amplitude</th><th>|a|²</th><th>phase</th><th></th></tr>` +
      sv.rows.map((r) => {
        const hue = ((r.phase / Math.PI) * 180 + 360) % 360;
        const amp = `${r.re.toFixed(4)} ${r.im < 0 ? "−" : "+"} ${Math.abs(r.im).toFixed(4)}i`;
        return `<tr><td class="k">|${r.basis}⟩</td><td class="mono">${amp}</td><td>${r.prob.toFixed(4)}</td><td>${(r.phase / Math.PI).toFixed(3)}π</td><td><span class="swatch" style="background:hsl(${hue},70%,50%);opacity:${Math.max(0.15, Math.sqrt(r.prob))}"></span></td></tr>`;
      }).join("") + "</table>";
  }

  // stats
  const st = res.stats;
  const opsTable = (ops) => `<table class="data"><tr><th class="k">operation</th><th>count</th></tr>${Object.entries(ops).map(([k, v]) => `<tr><td class="k">${esc(k)}</td><td>${v}</td></tr>`).join("")}</table>`;
  $("panel-stats").innerHTML = `<div class="cards">${card("qubits", st.qubits)}${card("classical bits", st.clbits)}${card("depth", st.depth)}${card("gates", st.gates)}${card("shots", res.shots)}${card("run time (ms)", res.elapsed_ms)}</div>
    <h4>After transpiling to {u, cx} (optimization level 1)</h4>
    <div class="cards">${card("depth", st.transpiled.depth)}${card("gates", st.transpiled.gates)}${card("CX gates", st.transpiled.cx)}</div>
    <div style="display:flex;gap:30px;flex-wrap:wrap"><div><h4>Circuit as drawn</h4>${opsTable(st.ops)}</div><div><h4>Transpiled</h4>${opsTable(st.transpiled.ops)}</div></div>`;

  // quantum image decode
  const dec = res.image_decode;
  $("tabImg").hidden = !dec;
  if (dec) $("panel-img").innerHTML = renderImageDecode(dec, res.shots);
  else if (activeTab === "img") showTab("counts");
}

function blochSvg(label, x, y, z) {
  const R = 46, cx = 56, cy = 56, len = Math.sqrt(x * x + y * y + z * z);
  const px = cx + x * R, py = cy - z * R;
  return `<div class="bloch"><svg width="112" height="112">
    <circle cx="${cx}" cy="${cy}" r="${R}" fill="var(--panel2)" stroke="var(--line)"/>
    <ellipse cx="${cx}" cy="${cy}" rx="${R}" ry="${R * 0.28}" fill="none" stroke="#dde1e8"/>
    <line x1="${cx}" y1="${cy - R}" x2="${cx}" y2="${cy + R}" stroke="#dde1e8"/>
    <text x="${cx}" y="${cy - R - 2}" text-anchor="middle" font-size="9">|0⟩</text>
    <text x="${cx}" y="${cy + R + 9}" text-anchor="middle" font-size="9">|1⟩</text>
    <line x1="${cx}" y1="${cy}" x2="${px}" y2="${py}" stroke="#3b2fc9" stroke-width="2.5"/>
    <circle cx="${px}" cy="${py}" r="4" fill="#3b2fc9"/></svg>
    <div class="mono"><b>${esc(label)}</b></div>
    <div class="mono small">x ${x.toFixed(2)} y ${y.toFixed(2)} z ${z.toFixed(2)}</div>
    <div class="small muted">|r| = ${len.toFixed(3)}</div></div>`;
}

function renderImageDecode(dec, shots) {
  const rgbCss = (c) => `rgb(${c[0]},${c[1]},${c[2]})`;
  const side = dec.side, px = side === 2 ? 64 : 34;
  const grid = (get) => `<div class="pix" style="--px:${px}px;grid-template-columns:repeat(${side}, ${px}px)">${dec.pixels.map((p) => `<div title="k=${p.k}" style="background:${rgbCss(get(p))}"></div>`).join("")}</div>`;
  const ps = (v) => (v === null || v === undefined ? "∞" : v.toFixed(1) + " dB");
  let html = `<div class="desc"><b>${esc(dec.model)}</b> · ${esc(dec.description || "")}<br><span class="muted small">${esc(dec.ref || "")}</span></div>
    <div class="img-row">
      <div class="img-box">${grid((p) => p.in)}input${["FRQI", "NEQR"].includes(dec.model) ? " (grayscale)" : ""}</div>
      <div class="img-box">${grid((p) => p.out)}read back from ${shots} shots</div>
      <div class="img-box">${grid((p) => p.out_exact)}exact (infinite shots)</div>
      <div class="cards" style="margin:0">
        <div class="card hl"><div class="v">${ps(dec.psnr)}</div><div class="k">PSNR, ${shots} shots</div></div>
        <div class="card"><div class="v">${dec.mse.toFixed(1)}</div><div class="k">MSE, ${shots} shots</div></div>
        <div class="card"><div class="v">${ps(dec.exact.psnr)}</div><div class="k">PSNR, exact</div></div>
      </div>
    </div>`;
  const fields = dec.pixels.find((p) => p.fields.length)?.fields.map((f) => f.name) || [];
  html += `<table class="data"><tr><th>k</th><th>(x, y)</th><th>in</th><th>out</th><th>share</th>${fields.map((f) => `<th>${esc(f)} true</th><th>${esc(f)} est.</th>`).join("")}</tr>`;
  const total = dec.pixels.reduce((a, p) => a + p.weight, 0) || 1;
  for (const p of dec.pixels) {
    html += `<tr><td>${p.k}</td><td>(${p.x}, ${p.y})</td><td><span class="swatch" style="background:${rgbCss(p.in)}"></span></td><td><span class="swatch" style="background:${rgbCss(p.out)}"></span></td><td>${(100 * p.weight / total).toFixed(1)}%</td>`;
    for (const f of p.fields) {
      if (typeof f.true === "string") html += `<td class="k">${f.true}</td><td class="k ${f.true === f.est ? "ok" : "bad"}">${f.est}</td>`;
      else html += `<td>${f.true.toFixed(f.name === "S" ? 3 : 1)}</td><td>${f.est.toFixed(f.name === "S" ? 3 : 1)}</td>`;
    }
    html += "</tr>";
  }
  html += `</table><p class="muted small">Each pixel gets about 1/${side * side} of the shots, so the read-back sharpens as shots grow; the exact column shows the limit of the encoding itself.</p>`;
  return html;
}

/* ----------------------------------------------------- QIR side panel */
const QIR = { model: "FRQI", side: 2, pixels: [] , info: {} };
const toHex = (c) => "#" + c.map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, "0")).join("");
const fromHex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));

function presetImage(kind, side) {
  const n = side * side, out = [];
  for (let k = 0; k < n; k++) {
    const x = k % side, y = Math.floor(k / side);
    if (kind === "demo") {
      const demo2 = [[250, 120, 100], [40, 60, 150], [60, 200, 80], [240, 230, 90]];
      out.push(side === 2 ? demo2[k] : [30 + 70 * x, 40 + 60 * y, 220 - 30 * (x + y)]);
    } else if (kind === "gradient") {
      const t = (x + y) / (2 * (side - 1));
      out.push([Math.round(20 + 230 * t), Math.round(40 + 120 * (1 - t)), Math.round(230 - 200 * t)]);
    } else if (kind === "checker") {
      out.push((x + y) % 2 ? [235, 235, 235] : [25, 25, 25]);
    } else {
      out.push([0, 0, 0].map(() => Math.floor(Math.random() * 256)));
    }
  }
  return out;
}

function renderQir() {
  const info = QIR.info[QIR.model];
  if (!info) return;
  if (CAT) saveSession();
  if (!info.sides.includes(QIR.side)) QIR.side = info.sides[0];
  if (QIR.pixels.length !== QIR.side * QIR.side) QIR.pixels = presetImage("demo", QIR.side);
  document.querySelectorAll("#qirModels button").forEach((b) => b.classList.toggle("on", b.dataset.model === QIR.model));
  $("qirSide").innerHTML = info.sides.map((s) => `<option value="${s}" ${s === QIR.side ? "selected" : ""}>${s}×${s}</option>`).join("");
  $("qirBitsWrap").hidden = QIR.model !== "NEQR";
  $("qirThrWrap").hidden = QIR.model !== "AFQIRHSI";
  const nb = 2 * Math.log2(QIR.side);
  if (QIR.model === "NEQR") {
    const maxBits = 10 - nb, cur = +$("qirBits").value || maxBits;
    $("qirBits").innerHTML = [...Array(maxBits).keys()].map((i) => i + 1).map((b) => `<option ${b === Math.min(cur, maxBits) ? "selected" : ""}>${b}</option>`).join("");
  }
  const ed = $("imgEditor");
  ed.className = "img-editor" + (info.color ? "" : " gray");
  ed.style.gridTemplateColumns = `repeat(${QIR.side}, 1fr)`;
  ed.innerHTML = QIR.pixels.map((c, k) => `<input type="color" data-k="${k}" value="${toHex(c)}" title="pixel k=${k} (x=${k % QIR.side}, y=${Math.floor(k / QIR.side)})">`).join("");
  const bits = QIR.model === "NEQR" ? +$("qirBits").value : 0;
  const nq = { FRQI: nb + 1, NEQR: nb + bits, MCQI: nb + 3, AFQIRHSI: 9 }[QIR.model];
  $("qirInfo").innerHTML = `<b>${QIR.model}</b> · ${QIR.side}×${QIR.side} · <b>${nq} qubits</b> (${esc(info.qubits)})${info.color ? "" : " · grayscale"}<br>${esc(info.ref)}`;
}

function bindQir() {
  $("qirModels").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-model]");
    if (b) { QIR.model = b.dataset.model; renderQir(); }
  });
  $("qirSide").onchange = (e) => { QIR.side = +e.target.value; QIR.pixels = presetImage("demo", QIR.side); $("qirBits").innerHTML = ""; renderQir(); };
  $("qirBits").onchange = renderQir;
  $("imgEditor").addEventListener("input", (e) => {
    const k = e.target.dataset.k;
    if (k !== undefined) { QIR.pixels[+k] = fromHex(e.target.value); saveSession(); }
  });
  document.querySelectorAll(".presets button").forEach((b) => (b.onclick = () => { QIR.pixels = presetImage(b.dataset.preset, QIR.side); renderQir(); }));
  $("btnQir").onclick = async () => {
    const body = { model: QIR.model, side: QIR.side, rgb: QIR.pixels, edge_threshold: +$("qirThreshold").value || 40 };
    if (QIR.model === "NEQR") body.bits = +$("qirBits").value;
    try {
      const m = await api("/api/qimage", body);
      commit(() => { state = m; selected = null; });
      toast(`${m.name}: ${m.num_qubits} qubits. Press Run, then open Image decode.`);
    } catch (err) { toast(err.message, true); }
  };
}

function setStatus(text, kind = "") {
  const el = $("sbState");
  el.textContent = text;
  el.className = "sb-dot" + (kind ? " " + kind : "");
}

function updateMeta() {
  const gates = state.columns.reduce((a, col) => a + col.filter((x) => x && !["ctrl", "actrl", "barrier"].includes(x.g)).length, 0);
  const txt = `${state.num_qubits} qubits · ${state.columns.length} columns · ${gates} gates`;
  $("canvasMeta").textContent = txt + (state.meta && state.meta.model ? ` · ${state.meta.model} image circuit` : "");
  $("sbCircuit").textContent = txt;
  $("emptyState").hidden = state.columns.some((col) => col.some((x) => x));
}

/* --------------------------------------------------------------- init */
async function init() {
  let boot = null, offline = false;
  try {
    const [gates, info, temps, models] = await Promise.all([api("/api/gates"), api("/api/info"), api("/api/templates"), api("/api/qimage/models")]);
    boot = { gates, info, temps, models };
    LS.set("nq.boot", boot);
  } catch (err) {
    boot = LS.get("nq.boot");
    offline = true;
    if (!boot) {
      document.body.innerHTML = `<p style="padding:30px">Cannot reach the Nawres Quantum server: ${esc(err.message)}</p>`;
      return;
    }
  }
  CAT = boot.gates;
  QIR.info = boot.models;
  const info = boot.info;
  $("sbVersion").textContent = `Nawres Quantum v${info.version} · Qiskit ${info.qiskit}` + (offline ? " · server offline" : " · server ready");
  $("aboutVersion").textContent = `Version ${info.version} · Qiskit ${info.qiskit}`;
  $("qirModels").innerHTML = Object.keys(QIR.info).map((m) => `<button data-model="${m}">${m}</button>`).join("");
  $("aboutModels").innerHTML = `<table class="data"><tr><th class="k">model</th><th class="k">qubits</th><th class="k">reference</th></tr>${Object.entries(QIR.info).map(([m, i]) => `<tr><td class="k">${m}</td><td class="k">${esc(i.qubits)}</td><td class="k" style="font-family:inherit">${esc(i.ref)}</td></tr>`).join("")}</table>`;
  $("templateSelect").innerHTML = boot.temps.map((t) => `<option value="${t.id}">${esc(t.title)}</option>`).join("");

  try { const t = localStorage.getItem("nq.theme"); if (t) document.documentElement.dataset.theme = t; } catch (_) { /* ignore */ }
  const restored = restoreSession();
  buildPalette();
  renderQir();
  bindCanvas();
  bindToolbar();
  normaliseLocal();
  render();
  if (restored.res) {
    lastResult = restored.res; lastImage = restored.res.image; lastText = restored.res.text || "";
    renderResults();
    setStale(restored.stale);
    $("sbRun").textContent = `Restored last run: ${restored.res.shots} shots`;
  }
  if (restored.tab && $("panel-" + restored.tab) && (restored.tab !== "img" || (lastResult && lastResult.image_decode))) showTab(restored.tab);
  if (offline) { setStatus("Server offline · editing works, Run needs the server", "err"); toast("Server not reachable. Your saved circuit is loaded; Run will work when the connection is back.", true); }
  // keep settings fields saved as you type
  [...SETTINGS, "autoMeasure"].forEach((id) => $(id).addEventListener("input", saveSession));
  $("autoMeasure").addEventListener("change", saveSession);
  $("qirBits").addEventListener("change", saveSession);
  window.addEventListener("beforeunload", () => { LS.set("nq.circuit", state); });
}
init();
