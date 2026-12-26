// BFME2 Map Forge 1.0 Studio Frontend
// 3-room desktop experience: War Table (Forge), Forged Maps Studio (Inspect /
// Gallery / Compare + Tactical Ruler), and Unified Map Library (Browse / Bulk / Trash).
const $ = (id) => document.getElementById(id);
const canvas = $('map-canvas');
const ctx = canvas.getContext('2d');
const mapImage = new Image();

let points = [];
let closed = false;
let spot = null;              // single-point mode: chosen [x, y]
let regions = [];
let hoverFirst = false;
let hoveredRegionId = null;   // hovered Quick-pick realm highlighted live on board
let current = null;           // active forged result
const history = [];           // forged maps this session
const starredIds = new Set(); // kept favorites in session
let randomMode = true;        // Default: secret random spot, Forge ready immediately!
let stopRequested = false;
const state = {};             // segmented-control values
let activeRoom = 'forge';     // 'forge' | 'result' | 'library'
let activeResultMode = 'inspect'; // 'inspect' | 'gallery' | 'compare'

// War Table pan & zoom state
let viewZoom = 1;
let viewPanX = 0;             // normalized [0..1] top-left viewport offset
let viewPanY = 0;
let panDrag = null;

// Multi-Line Persistent Tactical Plan Ruler, Base Spotlight & Hotspot/Objective Spotlight state
const MEASURE_COLORS = ['#f8d468', '#6be0ff', '#74e888', '#ff8566', '#d49bff', '#ffb74d'];
let measureMode = false;
let measureLines = [];        // [{ id, start:[u,v], end:[u,v], color }]
let measureDraft = null;      // { start:[u,v], end:[u,v], color } while dragging or waiting for 2nd click
let measureNextId = 1;
let measureDragging = false;
let measureDownPt = null;     // [clientX, clientY] to allow both click-drag and click-A -> click-B
let spotlightBaseIdx = null;  // 0-based player index hovered in farm/base table
let spotlightPoint = null;    // { at: [u, v], label, color } hovered in Pathing & Objectives

const LANDFORM_HELP = {
  auto: "The map's big shape. Auto picks one that suits the region.",
  open: 'Rolling country with no single dominant feature.',
  hill: 'A stepped hill rises in the middle: high ground worth fighting for, reached by graded ramps.',
  basin: 'The middle sinks into a bowl, holding a lake if the map has water, with ports on its shore.',
  ridges: 'A ridge walls off each pair of neighbours, broken by a pass where the road crosses.',
  terraces: 'Mesa country: flat terraces between cliff steps, with ramps cut where the roads climb.',
  plateau: 'A raised table walled by cliffs in the middle of the map, climbed by ramps where the roads reach it.',
  highground: 'Every base sits on raised country; the land between territories falls away into valleys.',
  canyon: 'A gorge with steep walls winds between the territories, crossed where the roads ramp down into it.',
  crater: 'A ring wall round a sunken middle, like a caldera, breached by a pass facing every base.',
  vales: 'Every base lies in its own valley opening towards the centre, walled from its neighbours by high shoulders.',
  badlands: 'Ground cut by a branching network of dry gullies, with rock spires standing among them.',
  drumlins: 'A field of smooth, elongated hills all running one way, as if an old glacier had passed.',
  dunes: 'Long parallel waves of wind-built sand ridges.',
};

const COUNTER_LABELS = {
  WargLair: 'Warg',
  CaveTrollLair: 'Cave troll',
  CaveTrollLairSnow: 'Snow troll',
  BarrowWightLair: 'Barrow-wight',
  SpiderLair: 'Spider',
  FireDrakeLair: 'Fire-drake',
  MoriarGoblinLair: 'Goblin',
  MoriarGoblinLairSnow: 'Snow goblin',
  Outpost: 'Outpost',
  Inn: 'Inn',
  SignalFire: 'Signal fire',
  ShipWright: 'Port (ShipWright)',
  RuinedTower: 'Ruined tower',
};

const FEATURE_LABELS = {
  settlement: 'Hamlets', camp: 'Camps', ruin: 'Ruins', monument: 'Monuments',
  landmark: 'Landmark', battlefield: 'Battlefields', paths_cleared: 'Paths and cliffs cleared',
  farm_min: 'Farm floor', houses: 'Houses', rivers: 'Rivers', streams: 'Streams',
  lakes: 'Lakes', braideds: 'Braided rivers', road: 'Road', 'road pieces': 'Road segments',
  'trail pieces': 'Trail segments', 'terrain set pieces': 'Terrain set pieces',
  pocket: 'Pocket passes', bridges: 'Bridges', trees: 'Trees', shrubs: 'Shrubs',
  'ambient sounds': 'Ambient sounds', crows: 'Crow flocks',
};

const HEAVY_LAIRS = new Set(['CaveTrollLair', 'CaveTrollLairSnow', 'FireDrakeLair', 'BarrowWightLair']);
const PLAYER_COLORS = ['#d9534f', '#4a90d9', '#5cb85c', '#e8c230', '#a864d4', '#48b8b8', '#e68a38', '#e8e4d8'];
const SYM_NAMES = { 90: 'Mirror match', 60: 'Balanced', 40: 'Natural', 10: 'Wild' };

function escapeHtml(t) {
  return String(t).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// =============================================================== 1. ROOM NAVIGATION & OVERLAYS
function setRoom(room) {
  activeRoom = room;
  $('forge-workspace').classList.toggle('hidden', room !== 'forge');
  $('result-pane').classList.toggle('hidden', room !== 'result');
  $('library-pane').classList.toggle('hidden', room !== 'library');

  $('nav-forge').classList.toggle('active', room === 'forge');
  $('nav-result').classList.toggle('active', room === 'result');
  $('maps-btn').classList.toggle('active', room === 'library');
  document.body.className = `room-${room}`;

  if (room !== 'result') view3d?.handle?.hide();
  else if (current && activeResultMode === 'inspect' && $('view-3d').classList.contains('active')) open3d();
  if (room !== 'library') closeGroupAssignPopover();

  if (room === 'result') updateRoomNav();
  if (room === 'forge') redraw();
  if (room === 'library') {
    hideToast();
    loadMaps(multiMode ? null : mapShown, true);
    loadTrash();
  }
}

function updateRoomNav() {
  const n = history.length;
  const hasAny = n > 0 || !!current;
  $('nav-result').disabled = false;
  $('nav-result-count').textContent = String(n);
  $('nav-result-count').classList.toggle('hidden', n === 0);
  $('gallery-count').textContent = String(n);
  $('compare-btn').disabled = n < 2;
  $('session-pager').classList.toggle('hidden', n < 2 || activeResultMode !== 'inspect');
  $('discard-others-btn').classList.toggle('hidden', n < 2);
  if ($('studio-empty')) $('studio-empty').classList.toggle('hidden', hasAny);
  document.querySelector('.studio-modes')?.classList.toggle('hidden', !hasAny);
  if (!hasAny) {
    $('rmode-inspect')?.classList.remove('active');
    $('rmode-gallery')?.classList.remove('active');
    $('rmode-compare')?.classList.remove('active');
  } else if (!$('rmode-inspect')?.classList.contains('active') && !$('rmode-gallery')?.classList.contains('active') && !$('rmode-compare')?.classList.contains('active')) {
    $('rmode-inspect')?.classList.add('active');
  }
}

$('nav-forge').onclick = () => setRoom('forge');
$('nav-result').onclick = () => setRoom('result');
$('maps-btn').onclick = () => setRoom('library');
$('back-to-forge').onclick = () => setRoom('forge');

const OVERLAY_IDS = ['blank-modal', 'engine-snap-modal', 'changelog-modal', 'load-map-modal', 'board-modal', 'shortcuts-modal', 'guide', 'map-modal', 'settings'];
function syncScrim() {
  const anyOpen = OVERLAY_IDS.some((id) => !$(id).classList.contains('hidden'));
  $('scrim').classList.toggle('hidden', !anyOpen);
}
function openOverlay(id) {
  hideToast();
  if (id === 'board-modal') {
    $('board-modal-host').appendChild($('side-board-host'));
    setTimeout(redraw, 30);
  }
  $(id).classList.remove('hidden');
  syncScrim();
}
function closeOverlay(id) {
  $(id).classList.add('hidden');
  if (id === 'map-modal') mapTip.classList.add('hidden');
  if (id === 'changelog-modal' && changelogPending) {
    changelogPending = false;
    fetch('/api/changelog/dismiss', { method: 'POST' }).catch(() => {});
  }
  if (id === 'board-modal') {
    const loc = document.querySelector('.location-card');
    if (loc && $('region-chips')) loc.insertBefore($('side-board-host'), $('region-chips'));
    setTimeout(redraw, 30);
  }
  syncScrim();
}
$('scrim').onclick = () => {
  for (const id of OVERLAY_IDS) {
    if (!$(id).classList.contains('hidden')) { closeOverlay(id); return; }
  }
};
$('keys-btn').onclick = () => openOverlay('shortcuts-modal');
$('shortcuts-close').onclick = () => closeOverlay('shortcuts-modal');
$('expand-map-btn').onclick = () => openOverlay('board-modal');
$('board-modal-close').onclick = () => closeOverlay('board-modal');

// =============================================================== 2. WAR TABLE CANVAS (PAN / ZOOM / BEACON)
const SPOT = 0.004;
function spotPolygon([x, y]) {
  const dy = SPOT * (canvas.width / canvas.height);
  return [[x - SPOT, y - dy], [x + SPOT, y - dy], [x + SPOT, y + dy], [x - SPOT, y + dy]];
}
function setSpot(p) {
  spot = p;
  points = spotPolygon(p);
  closed = true;
  shapeChanged();
}

function clampPan() {
  const maxOffset = Math.max(0, 1 - 1 / viewZoom);
  viewPanX = Math.max(0, Math.min(maxOffset, viewPanX));
  viewPanY = Math.max(0, Math.min(maxOffset, viewPanY));
}
function setZoom(next, focusU = 0.5, focusV = 0.5) {
  const prev = viewZoom;
  viewZoom = Math.max(1, Math.min(2.6, next));
  if (viewZoom <= 1.01) { viewZoom = 1; viewPanX = 0; viewPanY = 0; }
  else {
    const worldX = viewPanX + focusU / prev;
    const worldY = viewPanY + focusV / prev;
    viewPanX = worldX - focusU / viewZoom;
    viewPanY = worldY - focusV / viewZoom;
    clampPan();
  }
  $('zoom-reset').textContent = viewZoom === 1 ? '1×' : `${viewZoom.toFixed(1)}×`;
  redraw();
}
$('zoom-in').onclick = () => setZoom(viewZoom * 1.3);
$('zoom-out').onclick = () => setZoom(viewZoom / 1.3);
$('zoom-reset').onclick = () => setZoom(1);

// Transform between normalised board [0..1] (y south->north) and canvas pixel coordinates
function toCanvas([x, y]) {
  const sy = 1 - y;
  return [(x - viewPanX) * viewZoom * canvas.width, (sy - viewPanY) * viewZoom * canvas.height];
}
function canvasPoint(event) {
  const rect = canvas.getBoundingClientRect();
  const u = (event.clientX - rect.left) / rect.width;
  const v = (event.clientY - rect.top) / rect.height;
  const x = viewPanX + u / viewZoom;
  const sy = viewPanY + v / viewZoom;
  return [Math.max(0.005, Math.min(0.995, x)), Math.max(0.005, Math.min(0.995, 1 - sy))];
}

function randomPoint() {
  const r = regions[Math.floor(Math.random() * regions.length)];
  const a = Math.random() * 2 * Math.PI, d = Math.sqrt(Math.random()) * 0.9 * r.radius;
  return [Math.min(.98, Math.max(.02, r.center[0] + Math.cos(a) * d)),
    Math.min(.98, Math.max(.02, r.center[1] + Math.sin(a) * d * (canvas.width / canvas.height)))];
}
async function drawRandomSpot() {
  try {
    const r = await fetch('/api/random-spot');
    if (r.ok) return (await r.json()).point;
  } catch (e) { /* offline fallback */ }
  return randomPoint();
}
function randomSpot() {
  points = []; closed = false; spot = null;
  randomMode = true;
  markRegionChip(null);
  shapeChanged();
}
function leaveRandom() { randomMode = false; }

function redraw() { drawMap(); drawRandomBadge(); }
function drawMap() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  if (mapImage.complete && mapImage.naturalWidth) {
    const sx = viewPanX * mapImage.naturalWidth;
    const sy = viewPanY * mapImage.naturalHeight;
    const sw = mapImage.naturalWidth / viewZoom;
    const sh = mapImage.naturalHeight / viewZoom;
    ctx.drawImage(mapImage, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height);
  }

  // Highlight hovered Quick-Pick realm right on Middle-earth!
  if (hoveredRegionId && !randomMode) {
    const r = regions.find((x) => x.id === hoveredRegionId);
    if (r) {
      const [rx, ry] = toCanvas(r.center);
      const rad = Math.max(24, r.radius * canvas.width * viewZoom * 0.62);
      ctx.save();
      ctx.beginPath();
      ctx.arc(rx, ry, rad, 0, 2 * Math.PI);
      ctx.fillStyle = 'rgba(240, 199, 90, 0.16)';
      ctx.fill();
      ctx.lineWidth = 2;
      ctx.setLineDash([6, 4]);
      ctx.strokeStyle = 'rgba(248, 228, 168, 0.9)';
      ctx.stroke();
      ctx.restore();
    }
  }

  if (spot) {
    const [px, py] = toCanvas(spot);
    ctx.save();
    ctx.beginPath();
    ctx.arc(px, py, 20, 0, 2 * Math.PI);
    ctx.fillStyle = 'rgba(235, 178, 72, 0.22)';
    ctx.fill();
    ctx.lineWidth = 1.8;
    ctx.strokeStyle = 'rgba(247, 226, 164, 0.85)';
    ctx.stroke();

    ctx.shadowColor = 'rgba(0,0,0,.75)';
    ctx.shadowBlur = 12;
    const grad = ctx.createLinearGradient(px - 10, py - 38, px + 10, py - 8);
    grad.addColorStop(0, '#fae4a2');
    grad.addColorStop(0.55, '#d9a43e');
    grad.addColorStop(1, '#9c681c');
    ctx.fillStyle = grad;
    ctx.strokeStyle = '#241809';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(px, py);
    ctx.bezierCurveTo(px - 15, py - 19, px - 11, py - 37, px, py - 37);
    ctx.bezierCurveTo(px + 11, py - 37, px + 15, py - 19, px, py);
    ctx.fill();
    ctx.stroke();

    ctx.shadowBlur = 0;
    ctx.beginPath();
    ctx.arc(px, py - 26, 4.8, 0, 2 * Math.PI);
    ctx.fillStyle = '#241809';
    ctx.fill();
    ctx.beginPath();
    ctx.arc(px, py - 26, 2.1, 0, 2 * Math.PI);
    ctx.fillStyle = '#f49f3a';
    ctx.fill();
    ctx.restore();
    return;
  }

  if (!points.length) return;
  ctx.save();
  ctx.lineWidth = 3;
  ctx.lineJoin = 'round';
  ctx.strokeStyle = '#f0c75a';
  ctx.fillStyle = 'rgba(240, 199, 90, 0.22)';
  ctx.shadowColor = 'rgba(0,0,0,.65)';
  ctx.shadowBlur = 6;
  ctx.beginPath();
  points.forEach((p, i) => { const [px, py] = toCanvas(p); i ? ctx.lineTo(px, py) : ctx.moveTo(px, py); });
  if (closed) { ctx.closePath(); ctx.fill(); }
  ctx.stroke();
  ctx.shadowBlur = 0;
  points.forEach((p, i) => {
    const [px, py] = toCanvas(p);
    ctx.beginPath();
    ctx.arc(px, py, i === 0 && !closed && hoverFirst ? 9 : 5, 0, 2 * Math.PI);
    ctx.fillStyle = i === 0 ? '#fff4cf' : '#f0c75a';
    ctx.fill();
    ctx.strokeStyle = '#241809';
    ctx.lineWidth = 1.6;
    ctx.stroke();
  });
  ctx.restore();
}

function nearFirst([x, y]) {
  if (points.length < 3) return false;
  const [px, py] = toCanvas([x, y]);
  const [fx, fy] = toCanvas(points[0]);
  return Math.hypot(px - fx, py - fy) < 16;
}

function nearestRegionAt([x, y]) {
  if (!regions.length) return null;
  const aspect = canvas.height / canvas.width;
  let best = null;
  for (const r of regions) {
    const d = Math.hypot(x - r.center[0], (y - r.center[1]) * aspect);
    const ratio = d / Math.max(r.radius * 1.45, 0.045);
    if (ratio <= 1 && (!best || ratio < best.ratio)) best = { r, ratio };
  }
  return best ? best.r : null;
}

canvas.addEventListener('contextmenu', (e) => e.preventDefault());
canvas.addEventListener('wheel', (e) => {
  e.preventDefault();
  const rect = canvas.getBoundingClientRect();
  const u = (e.clientX - rect.left) / rect.width;
  const v = (e.clientY - rect.top) / rect.height;
  setZoom(viewZoom * (e.deltaY < 0 ? 1.18 : 1 / 1.18), u, v);
}, { passive: false });

canvas.addEventListener('pointerdown', (e) => {
  if ((e.button === 2 || e.button === 1) && viewZoom > 1) {
    panDrag = { x: e.clientX, y: e.clientY, px: viewPanX, py: viewPanY };
    $('canvas-wrap').classList.add('panning');
    canvas.setPointerCapture(e.pointerId);
  }
});
canvas.addEventListener('pointermove', (e) => {
  if (panDrag) {
    const rect = canvas.getBoundingClientRect();
    viewPanX = panDrag.px - (e.clientX - panDrag.x) / (rect.width * viewZoom);
    viewPanY = panDrag.py - (e.clientY - panDrag.y) / (rect.height * viewZoom);
    clampPan();
    redraw();
    return;
  }
  const pt = canvasPoint(e);
  const h = !closed && nearFirst(pt);
  if (h !== hoverFirst) { hoverFirst = h; redraw(); }
  const badge = $('board-hover');
  if (badge && !randomMode && regions.length) {
    const r = nearestRegionAt(pt);
    badge.textContent = r ? r.name : 'The wilds';
    badge.classList.remove('hidden');
  }
});
const endPan = () => { panDrag = null; $('canvas-wrap').classList.remove('panning'); };
canvas.addEventListener('pointerup', endPan);
canvas.addEventListener('pointercancel', endPan);
canvas.addEventListener('mouseleave', () => { endPan(); $('board-hover')?.classList.add('hidden'); });

canvas.addEventListener('click', (event) => {
  if (event.button !== 0) return;
  leaveRandom();
  if (state.pick === 'point') { markRegionChip(null); setSpot(canvasPoint(event)); return; }
  if (closed) return;
  const p = canvasPoint(event);
  if (nearFirst(p)) { closeShape(); return; }
  points.push(p);
  shapeChanged();
});

function closeShape() { if (points.length < 3) return; closed = true; shapeChanged(); }
function clearShape(toRandom) {
  points = []; closed = false; spot = null; markRegionChip(null);
  if (toRandom) { randomMode = true; } else { leaveRandom(); }
  shapeChanged();
}
function undoPoint() { if (spot) { clearShape(true); return; } if (closed) closed = false; else points.pop(); shapeChanged(); }

$('clear-polygon').onclick = () => clearShape(state.pick === 'point');
$('random-spot').onclick = randomSpot;
$('undo-point').onclick = undoPoint;
$('close-shape').onclick = closeShape;

let coverageTimer = null;
const isReady = () => randomMode || (closed && points.length >= 3);
function drawRandomBadge() {
  if (!randomMode) return;
  ctx.save();
  ctx.fillStyle = 'rgba(12, 10, 8, .64)';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.strokeStyle = 'rgba(231, 194, 104, .38)';
  ctx.lineWidth = 2;
  ctx.strokeRect(canvas.width / 2 - 280, canvas.height / 2 - 74, 560, 140);
  ctx.font = '600 54px Georgia, serif';
  ctx.textAlign = 'center';
  ctx.fillStyle = '#f0c75a';
  ctx.fillText('Random', canvas.width / 2, canvas.height / 2 - 4);
  ctx.font = '20px Georgia, serif';
  ctx.fillStyle = '#e8dcc0';
  ctx.fillText('a spot is drawn when you forge - a new one for every map', canvas.width / 2, canvas.height / 2 + 36);
  ctx.restore();
}

function shapeChanged() {
  redraw();
  const ready = isReady();
  $('create-btn').disabled = !ready;
  $('random-spot').classList.toggle('on', randomMode);
  const pointMode = state.pick === 'point';
  $('close-shape').classList.toggle('hidden', pointMode);
  $('close-shape').disabled = closed || points.length < 3;
  $('undo-point').disabled = !points.length;
  $('canvas-hint').textContent = randomMode ? 'Random spot (default) — click a realm or the map to pin a location'
    : spot ? 'Beacon set — click elsewhere to move it (scroll to zoom)'
    : pointMode ? 'Click anywhere on Middle-earth to pin a spot'
      : closed ? `Area closed (${points.length} points)`
        : points.length ? `${points.length} point${points.length > 1 ? 's' : ''} — click first point or press Enter to close`
          : 'Click corners to outline an area · press Enter to close';
  updateReadyNote();
  renderBlueprint();
  clearTimeout(coverageTimer);
  if (ready && !randomMode) coverageTimer = setTimeout(updateCoverage, 120);
  else { $('coverage').classList.add('hidden'); if (randomMode) { lastMix = []; syncRealm(); } }
}

function updateReadyNote() {
  const ready = isReady();
  const n = $('player-count') ? $('player-count').value : '4';
  const sym = $('sym-mode-tag') ? $('sym-mode-tag').textContent : 'Balanced';
  const modeTxt = state.layout === 'team' ? `Teams (${$('team-sizes').value.split(',').join(' v ')})` : 'FFA';
  if (randomMode) {
    $('ready-note').textContent = `Ready · Random spot · ${n}p ${modeTxt} · ${sym}`;
  } else if (ready) {
    const lead = lastMix.length ? lastMix[0].name : (spot ? 'Chosen spot' : 'Drawn area');
    $('ready-note').textContent = `Ready · ${lead} · ${n}p ${modeTxt} · ${sym}`;
  } else {
    $('ready-note').textContent = 'Finish closing your drawn area or click Random spot.';
  }
}

let lastMix = [];
// GENERATOR-BINDING-SYNC: Canonical fallback option rules (live copy fetched from GET /api/option-rules).
// Keep aligned with src/companion/option_rules.py and verify with `python tools/test_option_sync.py`.
let OPTION_RULES = {
  great_lake_clash: ['isthmus', 'bay', 'islands', 'island_chain'],
  inland_sea_water_clash: ['lake', 'lakes'],
  sea_landmasses: ['island_realm', 'inland_sea', 'islands', 'island_chain', 'coast', 'isthmus', 'bay'],
  mirror_look_min_terrain: 85,
  mirror_look_force_terrain: 90,
  size_cells: { small: 400, medium: 500, large: 600, huge: 720 },
  min_cells_base: 260,
  min_cells_per_player: 40,
  sites: {
    Outpost: { scope: 'both', note: 'Available on Surface and Underground maps.' },
    Inn: { scope: 'both', note: 'Both realms (Auto skips Inns underground unless you enter an explicit count).' },
    SignalFire: { scope: 'both', note: 'Available on Surface and Underground maps.' },
    ShipWright: { scope: 'surface', note: 'Surface only — requires a lake or sea shore.' },
  },
};
const SURFACE_ONLY_SEGS = new Set(['landform', 'rock', 'relief', 'landmass', 'water', 'atmosphere', 'roads', 'signature', 'look']);
const VISUAL_SCOPED_SEGS = new Set(['landform', 'landmass', 'water', 'atmosphere', 'cave']);
let bindingGuard = false;
let lastBindingUndo = null;

function withBindingsSuppressed(fn) {
  const prev = bindingGuard;
  bindingGuard = true;
  try { return fn(); } finally { bindingGuard = prev; }
}

function isUnevenTeams() {
  if (state.layout !== 'team') return false;
  const sizes = parseTeamSizes();
  return sizes.length > 1 && new Set(sizes).size > 1;
}

function captureControlSnapshot() {
  return {
    segs: { ...state },
    forest: $('forest')?.value,
    settlements: $('settlements')?.value,
    ruins: $('ruins')?.value,
    symTerrain: $('sym-terrain')?.value,
    aiExpansion: $('ai-expansion')?.value,
    baseLayout: $('base-layout')?.value,
    caveRules: $('cave-rules')?.value,
    towers: $('towers')?.value,
    sites: collectCounts('site-inputs'),
  };
}

function restoreControlSnapshot(snap) {
  if (!snap) return;
  withBindingsSuppressed(() => {
    Object.entries(snap.segs || {}).forEach(([k, v]) => {
      if (k === 'pick' || k === 'layout') return;
      if (document.querySelector(`.seg[data-name="${k}"] button[data-value="${v}"]`)) setSegRaw(k, v);
    });
    if ($('forest') && snap.forest !== undefined) { $('forest').value = snap.forest; refreshForest(); }
    if ($('settlements') && snap.settlements !== undefined) { $('settlements').value = snap.settlements; refreshSettlements(); }
    if ($('ruins') && snap.ruins !== undefined) { $('ruins').value = snap.ruins; refreshRuins(); }
    if ($('sym-terrain') && snap.symTerrain !== undefined) { $('sym-terrain').value = snap.symTerrain; refreshSym[0](); }
    if ($('ai-expansion') && snap.aiExpansion !== undefined) $('ai-expansion').value = snap.aiExpansion;
    if ($('base-layout') && snap.baseLayout !== undefined) $('base-layout').value = snap.baseLayout;
    if ($('cave-rules') && snap.caveRules !== undefined) $('cave-rules').value = snap.caveRules;
    if ($('towers') && snap.towers !== undefined) $('towers').value = snap.towers;
    document.querySelectorAll('#site-inputs input').forEach((i) => {
      const v = (snap.sites || {})[i.dataset.type];
      i.value = v === undefined || v === null ? '' : v;
    });
    syncBaseLayout();
    syncRealm();
    syncOverrides();
  });
  hideBindingBanner();
}

function showBindingBanner(messages, undoSnap) {
  const box = $('binding-banner');
  if (!box || !messages.length) return;
  lastBindingUndo = undoSnap || null;
  $('binding-msg').textContent = messages.join(' · ');
  $('binding-undo-btn').classList.toggle('hidden', !lastBindingUndo);
  box.classList.remove('hidden');
}

function hideBindingBanner() {
  lastBindingUndo = null;
  $('binding-banner')?.classList.add('hidden');
}

$('binding-undo-btn').onclick = () => { if (lastBindingUndo) restoreControlSnapshot(lastBindingUndo); };
$('binding-close-btn').onclick = hideBindingBanner;

function activeSurfaceSummary() {
  const active = [];
  ['landform', 'rock', 'relief', 'landmass', 'water', 'atmosphere', 'roads', 'signature', 'look'].forEach((k) => {
    if (state[k] && state[k] !== 'auto') active.push(segLabel(k));
  });
  if ($('forest') && parseInt($('forest').value, 10) >= 0) active.push('Forest');
  if ($('settlements') && parseInt($('settlements').value, 10) !== 100) active.push('Settlements');
  if ($('ruins') && parseInt($('ruins').value, 10) !== 100) active.push('Ruins');
  if ($('base-layout') && $('base-layout').value !== 'auto') active.push('Base layout');
  return active;
}

function clearSurfaceOverrides() {
  const cleared = [];
  ['landform', 'rock', 'relief', 'landmass', 'water', 'atmosphere', 'roads', 'signature', 'look'].forEach((k) => {
    if (state[k] && state[k] !== 'auto') { cleared.push(segLabel(k)); setSegRaw(k, 'auto'); }
  });
  if ($('forest') && parseInt($('forest').value, 10) >= 0) { cleared.push('Forest'); $('forest').value = -1; refreshForest(); }
  if ($('settlements') && parseInt($('settlements').value, 10) !== 100) { cleared.push('Settlements'); $('settlements').value = 100; refreshSettlements(); }
  if ($('ruins') && parseInt($('ruins').value, 10) !== 100) { cleared.push('Ruins'); $('ruins').value = 100; refreshRuins(); }
  if ($('base-layout') && $('base-layout').value !== 'auto') { cleared.push('Base layout'); $('base-layout').value = 'auto'; }
  const portInp = document.querySelector('#site-inputs input[data-type="ShipWright"]');
  if (portInp && parseInt(portInp.value, 10) > 0) { cleared.push('Ports'); portInp.value = ''; }
  return cleared;
}

function syncClashHints() {
  const glClash = new Set(OPTION_RULES.great_lake_clash || []);
  const isClash = new Set(OPTION_RULES.inland_sea_water_clash || []);
  const water = state.water;
  const mass = state.landmass;
  document.querySelectorAll('.seg[data-name="landmass"] button').forEach((b) => {
    const v = b.dataset.value;
    const clashGL = water === 'lake' && (glClash.has(v) || v === 'inland_sea');
    const clashLakes = water === 'lakes' && v === 'inland_sea';
    b.classList.toggle('clash-hint', clashGL || clashLakes);
    if (clashGL) b.title = `Surface only — clashes with Great lake (picking this switches Water to ${v === 'inland_sea' ? 'Auto' : 'Rivers & lakes'})`;
    else if (clashLakes) b.title = 'Surface only — clashes with Rivers & lakes (picking this switches Water to Auto)';
    else if (v !== 'auto') b.title = 'Surface only — selecting sets Realm to Surface';
    else b.title = 'Works in both Surface and Underground maps';
  });
  document.querySelectorAll('.seg[data-name="water"] button').forEach((b) => {
    const v = b.dataset.value;
    const clash = (v === 'lake' && (glClash.has(mass) || mass === 'inland_sea')) || (isClash.has(v) && mass === 'inland_sea');
    b.classList.toggle('clash-hint', clash);
    if (clash) b.title = `Surface only — clashes with ${segLabel('landmass')} (picking this resets Land and sea to Auto)`;
    else if (v !== 'auto') b.title = 'Surface only — selecting sets Realm to Surface';
    else b.title = 'Works in both Surface and Underground maps';
  });
}

function syncMapSizeNote() {
  const note = $('map-size-note');
  if (!note) return;
  const players = parseInt($('player-count')?.value || '4', 10);
  const cells = (OPTION_RULES.size_cells || {})[state.map_size];
  const least = (OPTION_RULES.min_cells_base || 260) + (OPTION_RULES.min_cells_per_player || 40) * players;
  if (cells && cells < least) {
    note.textContent = `Note: ${players} players need at least ${least} cells — the generator will expand ${segLabel('map_size')} to ${least} cells.`;
    note.classList.remove('hidden');
  } else {
    note.textContent = '';
    note.classList.add('hidden');
  }
}

function syncRealm() {
  const realm = state.realm;
  const below = realm === 'underground';
  const surface = realm === 'surface';
  const caveRow = $('cave-row');
  if (caveRow) {
    caveRow.classList.remove('hidden');
    caveRow.classList.toggle('inactive', surface);
  }
  const caveRulesRow = $('cave-rules-row');
  if (caveRulesRow) {
    caveRulesRow.classList.remove('hidden');
    caveRulesRow.classList.toggle('inactive', surface);
  }
  if ($('cave-help')) {
    $('cave-help').textContent = below
      ? 'Active: shapes the heart of the underground delving.'
      : (surface
        ? 'Underground only — paused on Surface. Pick any cavern variant to switch Realm to Underground halls.'
        : 'Underground only — used if Auto goes underground, or pick one to switch Realm to Underground halls.');
  }
  document.querySelectorAll('.surface-only').forEach((f) => {
    f.classList.toggle('inactive', below);
    f.querySelectorAll('button:not(.tip), input, select').forEach((el) => { el.disabled = false; });
  });
  const lookField = $('look-field');
  if (lookField) {
    const uneven = isUnevenTeams();
    const lowSym = parseInt($('sym-terrain')?.value || '60', 10) < (OPTION_RULES.mirror_look_min_terrain || 85);
    lookField.classList.toggle('inactive', below || uneven || lowSym);
  }
  document.querySelectorAll('.underground-note').forEach((n) => n.classList.toggle('hidden', !below));
}

async function updateCoverage() {
  try {
    const res = await fetch('/api/coverage', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ polygon: points }) });
    const mix = await res.json();
    lastMix = mix;
    syncRealm();
    const loreEl = $('region-lore');
    if (!mix.length) {
      $('coverage-bar').innerHTML = '';
      $('coverage-legend').innerHTML = '<span>Outside the known regions: the wilds (neutral country).</span>';
      if (loreEl) loreEl.classList.add('hidden');
    } else {
      renderMix(mix, 'coverage-bar', 'coverage-legend');
      const lead = regions.find((r) => r.id === mix[0].id);
      if (loreEl && lead && lead.lore) { loreEl.textContent = lead.lore; loreEl.classList.remove('hidden'); }
      else if (loreEl) loreEl.classList.add('hidden');
    }
    $('coverage').querySelector('.label').textContent = spot ? 'This spot is' : 'This shape covers';
    showWhatsHere();
    updateReadyNote();
    renderBlueprint();
    $('coverage').classList.remove('hidden');
  } catch (_) {}
}

async function showWhatsHere() {
  const box = $('whats-here');
  let pt = spot;
  if (!pt && points.length >= 3) {
    pt = [points.reduce((a, p) => a + p[0], 0) / points.length, points.reduce((a, p) => a + p[1], 0) / points.length];
  }
  if (!pt) { box.textContent = ''; return; }
  try {
    const r = await fetch(`/api/whats-here?x=${pt[0].toFixed(4)}&y=${pt[1].toFixed(4)}`);
    box.textContent = r.ok ? `Around ${spot ? 'here' : 'its middle'}: ${(await r.json()).text}` : '';
  } catch (_) { box.textContent = ''; }
}

function renderMix(mix, barId, legendId) {
  $(barId).innerHTML = mix.map((r) => `<i style="width:${(r.share * 100).toFixed(1)}%;background:${r.color}" title="${r.name}"></i>`).join('');
  $(legendId).innerHTML = mix.filter((r) => r.share >= 0.02)
    .map((r) => `<span><i class="sw" style="background:${r.color}"></i><b>${r.name}</b> ${Math.round(r.share * 100)}%</span>`).join('');
}

function regionPolygon(r) {
  const rad = r.radius * 0.5, out = [];
  for (let k = 0; k < 12; k++) {
    const a = (k / 12) * 2 * Math.PI;
    const wob = 1 + 0.12 * Math.sin(a * 3 + r.center[0] * 10);
    out.push([Math.min(1, Math.max(0, r.center[0] + Math.cos(a) * rad * wob)),
      Math.min(1, Math.max(0, r.center[1] + Math.sin(a) * rad * wob))]);
  }
  return out;
}
function markRegionChip(id) {
  document.querySelectorAll('#region-chips .chip').forEach((c) => c.classList.toggle('on', c.dataset.id === id));
}
function pickRegion(id) {
  const r = regions.find((x) => x.id === id);
  if (!r) return;
  leaveRandom();
  if (state.pick === 'point') { setSpot([r.center[0], r.center[1]]); markRegionChip(id); return; }
  spot = null;
  points = regionPolygon(r);
  closed = true;
  markRegionChip(id);
  shapeChanged();
}

// =============================================================== 3. MATCH HUD & VISUAL SCULPTOR
function paintRange(input) {
  const min = parseFloat(input.min || '0');
  const max = parseFloat(input.max || '100');
  const val = parseFloat(input.value || '0');
  const pct = max > min ? ((val - min) / (max - min)) * 100 : 0;
  input.style.setProperty('--pct', `${Math.max(0, Math.min(100, pct)).toFixed(1)}%`);
}

function buildSegs() {
  withBindingsSuppressed(() => {
    document.querySelectorAll('.seg').forEach((seg) => {
      const name = seg.dataset.name;
      const iconGroup = seg.dataset.icons;
      const segScope = seg.dataset.scope || '';
      const opts = seg.dataset.options.split(',').map((o) => o.split(':'));
      seg.innerHTML = '';
      opts.forEach(([value, label]) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.dataset.value = value;
        const ico = iconGroup && window.ForgeIcons ? window.ForgeIcons.iconFor(iconGroup, value) : '';
        let scopeTag = '';
        if (VISUAL_SCOPED_SEGS.has(name) && segScope) {
          if (value === 'auto' && segScope !== 'underground') {
            scopeTag = '<em class="opt-scope both">Both</em>';
            b.title = 'Adapts to Surface or Underground';
          } else if (segScope === 'surface') {
            scopeTag = '<em class="opt-scope surface">Surf</em>';
            b.title = 'Surface only — selecting sets Realm to Surface';
          } else if (segScope === 'underground') {
            scopeTag = '<em class="opt-scope underground">Undg</em>';
            b.title = value === 'auto' ? 'Underground only — picks a cavern type automatically' : 'Underground only — selecting sets Realm to Underground halls';
          }
        }
        b.innerHTML = `${ico}<span class="opt-lbl">${escapeHtml(label)}</span>${scopeTag}`;
        b.onclick = () => setSeg(name, value, true);
        seg.appendChild(b);
      });
      setSegRaw(name, opts[0][0]);
    });
  });
}

function setSegRaw(name, value) {
  state[name] = value;
  document.querySelectorAll(`.seg[data-name="${name}"] button`).forEach((b) => b.classList.toggle('on', b.dataset.value === value));
  if (name === 'layout') {
    $('team-row').classList.toggle('hidden', value !== 'team');
    syncTeams();
  }
  if (name === 'landform') $('landform-help').textContent = LANDFORM_HELP[value] || LANDFORM_HELP.auto;
  if (name === 'realm') syncRealm();
  if (name === 'pick' && typeof shapeChanged === 'function' && canvas) {
    if (value === 'point' && points.length && !spot) clearShape(true);
    else if (value === 'area' && (spot || randomMode)) clearShape(false);
    else shapeChanged();
  }
}

function setSeg(name, value, isUser = false) {
  const snap = (isUser && !bindingGuard) ? captureControlSnapshot() : null;
  const prevWater = state.water;
  const prevMass = state.landmass;
  const prevMassLbl = prevMass && prevMass !== 'auto' ? segLabel('landmass') : '';
  const prevCave = state.cave;
  setSegRaw(name, value);
  if (isUser && !bindingGuard) {
    const notes = [];
    const chosenLabel = segLabel(name);
    const glClash = new Set(OPTION_RULES.great_lake_clash || []);
    const isClash = new Set(OPTION_RULES.inland_sea_water_clash || []);

    // 1. Surface-only option forces Realm -> Surface (and resets Caverns)
    if (SURFACE_ONLY_SEGS.has(name) && value !== 'auto' && state.realm !== 'surface') {
      setSegRaw('realm', 'surface');
      const clearedCave = prevCave && prevCave !== 'auto';
      if (clearedCave) setSegRaw('cave', 'auto');
      notes.push(`Realm set to Surface${clearedCave ? ' (cleared Caverns)' : ''} — ${chosenLabel} is Surface only.`);
    }
    // 2. Underground-only Caverns option forces Realm -> Underground halls (and clears incompatible surface choices)
    if (name === 'cave' && value !== 'auto' && state.realm !== 'underground') {
      const cleared = clearSurfaceOverrides();
      setSegRaw('realm', 'underground');
      notes.push(`Realm set to Underground halls${cleared.length ? ` (reset ${cleared.slice(0, 3).join(', ')}${cleared.length > 3 ? '…' : ''} to Auto)` : ''} — ${chosenLabel} is Underground only.`);
    }
    // 3. Explicit Realm switches explain paused/reset options
    if (name === 'realm' && value === 'underground') {
      const paused = activeSurfaceSummary();
      if (paused.length) {
        notes.push(`Paused Surface-only settings (${paused.slice(0, 3).join(', ')}${paused.length > 3 ? '…' : ''}) while Underground halls is active.`);
      }
    }
    if (name === 'realm' && value === 'surface' && prevCave && prevCave !== 'auto') {
      setSegRaw('cave', 'auto');
      notes.push('Caverns reset to Auto — Surface maps do not use cavern variants.');
    }
    // 4. Great lake / Inland sea vs Land and sea clashes (landmass.GREAT_LAKE_CLASH & landmass.py:79-82)
    if (name === 'water' && value === 'lake' && (glClash.has(prevMass) || prevMass === 'inland_sea')) {
      setSegRaw('landmass', 'auto');
      notes.push(`Land and sea set to Auto — Great lake fills the center and clashes with ${prevMassLbl}.`);
    }
    if (name === 'water' && value === 'lakes' && prevMass === 'inland_sea') {
      setSegRaw('landmass', 'auto');
      notes.push('Land and sea set to Auto — Rivers & lakes clashes with Inland sea.');
    }
    if (name === 'landmass' && glClash.has(value) && prevWater === 'lake') {
      setSegRaw('water', 'lakes');
      notes.push(`Water switched to Rivers & lakes — Great lake cannot sit in the middle of ${chosenLabel}.`);
    }
    if (name === 'landmass' && value === 'inland_sea' && isClash.has(prevWater)) {
      setSegRaw('water', 'auto');
      notes.push('Water set to Auto — Inland sea already fills the map center with deep water.');
    }
    // 4b. Team Base layout vs Islands/Island chain & Crossed vs sea landmass (feat/fewer-rings)
    const curBL = $('base-layout')?.value || 'auto';
    if (name === 'landmass' && curBL !== 'auto' && state.layout === 'team') {
      if ((OPTION_RULES.island_team_clash || ['islands', 'island_chain']).includes(value)) {
        $('base-layout').value = 'auto';
        notes.push(`Base layout reset to Auto — ${chosenLabel} puts each team on its own island.`);
      } else if (curBL === 'crossed' && (OPTION_RULES.sea_landmasses || []).includes(value)) {
        $('base-layout').value = 'auto';
        notes.push(`Base layout reset to Auto — Crossed teams require open land (not ${chosenLabel}).`);
      }
    }
    if (name === 'landmass' && curBL === 'dice' && state.layout !== 'team' && value === 'inland_sea'
        && parseInt($('player-count')?.value || '4', 10) % 2 === 1) {
      $('base-layout').value = 'auto';
      notes.push('Base layout reset to Auto — odd-player Dice places a base in the middle where Inland sea sits.');
    }
    const rowsClash = OPTION_RULES.rows_landmass_clash || ['coast', 'bay', 'isthmus', 'island_realm', 'inland_sea'];
    if (name === 'landmass' && curBL === 'rows' && state.layout !== 'team' && rowsClash.includes(value)) {
      $('base-layout').value = 'auto';
      notes.push(`Base layout reset to Auto — Rows hugs two edges where ${chosenLabel} puts sea.`);
    }
    // 5. Mirrored look requires Terrain symmetry >= 85 and even shares (terrain.py:705)
    if (name === 'look' && value !== 'auto') {
      if (isUnevenTeams()) {
        setSegRaw('look', 'auto');
        notes.push('Mirrored look stays Auto — uneven teams have no mirrored shares.');
      } else if (parseInt($('sym-terrain').value, 10) < (OPTION_RULES.mirror_look_min_terrain || 85)) {
        const target = OPTION_RULES.mirror_look_force_terrain || 90;
        withBindingsSuppressed(() => { $('sym-terrain').value = target; refreshSym[0](); });
        notes.push(`Terrain symmetry raised to ${target} — Mirrored look requires Terrain symmetry ${OPTION_RULES.mirror_look_min_terrain || 85}+.`);
      }
    }
    if (notes.length) showBindingBanner(notes, snap);
  }
  syncRealm();
  syncOverrides();
}

function bindRange(id, outId, fmt, onUserChange) {
  const input = $(id), out = $(outId);
  const update = (isUser) => {
    const v = parseInt(input.value, 10);
    out.textContent = fmt(v);
    paintRange(input);
    if (id === 'player-count') syncHudPlayers();
    if (isUser && !bindingGuard && onUserChange) onUserChange(v);
    syncSymVisuals();
    syncRealm();
    syncOverrides();
  };
  input.addEventListener('input', () => update(true));
  update(false);
  return () => update(false);
}

const SYM = ['terrain', 'bases', 'lairs', 'sites'];
function syncSymVisuals() {
  if (!$('sym-terrain')) return;
  const vals = SYM.map((k) => parseInt($(`sym-${k}`).value, 10));
  const same = vals.every((v) => v === vals[0]);
  const preset = same && SYM_NAMES[vals[0]] ? vals[0] : null;
  document.querySelectorAll('#sym-presets .chip, #hud-sym-chips .chip').forEach((c) => {
    c.classList.toggle('on', preset !== null && parseInt(c.dataset.sym, 10) === preset);
  });
  const tag = $('sym-mode-tag');
  if (tag) tag.textContent = preset !== null ? SYM_NAMES[preset] : 'Custom';
  const radar = $('sym-radar-box');
  if (radar && window.ForgeIcons) radar.innerHTML = window.ForgeIcons.symmetryRadar(vals[0], vals[1], vals[2], vals[3]);
}

function syncHudPlayers() {
  const n = String($('player-count').value);
  document.querySelectorAll('#hud-players button').forEach((b) => b.classList.toggle('on', b.dataset.p === n));
}
document.querySelectorAll('#hud-players button').forEach((b) => {
  b.onclick = () => {
    $('player-count').value = b.dataset.p;
    refreshPlayers();
    syncTeams();
  };
});

const refreshPlayers = bindRange('player-count', 'players-out', (v) => v);
const refreshSym = SYM.map((k) => bindRange(`sym-${k}`, `sym-${k}-out`, (v) => v, (val) => {
  if (k === 'terrain' && val < (OPTION_RULES.mirror_look_min_terrain || 85) && state.look && state.look !== 'auto') {
    const snap = captureControlSnapshot();
    setSegRaw('look', 'auto');
    showBindingBanner([`Mirrored look reset to Auto — requires Terrain symmetry ${OPTION_RULES.mirror_look_min_terrain || 85}+.`], snap);
  }
}));
function setSymmetry(v) { SYM.forEach((k, i) => { $(`sym-${k}`).value = v; refreshSym[i](); }); }
document.querySelectorAll('#sym-presets .chip, #hud-sym-chips .chip').forEach((c) => {
  c.onclick = () => {
    withBindingsSuppressed(() => {
      setSymmetry(parseInt(c.dataset.sym, 10));
      setSegRaw('look', c.dataset.sym === '90' && !isUnevenTeams() ? 'mirrored' : 'auto');
    });
    syncRealm();
    syncOverrides();
  };
});
function enforceSurfaceSlider(label, active) {
  if (!active || state.realm === 'surface') return;
  const snap = captureControlSnapshot();
  setSegRaw('realm', 'surface');
  if (state.cave !== 'auto') setSegRaw('cave', 'auto');
  showBindingBanner([`Realm set to Surface — ${label} is Surface only.`], snap);
}
const refreshForest = bindRange('forest', 'forest-out', (v) => (v < 0 ? 'Auto' : `${v}%`), (v) => enforceSurfaceSlider('Forest cover', v >= 0));
const refreshGeography = bindRange('geography', 'geography-out', (v) => v);
const refreshSettlements = bindRange('settlements', 'settlements-out', (v) => `${v}%`, (v) => enforceSurfaceSlider('Settlements', v !== 100));
const refreshRuins = bindRange('ruins', 'ruins-out', (v) => `${v}%`, (v) => enforceSurfaceSlider('Ruins & lore', v !== 100));
$('player-count').addEventListener('input', syncTeams);

// Quick camera chips
document.querySelectorAll('.cam-chips .chip').forEach((c) => {
  c.onclick = () => { $('camera-height').value = c.dataset.cam; syncOverrides(); };
});

// Batch stepper
function updateForgeLabel() {
  const n = Math.max(1, Math.min(10, parseInt($('variations').value, 10) || 1));
  const span = $('create-btn').querySelector('span');
  if (span) span.textContent = n > 1 ? `Forge ${n} maps` : 'Forge map';
}
$('var-dec').onclick = () => { $('variations').value = Math.max(1, (parseInt($('variations').value, 10) || 1) - 1); updateForgeLabel(); };
$('var-inc').onclick = () => { $('variations').value = Math.min(10, (parseInt($('variations').value, 10) || 1) + 1); updateForgeLabel(); };
$('variations').addEventListener('input', updateForgeLabel);
$('variations').addEventListener('change', updateForgeLabel);

// Clickable active overrides bar (click X on any pill to revert ONLY that setting!)
function segLabel(name) {
  const on = document.querySelector(`.seg[data-name="${name}"] button.on`);
  if (!on) return state[name];
  const lbl = on.querySelector('.opt-lbl');
  return (lbl ? lbl.textContent : on.textContent).trim();
}
function syncOverrides() {
  if (!$('override-bar')) return;
  const tabs = { terrain: [], water: [], world: [], balance: [], objectives: [] };
  const pills = [];
  const push = (tab, label, val, resetFn) => {
    tabs[tab].push(label);
    pills.push({ label, val, resetFn });
  };

  if (state.realm !== 'underground') {
    if (state.landform && state.landform !== 'auto') push('terrain', 'Landform', segLabel('landform'), () => setSeg('landform', 'auto'));
    if (state.rock && state.rock !== 'auto') push('terrain', 'Rock', segLabel('rock'), () => setSeg('rock', 'auto'));
    if (state.relief && state.relief !== 'auto') push('terrain', 'Relief', segLabel('relief'), () => setSeg('relief', 'auto'));
    const f = parseInt($('forest').value, 10);
    if (f >= 0) push('terrain', 'Forest', `${f}%`, () => { $('forest').value = -1; refreshForest(); });

    if (state.landmass && state.landmass !== 'auto') push('water', 'Land & sea', segLabel('landmass'), () => setSeg('landmass', 'auto'));
    if (state.water && state.water !== 'auto') push('water', 'Water', segLabel('water'), () => setSeg('water', 'auto'));
  }
  if (state.map_size && state.map_size !== 'auto') push('water', 'Size', segLabel('map_size'), () => setSeg('map_size', 'auto'));

  if (state.realm && state.realm !== 'auto') push('world', 'Realm', segLabel('realm'), () => setSeg('realm', 'auto'));
  if (state.realm !== 'surface' && state.cave && state.cave !== 'auto') push('world', 'Caverns', segLabel('cave'), () => setSeg('cave', 'auto'));
  if (state.realm !== 'surface' && $('cave-rules') && $('cave-rules').value === 'off') push('world', 'Cave rules', 'Off', () => { $('cave-rules').value = 'on'; syncOverrides(); });
  if (state.realm !== 'underground') {
    if (state.atmosphere && state.atmosphere !== 'auto') push('world', 'Sky', segLabel('atmosphere'), () => setSeg('atmosphere', 'auto'));
    if (state.roads && state.roads !== 'auto') push('world', 'Roads', segLabel('roads'), () => setSeg('roads', 'auto'));
    if (state.signature && state.signature !== 'auto') push('world', 'Signature places', segLabel('signature'), () => setSeg('signature', 'auto'));
    const st = parseInt($('settlements').value, 10);
    if (st !== 100) push('world', 'Settlements', `${st}%`, () => { $('settlements').value = 100; refreshSettlements(); });
    const ru = parseInt($('ruins').value, 10);
    if (ru !== 100) push('world', 'Ruins', `${ru}%`, () => { $('ruins').value = 100; refreshRuins(); });
  }

  const symVals = SYM.map((k) => parseInt($(`sym-${k}`).value, 10));
  if (symVals.some((v) => v !== 60)) {
    const mode = $('sym-mode-tag')?.textContent || 'Custom';
    push('balance', 'Symmetry', mode === 'Custom' ? symVals.join('/') : mode, () => { setSymmetry(60); setSeg('look', 'auto'); });
  }
  if (state.look && state.look !== 'auto') push('balance', 'Look', segLabel('look'), () => setSeg('look', 'auto'));
  if ($('base-layout') && $('base-layout').value !== 'auto' && state.realm !== 'underground') {
    const blOpt = $('base-layout').selectedOptions[0];
    push('balance', 'Base layout', blOpt ? blOpt.textContent.trim() : $('base-layout').value, () => { $('base-layout').value = 'auto'; syncOverrides(); });
  }
  const geo = parseInt($('geography').value, 10);
  if (geo !== 50) push('balance', 'Geography', `${geo}`, () => { $('geography').value = 50; refreshGeography(); });
  if ($('underdog') && !$('underdog-row').classList.contains('hidden') && $('underdog').value !== 'auto') {
    push('balance', 'Smaller side', $('underdog').value, () => { $('underdog').value = 'auto'; syncOverrides(); });
  }

  if ($('farm-min').value !== '6') push('objectives', 'Farms', $('farm-min').value, () => { $('farm-min').value = '6'; syncOverrides(); });
  if ($('ai-expansion').value !== 'on') push('objectives', 'AI fortresses', 'Off', () => { $('ai-expansion').value = 'on'; syncOverrides(); });
  if ($('max-lairs').value !== '16' && $('max-lairs').value !== '') push('objectives', 'Max lairs', $('max-lairs').value, () => { $('max-lairs').value = '16'; syncOverrides(); });
  if ($('nests').value !== 'auto') push('objectives', 'Nests', $('nests').value, () => { $('nests').value = 'auto'; syncOverrides(); });
  if ($('max-nests').value !== '4') push('objectives', 'Max nests', $('max-nests').value, () => { $('max-nests').value = '4'; syncOverrides(); });
  if (state.realm !== 'underground' && $('towers') && $('towers').value !== 'auto') push('objectives', 'Towers', $('towers').value === '0' ? 'None' : $('towers').value, () => { $('towers').value = 'auto'; syncOverrides(); });
  const lairC = Object.keys(collectCounts('lair-inputs')).length;
  const siteC = Object.keys(collectCounts('site-inputs')).length;
  if (lairC) push('objectives', 'Lair counts', `${lairC} set`, () => { document.querySelectorAll('#lair-inputs input').forEach((i) => { i.value = ''; }); syncOverrides(); });
  if (siteC) push('objectives', 'Site counts', `${siteC} set`, () => { document.querySelectorAll('#site-inputs input').forEach((i) => { i.value = ''; }); syncOverrides(); });
  if ($('seed-input').value.trim()) push('objectives', 'Seed', $('seed-input').value.trim(), () => { $('seed-input').value = ''; syncOverrides(); });
  if ($('camera-height').value.trim()) push('objectives', 'Camera', $('camera-height').value.trim(), () => { $('camera-height').value = ''; syncOverrides(); });

  Object.entries(tabs).forEach(([tab, items]) => {
    const dot = document.querySelector(`.tab-dot[data-dot="${tab}"]`);
    if (dot) dot.classList.toggle('hidden', items.length === 0);
  });

  const badge = $('override-pill');
  badge.textContent = String(pills.length);
  badge.classList.toggle('hidden', pills.length === 0);

  const bar = $('override-bar');
  bar.classList.toggle('hidden', pills.length === 0);
  bar.innerHTML = '';
  pills.slice(0, 8).forEach((p) => {
    const el = document.createElement('span');
    el.className = 'ov-pill';
    el.innerHTML = `<span>${escapeHtml(p.label)}: <b>${escapeHtml(p.val)}</b></span><button type="button" aria-label="Reset ${escapeHtml(p.label)} to Auto" title="Reset to Auto">×</button>`;
    el.querySelector('button').onclick = () => p.resetFn();
    bar.appendChild(el);
  });
  if (pills.length > 8) {
    const more = document.createElement('span');
    more.className = 'ov-pill';
    more.textContent = `+${pills.length - 8} more`;
    bar.appendChild(more);
  }
  updateReadyNote();
  syncClashHints();
  syncMapSizeNote();
  renderBlueprint();
}

// Live Tactical Blueprint Canvas & Plain-English Forge Summary
function renderBlueprint() {
  if (!$('blueprint-canvas') || !window.ForgeBlueprint) return;
  const players = parseInt($('player-count')?.value || '4', 10);
  const teams = state.layout === 'team'
    ? ($('team-sizes')?.value || '').split(',').map((s) => parseInt(s.trim(), 10)).filter((x) => x > 0)
    : null;
  const leadReg = !randomMode && lastMix.length ? regions.find((r) => r.id === lastMix[0].id) : null;
  const seedRaw = ($('seed-input')?.value || '').trim();
  const lairReq = collectCounts('lair-inputs');
  const siteReq = collectCounts('site-inputs');
  const lairCount = Object.values(lairReq).reduce((a, b) => a + (Number(b) || 0), 0);
  const siteCount = Object.values(siteReq).reduce((a, b) => a + (Number(b) || 0), 0);
  const cfg = {
    players,
    layout: state.layout || 'ffa',
    teams,
    landmass: state.landmass || 'auto',
    landform: state.landform || 'auto',
    relief: state.relief || 'auto',
    water: state.water || 'auto',
    rock: state.rock || 'auto',
    realm: state.realm || 'auto',
    cave: state.cave || 'auto',
    atmosphere: state.atmosphere || 'auto',
    roads: state.roads || 'auto',
    signature: state.signature || 'auto',
    mapSize: state.map_size || 'auto',
    forest: parseInt($('forest')?.value ?? '-1', 10),
    settlements: parseInt($('settlements')?.value ?? '100', 10),
    ruins: parseInt($('ruins')?.value ?? '100', 10),
    underdog: $('underdog')?.value || 'auto',
    nests: $('nests')?.value || 'auto',
    symTerrain: parseInt($('sym-terrain')?.value || '60', 10),
    symBases: parseInt($('sym-bases')?.value || '60', 10),
    symLairs: parseInt($('sym-lairs')?.value || '60', 10),
    symSites: parseInt($('sym-sites')?.value || '60', 10),
    baseLayout: $('base-layout')?.value || 'auto',
    maxLairs: parseInt($('max-lairs')?.value || '16', 10),
    lairCount,
    siteCount,
    seed: seedRaw !== '' ? seedRaw : null,
    regionId: leadReg ? leadReg.id : null,
    regionName: leadReg ? leadReg.name : null,
    regionColor: leadReg ? leadReg.color : null,
  };
  const bpMeta = window.ForgeBlueprint.drawBlueprint($('blueprint-canvas'), cfg) || {};

  if ($('bp-seed-val')) $('bp-seed-val').textContent = seedRaw !== '' ? seedRaw : 'Auto (random)';
  if ($('bp-clear-seed')) $('bp-clear-seed').classList.toggle('hidden', seedRaw === '');

  const symName = $('sym-mode-tag')?.textContent || 'Balanced';
  const modeStr = teams && teams.length > 1 ? `Teams (${teams.join(' v ')})` : 'FFA';
  $('bp-match-pill').textContent = `${players}p ${modeStr} · ${symName}`;

  const worldBits = [];
  if (bpMeta.uncharted) {
    worldBits.push('All Auto · Uncharted');
  } else if (cfg.realm === 'underground') {
    worldBits.push('Underground halls');
    if (cfg.cave !== 'auto') worldBits.push(segLabel('cave'));
  } else {
    if (cfg.landform !== 'auto') worldBits.push(segLabel('landform'));
    if (cfg.landmass !== 'auto') worldBits.push(segLabel('landmass'));
    if (cfg.water !== 'auto') worldBits.push(segLabel('water'));
    if (cfg.atmosphere !== 'auto') worldBits.push(segLabel('atmosphere'));
    if (!worldBits.length) worldBits.push('Schematic preview');
  }
  const formNames = { ring: 'Ring', facing: 'Arcs', front: 'Front lines', staggered: 'Staggered', corners: 'Corner camps', camps: 'Team camps', mixed: 'Mixed', crossed: 'Crossed', free: 'Free', grid: 'Grid', dice: 'Dice', rows: 'Rows' };
  const showForm = !bpMeta.uncharted && (cfg.baseLayout && cfg.baseLayout !== 'auto');
  if (showForm && bpMeta.formation && formNames[bpMeta.formation]) worldBits.push(formNames[bpMeta.formation]);
  $('bp-world-pill').textContent = worldBits.join(' · ');
  const bpLeg = document.querySelector('.bp-legend');
  if (bpLeg) bpLeg.classList.toggle('hidden', !!bpMeta.uncharted);

  // Build plain-English summary sentence
  const uneven = teams && teams.length > 1 && new Set(teams).size > 1;
  const locTxt = randomMode ? 'a <b>secret random spot</b> in Middle-earth'
    : (lastMix.length ? `<b>${escapeHtml(lastMix[0].name)}</b>` : (spot ? 'your pinned Middle-earth spot' : 'your drawn Middle-earth area'));
  const sizeTxt = state.map_size && state.map_size !== 'auto' ? `${segLabel('map_size').split(' ')[0].toLowerCase()} ` : '';
  const realmTxt = cfg.realm === 'underground'
    ? `<b>Underground halls</b>${cfg.cave !== 'auto' ? ` (${escapeHtml(segLabel('cave'))})` : ''}`
    : `${cfg.landform === 'auto' ? 'region-matched terrain' : `<b>${escapeHtml(segLabel('landform'))}</b>`}`
      + `${cfg.landmass !== 'auto' ? ` on a <b>${escapeHtml(segLabel('landmass'))}</b>` : ''}`
      + `${cfg.water !== 'auto' ? ` with <b>${escapeHtml(segLabel('water'))}</b>` : ''}`
      + `${cfg.atmosphere !== 'auto' ? ` under <b>${escapeHtml(segLabel('atmosphere'))}</b>` : ''}`;
  const pocketTxt = uneven ? ' with a <b>fortified mountain pocket</b> for the smaller side' : '';
  const seedVal = $('seed-input')?.value.trim();
  const seedTxt = seedVal ? ` · fixed seed <b>${escapeHtml(seedVal)}</b>` : '';
  $('blueprint-summary').innerHTML = `Forging a <b>${players}-player ${escapeHtml(modeStr)}</b> ${sizeTxt}map featuring ${realmTxt}, `
    + `<b>${escapeHtml(symName)}</b> symmetry${pocketTxt}, drawn from ${locTxt}${seedTxt}.`;
}

['farm-min', 'ai-expansion', 'base-layout', 'cave-rules', 'towers', 'max-lairs', 'nests', 'max-nests', 'underdog', 'seed-input', 'camera-height', 'team-sizes'].forEach((id) => {
  const el = $(id);
  if (!el) return;
  const onChange = () => {
    if (id === 'cave-rules' && !bindingGuard && el.value === 'off' && state.realm === 'surface') {
      const snap = captureControlSnapshot();
      setSegRaw('realm', 'underground');
      syncRealm();
      showBindingBanner(['Realm set to Underground halls — Cave rules only apply to underground maps.'], snap);
    }
    if (id === 'towers' && !bindingGuard && el.value !== 'auto' && state.realm === 'underground') {
      const snap = captureControlSnapshot();
      setSegRaw('realm', 'surface');
      if (state.cave !== 'auto') setSegRaw('cave', 'auto');
      syncRealm();
      showBindingBanner(['Realm set to Surface — Garrison towers only spawn on Surface maps.'], snap);
    }
    if (id === 'ai-expansion' && !bindingGuard && el.value === 'off' && state.realm !== 'surface') {
      const snap = captureControlSnapshot();
      setSegRaw('realm', 'surface');
      if (state.cave !== 'auto') setSegRaw('cave', 'auto');
      syncRealm();
      showBindingBanner(['Realm set to Surface — AI fortresses only apply to Surface maps.'], snap);
    }
    if (id === 'base-layout' && !bindingGuard && el.value !== 'auto') {
      const snap = captureControlSnapshot();
      const notes = [];
      const val = el.value;
      const lbl = el.selectedOptions[0]?.textContent?.trim() || val;
      if (state.realm !== 'surface') {
        setSegRaw('realm', 'surface');
        if (state.cave !== 'auto') setSegRaw('cave', 'auto');
        notes.push(`Realm set to Surface — Base layout (${lbl}) is Surface only.`);
      }
      if (state.layout === 'team' && (OPTION_RULES.island_team_clash || ['islands', 'island_chain']).includes(state.landmass)) {
        const oldM = segLabel('landmass');
        setSegRaw('landmass', 'auto');
        notes.push(`Land and sea set to Auto — ${lbl} clashes with ${oldM}.`);
      }
      if (val === 'crossed' && (OPTION_RULES.sea_landmasses || []).includes(state.landmass)) {
        const oldM = segLabel('landmass');
        setSegRaw('landmass', 'continent');
        notes.push(`Land and sea set to Continent — Crossed teams require open land (not ${oldM}).`);
      }
      if (val === 'dice' && state.layout !== 'team' && state.landmass === 'inland_sea'
          && parseInt($('player-count')?.value || '4', 10) % 2 === 1) {
        setSegRaw('landmass', 'auto');
        notes.push('Land and sea set to Auto — odd-player Dice places a base in the middle where Inland sea sits.');
      }
      const rowsClash = OPTION_RULES.rows_landmass_clash || ['coast', 'bay', 'isthmus', 'island_realm', 'inland_sea'];
      if (val === 'rows' && state.layout !== 'team' && rowsClash.includes(state.landmass)) {
        const oldM = segLabel('landmass');
        setSegRaw('landmass', 'auto');
        notes.push(`Land and sea set to Auto — Rows requires open edges (not ${oldM}).`);
      }
      if (notes.length) { syncRealm(); showBindingBanner(notes, snap); }
    }
    syncOverrides();
  };
  el.addEventListener('change', onChange);
  el.addEventListener('input', onChange);
});

// Targeted per-tab shuffle & reset helpers
function rollSegs(names) {
  const pick = (xs) => xs[Math.floor(Math.random() * xs.length)];
  names.forEach((name) => {
    const opts = [...document.querySelectorAll(`.seg[data-name="${name}"] button`)].map((b) => b.dataset.value);
    if (opts.length) setSeg(name, pick(opts));
  });
}
$('roll-land-btn').onclick = () => {
  if (state.realm === 'underground') setSeg('realm', 'surface');
  rollSegs(['landform', 'rock', 'relief']);
  $('forest').value = Math.random() < .3 ? -1 : Math.floor(Math.random() * 101);
  refreshForest();
  syncOverrides();
};
$('reset-land-btn').onclick = () => {
  ['landform', 'rock', 'relief'].forEach((n) => setSeg(n, 'auto'));
  $('forest').value = -1; refreshForest();
  syncOverrides();
};
$('roll-world-btn').onclick = () => {
  rollSegs(['atmosphere', 'roads']);
  setSeg('signature', Math.random() < .7 ? 'auto' : 'more');      // (a roll never takes the places away)
  $('settlements').value = Math.floor(Math.random() * 31) * 10; refreshSettlements();
  $('ruins').value = Math.floor(Math.random() * 31) * 10; refreshRuins();
  syncOverrides();
};
$('reset-world-btn').onclick = () => {
  ['realm', 'cave', 'atmosphere', 'roads', 'signature'].forEach((n) => setSeg(n, 'auto'));
  if ($('cave-rules')) $('cave-rules').value = 'on';
  $('settlements').value = 100; refreshSettlements();
  $('ruins').value = 100; refreshRuins();
  syncOverrides();
};

function teamOptions(n) {
  const out = [];
  if (n % 2 === 0) out.push(`${n / 2},${n / 2}`);
  if (n % 3 === 0 && n >= 6) out.push(Array(3).fill(n / 3).join(','));
  if (n % 4 === 0 && n >= 8) out.push('2,2,2,2');
  if (n === 6 || n === 7) out.push(`${n - 2},2`);
  if (n === 8) out.push('5,3');
  if (n === 7 || n === 8) out.push(`3,${n - 5},2`);
  if (n >= 3) out.push(`${n - 1},1`);
  if (n >= 5 && n % 2 === 1) out.push(`${Math.ceil(n / 2)},${Math.floor(n / 2)}`);
  return [...new Set(out)];
}
function splitEvenly(total, numTeams) {
  const k = Math.max(2, Math.min(4, Math.min(numTeams, total)));
  const base = Math.floor(total / k);
  let rem = total - base * k;
  const out = [];
  for (let i = 0; i < k; i++) { out.push(base + (rem > 0 ? 1 : 0)); rem -= 1; }
  return out;
}
function parseTeamSizes() {
  return $('team-sizes').value.split(',').map((s) => parseInt(s.trim(), 10)).filter((x) => x > 0);
}
function renderTeamBuilder() {
  const sizes = parseTeamSizes();
  const n = parseInt($('player-count').value, 10);
  const k = Math.max(2, Math.min(4, sizes.length || 2));
  document.querySelectorAll('#team-count-strip button').forEach((b) => {
    const tc = parseInt(b.dataset.tc, 10);
    b.classList.toggle('on', tc === k);
  });
  const cols = (window.ForgeBlueprint && window.ForgeBlueprint.TEAM_COLORS) || PLAYER_COLORS;
  const host = $('team-cards');
  if (!host) return;
  host.innerHTML = '';
  const total = sizes.reduce((a, b) => a + b, 0);
  sizes.forEach((sz, idx) => {
    const col = cols[idx % cols.length];
    const card = document.createElement('div');
    card.className = 'team-card';
    card.style.setProperty('--tcol', col);
    const pips = Array.from({ length: Math.min(8, sz) }, () => '<i class="tc-pip"></i>').join('');
    card.innerHTML = `
      <div class="tc-info">
        <span class="tc-name">Team ${idx + 1}</span>
        <span class="tc-pips">${pips}</span>
      </div>
      <div class="tc-ctrl">
        <button type="button" class="ghost tc-dec" aria-label="Remove player from Team ${idx + 1}" ${sz <= 1 ? 'disabled' : ''}>&minus;</button>
        <span class="tc-num">${sz}</span>
        <button type="button" class="ghost tc-inc" aria-label="Add player to Team ${idx + 1}" ${total >= 8 && !sizes.some((v, j) => j !== idx && v > 1) ? 'disabled' : ''}>+</button>
      </div>`;
    card.querySelector('.tc-dec').onclick = () => {
      const next = [...sizes];
      if (next[idx] <= 1) return;
      next[idx] -= 1;
      const newSum = next.reduce((a, b) => a + b, 0);
      $('team-sizes').value = next.join(',');
      if (newSum >= 2 && newSum <= 8 && newSum !== n) {
        $('player-count').value = newSum;
        refreshPlayers();
      }
      syncTeams();
    };
    card.querySelector('.tc-inc').onclick = () => {
      const next = [...sizes];
      const curSum = next.reduce((a, b) => a + b, 0);
      if (curSum < 8) {
        next[idx] += 1;
      } else {
        // Borrow 1 from the largest other team that has > 1 player
        let donor = -1;
        next.forEach((v, j) => { if (j !== idx && v > 1 && (donor < 0 || v > next[donor])) donor = j; });
        if (donor < 0) return;
        next[donor] -= 1;
        next[idx] += 1;
      }
      const newSum = next.reduce((a, b) => a + b, 0);
      $('team-sizes').value = next.join(',');
      if (newSum >= 2 && newSum <= 8 && newSum !== n) {
        $('player-count').value = newSum;
        refreshPlayers();
      }
      syncTeams();
    };
    host.appendChild(card);
  });
}
document.querySelectorAll('#team-count-strip button').forEach((b) => {
  b.onclick = () => {
    const tc = parseInt(b.dataset.tc, 10);
    let n = parseInt($('player-count').value, 10);
    if (n < tc) { n = tc; $('player-count').value = n; refreshPlayers(); }
    $('team-sizes').value = splitEvenly(n, tc).join(',');
    syncTeams();
  };
});
function syncHudTeamPill() { renderTeamBuilder(); }
function syncTeams() {
  const n = parseInt($('player-count').value, 10);
  const opts = teamOptions(n);
  const cur = parseTeamSizes();
  const sum = cur.reduce((a, b) => a + b, 0);
  if ((sum !== n || cur.length < 2) && opts.length) {
    const wantedK = Math.max(2, Math.min(4, cur.length || 2));
    $('team-sizes').value = n >= wantedK ? splitEvenly(n, wantedK).join(',') : opts[0];
  }
  $('team-presets').innerHTML = opts.slice(0, 5).map((o) => `<button type="button" class="chip" data-teams="${o}">${o.split(',').join(' v ')}</button>`).join('');
  $('team-presets').querySelectorAll('.chip').forEach((c) => {
    c.onclick = () => { $('team-sizes').value = c.dataset.teams; renderTeamBuilder(); syncUnderdog(); syncOverrides(); };
  });
  renderTeamBuilder();
  syncUnderdog();
  syncOverrides();
}
$('team-sizes').addEventListener('input', () => {
  const sz = parseTeamSizes();
  const sum = sz.reduce((a, b) => a + b, 0);
  if (sz.length >= 2 && sum >= 2 && sum <= 8 && sum !== parseInt($('player-count').value, 10)) {
    $('player-count').value = sum;
    refreshPlayers();
  }
  renderTeamBuilder();
  syncUnderdog();
});
// Base layout: FFA patterns in FFA, Team patterns in Teams, and live player-count / lineup fit (feat/fewer-rings)
function syncBaseLayout() {
  const sel = $('base-layout');
  if (!sel) return;
  const team = state.layout === 'team';
  const n = parseInt($('player-count')?.value || '4', 10);
  const sizes = team ? parseTeamSizes() : [];
  const uneven = team && sizes.length > 1 && new Set(sizes).size > 1;
  const ffaGroup = $('base-layout-ffa');
  const teamGroup = $('base-layout-team');
  if (ffaGroup) { ffaGroup.hidden = team; ffaGroup.disabled = team; }
  if (teamGroup) { teamGroup.hidden = !team; teamGroup.disabled = !team; }

  const ffaFits = new Set(['ring']);
  if (n >= 3) ffaFits.add('free');
  if (n === 4 || n === 6 || n === 8) ffaFits.add('grid');
  if (n >= 4 && n <= 8) ffaFits.add('dice');
  if (n >= 4) ffaFits.add('rows');

  const teamFits = new Set(['arcs']);
  if (sizes.length === 2 && !uneven) {
    teamFits.add('front'); teamFits.add('corners'); teamFits.add('mixed');
    if (sizes[0] >= 2) { teamFits.add('staggered'); teamFits.add('crossed'); }
  } else if (sizes.length === 2 && uneven) {
    teamFits.add('front'); teamFits.add('mixed');
  } else if (sizes.length >= 3) {
    teamFits.add('camps');
    if (!uneven && Math.min(...sizes) >= 2) teamFits.add('staggered');
  }

  if (ffaGroup) {
    [...ffaGroup.querySelectorAll('option')].forEach((o) => { o.disabled = team || !ffaFits.has(o.value); });
  }
  if (teamGroup) {
    [...teamGroup.querySelectorAll('option')].forEach((o) => { o.disabled = !team || !teamFits.has(o.value); });
  }
  const cur = sel.selectedOptions[0];
  if (cur && (cur.disabled || (cur.parentElement && cur.parentElement.disabled))) {
    const oldLbl = cur.textContent.trim();
    sel.value = 'auto';
    if (!bindingGuard) {
      showBindingBanner([`Base layout reset to Auto — ${oldLbl} does not fit ${team ? `Teams (${sizes.join('v')})` : `${n}p FFA`}.`], null);
    }
  }
}

function syncUnderdog() {
  const teamRow = $('team-row');
  const sizes = parseTeamSizes();
  const uneven = teamRow && !teamRow.classList.contains('hidden') && sizes.length > 1 && new Set(sizes).size > 1;
  $('underdog-row').classList.toggle('hidden', !uneven);
  if (uneven && !bindingGuard && state.look && state.look !== 'auto') {
    const snap = captureControlSnapshot();
    setSegRaw('look', 'auto');
    showBindingBanner(['Mirrored look reset to Auto — uneven teams have no mirrored shares.'], snap);
  }
  syncBaseLayout();
  syncRealm();
}

document.querySelectorAll('.tab').forEach((tab) => {
  tab.onclick = () => {
    document.querySelectorAll('.tab').forEach((t) => t.classList.toggle('active', t === tab));
    document.querySelectorAll('.tab-panel').forEach((p) => p.classList.toggle('active', p.dataset.panel === tab.dataset.tab));
  };
});

function buildCounters(containerId, types) {
  const container = $(containerId);
  container.innerHTML = '';
  const isSites = containerId === 'site-inputs';
  types.forEach((t) => {
    const row = document.createElement('label');
    row.className = 'counter';
    const label = COUNTER_LABELS[t] || t.replace(/([a-z])([A-Z])/g, '$1 $2').replace('Lair', ' lair').replace('  ', ' ');
    const siteMeta = isSites && (OPTION_RULES.sites || {})[t];
    const scopePill = siteMeta && siteMeta.scope === 'surface'
      ? '<em class="opt-scope surface" title="Surface only — requires a lake or sea shore">Surf</em>'
      : '';
    const tipTitle = siteMeta ? `${label} — ${siteMeta.note}` : `${label} (${t})`;
    row.innerHTML = `<span title="${escapeHtml(tipTitle)}">${escapeHtml(label)}</span>${scopePill}`;
    const input = document.createElement('input');
    input.type = 'number'; input.min = '0'; input.max = '15'; input.placeholder = '–';
    input.dataset.type = t;
    input.addEventListener('input', () => {
      if (t === 'ShipWright' && !bindingGuard && parseInt(input.value, 10) > 0) {
        const snap = captureControlSnapshot();
        const notes = [];
        if (state.realm !== 'surface') {
          setSegRaw('realm', 'surface');
          if (state.cave !== 'auto') setSegRaw('cave', 'auto');
          notes.push('Realm set to Surface — Ports (ShipWright) are Surface only.');
        }
        const hasSea = (OPTION_RULES.sea_landmasses || []).includes(state.landmass);
        if (state.water === 'none' && !hasSea) {
          setSegRaw('water', 'lakes');
          notes.push('Water switched to Rivers & lakes — Ports require a lake or sea shore.');
        }
        if (notes.length) { syncRealm(); showBindingBanner(notes, snap); }
      }
      syncOverrides();
    });
    row.appendChild(input);
    container.appendChild(row);
  });
}
function collectCounts(containerId) {
  const out = {};
  document.querySelectorAll(`#${containerId} input`).forEach((i) => { if (i.value !== '') out[i.dataset.type] = parseInt(i.value, 10); });
  return out;
}
function rollSeed() {
  $('seed-input').value = Math.floor(Math.random() * 2 ** 31);
  syncOverrides();
}
function clearSeed() {
  $('seed-input').value = '';
  syncOverrides();
}
$('dice-btn').onclick = rollSeed;
if ($('seed-clear-btn')) $('seed-clear-btn').onclick = clearSeed;
if ($('bp-roll-seed')) $('bp-roll-seed').onclick = rollSeed;
if ($('bp-clear-seed')) $('bp-clear-seed').onclick = clearSeed;

// =============================================================== 4. PRESETS & INLINE SAVE
const PRESETS = {
  duel: { players: 2, layout: 'ffa', map_size: 'small' },
  ffa4: { players: 4, layout: 'ffa', map_size: 'auto' },
  teams: { players: 4, layout: 'team', teams: '2,2' },
  lake: { water: 'lakes', landform: 'basin', realm: 'surface' },
  highlands: { landform: 'ridges', relief: 'hilly', realm: 'surface' },
  delve: { realm: 'underground', cave: 'auto', region: 'moria' },
};
function resetAll() {
  hideBindingBanner();
  withBindingsSuppressed(() => {
    ['layout', 'map_size', 'landform', 'landmass', 'rock', 'relief', 'water', 'realm', 'cave', 'atmosphere', 'roads', 'signature'].forEach((n) => {
      const first = document.querySelector(`.seg[data-name="${n}"] button`);
      if (first) setSegRaw(n, first.dataset.value);
    });
    $('player-count').value = 4; refreshPlayers();
    $('forest').value = -1; refreshForest();
    $('settlements').value = 100; refreshSettlements();
    $('ruins').value = 100; refreshRuins();
    setSymmetry(60);
    $('geography').value = 50; refreshGeography();
    setSegRaw('look', 'auto');
    $('farm-min').value = '6';
    $('max-lairs').value = '16';
    $('nests').value = 'auto';
    if ($('towers')) $('towers').value = 'auto';
    $('max-nests').value = '4';
    $('ai-expansion').value = 'on';
    if ($('cave-rules')) $('cave-rules').value = 'on';
    $('underdog').value = 'auto';
    if ($('base-layout')) $('base-layout').value = 'auto';
    $('seed-input').value = '';
    document.querySelectorAll('.counter input').forEach((i) => { i.value = ''; });
    syncTeams();
    syncRealm();
    syncOverrides();
  });
}

// Random: draws landscape, symmetry, weather, forests, scenery, farm sites and
// a secret random spot, while ALWAYS KEEPING player count and team vs FFA setup!
function randomizeAll() {
  const pick = (xs) => xs[Math.floor(Math.random() * xs.length)];
  const roll = (lo, hi) => lo + Math.floor(Math.random() * (hi - lo + 1));
  const keepPlayers = $('player-count').value;
  const keepLayout = state.layout || 'ffa';
  const keepTeams = $('team-sizes').value;
  const keepUnderdog = $('underdog').value;

  hideBindingBanner();
  withBindingsSuppressed(() => {
    resetAll();
    $('player-count').value = keepPlayers; refreshPlayers();
    setSegRaw('layout', keepLayout);
    if (keepLayout === 'team') {
      syncTeams();
      if (keepTeams) $('team-sizes').value = keepTeams;
      $('underdog').value = keepUnderdog;
      syncHudTeamPill();
      syncUnderdog();
    }

    SYM.forEach((k, i) => { $(`sym-${k}`).value = roll(0, 100); refreshSym[i](); });
    $('geography').value = Math.random() < .75 ? roll(30, 90) : roll(0, 100); refreshGeography();
    ['map_size', 'landform', 'landmass', 'rock', 'relief', 'water', 'atmosphere', 'roads', 'look'].forEach((name) => {
      const opts = [...document.querySelectorAll(`.seg[data-name="${name}"] button`)].map((b) => b.dataset.value);
      if (opts.length) setSegRaw(name, pick(opts));
    });
    setSegRaw('signature', Math.random() < .7 ? 'auto' : 'more');  // (a roll never takes the places away)
    const below = Math.random() < .15;
    setSegRaw('realm', below ? 'underground' : 'surface');
    const caves = [...document.querySelectorAll('.seg[data-name="cave"] button')].map((b) => b.dataset.value);
    if (caves.length) setSegRaw('cave', below ? pick(caves) : 'auto');
    $('forest').value = Math.random() < .3 ? -1 : roll(0, 100); refreshForest();
    $('settlements').value = roll(0, 30) * 10; refreshSettlements();
    $('ruins').value = roll(0, 30) * 10; refreshRuins();
    $('farm-min').value = pick(['random', '2', '3', '4', '5', '6', '6', '7', '8', '9', '10']);
    syncRealm();
    syncOverrides();
  });
  randomSpot();
}

function applyBuiltInPreset(name, chip) {
  if (name === 'reset') { resetAll(); return; }
  if (name === 'random') {
    randomizeAll();
    if (chip) { chip.classList.add('on'); setTimeout(() => chip.classList.remove('on'), 550); }
    toast('World & landscape randomized (your player count & team setup were kept) - Forge when ready!');
    return;
  }
  const p = PRESETS[name];
  if (!p) return;
  hideBindingBanner();
  withBindingsSuppressed(() => {
    ['map_size', 'landform', 'landmass', 'rock', 'relief', 'water', 'realm', 'cave', 'atmosphere', 'roads', 'signature'].forEach((n) => {
      const first = document.querySelector(`.seg[data-name="${n}"] button`);
      if (first) setSegRaw(n, first.dataset.value);
    });
    $('forest').value = -1; refreshForest();
    $('settlements').value = 100; refreshSettlements();
    $('ruins').value = 100; refreshRuins();
    if ($('base-layout')) $('base-layout').value = 'auto';
    if (p.players) { $('player-count').value = p.players; refreshPlayers(); syncTeams(); }
    ['layout', 'map_size', 'landform', 'relief', 'water', 'realm', 'cave'].forEach((k) => { if (p[k]) setSegRaw(k, p[k]); });
    if (p.teams) { $('team-sizes').value = p.teams; syncHudTeamPill(); syncUnderdog(); }
    syncRealm();
    syncOverrides();
  });
  if (p.region && !closed) pickRegion(p.region);
  if (chip) { chip.classList.add('on'); setTimeout(() => chip.classList.remove('on'), 550); }
}

document.querySelectorAll('#preset-chips .chip, #sculptor-random, #sculptor-reset').forEach((chip) => {
  chip.onclick = () => applyBuiltInPreset(chip.dataset.preset, chip);
});

let userPresets = [];
function presetSettings() { const s = requestBody(); delete s.polygon; delete s.seed; return s; }
async function loadUserPresets() {
  try {
    const res = await fetch('/api/presets');
    if (res.ok) userPresets = await res.json();
  } catch (_) {}
  renderUserPresets();
}
const LAST_FORGE = 'Last forge';
function renderLastForge() {
  const last = userPresets.find((p) => p.name === LAST_FORGE);
  let chip = $('last-forge-chip');
  if (!last) { chip?.remove(); return; }
  if (!chip) {
    chip = document.createElement('button');
    chip.type = 'button'; chip.id = 'last-forge-chip'; chip.className = 'chip last-forge';
    chip.textContent = LAST_FORGE;
    chip.title = 'The settings of your most recent Forge (spot and seed stay as they are)';
    chip.onclick = () => {
      const p = userPresets.find((x) => x.name === LAST_FORGE);
      if (!p) return;
      applySettings(p.settings);
      toast('Last forge loaded - spot and seed stay as they were.');
    };
    $('preset-chips').prepend(chip);
  }
}
function rememberLastForge(settings) {
  fetch(`/api/presets/${encodeURIComponent(LAST_FORGE)}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ settings }) })
    .then((res) => { if (res.ok) loadUserPresets(); }).catch(() => {});
}
function renderUserPresets() {
  renderLastForge();
  $('user-presets').innerHTML = userPresets.filter((p) => p.name !== LAST_FORGE).map((p) => {
    const n = escapeHtml(p.name);
    return `<span class="chip user-preset"><button type="button" class="up-load" data-name="${n}" title="Load these settings (spot and seed stay)">${n}</button>`
      + `<button type="button" class="up-del" data-name="${n}" aria-label="Delete preset ${n}" title="Delete this preset">×</button></span>`;
  }).join('') + '<button type="button" class="chip add" id="save-preset">+ Save recipe</button>';
}
async function errorText(res) {
  let m = await res.text();
  try { m = JSON.parse(m).detail || m; } catch (_) {}
  return m;
}
function openPresetSaveBar() {
  $('preset-save-bar').classList.remove('hidden');
  $('preset-name-input').value = '';
  $('preset-save-confirm').textContent = 'Save';
  $('preset-name-input').focus();
}
function closePresetSaveBar() { $('preset-save-bar').classList.add('hidden'); }
$('preset-name-input').addEventListener('input', () => {
  const name = $('preset-name-input').value.trim();
  const existed = name && userPresets.some((p) => p.name === name);
  $('preset-save-confirm').textContent = existed ? 'Overwrite' : 'Save';
});
async function commitPresetSave() {
  const name = $('preset-name-input').value.trim();
  if (!name) { toast('Type a recipe name first.', true); return; }
  if (name.length > 40 || /[/\\:*?"<>|]/.test(name)) { toast('Recipe name: up to 40 chars, no / \\ : * ? " < > |', true); return; }
  const existed = userPresets.some((p) => p.name === name);
  const res = await fetch(`/api/presets/${encodeURIComponent(name)}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ settings: presetSettings() }) });
  if (!res.ok) { toast(`Couldn't save preset: ${await errorText(res)}`, true); return; }
  closePresetSaveBar();
  await loadUserPresets();
  toast(existed ? `Updated recipe "${name}".` : `Saved recipe "${name}".`);
}
$('preset-save-confirm').onclick = commitPresetSave;
$('preset-save-cancel').onclick = closePresetSaveBar;
$('preset-name-input').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') { e.preventDefault(); commitPresetSave(); }
  else if (e.key === 'Escape') { e.preventDefault(); closePresetSaveBar(); }
});

async function deletePreset(name) {
  const res = await fetch(`/api/presets/${encodeURIComponent(name)}`, { method: 'DELETE' });
  if (!res.ok && res.status !== 404) { toast(`Couldn't delete preset: ${await errorText(res)}`, true); return; }
  await loadUserPresets();
  toast(`Deleted recipe "${name}".`);
}
$('user-presets').addEventListener('click', (e) => {
  const btn = e.target.closest('button');
  if (!btn) return;
  if (btn.id === 'save-preset') { openPresetSaveBar(); return; }
  const p = userPresets.find((x) => x.name === btn.dataset.name);
  if (btn.classList.contains('up-del')) { deletePreset(btn.dataset.name); return; }
  if (!p) return;
  applySettings(p.settings);
  const chip = btn.closest('.chip');
  chip.classList.add('on');
  setTimeout(() => chip.classList.remove('on'), 550);
  toast(`Recipe "${p.name}" loaded - spot and seed stay as they were.`);
});
loadUserPresets();

// =============================================================== 5. FORGING ENGINE & LIVE ANVIL
const STAGES = ['Raising the land…', 'Cutting rivers and fords…', 'Marking farm sites for the AI…', 'Settling lairs and outposts…',
  'Building hamlets and ruins…', 'Growing the woods…', 'Painting the ground…', 'Filling the air with birdsong…', 'Checking every base can reach the others…'];
let stageTimer = null;
function busy(on, total) {
  $('busy').classList.toggle('hidden', !on);
  clearInterval(stageTimer);
  $('busy-count').classList.toggle('hidden', !(on && total > 1));
  $('busy-stop').classList.toggle('hidden', !(on && total > 1));
  $('busy-stop').textContent = 'Stop after this map';
  $('busy-maps').classList.add('hidden');
  $('busy-maps').innerHTML = '';
  $('busy-stage').classList.remove('hidden');
  $('busy-hint').textContent = 'Usually 10–40 seconds a map';
}
function renderBusyMaps(maps, workers) {
  clearInterval(stageTimer);
  const box = $('busy-maps');
  const single = maps.length === 1;
  $('busy-stage').classList.add('hidden');
  box.classList.remove('hidden');
  box.classList.toggle('single', single);
  $('busy-count').classList.toggle('hidden', single);
  if (!single) {
    const done = maps.filter((m) => m.state === 'done').length;
    $('busy-count').textContent = `${done} of ${maps.length} forged`;
    $('busy-hint').textContent = `${workers} at a time - usually 20–60 seconds a map side by side`;
    if (!stopRequested) $('busy-stop').textContent = 'Stop - finish the maps under way';
  } else {
    $('busy-hint').textContent = 'Usually 10–40 seconds a map';
  }
  if (box.children.length !== maps.length) {
    box.innerHTML = maps.map((_, k) => `<div class="bm-row"><span class="bm-name">${single ? 'Forging' : `Map ${k + 1}`}</span>`
      + '<div class="bm-bar"><i></i></div><span class="bm-pct"></span><span class="bm-stage"></span></div>').join('');
  }
  maps.forEach((m, k) => {
    const row = box.children[k];
    row.className = `bm-row ${m.state}`;
    const pct = Math.round((m.state === 'done' ? 1 : (m.fraction || 0)) * 100);
    row.querySelector('.bm-bar i').style.width = `${pct}%`;
    row.querySelector('.bm-stage').textContent = m.state === 'waiting' ? 'Waiting for a free worker'
      : m.state === 'dropped' ? 'Not made (stopped)' : m.stage;
    const pctEl = row.querySelector('.bm-pct');
    if (pctEl) pctEl.textContent = (m.state === 'waiting' || m.state === 'dropped') ? '' : `${pct}%`;
  });
}
function busyCount(k, total) {
  clearInterval(stageTimer);
  $('busy-count').textContent = `Map ${k} of ${total}`;
  let s = 0;
  $('busy-stage').textContent = STAGES[0];
  stageTimer = setInterval(() => { s = Math.min(s + 1, STAGES.length - 1); $('busy-stage').textContent = STAGES[s]; }, 2600);
}

function requestBody(seedOverride) {
  const layout = state.layout;
  const forest = parseInt($('forest').value, 10);
  const seedText = $('seed-input').value;
  return {
    polygon: points,
    player_count: parseInt($('player-count').value, 10),
    teams: layout === 'team' ? $('team-sizes').value.split(',').map((s) => parseInt(s.trim(), 10)).filter((n) => n > 0) : null,
    terrain_symmetry: parseInt($('sym-terrain').value, 10),
    base_symmetry: parseInt($('sym-bases').value, 10),
    lair_symmetry: parseInt($('sym-lairs').value, 10),
    site_symmetry: parseInt($('sym-sites').value, 10),
    look: state.look,
    lair_requests: collectCounts('lair-inputs'),
    site_requests: collectCounts('site-inputs'),
    seed: seedOverride !== undefined ? seedOverride : (seedText ? parseInt(seedText, 10) : null),
    map_size: state.map_size, relief: state.relief, water: state.water, roads: state.roads, signature: state.signature,
    landform: state.landform, rock: state.rock, landmass: state.landmass, realm: state.realm, cave: state.cave, atmosphere: state.atmosphere,
    forest: forest < 0 ? null : forest,
    settlements: parseInt($('settlements').value, 10),
    ruins: parseInt($('ruins').value, 10),
    camera_height: parseFloat($('camera-height').value) || null,
    farm_min: $('farm-min').value === 'random' ? 'random' : parseInt($('farm-min').value, 10),
    max_lairs: Number.isNaN(parseInt($('max-lairs').value, 10)) ? 16 : Math.max(0, Math.min(40, parseInt($('max-lairs').value, 10))),
    nests: $('nests').value === 'auto' ? 'auto' : parseInt($('nests').value, 10),
    towers: !$('towers') || $('towers').value === 'auto' ? 'auto' : parseInt($('towers').value, 10),
    max_nests: parseInt($('max-nests').value, 10),
    ai_expansion: $('ai-expansion').value !== 'off',
    cave_rules: !$('cave-rules') || $('cave-rules').value !== 'off',
    underdog: $('underdog').value,
    base_layout: $('base-layout')?.value || 'auto',
    geography: parseInt($('geography').value, 10),
  };
}

async function create(seedOverride, count) {
  if (!isReady()) return;
  const total = count || Math.max(1, Math.min(10, parseInt($('variations').value, 10) || 1));
  const first = requestBody(seedOverride);
  if (first.teams && first.teams.reduce((a, b) => a + b, 0) !== first.player_count) {
    toast(`Team sizes must add up to ${first.player_count} players.`, true);
    return;
  }
  stopRequested = false;
  busy(true, total);
  $('create-btn').disabled = true;
  const made = [];
  const lastSettings = presetSettings();
  try {
    if (total > 1) { await createSeveral(seedOverride, total, made, lastSettings); return; }
    for (let k = 0; k < total && !stopRequested; k++) {
      const body = requestBody(seedOverride);
      if (randomMode) body.polygon = spotPolygon(await drawRandomSpot());
      if (body.seed !== null && body.seed !== undefined && k > 0) body.seed += k;
      const progressId = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
      renderBusyMaps([{ state: 'forging', fraction: 0.03, stage: 'Raising the land' }], 1);
      let pollDone = false;
      const pollTimer = setInterval(async () => {
        if (pollDone) return;
        try {
          const pr = await fetch(`/api/generate/progress/${progressId}`);
          if (!pr.ok || pollDone) return;
          const st = await pr.json();
          if (!pollDone && st && st.stage) renderBusyMaps([st], 1);
        } catch (_) {}
      }, 350);
      let response;
      try {
        response = await fetch('/api/generate', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-Progress-Id': progressId },
          body: JSON.stringify(body),
        });
      } finally {
        pollDone = true;
        clearInterval(pollTimer);
      }
      if (!response.ok) {
        toast('Generation failed: ' + await errorText(response), true);
        break;
      }
      renderBusyMaps([{ state: 'done', fraction: 1.0, stage: 'Done' }], 1);
      const result = await response.json();
      if (!made.length) rememberLastForge(lastSettings);
      made.push(result);
      history.splice(made.length - 1, 0, result);
      if (made.length === 1) { setResultMode('inspect'); show(result); }
      else renderHistory();
    }
  } finally {
    busy(false);
    $('create-btn').disabled = !isReady();
  }
}

let batchId = null;
async function createSeveral(seedOverride, total, made, lastSettings) {
  const bodies = [];
  for (let k = 0; k < total; k++) {
    const body = requestBody(seedOverride);
    if (randomMode) body.polygon = spotPolygon(await drawRandomSpot());
    if (body.seed !== null && body.seed !== undefined && k > 0) body.seed += k;
    bodies.push(body);
  }
  busyCount(0, total);
  const response = await fetch('/api/generate/batch', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ requests: bodies }) });
  if (!response.ok) { toast('Generation failed: ' + await errorText(response), true); return; }
  const started = await response.json();
  batchId = started.batch_id;
  let seen = 0, errors = 0, shownAt = 0;
  for (;;) {
    await new Promise((r) => setTimeout(r, 1000));
    if (stopRequested && batchId) { await fetch(`/api/generate/batch/${batchId}/stop`, { method: 'POST' }); stopRequested = false; }
    const st = await (await fetch(`/api/generate/batch/${batchId}`)).json();
    for (; seen < st.done.length; seen++) {
      const result = st.done[seen];
      if (!made.length) rememberLastForge(lastSettings);
      made.push(result);
      history.splice(made.length - 1, 0, result);
      if (made.length === 1) { setResultMode('inspect'); show(result); }
      else renderHistory();
    }
    if (st.errors.length > errors) { toast('A map failed: ' + st.errors[st.errors.length - 1], true); errors = st.errors.length; }
    if (st.maps) renderBusyMaps(st.maps, st.workers);
    else {
      const at = Math.min(total, st.done.length + st.errors.length + 1);
      if (at !== shownAt) { busyCount(at, total); shownAt = at; }
    }
    if (st.left === 0) break;
  }
  batchId = null;
  if (made.length > 1) {
    renderGallery();
    toast(`${made.length} maps forged — inspect below, switch to Gallery to triage all at once, or Compare 2!`);
  }
}
$('create-btn').onclick = () => create();
$('reroll-btn').onclick = () => create(null, 1);
$('busy-stop').onclick = () => { stopRequested = true; $('busy-stop').textContent = 'Stopping after this map…'; };
$('keep-seed-btn').onclick = () => {
  if (!current) return;
  $('seed-input').value = current.seed;
  syncOverrides();
  toast(`Seed ${current.seed} copied to Objectives & Seed — forging with the same spot & settings rebuilds this map.`);
};

// =============================================================== 6. FORGED MAPS STUDIO (INSPECT / GALLERY / COMPARE / RULER)
function setResultMode(mode) {
  if (mode === 'compare' && history.length < 2) mode = 'inspect';
  activeResultMode = mode;
  document.querySelectorAll('.smode').forEach((b) => b.classList.toggle('active', b.dataset.rmode === mode));
  $('rmode-inspect').classList.toggle('active', mode === 'inspect');
  $('rmode-gallery').classList.toggle('active', mode === 'gallery');
  $('rmode-compare').classList.toggle('active', mode === 'compare');
  updateRoomNav();
  if (mode !== 'inspect') view3d?.handle?.hide();
  else if ($('view-3d').classList.contains('active')) open3d();
  if (mode === 'gallery') renderGallery();
  if (mode === 'compare') {
    const cur = Math.max(0, history.indexOf(current));
    cmpPair = [cur, (cur + 1) % history.length];
    renderCompare();
  }
}
document.querySelectorAll('.smode').forEach((b) => { b.onclick = () => setResultMode(b.dataset.rmode); });

// Dossier sub-tabs
document.querySelectorAll('.dtab').forEach((b) => {
  b.onclick = () => {
    document.querySelectorAll('.dtab').forEach((x) => x.classList.toggle('active', x === b));
    document.querySelectorAll('.dpanel').forEach((p) => p.classList.toggle('active', p.dataset.dpanel === b.dataset.dtab));
    if (b.dataset.dtab === 'battles') loadBattleData(current);
  };
});

const pretty = (s) => FEATURE_LABELS[s] || COUNTER_LABELS[s] || s.replace(/_/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2');
function listItems(obj, empty) {
  const entries = Object.entries(obj || {}).filter(([, v]) => v);
  if (!entries.length) return `<li class="none">${empty}</li>`;
  return entries.map(([k, v]) => `<li><span>${escapeHtml(pretty(k))}</span><b>${escapeHtml(v)}</b></li>`).join('');
}

// Parse per-base distances and compute world-unit scale directly from /markers
function analyzeMarkers(result) {
  const markers = result.markers || [];
  const bases = [];
  let fords = 0;
  for (const m of markers) {
    if (m.kind === 'base') {
      const em = (m.detail || '').match(/nearest enemy fortress ([\d,]+)/);
      const lm = (m.detail || '').match(/nearest lair ([\d,]+)/);
      const fm = (m.detail || '').match(/(\d+)\s+AI farm/);
      bases.push({
        at: m.at,
        name: m.name,
        farms: fm ? parseInt(fm[1], 10) : null,
        enemyDist: em ? parseInt(em[1].replace(/,/g, ''), 10) : null,
        lairDist: lm ? parseInt(lm[1].replace(/,/g, ''), 10) : null,
      });
    } else if (m.kind === 'ford') {
      fords += 1;
    }
  }
  // Calibrate world dimensions (units) from the closest pair of bases + preview aspect
  let worldW = 5000, worldH = 5000;
  const img = $('view-preview');
  const aspect = (img && img.naturalWidth && img.naturalHeight) ? img.naturalWidth / img.naturalHeight : 1;
  if (bases.length >= 2 && bases[0].enemyDist) {
    let bestNorm = Infinity;
    for (let j = 1; j < bases.length; j++) {
      const du = (bases[j].at[0] - bases[0].at[0]) * aspect;
      const dv = bases[j].at[1] - bases[0].at[1];
      bestNorm = Math.min(bestNorm, Math.hypot(du, dv));
    }
    if (bestNorm > 0.05 && Number.isFinite(bestNorm)) {
      worldH = bases[0].enemyDist / bestNorm;
      worldW = worldH * aspect;
    }
  }
  return { bases, fords, worldW, worldH };
}

function projectSignal(result) {
  if (!result._abort) result._abort = new AbortController();
  return result._abort.signal;
}

async function loadTactics(result) {
  if (result._discarding) return;
  if (result.tactics) { if (result === current) renderIntel(result); return; }
  try {
    const res = await fetch(`/api/projects/${result.project_id}/tactics`, { signal: projectSignal(result) });
    if (res.ok && !result._discarding) { result.tactics = await res.json(); if (result === current) renderIntel(result); }
  } catch (_) {}
}

function toggleClashHeatmap() {
  if (!$('view-preview').classList.contains('active')) {
    document.querySelector('.vtab[data-view="preview"]')?.click();
  }
  setOverlay(overlayShown === 'pathing' ? '' : 'pathing');
}
$('tactics-heat-btn').onclick = toggleClashHeatmap;
$('hotspots-toggle-heat').onclick = toggleClashHeatmap;

function renderIntel(result) {
  const s = result.summary;
  const info = analyzeMarkers(result);
  result._intel = info;
  const tac = result.tactics || null;
  const enemyDists = info.bases.map((b) => b.enemyDist).filter((x) => x !== null);
  const lairDists = info.bases.map((b) => b.lairDist).filter((x) => x !== null);

  // Strategic Briefing Strip
  const banner = $('tactics-banner');
  if (banner) {
    if (tac && tac.strategic_brief) {
      $('tactics-archetype').textContent = tac.archetype || 'Tactical Brief';
      $('tactics-brief').textContent = tac.strategic_brief;
      $('tactics-heat-btn').textContent = overlayShown === 'pathing' ? 'Hide heatmap' : 'Clash heatmap';
      banner.classList.remove('hidden');
    } else {
      banner.classList.add('hidden');
    }
  }

  // Tile 1: True Walkable March Tempo
  let tempoVal = s.landmass === 'islands' ? 'Naval Isles' : 'Standard';
  let tempoSub = s.realm === 'underground' ? 'Delving halls' : `${s.players} fortresses`;
  if (tac && tac.walkable_rush && tac.walkable_rush.min_units) {
    const wr = tac.walkable_rush;
    tempoVal = `~${wr.cavalry_sec}s cav · ${wr.infantry_sec}s foot`;
    tempoSub = `${wr.min_units.toLocaleString()} u walkable · ${wr.winding_ratio}× ${wr.route_style.toLowerCase()}`;
  } else if (enemyDists.length) {
    const minD = Math.min(...enemyDists);
    tempoVal = minD < 2500 ? 'Fast Skirmish' : minD < 3600 ? 'Balanced Front' : 'Long March';
    tempoSub = `${minD.toLocaleString()} u (~${Math.round(minD / 60)}s foot)`;
  }

  // Tile 2: Chokepoint & Flank Index
  let flankVal = 'Analyzing…', flankSub = 'Walkable lane openness';
  if (tac && tac.openness) {
    flankVal = tac.openness.label;
    flankSub = `Openness ${tac.openness.score}/100 · ${tac.openness.chokes} choke${tac.openness.chokes === 1 ? '' : 's'}`;
  }

  // Tile 3: AI Economy
  const farms = s.farms_per_base || [];
  const fMin = farms.length ? Math.min(...farms) : 0;
  const fMax = farms.length ? Math.max(...farms) : 0;
  const fAvg = farms.length ? (farms.reduce((a, b) => a + b, 0) / farms.length) : 0;
  const ecoGrade = fMin >= 10 ? 'Abundant' : fMin >= 8 ? 'Rich' : fMin >= 6 ? 'Balanced' : 'Lean';
  const spreadTxt = s.territory_spread != null ? ` · ±${Math.round(s.territory_spread * 100)}% land` : '';
  const ecoSub = (fMin === fMax ? `${fMin} farms / base` : `${fMin}–${fMax} (avg ${fAvg.toFixed(1)})`) + spreadTxt;

  // Tile 4: Creep Lairs
  const totalLairs = Object.values(s.lairs || {}).reduce((a, b) => a + b, 0);
  const heavyLairs = Object.entries(s.lairs || {}).reduce((a, [k, v]) => a + (HEAVY_LAIRS.has(k) ? v : 0), 0);
  const creepSub = lairDists.length
    ? `Nearest ${Math.min(...lairDists).toLocaleString()} u · ${heavyLairs} heavy`
    : (totalLairs ? `${heavyLairs} heavy · ${totalLairs - heavyLairs} light` : 'No neutral creeps');

  // Tile 5: Contested Objectives
  let contestVal = '—', contestSub = 'Calculating arrival races…';
  if (tac) {
    const cc = tac.contested_count || 0;
    const hotObj = (tac.contested_objectives || []).find((o) => o.contested);
    contestVal = cc ? `${cc} contested` : 'Home-leaning';
    contestSub = hotObj ? `First race: ${hotObj.name} (~${hotObj.eta_cav_s}s cav)` : 'Most sites favor nearest base';
  }

  // Tile 6: Map Control
  const totalSites = Object.values(s.sites || {}).reduce((a, b) => a + b, 0);
  const ports = (s.sites || {}).ShipWright || 0;
  const ctrlBits = [];
  if (ports) ctrlBits.push(`${ports} port${ports > 1 ? 's' : ''}`);
  if (info.fords) ctrlBits.push(`${info.fords} ford${info.fords > 1 ? 's' : ''}`);
  if (s.pocket) ctrlBits.push(`${s.pocket} pass${s.pocket > 1 ? 'es' : ''}`);
  if (!ctrlBits.length && s.lakes) ctrlBits.push(`${s.lakes} lake${s.lakes > 1 ? 's' : ''}`);
  if (!ctrlBits.length) ctrlBits.push('Open routes');

  $('intel-strip').innerHTML = `
    <div class="intel-tile"><span class="intel-k">Walkable tempo</span><span class="intel-v">${escapeHtml(tempoVal)}</span><span class="intel-sub">${escapeHtml(tempoSub)}</span></div>
    <div class="intel-tile"><span class="intel-k">Flank &amp; chokes</span><span class="intel-v">${escapeHtml(flankVal)}</span><span class="intel-sub">${escapeHtml(flankSub)}</span></div>
    <div class="intel-tile"><span class="intel-k">AI economy</span><span class="intel-v">${escapeHtml(ecoGrade)}</span><span class="intel-sub">${escapeHtml(ecoSub)}</span></div>
    <div class="intel-tile"><span class="intel-k">Creep power</span><span class="intel-v">${totalLairs} lair${totalLairs === 1 ? '' : 's'}</span><span class="intel-sub">${escapeHtml(creepSub)}</span></div>
    <div class="intel-tile"><span class="intel-k">Contested fights</span><span class="intel-v">${escapeHtml(contestVal)}</span><span class="intel-sub">${escapeHtml(contestSub)}</span></div>
    <div class="intel-tile"><span class="intel-k">Map control</span><span class="intel-v">${totalSites} site${totalSites === 1 ? '' : 's'}</span><span class="intel-sub">${escapeHtml(ctrlBits.join(' · '))}</span></div>`;

  // Per-base tactical fairness table (5 cols when tactics loaded; hover to spotlight fortress on Plan!)
  const table = $('base-table');
  const bi = tac?.base_intel || [];
  if (table && (bi.length || info.bases.length)) {
    const count = Math.max(bi.length, info.bases.length);
    table.innerHTML = '<div class="base-row head"><span>Base</span><span>Farms</span><span>Walkable rush</span><span>Nearest lair</span><span>Defense</span></div>'
      + Array.from({ length: count }, (_, i) => {
        const col = PLAYER_COLORS[i % PLAYER_COLORS.length];
        const b = info.bases[i] || {};
        const ti = bi[i] || null;
        const f = farms[i] ?? b.farms ?? '—';
        const cf = (s.core_farms_per_base && s.core_farms_per_base[i] !== undefined) ? s.core_farms_per_base[i] : null;
        const fCell = (cf !== null && typeof f === 'number' && cf !== f) ? `${cf} core / ${f}` : String(f);
        const rush = ti && ti.walk_enemy_u
          ? `${ti.walk_enemy_u.toLocaleString()} u (${ti.walk_cav_s}s cav)`
          : (b.enemyDist !== null && b.enemyDist !== undefined ? `${b.enemyDist.toLocaleString()} u` : 'Naval');
        const ld = ti && ti.walk_lair_u ? `${ti.walk_lair_u.toLocaleString()} u`
          : (b.lairDist !== null && b.lairDist !== undefined ? `${b.lairDist.toLocaleString()} u` : '—');
        const def = ti ? `${ti.elevation} · ${ti.exposure}` : '—';
        return `<div class="base-row" data-base="${i}" title="Hover to spotlight Player ${i + 1}'s fortress on the plan">`
          + `<span><span class="p-dot" style="background:${col};margin-right:5px"></span>Player ${i + 1}</span>`
          + `<b>${escapeHtml(fCell)}</b><span>${escapeHtml(rush)}</span><span>${escapeHtml(ld)}</span><span>${escapeHtml(def)}</span></div>`;
      }).join('');
    table.querySelectorAll('.base-row[data-base]').forEach((row) => {
      const idx = parseInt(row.dataset.base, 10);
      row.onmouseenter = () => { spotlightBaseIdx = idx; drawPlanOverlay(); };
      row.onmouseleave = () => { spotlightBaseIdx = null; drawPlanOverlay(); };
    });
  } else if (table) {
    table.innerHTML = '';
  }

  // Predicted Clash Hotspots & Contested Objectives tab
  const hsBox = $('hotspots-list');
  if (hsBox) {
    const hlist = tac?.hotspots || [];
    hsBox.innerHTML = hlist.length
      ? hlist.map((h, i) => `
          <div class="hotspot-chip" data-hs="${i}" title="Hover to pinpoint on Plan · Click to view Clash heatmap">
            <div class="hs-head"><span>&#128293; ${escapeHtml(h.name)}</span><span>#${i + 1}</span></div>
            <span class="hs-sub">${escapeHtml(h.detail)}</span>
          </div>`).join('')
      : '<p class="muted small" style="margin:0">No land clash corridors (naval archipelago or computing…).</p>';
    hsBox.querySelectorAll('.hotspot-chip').forEach((el) => {
      const h = hlist[parseInt(el.dataset.hs, 10)];
      el.onmouseenter = () => { spotlightPoint = { at: h.at, label: h.name, color: '#ff4b36' }; drawPlanOverlay(); };
      el.onmouseleave = () => { spotlightPoint = null; drawPlanOverlay(); };
      el.onclick = () => {
        if (overlayShown !== 'pathing') setOverlay('pathing');
      };
    });
  }

  const coBox = $('contested-list');
  if (coBox) {
    const clist = tac?.contested_objectives || [];
    coBox.innerHTML = clist.length
      ? clist.map((o, i) => {
          const cls = o.contested ? 'hot' : (o.status.startsWith('Lean') ? 'lean' : 'safe');
          const timing = o.diff_s !== null && o.diff_s !== undefined && o.contested
            ? `~${o.eta_cav_s}s cav (±${o.diff_s}s)`
            : `~${o.eta_cav_s}s cav`;
          return `<div class="contested-row" data-co="${i}">
            <span><b>${escapeHtml(o.name)}</b> <span class="muted small">${o.kind === 'site' ? 'Site' : (o.kind === 'heavy_lair' ? 'Heavy lair' : 'Lair')}</span></span>
            <span class="muted small">${escapeHtml(timing)}</span>
            <span class="c-tag ${cls}">${escapeHtml(o.status)}</span>
          </div>`;
        }).join('')
      : '<p class="muted small" style="margin:0">No neutral sites or lairs placed on this map.</p>';
    coBox.querySelectorAll('.contested-row').forEach((el) => {
      const o = clist[parseInt(el.dataset.co, 10)];
      el.onmouseenter = () => { spotlightPoint = { at: o.at, label: `${o.name} (${o.status})`, color: o.contested ? '#f49f3a' : '#78b362' }; drawPlanOverlay(); };
      el.onmouseleave = () => { spotlightPoint = null; drawPlanOverlay(); };
    });
  }
}

// Interactive Tactical Plan Overlay Canvas (Ruler + Player Fortress Spotlight)
let planImgShape = null;   // the shown map's picture: its project and width / height
function planImgBox() {
  const frame = $('viewer-frame').getBoundingClientRect();
  const img = $('view-preview');
  // An edit reloads the picture, and it has no size until it arrives: the same map keeps its shape meanwhile,
  // or a click made then would land beside its spot on any map that isn't square.
  const loaded = img.naturalWidth && img.naturalHeight;
  if (loaded) planImgShape = { id: current?.project_id, r: img.naturalWidth / img.naturalHeight };
  const known = loaded || (planImgShape && planImgShape.id === current?.project_id);
  if (!frame.width || !known) return { x: 0, y: 0, w: frame.width, h: frame.height };
  const imgR = planImgShape.r;
  const frmR = frame.width / frame.height;
  let w = frame.width, h = frame.height, x = 0, y = 0;
  if (imgR > frmR) { h = frame.width / imgR; y = (frame.height - h) / 2; }
  else { w = frame.height * imgR; x = (frame.width - w) / 2; }
  return { x, y, w, h };
}

function measureStatsFor(line) {
  const intel = current?._intel || { worldW: 5000, worldH: 5000 };
  const dist = Math.round(Math.hypot((line.end[0] - line.start[0]) * intel.worldW, (line.end[1] - line.start[1]) * intel.worldH));
  return { dist, footS: Math.round(dist / 60), cavS: Math.round(dist / 100) };
}

function drawMeasureLine(c, box, w, h, line, idxLabel, isDraft = false, minTop = 12, placedBoxes = null) {
  const x1 = box.x + line.start[0] * box.w, y1 = box.y + line.start[1] * box.h;
  const x2 = box.x + line.end[0] * box.w, y2 = box.y + line.end[1] * box.h;
  const col = line.color || '#f8d468';
  const segPx = Math.hypot(x2 - x1, y2 - y1);
  c.save();
  // Dark outer casing so line reads clearly over snow, sand, water, or Moria rock
  c.strokeStyle = 'rgba(12, 9, 6, 0.82)';
  c.lineWidth = isDraft ? 5.2 : 4.8;
  c.beginPath(); c.moveTo(x1, y1); c.lineTo(x2, y2); c.stroke();

  // Coloured tactical dashed line
  c.strokeStyle = col;
  c.lineWidth = isDraft ? 2.4 : 2.1;
  c.setLineDash([7, 4]);
  c.beginPath(); c.moveTo(x1, y1); c.lineTo(x2, y2); c.stroke();
  c.setLineDash([]);

  // Endpoint pins (start pin shows line number #1, #2, ...)
  [[x1, y1, true], [x2, y2, false]].forEach(([px, py, isStart]) => {
    c.beginPath();
    c.arc(px, py, isStart ? 7 : 5, 0, 2 * Math.PI);
    c.fillStyle = col;
    c.fill();
    c.lineWidth = 2;
    c.strokeStyle = '#140e07';
    c.stroke();
    if (isStart && idxLabel) {
      c.fillStyle = '#140e07';
      const uSc = uiScaleFactor();
      c.font = `700 ${Math.round(8.5 * uSc * 10) / 10}px Segoe UI, system-ui, sans-serif`;
      c.textAlign = 'center';
      c.textBaseline = 'middle';
      c.fillText(String(idxLabel), px, py + 0.5);
    }
  });

  // Directly ON-MAP travel timing badge at line midpoint (clear of top HUD bar & other badges)
  if (segPx >= 14) {
    const uSc = uiScaleFactor();
    const { dist, footS, cavS } = measureStatsFor(line);
    const l1 = `#${idxLabel} · ${dist.toLocaleString()} u`;
    const l2 = `${footS}s foot · ${cavS}s cav`;
    const f1 = Math.round(10.5 * uSc * 10) / 10;
    const f2 = Math.round(10 * uSc * 10) / 10;
    c.font = `700 ${f1}px Segoe UI, system-ui, sans-serif`;
    const w1 = c.measureText(l1).width;
    c.font = `600 ${f2}px Segoe UI, system-ui, sans-serif`;
    const w2 = c.measureText(l2).width;
    const bw = Math.max(w1, w2) + Math.round(14 * uSc);
    const bh = Math.round(30 * uSc);
    const mx = (x1 + x2) * 0.5, my = (y1 + y2) * 0.5;
    // Slight perpendicular offset above the line (or below if near the top ruler bar)
    const nx = -(y2 - y1) / segPx, ny = (x2 - x1) / segPx;
    let offSign = ny <= 0 ? 1 : -1;
    if (my - bh < minTop + 6) offSign = -offSign;
    const bx = Math.max(6, Math.min(w - bw - 6, mx + nx * 16 * uSc * offSign - bw * 0.5));
    let by = Math.max(minTop, Math.min(h - bh - 6, my + ny * 16 * uSc * offSign - bh * 0.5));
    if (placedBoxes) {
      for (let tries = 0; tries < 5; tries++) {
        const hit = placedBoxes.find((b) => bx < b.x + b.w + 4 && bx + bw + 4 > b.x && by < b.y + b.h + 4 && by + bh + 4 > b.y);
        if (!hit) break;
        by = Math.min(h - bh - 6, hit.y + hit.h + 6);
      }
      placedBoxes.push({ x: bx, y: by, w: bw, h: bh });
    }

    c.fillStyle = 'rgba(15, 11, 7, 0.92)';
    c.strokeStyle = col;
    c.lineWidth = Math.max(1.4, 1.3 * uSc);
    c.beginPath();
    c.roundRect(bx, by, bw, bh, Math.round(5 * uSc));
    c.fill();
    c.stroke();

    c.textAlign = 'center';
    c.textBaseline = 'middle';
    c.fillStyle = col;
    c.font = `700 ${f1}px Segoe UI, system-ui, sans-serif`;
    c.fillText(l1, bx + bw * 0.5, by + bh * 0.32);
    c.fillStyle = '#f2e8d5';
    c.font = `600 ${f2}px Segoe UI, system-ui, sans-serif`;
    c.fillText(l2, bx + bw * 0.5, by + bh * 0.72);
  }
  c.restore();
}

function renderRulerBar() {
  const bar = $('ruler-readout');
  if (!bar) return;
  const all = measureDraft ? [...measureLines, { ...measureDraft, _draft: true }] : measureLines;
  if (!all.length) {
    bar.classList.add('hidden');
    bar.innerHTML = '';
    return;
  }
  bar.classList.remove('hidden');
  const chips = all.map((ln, i) => {
    const { dist, footS, cavS } = measureStatsFor(ln);
    const delBtn = ln._draft
      ? ''
      : `<button type="button" class="ruler-chip-x" data-ml-del="${ln.id}" title="Remove line #${i + 1}">&times;</button>`;
    return `<span class="ruler-chip"><i class="ruler-dot" style="background:${ln.color}"></i>#${i + 1} ${dist.toLocaleString()} u · ~${footS}s infantry · ~${cavS}s cavalry${delBtn}</span>`;
  }).join('');
  const clearBtn = measureLines.length
    ? '<button type="button" class="ghost small-btn danger ruler-clear-btn" id="ruler-clear-all" title="Clear all measured lines">Clear</button>'
    : '';
  bar.innerHTML = chips + clearBtn;
  bar.querySelectorAll('[data-ml-del]').forEach((b) => {
    b.onclick = (ev) => {
      ev.stopPropagation();
      const id = parseInt(b.dataset.mlDel, 10);
      measureLines = measureLines.filter((l) => l.id !== id);
      drawPlanOverlay();
    };
  });
  $('ruler-clear-all')?.addEventListener('click', (ev) => {
    ev.stopPropagation();
    measureLines = [];
    measureDraft = null;
    measureDragging = false;
    drawPlanOverlay();
  });
}

// Battles (battle_data.py): computer players fight over this map, each start's faction and team as set here. Watch
// battle runs one in the live engine picture (battleWatch); Get report fights them without a picture.
const battleData = { timer: null, heat: false };
const BATTLE_FACTIONS = [['auto', 'Automatic'], ['random', 'Random'], ['Men', 'Men of the West'], ['Elves', 'Elves'], ['Dwarves', 'Dwarves'],
  ['Isengard', 'Isengard'], ['Mordor', 'Mordor'], ['Wild', 'Goblins']];
const factionName = (key) => (BATTLE_FACTIONS.find(([k]) => k === key) || [key, key])[1];
function battleLineup(result) {                 // {picks, sides}: kept while the page has the map; the map's own teams first
  const teams = result?._battles?.teams;
  if (!teams?.length) return null;
  if (!result._lineup || result._lineup.sides.length !== teams.length) {
    result._lineup = { picks: teams.map(() => 'auto'), sides: [...teams] };
  }
  return result._lineup;
}
function battleOptions(result) {
  const line = battleLineup(result);
  return { ai: $('battle-ai').value, cash: Number($('battle-cash').value), ...(line ? { picks: line.picks, sides: line.sides } : {}) };
}
const battleOneSide = (line) => !!line && line.sides[0] > 0 && line.sides.every((s) => s === line.sides[0]);
function renderBattleSetup(result) {
  if (result !== current) return;
  const line = battleLineup(result), box = $('bt-seats');
  const busy = result._battles?.state === 'working';
  const options = (list, at) => list.map(([v, text]) => `<option value="${v}"${String(v) === String(at) ? ' selected' : ''}>${text}</option>`).join('');
  const shown = line ? JSON.stringify([result.project_id, line, busy]) : '';
  if (box.dataset.shown !== shown) {              // (drawn again only when it changed: a poll would close an open list)
    box.dataset.shown = shown;
    box.innerHTML = !line ? '' : line.sides.map((side, i) => `<div class="bt-seat"><span><i style="background:${PLAYER_COLORS[i % PLAYER_COLORS.length]}"></i>P${i + 1}</span>`
      + `<select data-bt-pick="${i}" aria-label="Faction of player ${i + 1}">${options(BATTLE_FACTIONS, line.picks[i])}</select>`
      + `<select data-bt-side="${i}" aria-label="Team of player ${i + 1}">${options([[0, 'No team'], [1, 'Team 1'], [2, 'Team 2'], [3, 'Team 3'], [4, 'Team 4']], side)}</select></div>`).join('');
    box.querySelectorAll('select').forEach((el) => {
      el.disabled = busy;
      el.onchange = () => {
        if (el.dataset.btPick !== undefined) line.picks[Number(el.dataset.btPick)] = el.value;
        else line.sides[Number(el.dataset.btSide)] = Number(el.value);
        box.dataset.shown = JSON.stringify([result.project_id, line, busy]);
        renderBattleData(result);
      };
      const row = Number(el.dataset.btPick ?? el.dataset.btSide);
      el.onfocus = () => { spotlightBaseIdx = row; drawPlanOverlay(); };
      el.onblur = () => { spotlightBaseIdx = null; drawPlanOverlay(); };
    });
  }
  const none = battleOneSide(line);
  $('bd-start').disabled = none;
  $('bt-watch').disabled = none || engineTest.starting;
  $('bt-watch').title = none ? 'Everyone is on one team: there is no one to fight' : 'Watch one game in the 3D view, in the game engine';
  $('bt-reset').disabled = busy;
  const picked = line?.picks.some((p) => p !== 'auto');
  const kinds = new Set(line?.sides.filter((s) => s));
  $('battle-plan').textContent = `${picked ? 'Your factions' : 'Factions in turn'}, ${kinds.size ? 'on teams' : 'each on its own side'}. ${$('battle-ai').selectedOptions[0].text} computer players, ${$('battle-speed').value}x.`;
}
$('bt-reset').onclick = () => { if (current) { current._lineup = null; renderBattleData(current); } };
['battle-ai', 'battle-cash', 'battle-speed'].forEach((id) => { $(id).addEventListener('change', () => renderBattleSetup(current)); });
function battleDataHeat(on) {
  battleData.heat = on;
  const b = $('bd-heat');
  b.textContent = on ? 'Hide the fighting' : 'Show the fighting on the Plan';
  b.setAttribute('aria-pressed', String(on));
  if (on && !$('view-preview').classList.contains('active')) document.querySelector('.vtab[data-view="preview"]')?.click();
  drawPlanOverlay();
}
function renderBattleData(result) {
  if (result !== current) return;
  const d = result._battles || { state: 'none' };
  const busy = d.state === 'working';
  renderBattleSetup(result);
  $('bd-start').classList.toggle('hidden', busy);
  $('bd-start').textContent = d.state === 'done' ? 'Get a new report' : 'Get report';
  $('bd-stop').classList.toggle('hidden', !busy);
  $('bd-count').disabled = busy;
  const bar = $('bd-progress');
  bar.classList.toggle('hidden', !busy);
  if (busy) {
    const pct = Math.round(100 * (d.share || 0));
    bar.setAttribute('aria-valuenow', pct);
    bar.querySelector('b').style.width = `${pct}%`;
    bar.querySelector('span').textContent = `${d.done} of ${d.total} fought · ${d.step}`;
  }
  const note = $('bd-note');
  note.textContent = '';
  if (d.state === 'failed') note.textContent = `The battles stopped: ${d.error}`;
  if (d.state === 'engine') note.textContent = `${d.reason || 'The game engine is not ready.'} ${(d.guide || [])[0] || ''}`;
  if (d.state === 'done' && d.stale) note.textContent = 'The map was edited since these battles: get a new report for the map as it is now.';
  if (battleOneSide(battleLineup(result))) note.textContent = 'Everyone is on one team: there is no one to fight. Put at least one player on another.';
  $('bd-result').classList.toggle('hidden', d.state !== 'done');
  if (d.state !== 'done') { if (battleData.heat) battleDataHeat(false); return; }
  $('bd-summary').textContent = `${d.battles} battle${d.battles === 1 ? '' : 's'}, ${d.minutes} minutes each on average${d.picks.includes('auto') ? ` · ${d.picks.every((p) => p === 'auto') ? 'every side' : 'Automatic'}: ${d.factions.map(factionName).join(', then ')}` : ''}`;
  const most = Math.max(1, ...d.starts.map((s) => s.income || 0));
  $('bd-starts').innerHTML = '<div class="bd-start bd-head"><span>Start</span><span>Income against the average</span><span></span><span>Units lost</span><span>First site</span><span>Fortress lost</span></div>'
    + d.starts.map((s, i) => {
      const col = PLAYER_COLORS[i % PLAYER_COLORS.length];
      return `<div class="bd-start" data-bd="${i}"><span><i style="background:${col}"></i>P${s.start}${s.side ? ` <span class="muted small">team ${s.side}</span>` : ''}${d.picks[i] === 'auto' ? '' : `<br><span class="muted small">${factionName(d.picks[i])}</span>`}</span>`
        + `<span class="bd-bar"><b style="width:${Math.round(100 * (s.income || 0) / most)}%;background:${col}"></b></span>`
        + `<span>${s.income === null ? '–' : `${Math.round(100 * s.income)}%`}</span>`
        + `<span>${s.lost.toLocaleString()}</span>`
        + `<span>${s.first_site === null ? 'none' : `${s.first_site} min`}</span>`
        + `<span>${s.fell ? `in ${s.fell} of ${d.battles}` : 'never'}</span></div>`;
    }).join('');
  document.querySelectorAll('#bd-starts [data-bd]').forEach((el) => {
    el.onmouseenter = () => { spotlightBaseIdx = Number(el.dataset.bd); drawPlanOverlay(); };
    el.onmouseleave = () => { spotlightBaseIdx = null; drawPlanOverlay(); };
  });
  const [ex, ey] = d.extent;
  $('bd-sites').innerHTML = d.sites.length ? d.sites.map((s, i) => {
    const tag = s.untaken ? ['lean', 'No one took it'] : (s.changes >= 1 ? ['hot', `Changed hands ${s.changes} times a battle`] : ['safe', 'Held once taken']);
    const by = s.untaken ? '' : `first taken after ${s.first} min · held by ${s.holders.map((p) => `P${p}`).join(', ')}`;
    return `<div class="contested-row" data-bs="${i}"><span><b>${escapeHtml(s.kind)}</b></span><span class="muted small">${by}</span><span class="c-tag ${tag[0]}">${tag[1]}</span></div>`;
  }).join('') : '<p class="muted small" style="margin:0">This map has no outposts, inns, signal fires or shipwrights.</p>';
  document.querySelectorAll('#bd-sites [data-bs]').forEach((el) => {
    const s = d.sites[Number(el.dataset.bs)];
    el.onmouseenter = () => { spotlightPoint = { at: [s.x / ex, 1 - s.y / ey], label: s.kind, color: s.changes >= 1 ? '#f49f3a' : '#78b362' }; drawPlanOverlay(); };
    el.onmouseleave = () => { spotlightPoint = null; drawPlanOverlay(); };
  });
  drawPlanOverlay();
}
async function loadBattleData(result) {
  clearTimeout(battleData.timer);
  if (!result || result !== current || result._discarding || result._bdPosting) return;
  let data;
  try {
    const res = await fetch(`/api/projects/${result.project_id}/battle-data`);
    if (!res.ok) return;
    data = await res.json();
  } catch (_) { return; }
  if (result !== current || result._bdPosting) return;
  result._battles = data;
  renderBattleData(result);
  if (result._battles.state === 'working') battleData.timer = setTimeout(() => loadBattleData(result), 1500);
}
$('bd-start').onclick = async () => {
  const result = current;
  if (!result) return;
  const count = Number($('bd-count').value);
  result._bdPosting = true;                     // the answer can take a few seconds: the map file may still be written
  const teams = result._battles?.teams;
  result._battles = { state: 'working', done: 0, total: count, share: 0, step: 'waiting for the map file', teams };
  renderBattleData(result);
  try {
    const res = await fetch(`/api/projects/${result.project_id}/battle-data`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ battles: count, ...battleOptions(result) }),
    });
    const data = await res.json();
    result._battles = res.ok ? { teams, ...data } : { state: 'failed', error: typeof data.detail === 'string' ? data.detail : 'the request was refused', teams };
  } catch (e) {
    result._battles = { state: 'failed', error: 'Map Forge did not answer.', teams };
  }
  result._bdPosting = false;
  renderBattleData(result);
  if (result._battles.state === 'working') battleData.timer = setTimeout(() => loadBattleData(result), 1500);
};
$('bd-stop').onclick = async () => {
  const result = current;
  clearTimeout(battleData.timer);
  await fetch(`/api/projects/${result.project_id}/battle-data`, { method: 'DELETE' }).catch(() => {});
  loadBattleData(result);
};
$('bd-heat').onclick = () => battleDataHeat(!battleData.heat);

function drawPlanOverlay() {
  if (window.StudioEditor?.isEditing()) { window.StudioEditor.renderCanvas(); return; }
  const ov = $('plan-overlay-canvas');
  const frame = $('viewer-frame');
  if (!ov || !frame || !$('view-preview').classList.contains('active')) return;
  const w = Math.round(frame.clientWidth), h = Math.round(frame.clientHeight);
  if (!w || !h) return;
  const dpr = window.devicePixelRatio || 1;
  if (ov.width !== Math.round(w * dpr) || ov.height !== Math.round(h * dpr)) {
    ov.width = Math.round(w * dpr);
    ov.height = Math.round(h * dpr);
  }
  const c = ov.getContext('2d');
  c.setTransform(dpr, 0, 0, dpr, 0, 0);
  c.clearRect(0, 0, w, h);
  const box = planImgBox();

  // 0. Where units fell in the map's battles (Battle Data)
  const fought = current?._battles;
  if (battleData.heat && fought?.state === 'done' && fought.hot?.length) {
    const [ex, ey] = fought.extent;
    const r = Math.max(9, (fought.cell / ex) * box.w * 1.05);
    c.save();
    fought.hot.forEach(([x, y, share]) => {
      const px = box.x + (x / ex) * box.w, py = box.y + (1 - y / ey) * box.h;
      const g = c.createRadialGradient(px, py, 0, px, py, r);
      const a = 0.16 + 0.62 * share;
      g.addColorStop(0, `rgba(255, 64, 30, ${a})`);
      g.addColorStop(1, 'rgba(255, 64, 30, 0)');
      c.fillStyle = g;
      c.fillRect(px - r, py - r, 2 * r, 2 * r);
    });
    c.restore();
  }

  // 1. Player Fortress Spotlight
  if (spotlightBaseIdx !== null && current && current._intel && current._intel.bases[spotlightBaseIdx]) {
    const b = current._intel.bases[spotlightBaseIdx];
    const px = box.x + b.at[0] * box.w;
    const py = box.y + b.at[1] * box.h;
    const col = PLAYER_COLORS[spotlightBaseIdx % PLAYER_COLORS.length];
    c.save();
    c.beginPath();
    c.arc(px, py, 24, 0, 2 * Math.PI);
    c.fillStyle = 'rgba(248, 228, 168, 0.2)';
    c.fill();
    c.lineWidth = 2.5;
    c.strokeStyle = '#f8e4a8';
    c.stroke();
    c.beginPath();
    c.arc(px, py, 32, 0, 2 * Math.PI);
    c.setLineDash([5, 4]);
    c.strokeStyle = col;
    c.lineWidth = 2;
    c.stroke();
    c.restore();
  }

  // 1b. Hotspot / Contested Objective Spotlight Reticle
  if (spotlightPoint && spotlightPoint.at) {
    const px = box.x + spotlightPoint.at[0] * box.w;
    const py = box.y + spotlightPoint.at[1] * box.h;
    const col = spotlightPoint.color || '#ff4b36';
    c.save();
    c.beginPath(); c.arc(px, py, 22, 0, 2 * Math.PI);
    c.fillStyle = 'rgba(255, 75, 54, 0.22)'; c.fill();
    c.lineWidth = 2.4; c.strokeStyle = col; c.stroke();
    c.beginPath();
    c.moveTo(px - 28, py); c.lineTo(px - 10, py);
    c.moveTo(px + 10, py); c.lineTo(px + 28, py);
    c.moveTo(px, py - 28); c.lineTo(px, py - 10);
    c.moveTo(px, py + 10); c.lineTo(px, py + 28);
    c.strokeStyle = '#fff3d4'; c.lineWidth = 1.6; c.stroke();
    if (spotlightPoint.label) {
      const uSc = uiScaleFactor();
      const bh = Math.round(20 * uSc);
      c.font = `600 ${Math.round(11 * uSc * 10) / 10}px Segoe UI, sans-serif`;
      const tw = c.measureText(spotlightPoint.label).width + Math.round(14 * uSc);
      const lx = Math.max(8, Math.min(w - tw - 8, px - tw / 2));
      const ly = py > bh + 24 ? py - bh - 18 : py + 28;
      c.fillStyle = 'rgba(15, 11, 7, 0.92)';
      c.strokeStyle = col; c.lineWidth = 1.2;
      c.beginPath(); c.roundRect(lx, ly, tw, bh, Math.round(6 * uSc)); c.fill(); c.stroke();
      c.fillStyle = '#fff5dc'; c.textAlign = 'center'; c.textBaseline = 'middle';
      c.fillText(spotlightPoint.label, lx + tw / 2, ly + bh / 2);
    }
    c.restore();
  }

  // 2. Persistent Multi-Line Tactical Distance Rulers (with on-map march timing pills!)
  renderRulerBar();
  const rulerBar = $('ruler-readout');
  const minTop = (rulerBar && !rulerBar.classList.contains('hidden'))
    ? Math.max(36, (rulerBar.offsetTop || 8) + (rulerBar.offsetHeight || 28) + 8)
    : 12;
  const placedBoxes = [];
  measureLines.forEach((ln, idx) => drawMeasureLine(c, box, w, h, ln, idx + 1, false, minTop, placedBoxes));
  if (measureDraft) drawMeasureLine(c, box, w, h, measureDraft, measureLines.length + 1, true, minTop, placedBoxes);
}

function toggleMeasure(force) {
  if (force !== false && window.StudioEditor?.isEditing()) {     // while editing: the editor's own measure tool
    window.StudioEditor.setActiveTool('measure');
    return;
  }
  measureMode = force !== undefined ? force : !measureMode;
  $('measure-btn').classList.toggle('on', measureMode);
  $('viewer-frame').classList.toggle('measuring', measureMode);
  if (!measureMode) {
    measureDraft = null;
    measureDragging = false;
    measureDownPt = null;
    drawPlanOverlay();
  } else {
    toast('Measure active: drag (or click A → B) to pin multiple timing lines on the map · Right-click removes last line (M to stop drawing).');
  }
}
$('measure-btn').onclick = () => toggleMeasure();

function planUv(event) {
  const frame = $('viewer-frame').getBoundingClientRect();
  const box = planImgBox();
  return [
    Math.max(0, Math.min(1, (event.clientX - frame.left - box.x) / Math.max(1, box.w))),
    Math.max(0, Math.min(1, (event.clientY - frame.top - box.y) / Math.max(1, box.h))),
  ];
}
$('plan-overlay-canvas').addEventListener('pointerdown', (e) => {
  if (!measureMode) return;
  if (e.button === 2) {
    e.preventDefault();
    if (measureDraft) { measureDraft = null; measureDragging = false; }
    else if (measureLines.length) { measureLines.pop(); }
    drawPlanOverlay();
    return;
  }
  if (e.button !== 0) return;
  const uv = planUv(e);
  // Click-A -> Click-B completion when a draft start is already waiting
  if (measureDraft && !measureDragging) {
    measureDraft.end = uv;
    const distPx = Math.hypot((measureDraft.end[0] - measureDraft.start[0]) * planImgBox().w, (measureDraft.end[1] - measureDraft.start[1]) * planImgBox().h);
    if (distPx >= 8) {
      measureLines.push({ id: measureNextId++, start: measureDraft.start, end: measureDraft.end, color: measureDraft.color });
    }
    measureDraft = null;
    drawPlanOverlay();
    return;
  }
  const color = MEASURE_COLORS[measureLines.length % MEASURE_COLORS.length];
  measureDragging = true;
  measureDownPt = [e.clientX, e.clientY];
  measureDraft = { start: uv, end: uv, color };
  $('plan-overlay-canvas').setPointerCapture(e.pointerId);
  drawPlanOverlay();
});
$('plan-overlay-canvas').addEventListener('pointermove', (e) => {
  if (!measureMode || !measureDraft) return;
  measureDraft.end = planUv(e);
  drawPlanOverlay();
});
$('plan-overlay-canvas').addEventListener('pointerup', (e) => {
  if (!measureMode || !measureDragging || !measureDraft) return;
  measureDragging = false;
  const movePx = measureDownPt ? Math.hypot(e.clientX - measureDownPt[0], e.clientY - measureDownPt[1]) : 0;
  measureDownPt = null;
  if (movePx >= 12) {
    // Drag-to-measure: pin this line immediately!
    measureDraft.end = planUv(e);
    measureLines.push({ id: measureNextId++, start: measureDraft.start, end: measureDraft.end, color: measureDraft.color });
    measureDraft = null;
  }
  // If movePx < 12 (a clean click), keep measureDraft open waiting for the second click!
  drawPlanOverlay();
});
$('plan-overlay-canvas').addEventListener('contextmenu', (e) => { if (measureMode) e.preventDefault(); });

function updateStarButton() {
  const btn = $('star-btn');
  if (!btn || !current) return;
  const on = starredIds.has(current.project_id);
  btn.classList.toggle('starred', on);
  btn.innerHTML = on ? '&#9733; Kept' : '&#9734; Keep';
}
$('star-btn').onclick = () => {
  if (!current) return;
  const id = current.project_id;
  if (starredIds.has(id)) starredIds.delete(id); else starredIds.add(id);
  updateStarButton();
  renderHistory();
  if (activeResultMode === 'gallery') renderGallery();
};

function show(result) {
  current = result;
  const s = result.summary;
  updateRoomNav();
  setRoom('result');
  hideToast();
  measureLines = []; measureDraft = null; measureDragging = false; measureDownPt = null;
  spotlightBaseIdx = null; spotlightPoint = null;
  drawPlanOverlay();

  $('result-title').textContent = result.title;
  updateStarButton();
  $('result-description').textContent = result.description || '';
  $('result-description').classList.toggle('hidden', !result.description);
  $('map-name').value = result.name || result.title;

  const isCustom = !!result.custom;
  const fromLibrary = result.source === 'library' && !!result.library_folder;
  const hasOrigin = result.has_origin !== false && !!result.origin_url;
  const hasSeed = result.seed !== null && result.seed !== undefined;

  // Source-aware studio buttons (safe Close for custom maps, Open in Library, Load recipe)
  const discardSpan = $('discard-btn').querySelector('span');
  if (discardSpan) discardSpan.textContent = isCustom ? 'Close' : 'Discard';
  $('discard-btn').title = isCustom
    ? 'Close from this Studio session — your map files on disk are untouched (Delete)'
    : 'Discard this map and advance to the next (Delete)';
  $('name-dice').classList.toggle('hidden', isCustom);
  $('save-btn').classList.toggle('hidden', fromLibrary);
  $('save-later-btn').classList.toggle('hidden', fromLibrary);
  $('run-btn').classList.toggle('hidden', fromLibrary);
  $('open-in-lib-btn').classList.toggle('hidden', !fromLibrary);
  $('load-recipe-btn').classList.toggle('hidden', !result.recipe_settings);
  $('keep-seed-btn').classList.toggle('hidden', !hasSeed);

  // Origin viewer tab: hide cleanly when inspecting a custom map without a War Table origin
  const originTab = document.querySelector('.vtab[data-view="origin"]');
  if (originTab) {
    originTab.classList.toggle('hidden', !hasOrigin);
    if (!hasOrigin && originTab.classList.contains('active')) {
      document.querySelector('.vtab[data-view="preview"]')?.click();
    }
  }

  function renderHeroTags(res) {
    const sm = res.summary || {};
    const cap = (x) => (x ? x[0].toUpperCase() + x.slice(1) : x);
    const water = { auto: null, braided: 'Braided river', pools: 'Pools', marsh: 'Marshland', lake: 'Great lake', lakes: 'Lakes', cave: null }[sm.waterform];
    const atmo = String(sm.atmosphere).startsWith('sun:') ? `Shadow of Mordor (${sm.atmosphere.slice(4)} sun)` : cap(sm.atmosphere);
    const sea = { island_realm: 'Island realm', inland_sea: 'Inland sea', islands: 'Islands', island_chain: 'Island chain', coast: 'Coast', isthmus: 'Isthmus', bay: 'Bay' }[sm.landmass];
    const pocket = sm.pocket ? [`Defensible pocket - ${sm.pocket} pass${sm.pocket > 1 ? 'es' : ''}`] : [];
    const sourceBadge = res.custom
      ? (res.source === 'library' ? (res.library_active === false ? 'Library · Stored on PC' : 'Library · In Game') : 'Loaded custom file')
      : null;
    const dimsTag = res.custom && sm.width_cells && sm.height_cells ? [`${sm.width_cells} × ${sm.height_cells} cells`] : [];
    const camTag = res.custom && sm.camera_height ? [`Camera ${Math.round(sm.camera_height)}`] : [];
    const formTag = sm.landform && sm.landform !== 'custom' ? [cap(sm.landform)] : [];
    const seedTag = (res.seed !== null && res.seed !== undefined) ? [`seed ${res.seed}`] : [];
    const flowLabels = { two: '2-way front', three: '3-way front', passes: '2-pass ridge', flanks: 'Flank massif', river: 'River front' };
    const frontTag = sm.flow && sm.flow.front_kind && flowLabels[sm.flow.front_kind] ? [flowLabels[sm.flow.front_kind]] : [];
    const fallsTag = sm.falls ? [`${sm.falls} waterfall${sm.falls > 1 ? 's' : ''}`] : [];
    const tags = [
      `${sm.players} player${sm.players === 1 ? '' : 's'}`, ...dimsTag, ...formTag, ...(sea ? [sea] : []),
      ...frontTag, ...pocket, ...(water ? [water] : []), ...fallsTag,
      ...(res.custom && sm.realm === 'surface' ? [] : [cap(sm.realm)]),
      atmo, ...camTag, ...seedTag,
    ];
    $('result-tags').innerHTML = (sourceBadge ? `<span class="tag tag-custom">${escapeHtml(sourceBadge)}</span>` : '')
      + tags.map((t) => `<span class="tag">${escapeHtml(t)}</span>`).join('');
  }
  window._refreshHeroTags = renderHeroTags;
  renderHeroTags(result);

  const bust = `?${Date.now()}`;
  $('view-preview').onload = () => { if (result === current) { renderIntel(result); drawPlanOverlay(); } };
  setOverlay('');
  loadMarkers(result);
  loadTactics(result);
  renderBattleData(result);
  loadBattleData(result);
  $('view-minimap').src = result.minimap_url + bust;
  if (hasOrigin) $('view-origin').src = result.origin_url + bust;
  else $('view-origin').removeAttribute('src');
  if (view3d && view3d.id !== result.project_id) close3d();
  if (activeResultMode === 'inspect' && $('view-3d').classList.contains('active')) open3d();
  gameView.result = result;
  if (activeResultMode === 'inspect' && $('view-game').classList.contains('active')) openGame();

  renderIntel(result);
  window.StudioEditor?.onProjectShown(result);
  const hasRegions = s.regions && s.regions.length > 0;
  if ($('mix-card-label')) $('mix-card-label').textContent = hasRegions ? 'Region mix' : 'Map profile';
  $('mix-bar').classList.toggle('hidden', !hasRegions);
  $('mix-legend').classList.toggle('hidden', !hasRegions);
  if (hasRegions) {
    renderMix(s.regions, 'mix-bar', 'mix-legend');
    $('map-profile-pills')?.classList.add('hidden');
  } else if ($('map-profile-pills')) {
    const prof = [];
    if (s.width_cells && s.height_cells) prof.push(`${s.width_cells} × ${s.height_cells} playable cells`);
    prof.push(`${s.players} player start${s.players === 1 ? '' : 's'}`);
    if (s.camera_height) prof.push(`Camera zoom ${Math.round(s.camera_height)}`);
    prof.push(`${(s.trees || 0).toLocaleString()} trees · ${(s.shrubs || 0).toLocaleString()} shrubs`);
    $('map-profile-pills').innerHTML = prof.map((t) => `<span class="tag">${escapeHtml(t)}</span>`).join('');
    $('map-profile-pills').classList.remove('hidden');
  }

  function renderDossierDetails(result) {
    const s = result.summary || {};
    const badges = [];
    badges.push(s.connected ? ['ok', 'All bases connected'] : ['bad', 'Bases cut off']);
    badges.push(s.unreachable_farms ? ['warn', `${s.unreachable_farms} farm sites unreachable`] : ['ok', 'Every farm site reachable']);
    badges.push(s.buildable >= 0.95 ? ['ok', `${Math.round(s.buildable * 100)}% buildable at bases`] : ['warn', `${Math.round(s.buildable * 100)}% buildable at bases`]);
    if (s.income_spread !== null && s.income_spread !== undefined) {
      const inc = Math.round(s.income_spread * 100);
      badges.push(s.income_spread <= 0.15 ? ['ok', `Income within ${inc}%`] : ['warn', `Income off by ${inc}%`]);
    } else if (s.territory_spread !== null && s.territory_spread !== undefined) {
      badges.push(s.territory_spread <= 0.15 ? ['ok', `Territory within ${Math.round(s.territory_spread * 100)}%`] : ['warn', `Territory off by ${Math.round(s.territory_spread * 100)}%`]);
    }
    const coreFarms = s.core_farms_per_base || [];
    if (coreFarms.length >= 2) {
      const gap = Math.max(...coreFarms) - Math.min(...coreFarms);
      badges.push(gap <= 2 ? ['ok', `Core farms ${Math.min(...coreFarms)}–${Math.max(...coreFarms)}/base`]
        : ['warn', `Core farms spread ${Math.min(...coreFarms)}–${Math.max(...coreFarms)}`]);
    }
    $('badges').innerHTML = badges.map(([c, t]) => `<span class="badge ${c}">${escapeHtml(t)}</span>`).join('');

    const farms = s.farms_per_base || [];
    const maxFarms = Math.max(12, ...farms);
    const fAvg = farms.length ? (farms.reduce((a, b) => a + b, 0) / farms.length).toFixed(1) : '0';
    $('farm-summary').textContent = `Avg ${fAvg} / base (stock ~9) · hover a base to spotlight`;
    $('farm-bars').innerHTML = farms.map((n, i) => {
      const pct = Math.max(10, Math.round((n / maxFarms) * 100));
      const col = PLAYER_COLORS[i % PLAYER_COLORS.length];
      return `<div class="bar ${n < 7 ? 'low' : ''}" data-base="${i}" title="Player ${i + 1}: ${n} AI farm sites">`
        + `<span class="bar-val">${n}</span>`
        + `<div class="bar-track"><i style="height:${pct}%"></i></div>`
        + `<span class="bar-lbl"><span class="p-dot" style="background:${col}"></span>P${i + 1}</span></div>`;
    }).join('');
    $('farm-bars').querySelectorAll('.bar[data-base]').forEach((bar) => {
      const idx = parseInt(bar.dataset.base, 10);
      bar.onmouseenter = () => { spotlightBaseIdx = idx; drawPlanOverlay(); };
      bar.onmouseleave = () => { spotlightBaseIdx = null; drawPlanOverlay(); };
    });

    $('lair-list').innerHTML = listItems(s.lairs, 'None');
    $('site-list').innerHTML = listItems(s.sites, 'None');
    const feats = { ...(s.features || {}) };
    Object.entries(s.planned || {}).forEach(([k, want]) => { const got = feats[k] || 0; if (want > got) feats[k] = `${got} of ${want}`; });
    if (s.houses) feats.houses = s.houses;
    (s.water || []).forEach((w) => { feats[w.kind + 's'] = (feats[w.kind + 's'] || 0) + 1; });
    if (s.lakes) feats.lakes = s.lakes;
    if (s.road_segments) feats[s.road ? 'road pieces' : 'road'] = s.road_segments;
    if (s.trail_segments) feats['trail pieces'] = s.trail_segments;
    if (s.falls) feats.waterfalls = s.falls;
    if (s.extras && s.extras.length) feats['extra landforms'] = s.extras.join(', ');
    if (s.flow && s.flow.front_kind) feats['strategic front'] = s.flow.front_kind + (s.flow.front_gaps ? ` (${s.flow.front_gaps} ways)` : '');
    if (s.set_pieces) feats['terrain set pieces'] = s.set_pieces;
    $('feature-list').innerHTML = listItems(feats, 'None');

    const treePct = Math.min(100, Math.round(((s.trees || 0) / 1200) * 100));
    const shrubPct = Math.min(100, Math.round(((s.shrubs || 0) / 2000) * 100));
    $('budget-bars').innerHTML = `
      <div class="budget-row"><div class="budget-head"><span>Trees</span><b>${(s.trees || 0).toLocaleString()} / 1,200</b></div><div class="budget-track"><i style="width:${treePct}%"></i></div></div>
      <div class="budget-row"><div class="budget-head"><span>Shrubs</span><b>${(s.shrubs || 0).toLocaleString()} / 2,000</b></div><div class="budget-track shrub"><i style="width:${shrubPct}%"></i></div></div>`;

    $('life-list').innerHTML = listItems({ 'ambient sounds': s.sounds, crows: s.crows }, 'Quiet');
    if (s.sound_bed) $('life-list').innerHTML += `<li><span>Sound bed</span><b>${escapeHtml(pretty(s.sound_bed.replace('AmbStream_', '')))}</b></li>`;

    $('result-warnings').innerHTML = (result.warnings || []).map((w) => `<li>${escapeHtml(w)}</li>`).join('');
    $('warn-badge').classList.toggle('hidden', !(result.warnings && result.warnings.length));
    $('result-stats').innerHTML = (result.stats || []).map((x) => `<li>${escapeHtml(x)}</li>`).join('');
  }
  window._refreshDossierDetails = renderDossierDetails;
  renderDossierDetails(result);
  renderHistory();
}

async function discardProject(target, silent) {
  if (!target || target._discarding) return false;
  target._discarding = true;
  if (target._abort) { try { target._abort.abort(); } catch (_) {} }
  if (target === current) {
    $('view-preview').removeAttribute('src');
    $('view-minimap').removeAttribute('src');
    $('view-origin').removeAttribute('src');
  }
  const idx = history.indexOf(target);
  try {
    const res = await fetch(`/api/projects/${target.project_id}`, { method: 'DELETE' });
    if (!res.ok && res.status !== 404) {
      target._discarding = false;
      if (!silent) toast('Error: ' + await res.text(), true);
      return false;
    }
  } catch (_) {
    target._discarding = false;
    if (!silent) toast('Could not discard map.', true);
    return false;
  }
  starredIds.delete(target.project_id);
  if (idx >= 0) history.splice(idx, 1);
  if (target === current) {
    if (history.length) {
      show(history[Math.min(idx >= 0 ? idx : 0, history.length - 1)]);
    } else {
      current = null;
      updateRoomNav();
      setRoom('forge');
    }
  } else {
    renderHistory();
  }
  if (activeResultMode === 'gallery') renderGallery();
  if (activeResultMode === 'compare') {
    if (history.length < 2) setResultMode('inspect'); else renderCompare();
  }
  if (!silent) {
    toast(target.custom ? `Closed "${target.title}" (your original map files are untouched).` : `Discarded "${target.title}".`);
  }
  return true;
}

$('discard-btn').onclick = () => discardProject(current);
$('open-in-lib-btn').onclick = () => {
  if (!current || !current.library_folder) return;
  const folder = current.library_folder;
  trashOpen = false;
  if (multiMode) setMultiMode(false);
  mapShown = folder;
  setRoom('library');
};
$('load-recipe-btn').onclick = () => {
  if (!current || !current.recipe_settings) return;
  useSettings(current.recipe_settings);
};
$('discard-others-btn').onclick = async () => {
  if (history.length < 2) return;
  const hasStars = history.some((r) => starredIds.has(r.project_id));
  const drop = history.filter((r) => (hasStars ? !starredIds.has(r.project_id) : r !== current));
  if (!drop.length) { toast('Every map in this session is starred.'); return; }
  for (const r of drop) await discardProject(r, true);
  toast(`Discarded ${drop.length} map${drop.length === 1 ? '' : 's'}.`);
};

function renderHistory() {
  updateRoomNav();
  $('history-wrap').classList.toggle('hidden', history.length < 2);
  $('history').innerHTML = '';
  history.forEach((r) => {
    const wrap = document.createElement('div');
    wrap.className = 'hist-card';
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'hist-pick' + (r === current ? ' current' : '');
    const star = starredIds.has(r.project_id) ? '<span class="hist-star-badge">&#9733;</span>' : '';
    const s = r.summary || {};
    const lead = (s.regions && s.regions[0]) ? s.regions[0].name.split('/')[0].trim() : (r.custom ? 'Custom' : '');
    const fArr = s.farms_per_base || [];
    const sub = [lead, s.landform && s.landform !== 'open' && s.landform !== 'custom' ? s.landform : '', fArr.length ? `${Math.min(...fArr)}f` : ''].filter(Boolean).join(' · ');
    const revQ = r._editRev ? `?v=${r._editRev}` : '';
    b.innerHTML = `<img src="${r.preview_url}${revQ}" alt=""><div class="hist-meta"><span class="hist-title">${star}${escapeHtml(r.title)}</span><span class="hist-sub">${escapeHtml(sub)}</span></div>`;
    b.onclick = () => { setResultMode('inspect'); show(r); };

    const x = document.createElement('span');
    x.className = 'hist-x';
    x.setAttribute('role', 'button'); x.setAttribute('tabindex', '0');
    x.setAttribute('aria-label', `${r.custom ? 'Close' : 'Discard'} ${r.title}`); x.title = r.custom ? 'Close from session' : 'Quick discard';
    x.textContent = '×';
    x.onclick = (e) => { e.stopPropagation(); discardProject(r); };
    x.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); discardProject(r); } };

    wrap.append(b, x);
    $('history').appendChild(wrap);
  });
  const i = history.indexOf(current);
  $('history-pos').textContent = i >= 0 ? `${i + 1} of ${history.length}` : '';
  $('hist-prev').disabled = i <= 0;
  $('hist-next').disabled = i < 0 || i >= history.length - 1;
  const starredCount = history.filter((r) => starredIds.has(r.project_id)).length;
  const dropCount = starredCount ? history.length - starredCount : Math.max(0, history.length - 1);
  $('discard-others-btn').textContent = starredCount ? `Discard unstarred (${dropCount})` : `Discard others (${dropCount})`;
  $('discard-others-btn').disabled = dropCount === 0;
  const on = $('history').querySelector('.current');
  if (on) on.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}

function stepHistory(d) {
  const i = history.indexOf(current) + d;
  if (i >= 0 && i < history.length) show(history[i]);
}
$('hist-prev').onclick = () => stepHistory(-1);
$('hist-next').onclick = () => stepHistory(1);

// Multi-map Gallery Grid
let galleryFilter = 'all';
document.querySelectorAll('#gallery-filter .fpill').forEach((b) => {
  b.onclick = () => {
    galleryFilter = b.dataset.gfilter;
    document.querySelectorAll('#gallery-filter .fpill').forEach((x) => x.classList.toggle('on', x === b));
    renderGallery();
  };
});
function renderGallery() {
  const grid = $('gallery-grid');
  const items = galleryFilter === 'starred' ? history.filter((r) => starredIds.has(r.project_id)) : history;
  grid.innerHTML = '';
  if (!items.length) {
    grid.innerHTML = '<p class="muted" style="padding:1rem">No maps match this filter yet.</p>';
    return;
  }
  const cap = (x) => (x ? x[0].toUpperCase() + x.slice(1) : x);
  items.forEach((r) => {
    const s = r.summary;
    const star = starredIds.has(r.project_id);
    const farms = s.farms_per_base || [];
    const fTxt = farms.length ? `${Math.min(...farms)}${Math.min(...farms) === Math.max(...farms) ? '' : '–' + Math.max(...farms)} farms` : '0 farms';
    const lairs = Object.values(s.lairs || {}).reduce((a, b) => a + b, 0);
    const lead = (s.regions && s.regions[0]) ? s.regions[0].name.split('/')[0].trim() : (r.custom ? 'Custom map' : 'Wilds');
    const card = document.createElement('div');
    card.className = 'gal-card' + (star ? ' starred' : '');
    const instBtn = r.source === 'library'
      ? ''
      : '<button type="button" class="ghost small-btn gal-inst">Install</button>'
        + '<button type="button" class="ghost small-btn gal-store" title="Save to PC vault (Stored on PC) without installing in BFME2">Save later</button>';
    const revQ = r._editRev ? `?v=${r._editRev}` : '';
    card.innerHTML = `
      <div class="gal-img-wrap" title="Inspect ${escapeHtml(r.title)}">
        <img src="${r.preview_url}${revQ}" alt="${escapeHtml(r.title)}">
        <div class="gal-top-badges">
          <span class="tag ${r.custom ? 'tag-custom' : ''}">${escapeHtml(lead)}</span>
          <span class="badge ${s.connected ? 'ok' : 'bad'}">${s.connected ? 'Playable' : 'Cut off'}</span>
        </div>
      </div>
      <div class="gal-body">
        <div class="gal-head"><strong>${escapeHtml(r.title)}</strong><span class="muted small">${s.players}p</span></div>
        <div class="gal-meta"><span>${escapeHtml(cap(s.landform))}</span><span>${escapeHtml(fTxt)}</span><span>${lairs} lairs</span></div>
        <div class="gal-actions">
          <button type="button" class="ghost small-btn star-btn ${star ? 'starred' : ''}">${star ? '★ Kept' : '☆ Keep'}</button>
          <button type="button" class="primary small-btn gal-open">Inspect</button>
          ${instBtn}
          <button type="button" class="ghost small-btn danger gal-drop" title="${r.custom ? 'Close from session' : 'Discard'}">&times;</button>
        </div>
      </div>`;
    card.querySelector('.gal-img-wrap').onclick = () => { setResultMode('inspect'); show(r); };
    card.querySelector('.gal-open').onclick = () => { setResultMode('inspect'); show(r); };
    card.querySelector('.star-btn').onclick = () => {
      if (starredIds.has(r.project_id)) starredIds.delete(r.project_id); else starredIds.add(r.project_id);
      updateStarButton(); renderHistory(); renderGallery();
    };
    const galInst = card.querySelector('.gal-inst');
    if (galInst) {
      galInst.onclick = async () => {
        const resp = await fetch(`/api/projects/${r.project_id}/save`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: r.name || r.title }) });
        const text = await resp.text();
        toast(resp.ok ? text : 'Error: ' + text, !resp.ok, true);
        if (resp.ok) loadMaps(null, true);
      };
    }
    const galStore = card.querySelector('.gal-store');
    if (galStore) {
      galStore.onclick = async () => {
        const resp = await fetch(`/api/projects/${r.project_id}/save-later`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: r.name || r.title }) });
        const text = await resp.text();
        toast(resp.ok ? text : 'Error: ' + text, !resp.ok, true);
        if (resp.ok) loadMaps(null, true);
      };
    }
    card.querySelector('.gal-drop').onclick = () => discardProject(r);
    grid.appendChild(card);
  });
}

// Side-by-side Compare Arena
let cmpPair = [0, 1];
function renderCompare() {
  if (history.length < 2) { setResultMode('inspect'); return; }
  cmpPair = [Math.min(cmpPair[0], history.length - 1), Math.min(cmpPair[1], history.length - 1)];
  if (cmpPair[0] === cmpPair[1]) cmpPair[1] = (cmpPair[0] + 1) % history.length;
  const rA = history[cmpPair[0]], rB = history[cmpPair[1]];
  const avgF = (r) => { const f = r.summary.farms_per_base || []; return f.length ? f.reduce((a, b) => a + b, 0) / f.length : 0; };
  const farmA = avgF(rA), farmB = avgF(rB);
  const sprA = rA.summary.territory_spread, sprB = rB.summary.territory_spread;
  const body = $('compare-body');
  body.innerHTML = '';
  const cap = (x) => (x ? x[0].toUpperCase() + x.slice(1) : x);
  cmpPair.forEach((idx, slot) => {
    const r = history[idx];
    const s = r.summary;
    const farms = s.farms_per_base || [];
    const fMin = farms.length ? Math.min(...farms) : 0, fMax = farms.length ? Math.max(...farms) : 0;
    const fTxt = !farms.length ? '—' : (fMin === fMax ? `${fMin} / base` : `${fMin}–${fMax} / base`);
    const farmWin = (slot === 0 && farmA > farmB) || (slot === 1 && farmB > farmA);
    const sprWin = sprA != null && sprB != null && ((slot === 0 && sprA < sprB) || (slot === 1 && sprB < sprA));
    const lairs = Object.values(s.lairs || {}).reduce((a, b) => a + b, 0);
    const sites = Object.values(s.sites || {}).reduce((a, b) => a + b, 0);
    const lead = (s.regions && s.regions[0])
      ? `${s.regions[0].name} ${Math.round(s.regions[0].share * 100)}%`
      : (r.custom ? `Custom · ${s.width_cells || '?'}×${s.height_cells || '?'}` : 'The wilds');
    const wf = s.waterform === 'auto' ? (s.lakes ? 'Lakes' : 'Standard') : cap(s.waterform);
    const starred = starredIds.has(r.project_id);
    const col = document.createElement('div');
    col.className = 'cmp-col';
    const cmpInstBtn = r.source === 'library'
      ? ''
      : '<button type="button" class="ghost small-btn cmp-inst">Install into BFME2</button>'
        + '<button type="button" class="ghost small-btn cmp-store" title="Save to PC vault without installing in BFME2">Save for later</button>';
    col.innerHTML = `
      <div class="cmp-head">
        <select class="cmp-pick">${history.map((h, k) => `<option value="${k}" ${k === idx ? 'selected' : ''}>${starredIds.has(h.project_id) ? '★ ' : ''}${h.custom ? '[Custom] ' : ''}${escapeHtml(h.title)}</option>`).join('')}</select>
        <button type="button" class="ghost small-btn star-btn ${starred ? 'starred' : ''}">${starred ? '★ Kept' : '☆ Keep'}</button>
      </div>
      <img class="cmp-img" src="${r.preview_url}${r._editRev ? `?v=${r._editRev}` : ''}" alt="${escapeHtml(r.title)}" title="Click to inspect">
      <div class="cmp-stats">
        <div class="cmp-stat"><span>${r.custom && !(s.regions && s.regions.length) ? 'Source &amp; size' : 'Region'}</span><b>${escapeHtml(lead)}</b></div>
        <div class="cmp-stat"><span>Landform &amp; water</span><b>${escapeHtml(cap(s.landform))} · ${escapeHtml(wf)}</b></div>
        <div class="cmp-stat ${farmWin ? 'win' : ''}"><span>AI farm sites</span><b>${escapeHtml(fTxt)}</b></div>
        <div class="cmp-stat ${sprWin ? 'win' : ''}"><span>Lairs, sites &amp; balance</span><b>${lairs} lairs · ${sites} sites${s.territory_spread != null ? ` · ±${Math.round(s.territory_spread * 100)}%` : ''}</b></div>
      </div>
      <div class="badges">
        <span class="badge ${s.connected ? 'ok' : 'bad'}">${s.connected ? 'Bases connected' : 'Bases cut off'}</span>
        ${s.territory_spread !== null && s.territory_spread !== undefined ? `<span class="badge ${s.territory_spread <= 0.15 ? 'ok' : 'warn'}">Territory ±${Math.round(s.territory_spread * 100)}%</span>` : ''}
      </div>
      ${r.description ? `<p class="result-description">${escapeHtml(r.description)}</p>` : ''}
      <div class="cmp-actions">
        <button type="button" class="primary small-btn cmp-open">Inspect map</button>
        ${cmpInstBtn}
        <button type="button" class="ghost small-btn danger cmp-drop">${r.custom ? 'Close' : 'Discard'}</button>
      </div>`;
    col.querySelector('.cmp-pick').onchange = (e) => { cmpPair[slot] = parseInt(e.target.value, 10); renderCompare(); };
    col.querySelector('.star-btn').onclick = () => {
      if (starredIds.has(r.project_id)) starredIds.delete(r.project_id); else starredIds.add(r.project_id);
      updateStarButton(); renderHistory(); renderCompare();
    };
    col.querySelector('.cmp-img').onclick = () => { setResultMode('inspect'); show(r); };
    col.querySelector('.cmp-open').onclick = () => { setResultMode('inspect'); show(r); };
    const cmpInst = col.querySelector('.cmp-inst');
    if (cmpInst) {
      cmpInst.onclick = async () => {
        const resp = await fetch(`/api/projects/${r.project_id}/save`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: r.name || r.title }) });
        const text = await resp.text();
        toast(resp.ok ? text : 'Error: ' + text, !resp.ok, true);
        if (resp.ok) loadMaps(null, true);
      };
    }
    const cmpStore = col.querySelector('.cmp-store');
    if (cmpStore) {
      cmpStore.onclick = async () => {
        const resp = await fetch(`/api/projects/${r.project_id}/save-later`, {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: r.name || r.title }) });
        const text = await resp.text();
        toast(resp.ok ? text : 'Error: ' + text, !resp.ok, true);
        if (resp.ok) loadMaps(null, true);
      };
    }
    col.querySelector('.cmp-drop').onclick = () => discardProject(r);
    body.appendChild(col);
  });
}

// =============================================================== 7. VIEWER TABS, 3D, GAME VIEW, ACTIONS
function activateViewerTab(viewName, { fromEditor = false } = {}) {
  document.querySelectorAll('.vtab').forEach((x) => x.classList.toggle('active', x.dataset.view === viewName));
  $('view-preview').classList.toggle('active', viewName === 'preview');
  $('view-minimap-wrap').classList.toggle('active', viewName === 'minimap');
  $('view-origin').classList.toggle('active', viewName === 'origin');
  $('view-3d').classList.toggle('active', viewName === '3d');
  $('view-game').classList.toggle('active', viewName === 'game');
  $('plan-meta-row').classList.toggle('hidden', viewName !== 'preview');
  $('overlay-bar').classList.toggle('hidden', viewName !== 'preview');
  $('overlay-key').classList.toggle('hidden', viewName !== 'preview' || !overlayShown);
  $('measure-btn').classList.toggle('hidden', viewName !== 'preview');
  const canEditHere = viewName === 'preview' || viewName === '3d';
  $('edit-map-btn')?.classList.toggle('hidden', !canEditHere || !window.StudioEditor?.isEnabled());
  $('plan-overlay-canvas').classList.toggle('hidden', viewName !== 'preview');
  if (viewName !== 'preview') $('ruler-readout')?.classList.add('hidden');
  if (viewName !== 'preview' && measureMode) toggleMeasure(false);
  if (!fromEditor && window.StudioEditor?.isEditing()) {
    if (viewName === '3d') window.StudioEditor.setViewMode?.('3d');
    else if (viewName === 'preview') window.StudioEditor.setViewMode?.('2d');
    else window.StudioEditor.exit();
  }
  $('enlarge-btn').classList.toggle('hidden', viewName === '3d' || viewName === 'game');
  if (viewName === '3d') open3d(); else { engineLiveStop(); view3d?.handle?.hide(); }
  if (viewName === 'game') openGame();
  if (viewName === 'preview') drawPlanOverlay();
  place3dTools();
}

// The 3D view's buttons (game engine view, whole map, go to base, full window) sit in the bar above the
// picture, beside Edit Map, so they never cover the map; in Full window they float over it, where there's room.
function place3dTools() {
  const tools = document.querySelector('.view3d-tools');
  const bar = document.querySelector('.viewer-tools-right');
  if (!tools || !bar) return;
  const view = $('view-3d');
  const full = view.classList.contains('full');
  if (full && tools.parentElement !== view) view.insertBefore(tools, view.children[1] || null);
  if (!full && tools.parentElement !== bar) bar.prepend(tools);
  tools.classList.toggle('in-bar', !full);
  tools.classList.toggle('hidden', !view.classList.contains('active'));
}

document.querySelectorAll('.vtab').forEach((t) => {
  t.onclick = () => activateViewerTab(t.dataset.view);
});

const gameView = { id: null, timer: null, shown: null, result: null };
async function openGame() {
  const id = gameView.result?.project_id;
  if (!id) return;
  if (gameView.id !== id) {
    gameView.id = id; gameView.shown = null;
    $('game-thumbs').innerHTML = ''; $('game-main').classList.add('hidden'); $('game-caption').classList.add('hidden');
  }
  clearTimeout(gameView.timer);
  const status = $('game-status');
  let engine;
  try { engine = await (await fetch('/api/engine/status')).json(); } catch { engine = { state: 'unavailable', reason: 'The app could not be reached.', guide: [] }; }
  if (gameView.id !== id) return;
  if (engine.state !== 'ready') {
    status.classList.remove('hidden');
    status.innerHTML = '';
    const box = document.createElement('div'); box.className = 'game-guide';
    const head = document.createElement('p'); head.textContent = engine.reason; box.appendChild(head);
    const list = document.createElement('ul');
    for (const line of engine.guide || []) { const li = document.createElement('li'); li.textContent = line; list.appendChild(li); }
    box.appendChild(list);
    if (engine.can_get) {
      const get = document.createElement('button'); get.type = 'button'; get.className = 'primary engine-get-btn';
      get.textContent = `${engine.outdated ? 'Update' : 'Get'} the game engine view (${engine.size_mb} MB)`;
      get.onclick = () => engineGet(() => openGame());
      box.append(get, ' ');
    }
    const again = document.createElement('button'); again.type = 'button'; again.className = 'ghost'; again.textContent = 'Check again';
    again.onclick = () => openGame();
    const quick = document.createElement('button'); quick.type = 'button'; quick.className = 'ghost'; quick.textContent = 'Open the 3D tab';
    quick.onclick = () => document.querySelector('.vtab[data-view="3d"]').click();
    box.append(again, ' ', quick);
    status.appendChild(box);
    return;
  }
  let job;
  try { job = await (await fetch(`/api/projects/${id}/engine`)).json(); } catch { job = { state: 'failed', shots: [] }; }
  if (gameView.id !== id) return;
  const shots = job.shots || [];
  const thumbs = $('game-thumbs');
  for (const shot of shots) {
    if (thumbs.querySelector(`[data-name="${shot.name}"]`)) continue;
    const img = document.createElement('img');
    img.src = `/api/projects/${id}/engine/${shot.name}.png?${job.started || ''}`;
    img.dataset.name = shot.name; img.title = shot.caption; img.alt = shot.caption;
    img.onclick = () => showShot(id, shot, job.started);
    thumbs.appendChild(img);
    if (!gameView.shown) showShot(id, shot, job.started);
  }
  if (job.state === 'working') {
    const secs = job.started ? Math.max(0, Math.round(Date.now() / 1000 - job.started)) : 0;
    if (!shots.length) {
      status.classList.remove('hidden');
      status.innerHTML = '<div><span class="spinner"></span>Creating 3D view...</div>';
      status.firstChild.append(` ${job.total ? `0 of ${job.total} pictures, ` : ''}${secs} s`);
    } else {
      status.classList.add('hidden');
      $('game-caption').textContent = `${captionOf(gameView.shown)} - more pictures coming (${shots.length} of ${job.total})`;
    }
    gameView.timer = setTimeout(openGame, 1500);
  } else if (!shots.length) {
    status.classList.remove('hidden');
    status.textContent = job.state === 'failed'
      ? `The game view could not be made for this map${job.error ? ` (${job.error})` : ''}. The 3D tab shows it meanwhile.`
      : 'No game view for this map yet.';
  } else {
    status.classList.add('hidden');
    if (gameView.shown) $('game-caption').textContent = captionOf(gameView.shown);
  }
}
function captionOf(shot) { return !shot ? '' : (shot.name.startsWith('base') ? `${shot.caption} - the fortress stands here once a game starts` : shot.caption); }
function stepShot(by) {
  const thumbs = [...$('game-thumbs').querySelectorAll('img')];
  if (!thumbs.length) return;
  const at = thumbs.findIndex((i) => i.classList.contains('on'));
  thumbs[(at + by + thumbs.length) % thumbs.length].click();
}
$('game-prev').onclick = () => stepShot(-1);
$('game-next').onclick = () => stepShot(1);
function showShot(id, shot, started) {
  gameView.shown = shot;
  const several = $('game-thumbs').querySelectorAll('img').length > 1;
  $('game-prev').classList.toggle('hidden', !several);
  $('game-next').classList.toggle('hidden', !several);
  const main = $('game-main');
  main.src = `/api/projects/${id}/engine/${shot.name}.png?${started || ''}`;
  main.classList.remove('hidden');
  $('game-caption').textContent = captionOf(shot);
  $('game-caption').classList.remove('hidden');
  $('game-thumbs').querySelectorAll('img').forEach((i) => i.classList.toggle('on', i.dataset.name === shot.name));
}

let view3d = null;
let view3dPromise = null;
async function open3d() {
  if (!current) return null;
  const id = current.project_id;
  refreshEngineSnapshots(id);
  if (view3d?.id === id && view3d.handle) {
    view3d.handle.show();
    if (engineLive.want) engineLiveStart();
    if (view3d.stale) {
      view3d.stale = false;
      const bust = `?v=${Date.now()}`;
      try {
        await view3d.handle.reload(`/api/projects/${id}/scene3d${bust}`, `/api/projects/${id}/scene3d.bin${bust}`);
        $('view3d-base').innerHTML = '<option value="">Go to base...</option>'
          + (view3d.handle.scene.starts || []).map((b) => `<option value="${b.n}">Base ${b.n}</option>`).join('');
      } catch (_) {}
    }
    return view3d.handle;
  }
  if (view3d?.id === id && view3d.loading && view3dPromise) return view3dPromise;
  close3d();
  view3d = { id, loading: true, stale: false };
  const frame = $('view-3d'), status = $('view3d-status');
  frame.querySelectorAll('.view3d-stage').forEach((el) => el.remove());
  const stage = document.createElement('div');
  stage.className = 'view3d-stage';
  frame.prepend(stage);
  status.textContent = 'Building the 3D view...';
  status.classList.remove('hidden', 'err');
  const started = performance.now();
  view3dPromise = (async () => {
    try {
      const mod = await import('/static/view3d.js');
      const bust = current._editRev ? `?v=${encodeURIComponent(current._editRev)}` : '';
      const handle = await mod.open(stage, `/api/projects/${id}/scene3d${bust}`, `/api/projects/${id}/scene3d.bin${bust}`,
        (name) => `/api/terrain-textures/${encodeURIComponent(name)}.jpg`,
        { onProgress: (text) => { status.textContent = text; } });
      if (view3d?.id !== id) { handle.dispose(); return null; }
      view3d = { id, handle, stale: false, seconds: (performance.now() - started) / 1000 };
      status.classList.add('hidden');
      $('view3d-base').innerHTML = '<option value="">Go to base...</option>'
        + handle.scene.starts.map((b) => `<option value="${b.n}">Base ${b.n}</option>`).join('');
      if (!$('view-3d').classList.contains('active')) handle.hide();
      else if (engineLive.want) engineLiveStart();
      return handle;
    } catch (error) {
      if (view3d?.id !== id) return null;
      view3d = { id, failed: true };
      status.textContent = error.message || String(error);
      status.classList.add('err');
      return null;
    }
  })();
  return view3dPromise;
}
function close3d() {
  view3d?.handle?.dispose();
  view3d = null;
  view3dPromise = null;
  $('view-3d').classList.remove('full');
  document.body.classList.remove('view3d-full');
  place3dTools();
}
$('view3d-reset').onclick = () => view3d?.handle?.reset();
$('view3d-base').onchange = (e) => { if (e.target.value) view3d?.handle?.focusBase(Number(e.target.value)); e.target.value = ''; };
$('view3d-full').onclick = () => {
  const full = !$('view-3d').classList.contains('full');
  $('view-3d').classList.toggle('full', full);
  document.body.classList.toggle('view3d-full', full);
  place3dTools();
  view3d?.handle?.canvas?.focus();
};

// ---------------- Render Game Engine View (exact 3D camera -> OpenBFME snapshot) ----------------
const engineSnaps = { projectId: null, items: [], activeSnap: null, builderRefs: {}, comparing: false, pollTimer: null, rendering: false };

async function refreshEngineSnapshots(pid) {
  if (!pid) return;
  try {
    const res = await fetch(`/api/projects/${pid}/editor/engine-snapshots`);
    if (!res.ok) return;
    const data = await res.json();
    if (current?.project_id !== pid) return;
    engineSnaps.projectId = pid;
    engineSnaps.items = data.items || [];
    const cnt = engineSnaps.items.length;
    $('view3d-snaps-btn')?.classList.toggle('hidden', cnt === 0);
    if ($('view3d-snaps-cnt')) $('view3d-snaps-cnt').textContent = String(cnt);
  } catch (_) {}
}

function showEngineSnapModal(snap, errorInfo = null) {
  engineSnaps.activeSnap = snap || null;
  engineSnaps.comparing = false;
  const img = $('esnap-img');
  const msg = $('esnap-msg');
  const cmpBtn = $('esnap-compare-btn');
  const flyBtn = $('esnap-fly-btn');
  const dlBtn = $('esnap-dl-btn');
  const pill = $('esnap-mode-pill');

  if (errorInfo) {
    if ($('esnap-title')) $('esnap-title').textContent = 'Game Engine View Unavailable';
    if ($('esnap-meta')) $('esnap-meta').textContent = '';
    img?.classList.add('hidden');
    pill?.classList.add('hidden');
    cmpBtn?.classList.add('hidden');
    flyBtn?.classList.add('hidden');
    dlBtn?.classList.add('hidden');
    if (msg) {
      const guideLi = (errorInfo.guide || []).map((g) => `<li>${escapeHtml(g)}</li>`).join('');
      msg.innerHTML = `<p><strong>${escapeHtml(errorInfo.reason || 'Could not render the game engine view.')}</strong></p>${guideLi ? `<ul>${guideLi}</ul>` : ''}`;
      msg.classList.remove('hidden');
    }
    $('esnap-strip')?.classList.add('hidden');
    openOverlay('engine-snap-modal');
    return;
  }

  msg?.classList.add('hidden');
  img?.classList.remove('hidden');
  pill?.classList.remove('hidden');
  flyBtn?.classList.remove('hidden');
  dlBtn?.classList.remove('hidden');

  const cam = snap.camera || {};
  const tx = cam.target ? Math.round(cam.target[0]) : 0;
  const ty = cam.target ? Math.round(cam.target[1]) : 0;
  const elev = cam.elevation !== undefined ? `${Math.round(cam.elevation)}°` : '';
  const head = cam.heading !== undefined ? `${Math.round(cam.heading)}°` : '';
  const secs = snap.seconds ? ` · ${snap.seconds}s` : '';
  if ($('esnap-title')) $('esnap-title').textContent = snap.caption || 'Game Engine View Snapshot';
  if ($('esnap-meta')) $('esnap-meta').textContent = `Target (${tx}, ${ty}) · Elev ${elev} · Heading ${head}${secs}`;
  if (img) img.src = `${snap.image_url}?t=${Date.now()}`;
  if (pill) pill.textContent = 'OpenBFME Game Engine Render';
  if (dlBtn) {
    dlBtn.href = snap.image_url;
    dlBtn.download = `${(current?.title || 'map').replace(/[^a-z0-9_-]+/gi, '_')}_${snap.snap_id}.png`;
    // The app's own window doesn't download files: there the picture opens in the browser, to save from.
    dlBtn.onclick = window.pywebview ? (e) => { e.preventDefault(); window.open(snap.image_url, '_blank'); } : null;
  }
  const hasBuilderRef = Boolean(engineSnaps.builderRefs[snap.snap_id]);
  if (cmpBtn) {
    cmpBtn.classList.toggle('hidden', !hasBuilderRef);
    cmpBtn.textContent = 'Compare 3D Builder';
    cmpBtn.classList.remove('on');
  }

  const strip = $('esnap-strip');
  if (strip) {
    if (engineSnaps.items.length > 1) {
      strip.innerHTML = engineSnaps.items.map((it) => `
        <button type="button" class="esnap-thumb ${it.snap_id === snap.snap_id ? 'active' : ''}" data-sid="${escapeHtml(it.snap_id)}">
          <img src="${escapeHtml(it.image_url)}" alt="${escapeHtml(it.caption || 'Snapshot')}">
          <span>${escapeHtml(it.caption || it.snap_id)}</span>
        </button>`).join('');
      strip.querySelectorAll('.esnap-thumb').forEach((b) => {
        b.onclick = () => {
          const found = engineSnaps.items.find((x) => x.snap_id === b.dataset.sid);
          if (found) showEngineSnapModal(found);
        };
      });
      strip.classList.remove('hidden');
    } else {
      strip.classList.add('hidden');
    }
  }
  openOverlay('engine-snap-modal');
}

async function renderGameEngineSnapshot() {
  if (!current || engineSnaps.rendering) return;
  const h = await open3d();
  if (!h) { toast('Open the 3D view first to frame a Game Engine snapshot.', true); return; }
  const pid = current.project_id;
  const cam = h.getCamera();
  const builderDataUrl = h.captureDataUrl();
  const w = 1280;
  const ht = Math.max(640, Math.min(960, Math.round(w / Math.max(1.2, Math.min(2.2, cam.aspect || 1.6)))));
  const stamp = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' });
  const caption = `Game Engine View (${stamp})`;

  engineSnaps.rendering = true;
  const btn = $('view3d-engine-snap');
  const pill = $('view3d-snap-status');
  const pillTxt = $('view3d-snap-status-txt');
  if (btn) btn.disabled = true;
  pill?.classList.remove('hidden');
  if (pillTxt) pillTxt.textContent = 'Flushing edits & launching OpenBFME…';

  const startedAt = Date.now();
  try {
    const res = await fetch(`/api/projects/${pid}/editor/engine-snapshot`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        target: cam.target,
        eye: cam.eye,
        distance: cam.distance,
        elevation: cam.elevation,
        heading: cam.heading,
        fov: cam.fov,
        width: w,
        height: ht,
        caption,
      }),
    });
    if (!res.ok) {
      toast(`Could not start Game Engine snapshot: ${await errorText(res)}`, true);
      engineSnaps.rendering = false;
      if (btn) btn.disabled = false;
      pill?.classList.add('hidden');
      return;
    }
    const job = await res.json();
    if (!job.snap_id || (job.state !== 'working' && job.state !== 'done')) {
      engineSnaps.rendering = false;
      if (btn) btn.disabled = false;
      pill?.classList.add('hidden');
      showEngineSnapModal(null, job);
      return;
    }
    if (builderDataUrl) engineSnaps.builderRefs[job.snap_id] = builderDataUrl;

    const poll = async () => {
      if (current?.project_id !== pid) {
        engineSnaps.rendering = false;
        if (btn) btn.disabled = false;
        pill?.classList.add('hidden');
        return;
      }
      const secs = Math.max(1, Math.round((Date.now() - startedAt) / 1000));
      if (pillTxt) pillTxt.textContent = `Rendering Game Engine View… ${secs}s`;
      try {
        const pr = await fetch(`/api/projects/${pid}/editor/engine-snapshot/${job.snap_id}`);
        if (!pr.ok) throw new Error(`HTTP ${pr.status}`);
        const st = await pr.json();
        if (st.state === 'done') {
          engineSnaps.rendering = false;
          if (btn) btn.disabled = false;
          pill?.classList.add('hidden');
          await refreshEngineSnapshots(pid);
          showEngineSnapModal(st);
          return;
        }
        if (st.state === 'failed' || st.state === 'none') {
          engineSnaps.rendering = false;
          if (btn) btn.disabled = false;
          pill?.classList.add('hidden');
          showEngineSnapModal(null, { reason: st.error || 'OpenBFME snapshot render failed.' });
          return;
        }
      } catch (err) {
        engineSnaps.rendering = false;
        if (btn) btn.disabled = false;
        pill?.classList.add('hidden');
        toast(`Snapshot poll error: ${err}`, true);
        return;
      }
      engineSnaps.pollTimer = setTimeout(poll, 900);
    };
    engineSnaps.pollTimer = setTimeout(poll, 700);
  } catch (err) {
    engineSnaps.rendering = false;
    if (btn) btn.disabled = false;
    pill?.classList.add('hidden');
    toast(`Could not render Game Engine View: ${err}`, true);
  }
}

$('view3d-engine-snap')?.addEventListener('click', renderGameEngineSnapshot);

// ---------------------------------------------------------------- the live game-engine picture in the 3D view
// One 3D view: with the game engine set up, the 3D view shows the engine's own picture live and the editor's tools
// over it (view3d.js liveOpen); without it, the 3D view draws the map itself, as before. On unless switched off.
const engineLive = { want: localStorage.getItem('engineLive') !== 'off', state: 'off', status: null, retried: false };
const LIVE_TEXT = {
  off: ['Engine view', 'Show the map as the game engine draws it, live, with the editor\'s tools over it'],
  starting: ['Engine starting…', 'Starting the game engine and building the map (the first time, up to a minute)'],
  'catching-up': ['Engine catching up…', 'The game engine is building the map again with your edit (about 10 seconds); the 3D view shows it meanwhile'],
  live: ['● Engine view', 'The game engine\'s own picture, live. Click to go back to the plain 3D view'],
  failed: ['Engine view failed', ''],
  unavailable: ['Engine view', ''],
};
// What the engine view shows (engine_view.live_views): kept in this browser, sent before it opens and on change.
const LIVE_VIEW_DEFAULTS = { shadows: true, grass: true, fog: true, clouds: true, objects: true, water: true, roads: true, starts: false };
const liveDisplay = (() => {
  const d = { views: { ...LIVE_VIEW_DEFAULTS }, quality: 'High' };
  try {
    const saved = JSON.parse(localStorage.getItem('engineLiveDisplay') || '{}');
    Object.assign(d.views, saved.views || {});
    if (saved.quality) d.quality = saved.quality;
  } catch (_) {}
  return d;
})();
function liveDisplaySend() {
  localStorage.setItem('engineLiveDisplay', JSON.stringify(liveDisplay));
  return fetch('/api/editor/live/views', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(liveDisplay) }).catch(() => {});
}
(function liveDisplayWire() {
  const box = $('view3d-live-display');
  if (!box) return;
  box.querySelectorAll('[data-live-view]').forEach((c) => {
    c.checked = !!liveDisplay.views[c.dataset.liveView];
    c.addEventListener('change', () => { liveDisplay.views[c.dataset.liveView] = c.checked; liveDisplaySend(); });
  });
  const q = $('view3d-live-quality');
  if (q) {
    q.value = liveDisplay.quality;
    q.addEventListener('change', () => { liveDisplay.quality = q.value; liveDisplaySend(); });
  }
  document.addEventListener('click', (e) => { if (box.open && !box.contains(e.target)) box.open = false; });
})();

// Test mode (engine_view.live_test): the map run as a game in the live engine picture, its units selected and
// ordered from the page (view3d.js liveTest). The first test of a map (or after an edit) starts the engine again
// with the map packed for the game, about a minute; the picture waits meanwhile (liveHold).
const engineTest = { on: false, starting: false };
function engineTestUi() {
  const b = $('view3d-test');
  if (!b) return;
  b.textContent = engineTest.starting ? 'Test starting…' : (engineTest.on ? (battle.on ? '\u25A0 End battle' : '\u25A0 End test') : '\u2694 Test');
  b.classList.toggle('on', engineTest.on || engineTest.starting);
  b.classList.toggle('starting', engineTest.starting);
  // Only from a picture that is up: a game started while the engine still opened the map was lost when the plain
  // map came in over it, its scoreboard left at 0:00.
  const wait = !engineTest.on && engineLive.state !== 'live';
  b.disabled = engineTest.starting || wait;
  const go = $('battle-start');
  if (go) {
    go.disabled = engineTest.starting || wait;
    go.textContent = wait ? 'Waiting for the engine…' : 'Start the battle';
  }
}
function engineTestEnded() {
  if (!engineTest.on) return;
  engineTest.on = false;
  view3d?.handle?.liveTest?.(false);
  battleStop();
  engineTestUi();
}

// AI battle (engine_view.live_test with a battle): every fortress a computer player, the game at up to 20x; the
// scoreboard (battle-hud) asks how it stands every two seconds.
const battle = { on: false, timer: null, speed: 10, paused: false, peak: {} };
const BATTLE_COLOURS = ['#d9534f', '#4a8fe0', '#4fb36a', '#e8c547', '#a066d0', '#4fc1c9', '#e8894a', '#d97fb0'];
function battleSpeedUi() {
  document.querySelectorAll('#battle-hud .bspd').forEach((b) => {
    const s = b.dataset.speed;
    b.classList.toggle('on', s === 'pause' ? battle.paused : (!battle.paused && Number(s) === battle.speed));
  });
}
function battleBegin(speed) {
  battle.on = true;
  battle.speed = Number(speed) || 10;
  battle.paused = false;
  battle.peak = {};
  battle.silent = 0;
  engineTestUi();
  $('battle-hud')?.classList.remove('hidden');
  $('view-3d').classList.add('in-battle');
  $('battle-players').innerHTML = '<span class="muted small">The armies are forming…</span>';
  battleSpeedUi();
  clearInterval(battle.timer);
  battle.timer = setInterval(battlePoll, 2000);
  battlePoll();
}
function battleStop() {
  battle.on = false;
  clearInterval(battle.timer);
  battle.timer = null;
  $('battle-hud')?.classList.add('hidden');
  $('view-3d').classList.remove('in-battle');
}
async function battlePoll() {
  if (!battle.on) return;
  let r;
  try { r = await (await fetch('/api/editor/live/test/report')).json(); } catch (_) { return; }
  if (!battle.on) return;
  if (!r || r.error || r.seconds === undefined) {
    battle.silent += 1;
    if (battle.silent >= 8) {              // ~16 seconds without a word: the game is gone
      engineTestEnded();
      toast('The AI battle stopped: the engine closed the game. Start it again from AI battle.', true);
    }
    return;
  }
  battle.silent = 0;
  const s = Math.floor(r.seconds);
  $('battle-clock').textContent = `${Math.floor(s / 3600) ? Math.floor(s / 3600) + ':' : ''}${String(Math.floor(s / 60) % 60).padStart(Math.floor(s / 3600) ? 2 : 1, '0')}:${String(s % 60).padStart(2, '0')}`;
  $('battle-kills').textContent = `${(r.kills || 0).toLocaleString()} killed`;
  const seats = r.seats || [];
  const rows = [];
  const players = r.players || {};
  const top = Math.max(1, ...Object.values(players).map((p) => p.objects || 0));
  seats.forEach((seat, i) => {
    const key = `Player_${i + 1}`;
    const p = players[key] || { objects: 0, health: 0 };
    battle.peak[key] = Math.max(battle.peak[key] || 0, p.objects || 0);
    const out = (battle.peak[key] || 0) > 10 && (p.objects || 0) <= 6 && (p.health || 0) < 50;
    const pct = Math.round(100 * (p.objects || 0) / top);
    rows.push(`<div class="bp${out ? ' out' : ''}"><span class="bp-name"><i style="background:${BATTLE_COLOURS[i % 8]}"></i>P${i + 1} ${escapeHtml(factionName(seat.faction))}${seat.team >= 0 ? ` <small>team ${seat.team + 1}</small>` : ''}</span>`
      + `<span class="bp-bar"><b style="width:${pct}%;background:${BATTLE_COLOURS[i % 8]}"></b></span>`
      + `<span class="bp-n">${out ? 'defeated' : `${p.objects || 0}`}</span></div>`);
  });
  $('battle-players').innerHTML = rows.join('') || '<span class="muted small">No sides yet</span>';
}
async function battleSpeed(value) {
  if (value === 'pause') battle.paused = !battle.paused;
  else { battle.speed = Number(value); battle.paused = false; }
  battleSpeedUi();
  fetch('/api/editor/live/test/speed', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ speed: battle.speed, paused: battle.paused }),
  }).catch(() => {});
}
document.querySelectorAll('#battle-hud .bspd').forEach((b) => b.addEventListener('click', () => battleSpeed(b.dataset.speed)));
$('battle-end')?.addEventListener('click', () => { if (engineTest.on) engineTestToggle(); });
$('battle-start')?.addEventListener('click', () => {
  $('view3d-battle').open = false;
  engineTestToggle({ ...battleOptions(current), speed: Number($('battle-speed').value) });
});
$('battle-choose')?.addEventListener('click', () => {
  $('view3d-battle').open = false;
  if ($('view-3d').classList.contains('full')) $('view3d-full').click();
  document.querySelector('.dtab[data-dtab="battles"]').click();
  $('bt-seats').scrollIntoView({ block: 'center', behavior: 'smooth' });
});
// Watch battle, from the Battles tab: the 3D view opened, the engine's picture up in it, and then the game. Asked
// for before the picture is up, it waits for it (battleWaiting, let go of when the engine can't start).
let battleWaiting = null;
function battleWatch() {
  if (!current || engineTest.starting) return;
  battleWaiting = { id: current.project_id, battle: { ...battleOptions(current), speed: Number($('battle-speed').value) } };
  engineLive.want = true;
  localStorage.setItem('engineLive', 'on');
  document.querySelector('.vtab[data-view="3d"]').click();
  $('view-3d').scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  if (engineLive.state === 'live' || engineTest.on) battleWaitingGo('live');
  else toast('Opening the map in the game engine: the battle starts when it is up.');
}
function battleWaitingGo(state) {
  if (!battleWaiting) return;
  if (battleWaiting.id !== current?.project_id) { battleWaiting = null; return; }
  if (state === 'unavailable' || state === 'failed') {
    battleWaiting = null;
    toast(`The battle can't be watched: ${engineLive.status?.reason || 'the game engine view did not start'}`, true);
  } else if (state === 'live') {
    const { battle } = battleWaiting;
    battleWaiting = null;
    setTimeout(() => engineTestToggle(battle), 0);
  }
}
$('bt-watch').onclick = battleWatch;
async function engineTestToggle(battle = null) {
  const h = view3d?.handle;
  if (!h || !current || engineTest.starting || (!engineTest.on && engineLive.state !== 'live')) return;
  const url = `/api/projects/${current.project_id}/editor/live/test`;
  const post = (on, b = null) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b ? { on, battle: b } : { on }) });
  if (engineTest.on) {
    engineTestEnded();
    post(false).catch(() => {});
    if (!battle) return;
  }
  engineTest.starting = true;
  engineTestUi();
  h.liveHold?.(true);
  let res;
  try { res = await (await post(true, battle)).json(); } catch (e) { res = { test: false, reason: String(e) }; }
  h.liveHold?.(false);
  engineTest.starting = false;
  engineTest.on = !!res.test;
  h.liveTest?.(engineTest.on);
  engineTestUi();
  if (res.test && battle) {
    battleBegin(battle.speed);
    toast(`AI battle: ${res.players} ${battle.ai} computer players at ${battle.speed}x. The scoreboard shows how each side stands.`);
  } else if (res.test) {
    toast(`Test mode: the game runs (${res.players} players, each on its own side). Left click or drag selects units, right click orders them; X stops, Esc lets go.`);
  } else {
    toast(`${battle ? 'The battle' : 'Test mode'} did not start: ${res.reason || res.detail || res.state || 'unknown error'}`, true);
  }
}
$('view3d-test')?.addEventListener('click', () => engineTestToggle());
// X (stop) and Esc (let go) reach the game wherever the focus is, but not while typing (the 3D view's own keys
// already went: it stops them there).
document.addEventListener('keydown', (e) => {
  if (!engineTest.on || e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key === 'Escape' ? 'Escape' : (e.key.toLowerCase() === 'x' ? 'X' : '');
  if (!k || e.target.closest?.('input, textarea, select, [contenteditable="true"]')) return;
  view3d?.handle?.testKey?.(k);
  e.preventDefault();
  e.stopPropagation();
}, true);

function engineLiveUi(state, detail = '') {
  engineLive.state = state;
  const shown = state === 'live' || state === 'starting' || state === 'catching-up';
  const disp = $('view3d-live-display');
  if (disp) {
    disp.classList.toggle('hidden', !shown);
    if (!shown) disp.open = false;
  }
  $('view3d-test')?.classList.toggle('hidden', !shown);
  const bt = $('view3d-battle');
  if (bt) {
    bt.classList.toggle('hidden', !shown);
    if (!shown) bt.open = false;
  }
  if (state !== 'live' && !engineTest.starting) engineTestEnded();   // the engine read the map again: the game ended
  engineTestUi();
  battleWaitingGo(state);
  const b = $('view3d-live');
  if (!b) return;
  const [text, title] = LIVE_TEXT[state] || LIVE_TEXT.off;
  b.textContent = text;
  b.title = detail || title || LIVE_TEXT.off[1];
  b.classList.toggle('on', state === 'live' || state === 'starting' || state === 'catching-up');
  b.classList.toggle('starting', state === 'starting' || state === 'catching-up');
  b.classList.toggle('bad', state === 'failed');
  if (state === 'live') engineLive.retried = false;
  if (state === 'lost' && !engineLive.retried && engineLive.want) {   // the engine closed (idle): open it again
    engineLive.retried = true;
    engineLiveStart(true);
  }
}
async function engineLiveStart(force = false) {
  const h = view3d?.handle;
  if (!h || !current || (!force && h.isLive?.())) return;
  if (!engineLive.status || engineLive.status.state !== 'ready') {
    try { engineLive.status = await (await fetch('/api/engine/status')).json(); }
    catch { engineLive.status = { state: 'unavailable', reason: 'The app could not be reached.' }; }
  }
  if (engineLive.status.state !== 'ready') {
    engineLiveUi('unavailable', engineLive.status.reason || '');
    const b = $('view3d-live');
    if (b && engineLive.status.can_get && !engineGetting.running) {
      b.textContent = `${engineLive.status.outdated ? 'Update' : 'Get'} the game engine view (${engineLive.status.size_mb} MB)`;
      b.title = (engineLive.status.guide || [])[0] || '';
    }
    return;
  }
  await liveDisplaySend();          // the engine opens the map with them
  h.liveOpen(current.project_id, engineLiveUi);
}
function engineLiveStop() { view3d?.handle?.liveClose?.(); }

// Getting the engine from inside the app (engine_install.py): one download at a time, its progress on every
// "Get the game engine view" button; when it is in, the 3D view goes live and `after` runs (the Game view tab).
const engineGetting = { running: false, after: [] };
const GET_WORDS = { downloading: 'Downloading', checking: 'Checking', unpacking: 'Installing' };
async function engineGet(after) {
  if (after) engineGetting.after.push(after);
  if (engineGetting.running) return;
  engineGetting.running = true;
  const show = (text, title = '') => {
    document.querySelectorAll('.engine-get-btn').forEach((b) => { b.textContent = text; b.disabled = true; if (title) b.title = title; });
    const live = $('view3d-live');
    if (live && engineLive.state === 'unavailable') { live.textContent = text; live.classList.add('starting'); }
  };
  let p;
  try {
    p = await (await fetch('/api/engine/get', { method: 'POST' })).json();
    while (p.state === 'downloading' || p.state === 'checking' || p.state === 'unpacking') {
      const pct = p.total ? Math.floor((100 * p.done) / p.total) : 0;
      show(p.state === 'downloading' ? `Downloading the engine… ${pct}%` : `${GET_WORDS[p.state]} the engine…`,
           'Click Cancel in the 3D bar to stop');
      await new Promise((r) => setTimeout(r, 600));
      p = await (await fetch('/api/engine/get')).json();
    }
  } catch (e) { p = { state: 'failed', error: String(e) }; }
  engineGetting.running = false;
  document.querySelectorAll('.engine-get-btn').forEach((b) => { b.disabled = false; });
  $('view3d-live')?.classList.remove('starting');
  engineLive.status = null;
  if (p.state === 'done') {
    toast('The game engine view is installed.');
    const runs = engineGetting.after.splice(0);
    engineLive.want = true; localStorage.setItem('engineLive', 'on');
    engineLiveStart(true);
    runs.forEach((fn) => { try { fn(); } catch (_) {} });
  } else {
    engineGetting.after.length = 0;
    if (p.state !== 'cancelled') toast(`The game engine view could not be installed: ${p.error || p.state}`, true);
    engineLiveStart(true);           // shows "Get the game engine view" again
  }
}
function engineGetCancel() { fetch('/api/engine/get/cancel', { method: 'POST' }).catch(() => {}); }

$('view3d-live')?.addEventListener('click', () => {
  if (engineGetting.running) { engineGetCancel(); return; }
  if (engineLive.state === 'unavailable' && engineLive.status?.can_get) { engineGet(); return; }
  const on = !(view3d?.handle?.isLive?.());
  engineLive.want = on;
  localStorage.setItem('engineLive', on ? 'on' : 'off');
  if (on) engineLiveStart(); else engineLiveStop();
});
window.addEventListener('pagehide', engineLiveStop);
$('view3d-snaps-btn')?.addEventListener('click', () => {
  if (engineSnaps.items.length) showEngineSnapModal(engineSnaps.items[0]);
});
$('esnap-close')?.addEventListener('click', () => closeOverlay('engine-snap-modal'));
$('esnap-compare-btn')?.addEventListener('click', () => {
  const snap = engineSnaps.activeSnap;
  if (!snap || !engineSnaps.builderRefs[snap.snap_id]) return;
  engineSnaps.comparing = !engineSnaps.comparing;
  $('esnap-img').src = engineSnaps.comparing ? engineSnaps.builderRefs[snap.snap_id] : `${snap.image_url}?t=${Date.now()}`;
  $('esnap-compare-btn').textContent = engineSnaps.comparing ? 'Show Game Engine' : 'Compare 3D Builder';
  $('esnap-compare-btn').classList.toggle('on', engineSnaps.comparing);
  if ($('esnap-mode-pill')) $('esnap-mode-pill').textContent = engineSnaps.comparing ? '3D Builder Reference View' : 'OpenBFME Game Engine Render';
});
$('esnap-fly-btn')?.addEventListener('click', async () => {
  const cam = engineSnaps.activeSnap?.camera;
  closeOverlay('engine-snap-modal');
  if (cam) {
    const h = await open3d();
    h?.setCameraView(cam);
  }
});
$('esnap-rerender-btn')?.addEventListener('click', () => {
  closeOverlay('engine-snap-modal');
  renderGameEngineSnapshot();
});

let toastTimer = null;
function hideToast() { clearTimeout(toastTimer); $('action-status').classList.add('hidden'); }
function toast(text, isError, persist) {
  clearTimeout(toastTimer);
  const el = $('action-status');
  el.textContent = text;
  el.classList.toggle('err', !!isError);
  el.classList.remove('hidden');
  if (!isError && !persist && text) toastTimer = setTimeout(() => el.classList.add('hidden'), 5200);
}
$('action-status').addEventListener('click', (e) => { if (!e.target.closest('button, a')) hideToast(); });

async function projectAction(path, method, pending, body) {
  if (!current) return false;
  if (pending) toast(pending, false, true);
  const init = { method };
  if (body) { init.headers = { 'Content-Type': 'application/json' }; init.body = JSON.stringify(body); }
  const response = await fetch(`/api/projects/${current.project_id}${path}`, init);
  const text = await response.text();
  toast(response.ok ? text : 'Error: ' + text, !response.ok, true);
  return response.ok;
}
function chosenName() {
  const name = $('map-name').value.trim();
  if (current && name) { current.name = name; current.title = name; $('result-title').textContent = name; renderHistory(); }
  return { name: name || null };
}
$('save-btn').onclick = async () => {
  const ok = await projectAction('/save', 'POST', 'Installing…', chosenName());
  if (ok) loadMaps(null, true);
};
$('save-later-btn').onclick = async () => {
  const ok = await projectAction('/save-later', 'POST', 'Saving to PC vault…', chosenName());
  if (ok) loadMaps(null, true);
};
$('run-btn').onclick = async () => {
  const ok = await projectAction('/run', 'POST', 'Installing and launching BFME2…', chosenName());
  if (ok) loadMaps(null, true);
};
$('export-btn').onclick = async () => {
  if (!current) return;
  const { name } = chosenName();
  const api = window.pywebview && window.pywebview.api;
  if (api && api.export_map) {
    const out = await api.export_map(current.project_id, name);
    if (!out) { toast('Export cancelled.'); return; }
    if (out.error) { toast('Export failed: ' + out.error, true); return; }
    toast('', false, true);
    const el = $('action-status');
    el.innerHTML = `Saved to <b>${escapeHtml(out.path)}</b> - send it to the other players to Import in Map Library before playing online. <button type="button" class="ghost small-btn" id="show-export">Show in folder</button>`;
    $('show-export').onclick = () => api.show_in_folder(out.path);
    return;
  }
  window.location.href = `/api/projects/${current.project_id}/download${name ? `?name=${encodeURIComponent(name)}` : ''}`;
  toast("Exported - the .zip is in your browser's Downloads folder. Send it to friends to drag-and-drop into Map Library.", false, true);
};
$('name-dice').onclick = async () => {
  if (!current) return;
  const res = await fetch(`/api/projects/${current.project_id}/suggest-name`);
  if (res.ok) { $('map-name').value = (await res.json()).name; $('map-name').focus(); }
};
$('map-name').addEventListener('keydown', (e) => { if (e.key === 'Enter') $('save-btn').click(); });

// =============================================================== 8. GLOBAL KEYBOARD SHORTCUTS
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    if ($('group-assign-pop') && !$('group-assign-pop').classList.contains('hidden')) { closeGroupAssignPopover(); return; }
    if ($('view-3d').classList.contains('full')) { $('view3d-full').click(); return; }
    for (const id of OVERLAY_IDS) {
      if (!$(id).classList.contains('hidden')) { closeOverlay(id); return; }
    }
  }
  const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName);
  if ((e.ctrlKey || e.metaKey) && !e.altKey) {
    if (e.key === '=' || e.key === '+' || e.code === 'NumpadAdd') { e.preventDefault(); stepUiScale(1); return; }
    if (e.key === '-' || e.key === '_' || e.code === 'NumpadSubtract') { e.preventDefault(); stepUiScale(-1); return; }
    if (e.key === '0' || e.code === 'Numpad0') { e.preventDefault(); stepUiScale(0); return; }
  }
  if (typing) return;
  if (activeRoom === 'result' && window.StudioEditor?.handleKeyDown(e)) return;
  if (e.key === 'Escape') {
    if (activeRoom === 'result' && measureMode) { toggleMeasure(false); return; }
    if (activeRoom === 'result' && activeResultMode !== 'inspect') { setResultMode('inspect'); return; }
    if (activeRoom === 'library') {
      if (!$('mg-trash').classList.contains('hidden')) { toggleTrash(false); return; }
      if (multiMode) { setMultiMode(false); return; }
      setRoom('forge');
      return;
    }
    if (activeRoom === 'forge') { clearShape(state.pick === 'point'); return; }
  }
  if (e.key === '?') { openOverlay('shortcuts-modal'); return; }
  if (OVERLAY_IDS.some((id) => !$(id).classList.contains('hidden'))) return;

  if (activeRoom === 'forge') {
    if (e.key === 'Enter' && !closed && points.length >= 3) closeShape();
    else if (e.key === 'Backspace') { e.preventDefault(); undoPoint(); }
    else if (e.key === 'r' || e.key === 'R') randomSpot();
    else if (e.key === '+' || e.key === '=') setZoom(viewZoom * 1.25);
    else if (e.key === '-') setZoom(viewZoom / 1.25);
    else if (e.key === '0') setZoom(1);
    return;
  }

  if (activeRoom === 'result') {
    if ($('game-main') && !$('game-main').classList.contains('hidden') && $('game-main').offsetParent) {
      if (e.key === 'ArrowLeft') { stepShot(-1); e.preventDefault(); return; }
      if (e.key === 'ArrowRight') { stepShot(1); e.preventDefault(); return; }
    }
    if (activeResultMode === 'inspect') {
      const editingNow = !!window.StudioEditor?.isEditing();
      if (!editingNow) {
        if (e.key === 'ArrowLeft') stepHistory(-1);
        else if (e.key === 'ArrowRight') stepHistory(1);
        else if (e.key === 'Delete' && current) { e.preventDefault(); discardProject(current); }
        else if (e.key === 'k' || e.key === 'K') $('star-btn').click();
        else if ((e.key === 'e' || e.key === 'E') && $('view-preview').classList.contains('active') && window.StudioEditor?.isEnabled()) {
          e.preventDefault();
          window.StudioEditor.enter();
        }
        else if ((e.key === 'm' || e.key === 'M') && $('view-preview').classList.contains('active')) toggleMeasure();
      }
      if (['1', '2', '3', '4', '5', '6'].includes(e.key) && $('view-preview').classList.contains('active')) {
        const kinds = ['', 'pathing', 'buildable', 'walkable', 'elevation', 'water'];
        setOverlay(kinds[parseInt(e.key, 10) - 1]);
      }
    }
  }
});

// =============================================================== 9. PLAN HOVER DETAILS, OVERLAYS & ENLARGE
const mapTip = document.createElement('div');
mapTip.className = 'map-tip hidden';
document.body.appendChild(mapTip);
const HIT_PX = { base: 16, lair: 11, site: 11, place: 11, ford: 9, farm: 7 };
const PRIORITY = { base: 0, lair: 1, site: 2, place: 3, ford: 4, farm: 5 };

async function loadMarkers(result) {
  if (result._discarding) return;
  if (result.markers) { if (result === current) renderIntel(result); return; }
  try {
    const res = await fetch(`/api/projects/${result.project_id}/markers`, { signal: projectSignal(result) });
    if (res.ok && !result._discarding) { result.markers = await res.json(); if (result === current) renderIntel(result); }
  } catch (_) {}
}

function markerAt(img, event) {
  const markers = (current && current.markers) || [];
  const r = img.getBoundingClientRect();
  if (!r.width || !r.height) return null;
  // Account for object-fit: contain letterboxing on rectangular maps
  const nw = img.naturalWidth || $('view-preview')?.naturalWidth || 1;
  const nh = img.naturalHeight || $('view-preview')?.naturalHeight || 1;
  const imgR = nw / nh;
  const boxR = r.width / r.height;
  let w = r.width, h = r.height, ox = 0, oy = 0;
  if (imgR > boxR) { h = r.width / imgR; oy = (r.height - h) / 2; }
  else { w = r.height * imgR; ox = (r.width - w) / 2; }
  const u = (event.clientX - r.left - ox) / Math.max(1, w);
  const v = (event.clientY - r.top - oy) / Math.max(1, h);
  if (u < 0 || u > 1 || v < 0 || v > 1) return null;
  const hitMul = uiScaleFactor();
  let best = null;
  markers.forEach((m) => {
    if (m.kind === 'water') return;
    const d = Math.hypot((m.at[0] - u) * w, (m.at[1] - v) * h);
    if (d > (HIT_PX[m.kind] || 9) * hitMul) return;
    const rank = PRIORITY[m.kind] * 1000 + d;
    if (!best || rank < best.rank) best = { m, rank };
  });
  if (best) return best.m;
  let water = null;
  markers.forEach((m) => {
    if (m.kind !== 'water') return;
    const d = Math.hypot(m.at[0] - u, m.at[1] - v);
    const pad = 3 / w;
    const hit = m.ring ? Math.abs(d - m.ring) <= (m.r - m.ring) + pad : d <= m.r + pad;
    if (hit && (!water || d < water.d)) water = { m, d };
  });
  return water && water.m;
}

function showMapTip(m, event) {
  if (!m) { mapTip.classList.add('hidden'); return; }
  mapTip.innerHTML = '';
  const title = document.createElement('b');
  title.textContent = m.name;
  mapTip.appendChild(title);
  mapTip.appendChild(document.createTextNode(m.detail));
  mapTip.classList.remove('hidden');
  const w = mapTip.offsetWidth, h = mapTip.offsetHeight;
  let x = event.clientX + 16, y = event.clientY + 16;
  if (x + w > window.innerWidth - 8) x = event.clientX - w - 16;
  if (y + h > window.innerHeight - 8) y = event.clientY - h - 16;
  mapTip.style.left = `${x}px`;
  mapTip.style.top = `${y}px`;
}
['view-preview', 'modal-preview'].forEach((id) => {
  const img = $(id);
  img.addEventListener('mousemove', (e) => {
    if (id === 'modal-preview' && $('map-modal').dataset.mode !== 'preview') return;
    if (!measureMode || id === 'modal-preview') showMapTip(markerAt(img, e), e);
  });
  img.addEventListener('mouseleave', () => mapTip.classList.add('hidden'));
});

var OVERLAY_KEYS = {
  pathing: [['#2f95d6', 'Flank & scout trails'], ['#e8ba3e', 'Primary march corridors'], ['#ef6622', 'Contested chokes'], ['#ff2e2e', 'Clash hotspots']],
  buildable: [['#3fbf5a', 'Buildable (buildings, farms)'], ['#d9a43a', 'Walkable, too steep to build'], ['#c8423a', 'Impassable']],
  walkable: [['#4aa3df', 'Open to armies'], ['#7fd6d0', 'Wadeable water'], ['#c8423a', 'Impassable: cliffs, rock, deep water']],
  elevation: [['#1f5f73', 'Low'], ['#6aa84f', ''], ['#e8d26a', ''], ['#f4f1ea', 'High'], ['#141414', 'Contour lines']],
  water: [['#7fd6d0', 'Shallow: armies wade'], ['#1d3f8f', 'Deep: ships only']],
};
var overlayShown = '';
function setOverlay(kind) {
  overlayShown = kind;
  document.querySelectorAll('#overlay-bar .ovl').forEach((b) => b.classList.toggle('active', b.dataset.overlay === kind));
  if ($('tactics-heat-btn')) $('tactics-heat-btn').textContent = kind === 'pathing' ? 'Hide heatmap' : 'Clash heatmap';
  const key = $('overlay-key');
  key.classList.toggle('hidden', !kind);
  key.innerHTML = kind ? OVERLAY_KEYS[kind].map(([c, label]) => `<span><i class="k" style="background:${c}"></i>${label}</span>`).join('') : '';
  if (!current) return;
  const src = kind ? `/api/projects/${current.project_id}/overlay/${kind}.png` : current.preview_url;
  $('view-preview').src = src + `?${Date.now()}`;
  if (!$('map-modal').classList.contains('hidden')) $('modal-preview').src = $('view-preview').src;
}
document.querySelectorAll('#overlay-bar .ovl').forEach((b) => { b.onclick = () => setOverlay(b.dataset.overlay); });

function openPlan() {
  if (!current) return;
  const activeTab = document.querySelector('.vtab.active')?.dataset.view || 'preview';
  const modal = $('map-modal');
  const body = modal.querySelector('.map-modal-body');
  const titleEl = modal.querySelector('.map-modal-bar strong');
  const hintEl = modal.querySelector('.map-modal-bar .small');
  const mode = (activeTab === 'minimap' || activeTab === 'origin') ? activeTab : 'preview';
  modal.dataset.mode = mode;
  body?.classList.toggle('parchment-modal', mode === 'minimap');
  if (mode === 'minimap') {
    $('modal-preview').src = $('view-minimap').src;
    if (titleEl) titleEl.textContent = 'Lobby minimap';
    if (hintEl) hintEl.textContent = 'How the map appears on parchment in the BFME2 skirmish lobby';
  } else if (mode === 'origin') {
    $('modal-preview').src = $('view-origin').src;
    if (titleEl) titleEl.textContent = 'Origin in Middle-earth';
    if (hintEl) hintEl.textContent = 'Where on the War Table this map was drawn from';
  } else {
    $('modal-preview').src = $('view-preview').src;
    if (titleEl) titleEl.textContent = 'Plan';
    if (hintEl) hintEl.textContent = 'Hover over anything on the map for details';
  }
  openOverlay('map-modal');
}
$('enlarge-btn').onclick = openPlan;
$('view-preview').addEventListener('click', () => { if (!measureMode && !window.StudioEditor?.isEditing()) openPlan(); });
$('map-modal-close').onclick = () => closeOverlay('map-modal');
$('map-modal').addEventListener('click', (e) => { if (e.target === e.currentTarget || e.target.classList.contains('map-modal-body')) closeOverlay('map-modal'); });

// =============================================================== 10. UNIFIED FULL-WINDOW MAP LIBRARY (ACTIVE / STORED VAULT + GROUPS)
let mapsCache = [];
let groupsCache = [];
let activeGroupId = '__all__';  // '__all__' | '__ungrouped__' | group.id
let grpEditOpen = false;
let newGroupColor = '#d48a28';
let editGroupColor = '#d48a28';
let draggingMapFolders = null;
let assignPopFolder = null;
let mapShown = null;
let mapsStatusFilter = 'all';   // 'all' | 'active' | 'inactive'
let mapsKindFilter = 'all';
let multiMode = false;
let trashOpen = false;
const manageSel = new Set();
let lastLibIdx = null;
let mapsLoadSeq = 0;
let mapDetailSeq = 0;

function groupById(id) {
  return groupsCache.find((g) => g.id === id) || null;
}

function closeGroupAssignPopover() {
  assignPopFolder = null;
  $('group-assign-pop')?.classList.add('hidden');
}

document.addEventListener('click', (e) => {
  const pop = $('group-assign-pop');
  if (!pop || pop.classList.contains('hidden')) return;
  if (!e.target.closest('#group-assign-pop') && !e.target.closest('.lib-grp-btn')) {
    closeGroupAssignPopover();
  }
});

function mapsStatus(text, isError) {
  $('maps-status').textContent = text || '';
  $('maps-status').style.color = isError ? '#eb9484' : '';
}
function shortDate(ts) {
  if (!ts) return '';
  try { return new Date(ts * 1000).toLocaleDateString(undefined, { month: 'short', day: 'numeric' }); } catch (_) { return ''; }
}
function recipeSummary(s) {
  if (!s) return '';
  const bits = [`${s.player_count || 4}p ${s.teams ? `Teams (${s.teams.join('v')})` : 'FFA'}`];
  if (s.landform && s.landform !== 'auto') bits.push(s.landform);
  if (s.landmass && s.landmass !== 'auto') bits.push(s.landmass.replace(/_/g, ' '));
  if (s.water && s.water !== 'auto') bits.push(s.water);
  if (s.realm && s.realm !== 'auto') bits.push(s.realm);
  if (s.seed !== null && s.seed !== undefined) bits.push(`Seed ${s.seed}`);
  return bits.join(' · ');
}
async function postJson(url, body) {
  return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
}

function setMultiMode(on) {
  multiMode = !!on;
  if (!multiMode) manageSel.clear();
  $('library-pane').classList.toggle('multi-mode', multiMode);
  $('manage-btn').classList.toggle('primary', multiMode);
  $('manage-btn').classList.toggle('ghost', !multiMode);
  $('sel-strip').classList.toggle('hidden', !multiMode);
  $('mg-delete-confirm').classList.add('hidden');
  syncLibraryInspector();
  renderMaps();
}

function toggleTrash(open) {
  trashOpen = open !== undefined ? open : !trashOpen;
  $('trash-toggle').classList.toggle('primary', trashOpen);
  $('trash-toggle').classList.toggle('ghost', !trashOpen);
  $('trash-empty-confirm')?.classList.add('hidden');
  if (trashOpen) loadTrash();
  syncLibraryInspector();
}

function syncLibraryInspector() {
  $('mg-trash').classList.toggle('hidden', !trashOpen);
  $('lib-bulk').classList.toggle('hidden', trashOpen || !multiMode);
  $('map-detail').classList.toggle('hidden', trashOpen || multiMode);
  updateBulkControls();
}

$('manage-btn').onclick = () => { trashOpen = false; setMultiMode(!multiMode); };
$('trash-toggle').onclick = () => toggleTrash();
$('trash-close').onclick = () => toggleTrash(false);

function visibleLibraryMaps() {
  const q = $('maps-filter').value.trim().toLowerCase();
  const sort = $('maps-sort') ? $('maps-sort').value : 'newest';
  let list = mapsCache.filter((m) => {
    if (activeGroupId === '__ungrouped__') {
      if (m.groups && m.groups.length > 0) return false;
    } else if (activeGroupId !== '__all__') {
      if (!(m.groups || []).includes(activeGroupId)) return false;
    }
    if (mapsStatusFilter === 'active' && m.active === false) return false;
    if (mapsStatusFilter === 'inactive' && m.active !== false) return false;
    if (mapsKindFilter === 'forged' && !m.forged) return false;
    if (mapsKindFilter === 'other' && m.forged) return false;
    return !q || m.title.toLowerCase().includes(q) || m.folder.toLowerCase().includes(q);
  });
  if (sort === 'name') list = [...list].sort((a, b) => a.title.localeCompare(b.title));
  else if (sort === 'oldest') list = [...list].sort((a, b) => (a.modified || 0) - (b.modified || 0));
  return list;
}

async function setMapsActive(folders, activate) {
  if (!folders.length) return;
  const endpoint = activate ? '/api/maps/batch/activate' : '/api/maps/batch/deactivate';
  const res = await postJson(endpoint, { folders });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const out = await res.json();
  const moved = activate ? (out.activated || []) : (out.deactivated || []);
  const n = moved.length;
  const verb = activate ? 'Activated' : 'Deactivated';
  const dest = activate ? 'now shown in BFME2' : 'stored safely on your PC (hidden from BFME2)';
  await loadMaps(!multiMode && mapShown ? mapShown : null, true);
  mapsStatus(`${verb} ${n === 1 ? `"${moved[0]}"` : `${n} maps`} — ${dest}.`
    + (out.problems && out.problems.length ? ` Issues: ${out.problems.join('; ')}` : ''), out.problems && out.problems.length > 0);
}

async function loadMaps(select, keepStatus) {
  const seq = ++mapsLoadSeq;
  let loaded = [];
  let loadedGroups = [];
  try {
    const [resMaps, resGroups] = await Promise.all([fetch('/api/maps'), fetch('/api/map-groups')]);
    loaded = resMaps.ok ? await resMaps.json() : [];
    loadedGroups = resGroups.ok ? await resGroups.json() : [];
  } catch (_) { loaded = []; loadedGroups = []; }
  if (seq !== mapsLoadSeq) return;
  mapsCache = loaded;
  groupsCache = loadedGroups;
  if (activeGroupId !== '__all__' && activeGroupId !== '__ungrouped__' && !groupById(activeGroupId)) {
    activeGroupId = '__all__';
    grpEditOpen = false;
  }

  const activeCount = mapsCache.filter((m) => m.active !== false).length;
  const inactiveCount = mapsCache.length - activeCount;
  const badge = $('nav-lib-count');
  badge.textContent = String(activeCount);
  badge.title = `${activeCount} active in BFME2, ${inactiveCount} stored on PC`;
  badge.classList.toggle('hidden', mapsCache.length === 0);
  if ($('cnt-all')) $('cnt-all').textContent = String(mapsCache.length);
  if ($('cnt-active')) $('cnt-active').textContent = String(activeCount);
  if ($('cnt-inactive')) $('cnt-inactive').textContent = String(inactiveCount);

  const have = new Set(mapsCache.map((m) => m.folder));
  [...manageSel].forEach((f) => { if (!have.has(f)) manageSel.delete(f); });
  renderGroupsRail();
  renderGroupBanner();
  renderMaps();
  syncBulkGroupSelect();
  if (assignPopFolder) {
    if (have.has(assignPopFolder)) renderGroupAssignPopoverContent();
    else closeGroupAssignPopover();
  }
  if (!multiMode && !trashOpen && select && have.has(select)) {
    await showMap(select, keepStatus);
    if (seq !== mapsLoadSeq) return false;
  } else if (!select && mapShown && !have.has(mapShown)) {
    mapShown = null;
    $('map-detail').innerHTML = '<div class="empty-detail muted"><strong>Select a map on the left</strong><p>Toggle any map\'s switch to <b>Activate</b> it in BFME2 or <b>Deactivate</b> it to keep your in-game list clean while storing it safely on your PC.</p></div>';
  }
  updateBulkControls();
  return seq === mapsLoadSeq;
}

function wireGroupDropTarget(el, targetGroupId) {
  el.addEventListener('dragenter', (e) => {
    if (!draggingMapFolders && !(e.dataTransfer && [...(e.dataTransfer.types || [])].includes('application/x-mapforge-folders'))) return;
    e.preventDefault();
    e.stopPropagation();
    el.classList.add('drop-over');
  });
  el.addEventListener('dragover', (e) => {
    if (!draggingMapFolders && !(e.dataTransfer && [...(e.dataTransfer.types || [])].includes('application/x-mapforge-folders'))) return;
    e.preventDefault();
    e.stopPropagation();
    el.classList.add('drop-over');
    const isCopy = e.ctrlKey || e.altKey || activeGroupId === '__all__' || activeGroupId === '__ungrouped__';
    if (e.dataTransfer) e.dataTransfer.dropEffect = targetGroupId ? (isCopy ? 'copy' : 'move') : 'move';
  });
  el.addEventListener('dragleave', (e) => {
    if (!el.contains(e.relatedTarget)) el.classList.remove('drop-over');
  });
  el.addEventListener('drop', async (e) => {
    const raw = e.dataTransfer?.getData('application/x-mapforge-folders');
    let folders = draggingMapFolders;
    if (!folders && raw) { try { folders = JSON.parse(raw); } catch (_) {} }
    if (!folders || !folders.length) return;
    e.preventDefault();
    e.stopPropagation();
    el.classList.remove('drop-over');
    const copyMap = !!(e.ctrlKey || e.altKey);
    draggingMapFolders = null;
    await handleDropOnGroup(folders, targetGroupId, copyMap);
  });
}

async function handleDropOnGroup(folders, targetGroupId, copyMap) {
  const fromId = (activeGroupId !== '__all__' && activeGroupId !== '__ungrouped__') ? activeGroupId : null;
  if (targetGroupId && targetGroupId === fromId) return;
  const res = await postJson('/api/map-groups/move', {
    folders,
    from_group_id: fromId,
    to_group_id: targetGroupId,
    copy_map: copyMap,
  });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const n = folders.length;
  const label = n === 1 ? `"${folders[0]}"` : `${n} maps`;
  const fromG = fromId ? groupById(fromId) : null;
  const dstG = targetGroupId ? groupById(targetGroupId) : null;
  await loadMaps(!multiMode && mapShown ? mapShown : null, true);
  if (!targetGroupId) {
    mapsStatus(fromG ? `Removed ${label} from "${fromG.name}".` : `Removed ${label} from all groups.`);
  } else if (fromId && !copyMap) {
    mapsStatus(`Moved ${label} from "${fromG ? fromG.name : 'group'}" to "${dstG ? dstG.name : 'group'}".`);
  } else {
    mapsStatus(`Added ${label} to "${dstG ? dstG.name : 'group'}".`);
  }
}

function selectGroup(gid) {
  activeGroupId = gid;
  $('grp-delete-confirm')?.classList.add('hidden');
  if (gid === '__all__' || gid === '__ungrouped__') grpEditOpen = false;
  renderGroupsRail();
  renderGroupBanner();
  renderMaps();
}

function renderGroupsRail() {
  const ungrouped = mapsCache.filter((m) => !(m.groups && m.groups.length)).length;
  if ($('grp-cnt-all')) $('grp-cnt-all').textContent = String(mapsCache.length);
  if ($('grp-cnt-ungrouped')) $('grp-cnt-ungrouped').textContent = String(ungrouped);
  document.querySelectorAll('.grp-special-list .grp-row').forEach((btn) => {
    btn.classList.toggle('active', btn.dataset.grp === activeGroupId);
  });

  const listEl = $('groups-list');
  if (!listEl) return;
  listEl.innerHTML = '';
  if (!groupsCache.length) {
    listEl.innerHTML = '<p class="muted small" style="padding:.28rem .32rem;margin:0">No groups yet. Click <b>+ New</b> to bundle maps by player count, theme, or game night.</p>';
    return;
  }
  groupsCache.forEach((g) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'grp-row' + (activeGroupId === g.id ? ' active' : '');
    btn.dataset.grp = g.id;
    btn.title = `${g.name}: ${g.active_count} in game, ${g.inactive_count} stored on PC${g.prefix ? ` · Prefix ${g.prefix}` : ''}`;
    const stateCls = g.count === 0 ? 'all-off' : (g.active_count === g.count ? 'all-on' : (g.active_count > 0 ? 'mixed' : 'all-off'));
    const countTxt = g.count > 0 && g.active_count !== g.count ? `${g.active_count}/${g.count}` : String(g.count);
    btn.innerHTML = `
      <span class="grp-row-main">
        <span class="grp-color-dot" style="--gcol:${escapeHtml(g.color)}"></span>
        <span class="grp-row-text">
          <span class="grp-row-name">${escapeHtml(g.name)}</span>
          ${g.prefix ? `<span class="grp-row-pref">${escapeHtml(g.prefix)}</span>` : ''}
        </span>
      </span>
      <span class="grp-row-right">
        <i class="grp-state-dot ${stateCls}" title="${g.active_count} of ${g.count} active in BFME2"></i>
        <span class="pill-n">${countTxt}</span>
      </span>`;
    btn.onclick = () => selectGroup(g.id);
    wireGroupDropTarget(btn, g.id);
    listEl.appendChild(btn);
  });
}

function updateGroupPrefixPreview() {
  const box = $('grp-prefix-preview');
  const g = groupById(activeGroupId);
  if (!box || !g) return;
  const target = $('grp-edit-prefix')?.value || '';
  const oldPref = g.prefix || '';
  const members = g.maps || [];
  if (!target || !members.length) { box.classList.add('hidden'); return; }
  const rows = members.slice(0, 3).map((name) => {
    let next = name;
    if (oldPref && oldPref !== target && name.startsWith(oldPref)) {
      const rest = name.slice(oldPref.length).trimStart();
      next = rest ? target + rest : name;
    } else if (!name.startsWith(target)) {
      next = target + name;
    }
    return `<span>${escapeHtml(name)} &rarr; <b>${escapeHtml(next)}</b></span>`;
  });
  if (members.length > 3) rows.push(`<span class="muted">+ ${members.length - 3} more…</span>`);
  box.innerHTML = rows.join('');
  box.classList.remove('hidden');
}

function renderGroupBanner() {
  const banner = $('group-banner');
  if (!banner) return;
  const g = groupById(activeGroupId);
  banner.classList.toggle('hidden', !g);
  if (!g) return;
  $('grp-banner-dot').style.setProperty('--gcol', g.color);
  $('grp-banner-title').textContent = g.name;
  const prefEl = $('grp-banner-prefix');
  prefEl.textContent = g.prefix ? `Prefix: ${g.prefix}` : '';
  prefEl.classList.toggle('hidden', !g.prefix);
  $('grp-banner-meta').textContent = `${g.count} map${g.count === 1 ? '' : 's'} · ${g.active_count} in game · ${g.inactive_count} stored`;
  $('grp-activate-btn').disabled = g.inactive_count === 0;
  $('grp-deactivate-btn').disabled = g.active_count === 0;
  $('grp-solo-btn').disabled = g.count === 0;
  $('grp-export-btn').disabled = g.count === 0;
  $('grp-edit-toggle').classList.toggle('primary', grpEditOpen);
  $('grp-edit-toggle').classList.toggle('ghost', !grpEditOpen);
  $('grp-edit-panel').classList.toggle('hidden', !grpEditOpen);
  if (document.activeElement !== $('grp-edit-name')) $('grp-edit-name').value = g.name;
  if (document.activeElement !== $('grp-edit-prefix')) $('grp-edit-prefix').value = g.prefix || '';
  editGroupColor = g.color || '#d48a28';
  document.querySelectorAll('#grp-edit-colors .grp-swatch').forEach((s) => s.classList.toggle('on', s.dataset.color.toLowerCase() === editGroupColor.toLowerCase()));
  $('grp-prefix-remove').disabled = !(g.prefix || $('grp-edit-prefix').value.trim()) || g.count === 0;
  updateGroupPrefixPreview();
}

function syncBulkGroupSelect() {
  const sel = $('mg-group-select');
  if (!sel) return;
  const prev = sel.value;
  if (!groupsCache.length) {
    sel.innerHTML = '<option value="">No groups yet — create one below</option>';
  } else {
    sel.innerHTML = groupsCache.map((g) => `<option value="${escapeHtml(g.id)}">${escapeHtml(g.name)} (${g.count})</option>`).join('');
    if (groupsCache.some((g) => g.id === prev)) sel.value = prev;
  }
  const hasSel = manageSel.size > 0;
  const hasGrp = groupsCache.length > 0;
  if ($('mg-group-add')) $('mg-group-add').disabled = !hasSel || !hasGrp;
  if ($('mg-group-remove')) $('mg-group-remove').disabled = !hasSel || !hasGrp;
  if ($('mg-group-new-btn')) $('mg-group-new-btn').disabled = !hasSel;
}

async function setMapGroups(folder, groupIds, statusMsg) {
  const res = await fetch(`/api/maps/${encodeURIComponent(folder)}/groups`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ group_ids: groupIds }),
  });
  if (!res.ok) { mapsStatus(await errorText(res), true); return false; }
  await loadMaps(!multiMode && mapShown ? mapShown : null, true);
  if (statusMsg) mapsStatus(statusMsg);
  return true;
}

function renderGroupAssignPopoverContent() {
  const pop = $('group-assign-pop');
  if (!pop || !assignPopFolder) return;
  const mapObj = mapsCache.find((m) => m.folder === assignPopFolder);
  if (!mapObj) { closeGroupAssignPopover(); return; }
  const currentIds = new Set(mapObj.groups || []);
  pop.innerHTML = `
    <div class="grp-pop-head">
      <strong title="${escapeHtml(mapObj.folder)}">${escapeHtml(mapObj.title)}</strong>
      <button type="button" class="ghost small-btn" id="grp-pop-close" aria-label="Close">&times;</button>
    </div>
    <div class="muted small">Check any groups for this map (maps can belong to multiple groups):</div>
    <div class="grp-pop-list" id="grp-pop-list">
      ${groupsCache.length ? groupsCache.map((g) => `
        <label class="grp-pop-item">
          <input type="checkbox" data-gid="${escapeHtml(g.id)}" ${currentIds.has(g.id) ? 'checked' : ''}>
          <span class="grp-color-dot" style="--gcol:${escapeHtml(g.color)}"></span>
          <span>${escapeHtml(g.name)}</span>
          <span class="muted small">${g.count}</span>
        </label>`).join('') : '<p class="muted small" style="margin:.2rem 0">No groups yet — create your first group below.</p>'}
    </div>
    <div class="grp-pop-new">
      <input type="text" id="grp-pop-new-name" placeholder="+ New group name&hellip;" maxlength="60">
      <button type="button" id="grp-pop-new-btn" class="primary small-btn">Add</button>
    </div>`;
  pop.querySelector('#grp-pop-close').onclick = closeGroupAssignPopover;
  pop.querySelectorAll('#grp-pop-list input[type=checkbox]').forEach((cb) => {
    cb.onchange = async () => {
      const checkedIds = [...pop.querySelectorAll('#grp-pop-list input[type=checkbox]:checked')].map((x) => x.dataset.gid);
      pop.querySelectorAll('#grp-pop-list input[type=checkbox]').forEach((x) => { x.disabled = true; });
      const g = groupById(cb.dataset.gid);
      await setMapGroups(assignPopFolder, checkedIds,
        cb.checked ? `Added "${mapObj.title}" to "${g ? g.name : 'group'}".` : `Removed "${mapObj.title}" from "${g ? g.name : 'group'}".`);
    };
  });
  const createAndAdd = async () => {
    const inp = pop.querySelector('#grp-pop-new-name');
    const name = inp.value.trim();
    if (!name) return;
    const res = await postJson('/api/map-groups', { name, maps: [assignPopFolder] });
    if (!res.ok) { mapsStatus(await errorText(res), true); return; }
    await loadMaps(!multiMode && mapShown ? mapShown : null, true);
    mapsStatus(`Created group "${name}" and added "${mapObj.title}".`);
  };
  pop.querySelector('#grp-pop-new-btn').onclick = createAndAdd;
  pop.querySelector('#grp-pop-new-name').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); createAndAdd(); }
  });
}

function openGroupAssignPopover(folder, anchorBtn) {
  if (assignPopFolder === folder && !$('group-assign-pop').classList.contains('hidden')) {
    closeGroupAssignPopover();
    return;
  }
  assignPopFolder = folder;
  const pop = $('group-assign-pop');
  renderGroupAssignPopoverContent();
  pop.classList.remove('hidden');
  const r = anchorBtn.getBoundingClientRect();
  const pw = pop.offsetWidth || 262;
  const ph = pop.offsetHeight || 220;
  let left = Math.min(window.innerWidth - pw - 12, Math.max(12, r.left - pw / 2 + r.width / 2));
  let top = r.bottom + 6;
  if (top + ph > window.innerHeight - 12) top = Math.max(12, r.top - ph - 6);
  pop.style.left = `${left}px`;
  pop.style.top = `${top}px`;
}

// Wire special rail rows (All Maps + Ungrouped drop target)
document.querySelectorAll('.grp-special-list .grp-row').forEach((btn) => {
  btn.onclick = () => selectGroup(btn.dataset.grp);
  if (btn.dataset.grp === '__ungrouped__') wireGroupDropTarget(btn, null);
});

// Inline New Group creation form
$('grp-new-btn').onclick = () => {
  const box = $('grp-create-box');
  box.classList.toggle('hidden');
  if (!box.classList.contains('hidden')) $('grp-new-name').focus();
};
$('grp-new-cancel').onclick = () => {
  $('grp-create-box').classList.add('hidden');
  $('grp-new-name').value = '';
  $('grp-new-prefix').value = '';
};
document.querySelectorAll('#grp-new-colors .grp-swatch').forEach((s) => {
  s.onclick = () => {
    newGroupColor = s.dataset.color;
    document.querySelectorAll('#grp-new-colors .grp-swatch').forEach((x) => x.classList.toggle('on', x === s));
  };
});
async function submitNewGroup() {
  const name = $('grp-new-name').value.trim();
  const prefix = $('grp-new-prefix').value;
  if (!name) { mapsStatus('Type a group name first.', true); $('grp-new-name').focus(); return; }
  const res = await postJson('/api/map-groups', { name, prefix, color: newGroupColor });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const created = await res.json();
  $('grp-create-box').classList.add('hidden');
  $('grp-new-name').value = '';
  $('grp-new-prefix').value = '';
  activeGroupId = created.id;
  const latest = await loadMaps(!multiMode && mapShown ? mapShown : null, true);
  if (latest) mapsStatus(`Created group "${created.name}". Drag maps onto it or click Groups on any card.`);
}
$('grp-new-save').onclick = submitNewGroup;
$('grp-new-name').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); submitNewGroup(); } });

// Group Banner actions: Activate all, Deactivate all, Solo, Edit & Prefix, Export, Delete
$('grp-activate-btn').onclick = async () => {
  const g = groupById(activeGroupId);
  if (!g) return;
  const res = await fetch(`/api/map-groups/${encodeURIComponent(g.id)}/activate`, { method: 'POST' });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const out = await res.json();
  const n = (out.activated || []).length;
  await loadMaps(!multiMode && mapShown ? mapShown : null, true);
  mapsStatus(`Activated ${n} map${n === 1 ? '' : 's'} in "${g.name}" — now shown in BFME2.`
    + (out.problems && out.problems.length ? ` Issues: ${out.problems.join('; ')}` : ''), out.problems && out.problems.length > 0);
};
$('grp-deactivate-btn').onclick = async () => {
  const g = groupById(activeGroupId);
  if (!g) return;
  const res = await fetch(`/api/map-groups/${encodeURIComponent(g.id)}/deactivate`, { method: 'POST' });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const out = await res.json();
  const n = (out.deactivated || []).length;
  await loadMaps(!multiMode && mapShown ? mapShown : null, true);
  mapsStatus(`Deactivated ${n} map${n === 1 ? '' : 's'} in "${g.name}" — stored safely on your PC.`
    + (out.problems && out.problems.length ? ` Issues: ${out.problems.join('; ')}` : ''), out.problems && out.problems.length > 0);
};
$('grp-solo-btn').onclick = async () => {
  const g = groupById(activeGroupId);
  if (!g) return;
  const res = await fetch(`/api/map-groups/${encodeURIComponent(g.id)}/activate?solo=true`, { method: 'POST' });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const out = await res.json();
  await loadMaps(!multiMode && mapShown ? mapShown : null, true);
  mapsStatus(`"${g.name}" is now solo in BFME2 (${(out.activated || []).length} activated, ${(out.deactivated || []).length} other maps stored on PC).`);
};
$('grp-edit-toggle').onclick = () => {
  grpEditOpen = !grpEditOpen;
  renderGroupBanner();
};
document.querySelectorAll('#grp-edit-colors .grp-swatch').forEach((s) => {
  s.onclick = () => {
    editGroupColor = s.dataset.color;
    document.querySelectorAll('#grp-edit-colors .grp-swatch').forEach((x) => x.classList.toggle('on', x === s));
  };
});
$('grp-edit-save').onclick = async () => {
  const g = groupById(activeGroupId);
  if (!g) return;
  const name = $('grp-edit-name').value.trim();
  if (!name) { mapsStatus('Group name cannot be empty.', true); return; }
  const res = await fetch(`/api/map-groups/${encodeURIComponent(g.id)}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, color: editGroupColor }),
  });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  await loadMaps(!multiMode && mapShown ? mapShown : null, true);
  mapsStatus(`Updated group "${name}".`);
};
$('grp-edit-prefix').oninput = () => {
  const g = groupById(activeGroupId);
  if (g) $('grp-prefix-remove').disabled = !(g.prefix || $('grp-edit-prefix').value.trim()) || g.count === 0;
  updateGroupPrefixPreview();
};
document.querySelectorAll('#grp-prefix-quick .chip').forEach((c) => {
  c.onclick = () => { $('grp-edit-prefix').value = c.dataset.prefix; updateGroupPrefixPreview(); $('grp-edit-prefix').focus(); };
});
async function runGroupPrefix(remove) {
  const g = groupById(activeGroupId);
  if (!g) return;
  closeGroupAssignPopover();
  const pref = $('grp-edit-prefix').value;
  if (!remove && !pref.trim()) { mapsStatus('Type a prefix first.', true); return; }
  const res = await postJson(`/api/map-groups/${encodeURIComponent(g.id)}/prefix`, {
    prefix: pref || null,
    remove: !!remove,
    replace_old: true,
  });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const out = await res.json();
  const renamed = out.renamed || {};
  if (mapShown && renamed[mapShown]) mapShown = renamed[mapShown];
  Object.entries(renamed).forEach(([oldN, newN]) => {
    if (manageSel.has(oldN)) { manageSel.delete(oldN); manageSel.add(newN); }
  });
  const n = Object.keys(renamed).length;
  await loadMaps(!multiMode && mapShown ? mapShown : null, true);
  mapsStatus(remove
    ? `Removed prefix from ${n} map${n === 1 ? '' : 's'} in "${g.name}".`
    : `Applied prefix "${pref}" to ${n} map${n === 1 ? '' : 's'} in "${g.name}".`
      + (out.problems && out.problems.length ? ` Issues: ${out.problems.join('; ')}` : ''),
    out.problems && out.problems.length > 0);
}
$('grp-prefix-apply').onclick = () => runGroupPrefix(false);
$('grp-prefix-remove').onclick = () => runGroupPrefix(true);
$('grp-export-btn').onclick = async () => {
  const g = groupById(activeGroupId);
  if (!g) return;
  // The app's own window doesn't download files: there the .zip is saved through its Save As dialog.
  if (window.pywebview && window.pywebview.api && window.pywebview.api.export_maps) {
    await exportFolders(mapsCache.filter((m) => (m.groups || []).includes(g.id)).map((m) => m.folder), mapsStatus);
    return;
  }
  const res = await fetch(`/api/map-groups/${encodeURIComponent(g.id)}/export`, { method: 'POST' });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const blob = await res.blob();
  const match = (res.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = match ? match[1] : `${g.name}.zip`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  mapsStatus(`Exported group "${g.name}" (${g.count} map${g.count === 1 ? '' : 's'}) as .zip.`);
};
$('grp-delete-btn').onclick = () => {
  const g = groupById(activeGroupId);
  if (!g) return;
  $('grp-delete-msg').textContent = `Delete group "${g.name}"? It currently holds ${g.count} map${g.count === 1 ? '' : 's'}.`;
  $('grp-del-with-maps').classList.toggle('hidden', g.count === 0);
  $('grp-del-with-maps').textContent = `Delete group + move ${g.count} map${g.count === 1 ? '' : 's'} to Trash`;
  $('grp-delete-confirm').classList.remove('hidden');
};
$('grp-del-cancel').onclick = () => $('grp-delete-confirm').classList.add('hidden');
async function confirmDeleteGroup(deleteMaps) {
  const g = groupById(activeGroupId);
  if (!g) return;
  $('grp-delete-confirm').classList.add('hidden');
  const res = await fetch(`/api/map-groups/${encodeURIComponent(g.id)}?delete_maps=${deleteMaps ? 'true' : 'false'}`, { method: 'DELETE' });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const out = await res.json();
  activeGroupId = '__all__';
  grpEditOpen = false;
  await Promise.all([loadMaps(null, true), deleteMaps ? loadTrash() : Promise.resolve()]);
  mapsStatus(deleteMaps
    ? `Deleted group "${out.name}" and moved ${(out.trashed || []).length} map${(out.trashed || []).length === 1 ? '' : 's'} to Trash.`
    : `Removed group "${out.name}" (all maps kept safely in your Map Library).`);
}
$('grp-del-only').onclick = () => confirmDeleteGroup(false);
$('grp-del-with-maps').onclick = () => confirmDeleteGroup(true);

function renderMaps() {
  const list = visibleLibraryMaps();
  const box = $('maps-list');
  box.innerHTML = '';
  list.forEach((m, idx) => {
    const checked = manageSel.has(m.folder);
    const selected = !multiMode && m.folder === mapShown;
    const isOn = m.active !== false;
    const card = document.createElement('div');
    card.className = 'lib-card' + (selected ? ' active' : '') + (checked ? ' checked' : '') + (isOn ? '' : ' is-inactive');
    card.dataset.folder = m.folder;
    card.dataset.active = isOn ? 'true' : 'false';
    card.draggable = true;
    const dt = shortDate(m.modified);
    const metaBits = [];
    if (m.forged) metaBits.push('<span class="forged-badge">Map Forge</span>');
    else metaBits.push('<span>Custom</span>');
    if (m.players) metaBits.push(`<span>${m.players}p${m.teams ? ' Teams' : ''}</span>`);
    if (m.landform && m.landform !== 'auto') metaBits.push(`<span>${escapeHtml(m.landform)}</span>`);
    if (dt) metaBits.push(`<span>${escapeHtml(dt)}</span>`);

    const memberGroups = (m.groups || []).map((gid) => groupById(gid)).filter(Boolean);
    const groupPillsHtml = memberGroups.length
      ? `<div class="card-groups">${memberGroups.map((g) => `<span class="card-grp-pill" data-gid="${escapeHtml(g.id)}" style="--gcol:${escapeHtml(g.color)}" title="Group: ${escapeHtml(g.name)}"><span>${escapeHtml(g.name)}</span><button type="button" class="cgp-x" data-rm-gid="${escapeHtml(g.id)}" title="Remove from ${escapeHtml(g.name)}" aria-label="Remove from ${escapeHtml(g.name)}">&times;</button></span>`).join('')}</div>`
      : '';

    card.innerHTML = `
      <div class="lib-thumb-wrap">
        <span class="lib-status-badge ${isOn ? 'in-game' : 'stored'}"><i class="sdot ${isOn ? 'on' : 'off'}"></i>${isOn ? 'In Game' : 'Stored'}</span>
        <input type="checkbox" class="lib-card-check" ${checked ? 'checked' : ''} aria-label="Select ${escapeHtml(m.folder)}">
        <img loading="lazy" src="/api/maps/${encodeURIComponent(m.folder)}/picture.png" alt="" onerror="this.style.visibility='hidden'">
      </div>
      <div class="lib-card-body">
        <span class="lib-card-title" title="${escapeHtml(m.folder)}">${escapeHtml(m.title)}</span>
        <span class="lib-card-meta">${metaBits.join('')}</span>
        ${groupPillsHtml}
        <div class="lib-card-foot">
          <button type="button" class="lib-toggle-btn ${isOn ? 'is-on' : 'is-off'}" title="${isOn ? 'Deactivate: remove from BFME2 lobby while keeping it safely on this PC' : 'Activate: install back into BFME2 so it appears in game'}">
            <span class="switch-track"><i></i></span>
            <span>${isOn ? 'Active' : 'Inactive'}</span>
          </button>
          <div class="lib-card-actions">
            <button type="button" class="ghost lib-grp-btn" title="Assign this map to one or more groups">Groups</button>
            <button type="button" class="ghost lib-inspect-btn" title="Open in Forged Maps Studio (Plan, Clash Heatmap, 3D view &amp; tactical stats)">Inspect</button>
            <button type="button" class="ghost danger lib-del-mini" title="Delete map (moves to 30-day Trash)" aria-label="Delete ${escapeHtml(m.folder)}">&times;</button>
          </div>
        </div>
      </div>`;

    card.addEventListener('dragstart', (e) => {
      draggingMapFolders = (multiMode && manageSel.has(m.folder)) ? [...manageSel] : [m.folder];
      card.classList.add('dragging');
      if (e.dataTransfer) {
        e.dataTransfer.effectAllowed = 'copyMove';
        e.dataTransfer.setData('application/x-mapforge-folders', JSON.stringify(draggingMapFolders));
        e.dataTransfer.setData('text/plain', draggingMapFolders.join(', '));
      }
    });
    card.addEventListener('dragend', () => {
      draggingMapFolders = null;
      card.classList.remove('dragging');
      document.querySelectorAll('.grp-row.drop-over').forEach((el) => el.classList.remove('drop-over'));
    });

    card.querySelectorAll('.card-grp-pill').forEach((pill) => {
      pill.onclick = (e) => {
        e.stopPropagation();
        if (e.target.closest('.cgp-x')) return;
        selectGroup(pill.dataset.gid);
      };
    });
    card.querySelectorAll('.cgp-x').forEach((xbtn) => {
      xbtn.onclick = async (e) => {
        e.stopPropagation();
        const gid = xbtn.dataset.rmGid;
        const g = groupById(gid);
        const r = await postJson(`/api/map-groups/${encodeURIComponent(gid)}/maps/remove`, { folders: [m.folder] });
        if (!r.ok) { mapsStatus(await errorText(r), true); return; }
        await loadMaps(!multiMode && mapShown ? mapShown : null, true);
        mapsStatus(`Removed "${m.title}" from "${g ? g.name : 'group'}".`);
      };
    });

    const chk = card.querySelector('.lib-card-check');
    chk.onclick = (e) => {
      e.stopPropagation();
      if (!multiMode) { multiMode = true; $('library-pane').classList.add('multi-mode'); $('manage-btn').classList.add('primary'); $('manage-btn').classList.remove('ghost'); $('sel-strip').classList.remove('hidden'); trashOpen = false; }
      if (e.shiftKey && lastLibIdx !== null && lastLibIdx !== idx) {
        const [a, b] = [Math.min(lastLibIdx, idx), Math.max(lastLibIdx, idx)];
        for (let k = a; k <= b; k++) {
          if (chk.checked) manageSel.add(list[k].folder); else manageSel.delete(list[k].folder);
        }
      } else {
        if (chk.checked) manageSel.add(m.folder); else manageSel.delete(m.folder);
      }
      lastLibIdx = idx;
      syncLibraryInspector();
      renderMaps();
    };
    card.querySelector('.lib-toggle-btn').onclick = (e) => {
      e.stopPropagation();
      setMapsActive([m.folder], !isOn);
    };
    card.querySelector('.lib-grp-btn').onclick = (e) => {
      e.stopPropagation();
      openGroupAssignPopover(m.folder, e.currentTarget);
    };
    card.querySelector('.lib-inspect-btn').onclick = (e) => {
      e.stopPropagation();
      inspectLibraryMap(m.folder);
    };
    card.querySelector('.lib-del-mini').onclick = async (e) => {
      e.stopPropagation();
      const r = await postJson('/api/maps/batch/delete', { folders: [m.folder] });
      if (!r.ok) { mapsStatus(await errorText(r), true); return; }
      if (mapShown === m.folder) mapShown = null;
      manageSel.delete(m.folder);
      await Promise.all([loadMaps(null, true), loadTrash()]);
      mapsStatus(`Moved "${m.folder}" to Trash (open Trash to restore or delete forever).`);
    };
    card.onclick = () => {
      if (multiMode) {
        if (manageSel.has(m.folder)) manageSel.delete(m.folder); else manageSel.add(m.folder);
        lastLibIdx = idx;
        syncLibraryInspector();
        renderMaps();
      } else {
        trashOpen = false;
        syncLibraryInspector();
        showMap(m.folder);
      }
    };
    box.appendChild(card);
  });
  if (!list.length) {
    box.innerHTML = `<p class="muted small" style="padding:1rem">${mapsStatusFilter === 'inactive'
      ? 'No deactivated maps stored on your PC yet. Flip any Active switch to store maps without cluttering BFME2.'
      : 'No maps match this filter.'}</p>`;
  }
  updateBulkControls();
}

document.querySelectorAll('#maps-status-filter .fpill').forEach((btn) => {
  btn.onclick = () => {
    mapsStatusFilter = btn.dataset.status;
    document.querySelectorAll('#maps-status-filter .fpill').forEach((x) => x.classList.toggle('on', x === btn));
    renderMaps();
  };
});
document.querySelectorAll('#maps-kind-filter .fpill').forEach((btn) => {
  btn.onclick = () => {
    mapsKindFilter = btn.dataset.kind;
    document.querySelectorAll('#maps-kind-filter .fpill').forEach((x) => x.classList.toggle('on', x === btn));
    renderMaps();
  };
});
$('maps-filter').oninput = renderMaps;
$('maps-sort').onchange = renderMaps;

async function exportFolders(folders, onStatus) {
  const api = window.pywebview && window.pywebview.api;
  if (api && api.export_maps) {
    const out = await api.export_maps(folders);
    if (!out) return;
    if (out.error) { onStatus(out.error, true); return; }
    onStatus(`Saved ${folders.length} map${folders.length === 1 ? '' : 's'} to ${out.path} - friends install them with Import.`);
    return;
  }
  const res = await postJson('/api/maps/batch/export', { folders });
  if (!res.ok) { onStatus(await errorText(res), true); return; }
  const blob = await res.blob();
  const name = (res.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name ? name[1] : 'maps.zip';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  onStatus(`Exported ${folders.length} map${folders.length === 1 ? '' : 's'} - the .zip is in your Downloads folder.`);
}

async function showMap(folder, keepStatus) {
  const seq = ++mapDetailSeq;
  mapShown = folder;
  renderMaps();
  if (!keepStatus && !multiMode) mapsStatus('');
  const res = await fetch(`/api/maps/${encodeURIComponent(folder)}`);
  if (seq !== mapDetailSeq) return;
  if (!res.ok) { mapsStatus(await res.text(), true); return; }
  const d = await res.json();
  if (seq !== mapDetailSeq) return;
  const isOn = d.active !== false;
  const weatherNames = { none: 'None', rain: 'Light rain', snow: 'Snow' };
  const rec = d.settings ? recipeSummary(d.settings) : '';
  $('map-detail').innerHTML = `
    <div class="md-preview-box">
      <img src="/api/maps/${encodeURIComponent(d.folder)}/picture.png" alt="" onerror="this.style.display='none'">
    </div>
    <div class="md-status-banner ${isOn ? 'in-game' : ''}">
      <div>
        <div class="small" style="font-weight:700;color:${isOn ? '#b7e5a4' : 'var(--text)'}">${isOn ? '● Active in BFME2' : '○ Stored on PC'}</div>
        <div class="muted small">${isOn ? 'Shown in your in-game skirmish list' : 'Kept on your PC, hidden from BFME2'}</div>
      </div>
      <button type="button" id="md-toggle-active" class="${isOn ? 'ghost' : 'primary'} small-btn">${isOn ? 'Deactivate' : 'Activate'}</button>
    </div>
    <button type="button" id="md-inspect-studio" class="primary md-studio-cta">
      <span>Open in Forged Maps Studio</span>
      <small>Plan, Clash Heatmap, 3D terrain, rush timings &amp; fairness</small>
    </button>
    <div class="md-title-edit">
      <input type="text" id="md-rename-input" value="${escapeHtml(d.folder)}" maxlength="120" title="Folder and lobby map name">
      <button type="button" id="md-rename-save" class="ghost small-btn">Rename</button>
    </div>
    <div class="md-facts">
      <span class="tag">${d.players} players</span>
      <span class="tag">${d.width} &times; ${d.height} cells</span>
    </div>
    <div class="md-groups-card">
      <div class="label">Groups <span class="muted small" style="font-weight:400;text-transform:none">(can belong to multiple)</span></div>
      <div class="md-groups-chips" id="md-groups-chips">
        ${groupsCache.length ? groupsCache.map((g) => {
          const on = (d.groups || []).includes(g.id);
          return `<button type="button" class="md-grp-toggle ${on ? 'on' : ''}" data-gid="${escapeHtml(g.id)}" style="--gcol:${escapeHtml(g.color)}"><span class="grp-color-dot" style="--gcol:${escapeHtml(g.color)}"></span>${on ? '&#10003; ' : ''}${escapeHtml(g.name)}</button>`;
        }).join('') : '<span class="muted small">No groups yet — create one below.</span>'}
      </div>
      <div class="md-grp-add-row">
        <input type="text" id="md-grp-new-name" placeholder="+ New group name&hellip;" maxlength="60">
        <button type="button" id="md-grp-new-btn" class="ghost small-btn">Add</button>
      </div>
    </div>
    ${rec ? `<div class="md-recipe"><span class="label">Forge recipe</span><span>${escapeHtml(rec)}</span><button id="md-use" class="primary small-btn">Load into War Table</button></div>`
      : '<p class="muted small" style="margin:0">Not forged with Map Forge (or before settings were embedded).</p>'}
    <div class="md-edit-card">
      <div class="label">Edit map settings</div>
      <div class="field">
        <div class="field-label"><span>Camera zoom-out height <button type="button" class="tip" aria-label="What is this?" data-tip="How far the camera zooms out in game. Community maps use 650; stock maps 300.">?</button></span></div>
        <input type="number" id="md-camera" min="200" max="2000" step="10" value="${d.camera_height || ''}" placeholder="game default">
        <div class="cam-chips">
          <button type="button" class="chip small-chip md-cam-q" data-cam="300">300 Stock</button>
          <button type="button" class="chip small-chip md-cam-q" data-cam="650">650 Std</button>
          <button type="button" class="chip small-chip md-cam-q" data-cam="900">900 Wide</button>
        </div>
      </div>
      <div class="field">
        <div class="field-label"><span>Falling weather <button type="button" class="tip" aria-label="What is this?" data-tip="Rain or snow falling, or none. Lighting stays as forged.">?</button></span></div>
        <select id="md-falling">${['none', 'rain', 'snow'].map((w) => `<option value="${w}" ${w === d.falling ? 'selected' : ''}>${weatherNames[w]}</option>`).join('')}</select>
      </div>
      <button id="md-save" class="primary small-btn">Save changes</button>
    </div>
    <div class="md-quick-actions">
      <button id="md-export" class="ghost small-btn">Export .zip</button>
      <button id="md-trash-btn" class="ghost small-btn danger">Delete map</button>
    </div>
    <div id="md-trash-confirm" class="confirm-strip hidden">
      <span class="small">Move "${escapeHtml(d.folder)}" to Trash? (You can restore or permanently delete it there.)</span>
      <div class="mg-btn-pair">
        <button type="button" id="md-trash-yes" class="danger small-btn">Move to trash</button>
        <button type="button" id="md-trash-no" class="ghost small-btn">Cancel</button>
      </div>
    </div>`;

  $('md-toggle-active').onclick = () => setMapsActive([d.folder], !isOn);
  $('md-inspect-studio').onclick = () => inspectLibraryMap(d.folder);
  $('map-detail').querySelectorAll('.md-grp-toggle').forEach((btn) => {
    btn.onclick = async () => {
      const gid = btn.dataset.gid;
      const g = groupById(gid);
      const cur = new Set(d.groups || []);
      const adding = !cur.has(gid);
      if (adding) cur.add(gid); else cur.delete(gid);
      await setMapGroups(d.folder, [...cur],
        adding ? `Added "${d.title}" to "${g ? g.name : 'group'}".` : `Removed "${d.title}" from "${g ? g.name : 'group'}".`);
    };
  });
  const addDetailGroup = async () => {
    const inp = $('md-grp-new-name');
    const name = inp.value.trim();
    if (!name) return;
    const r = await postJson('/api/map-groups', { name, maps: [d.folder] });
    if (!r.ok) { mapsStatus(await errorText(r), true); return; }
    await loadMaps(d.folder, true);
    mapsStatus(`Created group "${name}" and added "${d.title}".`);
  };
  if ($('md-grp-new-btn')) $('md-grp-new-btn').onclick = addDetailGroup;
  if ($('md-grp-new-name')) $('md-grp-new-name').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); addDetailGroup(); }
  });
  $('map-detail').querySelectorAll('.md-cam-q').forEach((c) => {
    c.onclick = () => { $('md-camera').value = c.dataset.cam; };
  });
  $('md-save').onclick = () => saveMap(d);
  if (d.settings) $('md-use').onclick = () => useSettings(d.settings);
  $('md-export').onclick = () => exportFolders([d.folder], mapsStatus);
  $('md-rename-save').onclick = async () => {
    const next = $('md-rename-input').value.trim();
    if (!next || next === d.folder) { mapsStatus('Edit the name box first.', true); return; }
    const r = await postJson(`/api/maps/${encodeURIComponent(d.folder)}/rename`, { name: next });
    if (!r.ok) { mapsStatus(await errorText(r), true); return; }
    const out = await r.json();
    mapsStatus(`Renamed "${d.folder}" to "${out.folder}".`);
    loadMaps(out.folder, true);
  };
  $('md-trash-btn').onclick = () => $('md-trash-confirm').classList.remove('hidden');
  $('md-trash-no').onclick = () => $('md-trash-confirm').classList.add('hidden');
  $('md-trash-yes').onclick = async () => {
    const r = await postJson('/api/maps/batch/delete', { folders: [d.folder] });
    if (!r.ok) { mapsStatus(await errorText(r), true); return; }
    mapShown = null;
    mapsStatus(`Moved "${d.folder}" to Trash (open Trash to restore or delete forever).`);
    loadMaps(null, true);
    loadTrash();
  };
}

async function saveMap(d) {
  const body = {};
  const cam = parseFloat($('md-camera').value);
  if (cam && cam !== d.camera_height) body.camera_height = cam;
  if ($('md-falling').value !== d.falling) body.falling = $('md-falling').value;
  if (!Object.keys(body).length) { mapsStatus('Nothing changed.'); return; }
  const res = await fetch(`/api/maps/${encodeURIComponent(d.folder)}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  mapsStatus(`Saved "${d.title}".`);
  showMap(d.folder, true);
}
// Bulk selection controls + Activate/Deactivate + live Prefix Before -> After preview
function updateBulkControls() {
  const n = manageSel.size;
  $('mg-count').textContent = `${n} selected`;
  ['mg-inspect-studio', 'mg-view', 'mg-rename', 'mg-use', 'mg-name'].forEach((id) => { if ($(id)) $(id).disabled = n !== 1; });
  const [one] = manageSel;
  if ($('mg-name') && document.activeElement !== $('mg-name')) $('mg-name').value = n === 1 ? one : '';
  ['mg-activate', 'mg-deactivate', 'mg-prefix-add', 'mg-prefix-remove', 'mg-export', 'mg-delete'].forEach((id) => { if ($(id)) $(id).disabled = n === 0; });
  $('mg-single-card')?.classList.toggle('dim', n !== 1);
  syncBulkGroupSelect();
  updatePrefixPreview();
}

function updatePrefixPreview() {
  const box = $('prefix-preview');
  if (!box) return;
  const pre = $('mg-prefix').value;
  const sel = [...manageSel];
  if (!pre || !sel.length) { box.classList.add('hidden'); return; }
  const rows = sel.slice(0, 3).map((name) => {
    const next = name.startsWith(pre) ? name : pre + name;
    return `<span>${escapeHtml(name)} &rarr; <b>${escapeHtml(next)}</b></span>`;
  });
  if (sel.length > 3) rows.push(`<span class="muted">+ ${sel.length - 3} more…</span>`);
  box.innerHTML = rows.join('');
  box.classList.remove('hidden');
}

$('mg-prefix').oninput = updatePrefixPreview;
document.querySelectorAll('#prefix-quick .chip').forEach((c) => {
  c.onclick = () => { $('mg-prefix').value = c.dataset.prefix; updatePrefixPreview(); $('mg-prefix').focus(); };
});
$('mg-activate').onclick = () => setMapsActive([...manageSel], true);
$('mg-deactivate').onclick = () => setMapsActive([...manageSel], false);
$('mg-group-add').onclick = async () => {
  const gid = $('mg-group-select')?.value;
  if (!gid || !manageSel.size) return;
  const g = groupById(gid);
  const res = await postJson(`/api/map-groups/${encodeURIComponent(gid)}/maps`, { folders: [...manageSel] });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  await loadMaps(null, true);
  mapsStatus(`Added ${manageSel.size} map${manageSel.size === 1 ? '' : 's'} to "${g ? g.name : 'group'}".`);
};
$('mg-group-remove').onclick = async () => {
  const gid = $('mg-group-select')?.value;
  if (!gid || !manageSel.size) return;
  const g = groupById(gid);
  const res = await postJson(`/api/map-groups/${encodeURIComponent(gid)}/maps/remove`, { folders: [...manageSel] });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  await loadMaps(null, true);
  mapsStatus(`Removed ${manageSel.size} map${manageSel.size === 1 ? '' : 's'} from "${g ? g.name : 'group'}".`);
};
$('mg-group-new-btn').onclick = async () => {
  const name = $('mg-group-new-name').value.trim();
  if (!name || !manageSel.size) { mapsStatus('Type a group name and select at least one map.', true); return; }
  const res = await postJson('/api/map-groups', { name, maps: [...manageSel] });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const created = await res.json();
  $('mg-group-new-name').value = '';
  await loadMaps(null, true);
  mapsStatus(`Created group "${created.name}" with ${created.count} map${created.count === 1 ? '' : 's'}.`);
};
$('mg-all').onclick = () => { visibleLibraryMaps().forEach((m) => manageSel.add(m.folder)); renderMaps(); };
$('mg-none').onclick = () => { manageSel.clear(); renderMaps(); };
$('mg-view').onclick = () => { const [folder] = manageSel; setMultiMode(false); showMap(folder); };
$('mg-inspect-studio').onclick = () => { const [folder] = manageSel; if (folder) inspectLibraryMap(folder); };
$('mg-rename').onclick = async () => {
  const [folder] = manageSel;
  const name = $('mg-name').value;
  if (!name.trim() || name.trim() === folder) { mapsStatus('Type the new name first.', true); return; }
  const res = await postJson(`/api/maps/${encodeURIComponent(folder)}/rename`, { name: name.trim() });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const out = await res.json();
  manageSel.clear(); manageSel.add(out.folder);
  if (mapShown === folder) mapShown = out.folder;
  mapsStatus(`Renamed "${folder}" to "${out.folder}".`);
  loadMaps(null, true);
};
$('mg-use').onclick = async () => {
  const [folder] = manageSel;
  const res = await fetch(`/api/maps/${encodeURIComponent(folder)}`);
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const d = await res.json();
  if (!d.settings) { mapsStatus(`"${folder}" has no embedded Map Forge settings.`, true); return; }
  useSettings(d.settings);
};
async function managePrefix(remove) {
  const text = $('mg-prefix').value;
  if (!text.trim()) { mapsStatus('Type the prefix first.', true); return; }
  const res = await postJson(`/api/maps/batch/prefix?remove=${remove}`, { folders: [...manageSel], prefix: text });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  const out = await res.json();
  const n = Object.keys(out.renamed).length;
  manageSel.clear(); Object.entries(out.renamed).forEach(([oldName, nw]) => {
    manageSel.add(nw);
    if (mapShown === oldName) mapShown = nw;
  });
  await loadMaps(null, true);
  mapsStatus(`${remove ? 'Removed the prefix from' : 'Added the prefix to'} ${n} map${n === 1 ? '' : 's'}.`
    + (out.problems.length ? ` Not renamed: ${out.problems.join('; ')}` : ''), out.problems.length > 0);
}
$('mg-prefix-add').onclick = () => managePrefix(false);
$('mg-prefix-remove').onclick = () => managePrefix(true);
$('mg-export').onclick = () => exportFolders([...manageSel], mapsStatus);
$('mg-delete').onclick = () => {
  const n = manageSel.size;
  if (!n) return;
  $('mg-delete-msg').textContent = `Move ${n} map${n === 1 ? '' : 's'} to Trash? (Restore or delete forever in Trash.)`;
  $('mg-delete-confirm').classList.remove('hidden');
};
$('mg-delete-no').onclick = () => $('mg-delete-confirm').classList.add('hidden');
$('mg-delete-yes').onclick = async () => {
  const n = manageSel.size;
  $('mg-delete-confirm').classList.add('hidden');
  const res = await postJson('/api/maps/batch/delete', { folders: [...manageSel] });
  if (!res.ok) { mapsStatus(await errorText(res), true); return; }
  manageSel.clear();
  mapsStatus(`Moved ${n} map${n === 1 ? '' : 's'} to trash - open Trash to restore or delete forever.`);
  loadMaps(null, true);
  loadTrash();
};

$('trash-empty-btn').onclick = () => $('trash-empty-confirm').classList.remove('hidden');
$('trash-empty-no').onclick = () => $('trash-empty-confirm').classList.add('hidden');
$('trash-empty-yes').onclick = async () => {
  $('trash-empty-confirm').classList.add('hidden');
  const r = await fetch('/api/maps-trash', { method: 'DELETE' });
  if (!r.ok) { mapsStatus(await errorText(r), true); return; }
  const out = await r.json();
  await loadTrash();
  mapsStatus(`Permanently deleted ${out.deleted} map${out.deleted === 1 ? '' : 's'} from Trash.`);
};

async function loadTrash() {
  try {
    const res = await fetch('/api/maps-trash');
    const items = res.ok ? await res.json() : [];
    $('mg-trash-count').textContent = items.length ? `(${items.length})` : '';
    $('trash-empty-btn')?.classList.toggle('hidden', items.length === 0);
    const box = $('mg-trash-list');
    box.innerHTML = items.length ? '' : '<p class="muted small">Trash is empty.</p>';
    items.forEach((it) => {
      const row = document.createElement('div');
      row.className = 'trash-row';
      row.innerHTML = `<div class="trash-row-meta"><span>${escapeHtml(it.folder)}</span><span class="muted small">Deleted ${new Date(it.deleted * 1000).toLocaleDateString()}</span></div>
        <div class="trash-row-actions">
          <button type="button" class="ghost small-btn trash-restore">Restore</button>
          <button type="button" class="ghost small-btn danger trash-purge" title="Delete permanently">&times;</button>
        </div>`;
      row.querySelector('.trash-restore').onclick = async () => {
        const r = await fetch(`/api/maps-trash/${encodeURIComponent(it.id)}/restore`, { method: 'POST' });
        if (!r.ok) { mapsStatus(await errorText(r), true); return; }
        const { folder } = await r.json();
        await Promise.all([loadMaps(null, true), loadTrash()]);
        mapsStatus(`Restored "${folder}" into BFME2.`);
      };
      row.querySelector('.trash-purge').onclick = async () => {
        const r = await fetch(`/api/maps-trash/${encodeURIComponent(it.id)}`, { method: 'DELETE' });
        if (!r.ok) { mapsStatus(await errorText(r), true); return; }
        await loadTrash();
        mapsStatus(`Permanently deleted "${it.folder}".`);
      };
      box.appendChild(row);
    });
  } catch (_) {}
}

async function importZipFiles(files) {
  const got = [], problems = [];
  for (const file of files) {
    mapsStatus(`Installing ${file.name}…`);
    let res = await fetch('/api/maps/import', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file });
    if (res.status === 400) {
      const m = await errorText(res);
      if (/Already installed/i.test(m)) {
        res = await fetch('/api/maps/import?overwrite=true', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file });
      } else { problems.push(`${file.name}: ${m}`); continue; }
    }
    if (!res.ok) { problems.push(`${file.name}: ${await errorText(res)}`); continue; }
    const data = await res.json();
    got.push(...(data.folders || [data.folder]));
  }
  mapsStatus((got.length ? `Installed "${got[0]}"` + (got.length > 1 ? ` and ${got.length - 1} more` : '') + ' into BFME2.' : '')
    + (problems.length ? ` Not installed: ${problems.join('; ')}` : ''), problems.length > 0);
  loadMaps(got[0] || null, true);
}

$('maps-import').onchange = (e) => {
  const files = [...e.target.files];
  e.target.value = '';
  if (files.length) importZipFiles(files);
};

// Drag-and-drop .zip install anywhere over Map Library (ignores internal map-card drags onto groups!)
let dragDepth = 0;
const libPane = $('library-pane');
const isExternalFileDrag = (e) => !draggingMapFolders && e.dataTransfer && [...(e.dataTransfer.types || [])].includes('Files')
  && ![...(e.dataTransfer.types || [])].includes('application/x-mapforge-folders');
libPane.addEventListener('dragenter', (e) => {
  if (!isExternalFileDrag(e)) return;
  e.preventDefault(); dragDepth += 1; $('lib-dropzone').classList.remove('hidden');
});
libPane.addEventListener('dragover', (e) => {
  if (!isExternalFileDrag(e)) return;
  e.preventDefault();
});
libPane.addEventListener('dragleave', () => {
  if (!dragDepth) return;
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) $('lib-dropzone').classList.add('hidden');
});
libPane.addEventListener('drop', (e) => {
  if (!isExternalFileDrag(e)) return;
  e.preventDefault(); dragDepth = 0; $('lib-dropzone').classList.add('hidden');
  const zips = [...(e.dataTransfer?.files || [])].filter((f) => f.name.toLowerCase().endsWith('.zip'));
  if (!zips.length) { mapsStatus('Drop a .zip map file or map pack.', true); return; }
  importZipFiles(zips);
});

function applySettings(s) {
  hideBindingBanner();
  withBindingsSuppressed(() => {
    const segs = ['map_size', 'landform', 'landmass', 'rock', 'relief', 'water', 'realm', 'cave', 'atmosphere', 'roads', 'signature', 'look'];
    segs.forEach((n) => { if (s[n] && document.querySelector(`.seg[data-name="${n}"] button[data-value="${s[n]}"]`)) setSegRaw(n, s[n]); });
    if (!s.signature) setSegRaw('signature', 'auto');          // a map from before the setting
    $('player-count').value = s.player_count; refreshPlayers();
    setSegRaw('layout', s.teams ? 'team' : 'ffa');
    if (s.teams) $('team-sizes').value = s.teams.join(','); syncUnderdog();
    const dial = (k, v) => { if (v !== null && v !== undefined) $(`sym-${k}`).value = v; };
    dial('terrain', s.terrain_symmetry ?? s.fairness); dial('bases', s.base_symmetry ?? s.fairness);
    dial('lairs', s.lair_symmetry ?? s.fairness); dial('sites', s.site_symmetry ?? s.fairness);
    refreshSym.forEach((f) => f());
    $('forest').value = s.forest === null || s.forest === undefined ? -1 : s.forest; refreshForest();
    $('settlements').value = s.settlements ?? 100; refreshSettlements();
    $('ruins').value = s.ruins ?? 100; refreshRuins();
    document.querySelectorAll('.counter input').forEach((i) => {
      const v = (s.lair_requests || {})[i.dataset.type] ?? (s.site_requests || {})[i.dataset.type];
      i.value = v === undefined || v === null ? '' : v;
    });
    $('camera-height').value = s.camera_height || '';
    $('farm-min').value = String(s.farm_min ?? 6);
    $('max-lairs').value = String(s.max_lairs ?? 16);
    $('geography').value = s.geography ?? 50; refreshGeography();
    $('nests').value = String(s.nests ?? 'auto');
    if ($('towers')) $('towers').value = String(s.towers ?? 'auto');
    $('max-nests').value = String(s.max_nests ?? 4);
    $('ai-expansion').value = s.ai_expansion === false ? 'off' : 'on';
    if ($('cave-rules')) $('cave-rules').value = s.cave_rules === false ? 'off' : 'on';
    $('underdog').value = s.underdog || 'auto';
    if ($('base-layout')) $('base-layout').value = s.base_layout || 'auto';
    syncTeams();
    if (s.teams) $('team-sizes').value = s.teams.join(',');
    syncHudTeamPill();
    syncUnderdog();
    if ($('base-layout') && s.base_layout) $('base-layout').value = s.base_layout;
    syncBaseLayout();
    syncRealm();
    syncSymVisuals();
    syncOverrides();
  });
}

function useSettings(s) {
  applySettings(s);
  $('seed-input').value = s.seed ?? '';
  syncOverrides();
  leaveRandom();
  const poly = s.polygon || [];
  const xs = poly.map((p) => p[0]), ys = poly.map((p) => p[1]);
  const small = poly.length === 4 && Math.max(...xs) - Math.min(...xs) < 0.0085;
  if (small) {
    if (state.pick !== 'point') setSeg('pick', 'point');
    setSpot([(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2]);
  } else if (poly.length >= 3) {
    if (state.pick !== 'area') setSeg('pick', 'area');
    spot = null; points = poly.map((p) => [p[0], p[1]]); closed = true; shapeChanged();
  }
  setRoom('forge');
  toast(`Settings loaded into War Table (seed ${s.seed}); clear the seed in Objectives for a fresh map like it.`);
}

// =============================================================== 10b. LOAD CUSTOM MAP INTO FORGED MAPS STUDIO
let lmStatusFilter = 'all';
let lmKindFilter = 'all';

async function inspectLibraryMap(folder) {
  closeOverlay('load-map-modal');
  busy(true, 1);
  $('busy-stage').textContent = `Loading "${folder}" into Studio…`;
  $('busy-hint').textContent = 'Rendering top-down plan, scanning objects, and analyzing walkable terrain';
  try {
    const res = await fetch(`/api/maps/${encodeURIComponent(folder)}/inspect`, { method: 'POST' });
    if (!res.ok) {
      const msg = await errorText(res);
      toast(`Could not load "${folder}": ${msg}`, true);
      if (activeRoom === 'library') mapsStatus(`Could not inspect "${folder}": ${msg}`, true);
      return;
    }
    const result = await res.json();
    history.unshift(result);
    setResultMode('inspect');
    show(result);
    toast(`Loaded "${result.title}" into Studio — try Clash heatmap (2), Measure (M), or 3D view!`);
  } catch (err) {
    toast(`Could not load "${folder}": ${err.message || err}`, true);
  } finally {
    busy(false);
  }
}

async function loadFileIntoStudio(file) {
  if (!file) return;
  closeOverlay('load-map-modal');
  busy(true, 1);
  $('busy-stage').textContent = `Opening "${file.name}" in Studio…`;
  $('busy-hint').textContent = 'Inspecting map safely in a scratch session (not installed into BFME2)';
  try {
    const res = await fetch(`/api/studio/load-file?filename=${encodeURIComponent(file.name)}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: file,
    });
    if (!res.ok) {
      toast(`Could not open "${file.name}": ${await errorText(res)}`, true);
      return;
    }
    const result = await res.json();
    history.unshift(result);
    setResultMode('inspect');
    show(result);
    toast(`Loaded "${result.title}" into Studio — inspect freely or click Install into BFME2 if you like it.`);
  } catch (err) {
    toast(`Could not open "${file.name}": ${err.message || err}`, true);
  } finally {
    busy(false);
  }
}

function renderLoadMapGrid() {
  const grid = $('lm-grid');
  if (!grid) return;
  const q = ($('lm-search')?.value || '').trim().toLowerCase();
  const list = mapsCache.filter((m) => {
    if (lmStatusFilter === 'active' && m.active === false) return false;
    if (lmStatusFilter === 'inactive' && m.active !== false) return false;
    if (lmKindFilter === 'forged' && !m.forged) return false;
    if (lmKindFilter === 'other' && m.forged) return false;
    return !q || m.title.toLowerCase().includes(q) || m.folder.toLowerCase().includes(q);
  });
  grid.innerHTML = '';
  if (!list.length) {
    grid.innerHTML = '<p class="muted small" style="padding:1rem">No maps in your Map Library match this filter — you can still open any .zip or .map file with the button above.</p>';
    return;
  }
  list.forEach((m) => {
    const isOn = m.active !== false;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'lm-card';
    btn.dataset.folder = m.folder;
    const tags = [];
    if (m.forged) tags.push('<span class="forged-badge">Map Forge</span>');
    else tags.push('<span>Custom</span>');
    if (m.players) tags.push(`<span>${m.players}p</span>`);
    btn.innerHTML = `
      <div class="lm-thumb">
        <span class="lib-status-badge ${isOn ? 'in-game' : 'stored'}"><i class="sdot ${isOn ? 'on' : 'off'}"></i>${isOn ? 'In Game' : 'Stored'}</span>
        <img loading="lazy" src="/api/maps/${encodeURIComponent(m.folder)}/picture.png" alt="" onerror="this.style.visibility='hidden'">
      </div>
      <div class="lm-body">
        <span class="lm-title" title="${escapeHtml(m.folder)}">${escapeHtml(m.title)}</span>
        <span class="lm-meta">${tags.join('')}</span>
      </div>`;
    btn.onclick = () => inspectLibraryMap(m.folder);
    grid.appendChild(btn);
  });
}

async function openLoadMapModal() {
  openOverlay('load-map-modal');
  if ($('lm-grid') && !mapsCache.length) {
    $('lm-grid').innerHTML = '<p class="muted small" style="padding:1rem">Scanning your Map Library…</p>';
  } else {
    renderLoadMapGrid();
  }
  try {
    const res = await fetch('/api/maps');
    if (res.ok) {
      mapsCache = await res.json();
      const activeCount = mapsCache.filter((m) => m.active !== false).length;
      const badge = $('nav-lib-count');
      if (badge) { badge.textContent = String(activeCount); badge.classList.toggle('hidden', mapsCache.length === 0); }
    }
  } catch (_) {}
  renderLoadMapGrid();
  $('lm-search')?.focus();
}

$('studio-load-btn').onclick = openLoadMapModal;

// ---- New blank map: an empty canvas opened straight in the editor
const blankChoice = { size: 'medium', players: 2, relief: 'flat' };
let blankOptions = null;
function blankSummary() {
  const side = { small: 400, medium: 500, large: 600, huge: 720 }[blankChoice.size];
  const cells = blankChoice.size === 'custom'
    ? [parseInt($('blank-w').value, 10) || 0, parseInt($('blank-h').value, 10) || 0]
    : [side, side];
  const region = $('blank-region').selectedOptions[0]?.textContent || '';
  $('blank-summary').textContent = `${cells[0]} × ${cells[1]} cells · ${blankChoice.players} players · ${region}`;
}
function blankSeg(id, key, attr, parse = (v) => v) {
  $(id).querySelectorAll('.bseg-btn').forEach((b) => {
    b.onclick = () => {
      blankChoice[key] = parse(b.dataset[attr]);
      $(id).querySelectorAll('.bseg-btn').forEach((x) => x.classList.toggle('on', x === b));
      if (key === 'size') $('blank-custom').classList.toggle('hidden', blankChoice.size !== 'custom');
      blankSummary();
    };
  });
}
async function openBlankModal() {
  openOverlay('blank-modal');
  if (!blankOptions) {
    try {
      const res = await fetch('/api/studio/blank/options');
      if (res.ok) blankOptions = await res.json();
    } catch (_) {}
    const sel = $('blank-region');
    sel.innerHTML = '';
    for (const r of blankOptions?.regions || [{ id: 'rohan', name: 'Rohan' }]) {
      const o = document.createElement('option');
      o.value = r.id; o.textContent = r.name;
      sel.appendChild(o);
    }
  }
  blankSummary();
  $('blank-title').focus();
}
blankSeg('blank-size', 'size', 'size');
blankSeg('blank-players', 'players', 'n', (v) => parseInt(v, 10));
blankSeg('blank-relief', 'relief', 'relief');
['blank-w', 'blank-h', 'blank-region'].forEach((id) => $(id).addEventListener('input', blankSummary));
$('studio-blank-btn').onclick = openBlankModal;
$('empty-blank').onclick = openBlankModal;
$('blank-close').onclick = () => closeOverlay('blank-modal');
$('blank-form').onsubmit = async (e) => {
  e.preventDefault();
  const body = {
    title: $('blank-title').value.trim(), size: blankChoice.size, players: blankChoice.players,
    width: parseInt($('blank-w').value, 10) || 500, height: parseInt($('blank-h').value, 10) || 500,
    region: $('blank-region').value || 'rohan', relief: blankChoice.relief,
  };
  if (body.size === 'custom' && [body.width, body.height].some((n) => n < 200 || n > 900)) {
    toast('Width and height are 200 to 900 cells.', true);
    return;
  }
  closeOverlay('blank-modal');
  busy(true, 1);
  $('busy-stage').textContent = 'Laying out a blank map…';
  $('busy-hint').textContent = 'Level ground, the fortresses on a ring and their AI farm sites';
  try {
    const res = await fetch('/api/studio/blank', {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    if (!res.ok) { toast(`Could not make the map: ${await errorText(res)}`, true); return; }
    const result = await res.json();
    history.unshift(result);
    setResultMode('inspect');
    show(result);
    toast(`"${result.title}" is ready: the editor is open. Install into BFME2 when you like it.`);
    setTimeout(() => { try { window.StudioEditor?.enter(); } catch (_) {} }, 150);
  } catch (err) {
    toast(`Could not make the map: ${err.message || err}`, true);
  } finally {
    busy(false);
  }
};
$('empty-load-lib').onclick = openLoadMapModal;
$('empty-go-forge').onclick = () => setRoom('forge');
$('load-map-close').onclick = () => closeOverlay('load-map-modal');
$('lm-search').oninput = renderLoadMapGrid;
document.querySelectorAll('#lm-status-filter .fpill').forEach((b) => {
  b.onclick = () => {
    lmStatusFilter = b.dataset.lmstatus;
    document.querySelectorAll('#lm-status-filter .fpill').forEach((x) => x.classList.toggle('on', x === b));
    renderLoadMapGrid();
  };
});
document.querySelectorAll('#lm-kind-filter .fpill').forEach((b) => {
  b.onclick = () => {
    lmKindFilter = b.dataset.lmkind;
    document.querySelectorAll('#lm-kind-filter .fpill').forEach((x) => x.classList.toggle('on', x === b));
    renderLoadMapGrid();
  };
});
$('lm-file-input').onchange = (e) => {
  const f = e.target.files && e.target.files[0];
  e.target.value = '';
  if (f) loadFileIntoStudio(f);
};
$('empty-load-file').onchange = (e) => {
  const f = e.target.files && e.target.files[0];
  e.target.value = '';
  if (f) loadFileIntoStudio(f);
};
const lmModal = $('load-map-modal');
lmModal.addEventListener('dragover', (e) => { e.preventDefault(); lmModal.classList.add('drag-over'); });
lmModal.addEventListener('dragleave', (e) => { if (!lmModal.contains(e.relatedTarget)) lmModal.classList.remove('drag-over'); });
lmModal.addEventListener('drop', (e) => {
  e.preventDefault();
  lmModal.classList.remove('drag-over');
  const f = [...(e.dataTransfer?.files || [])].find((x) => /\.(zip|map)$/i.test(x.name));
  if (!f) { toast('Drop a .zip map archive or a .map file.', true); return; }
  loadFileIntoStudio(f);
});

// =============================================================== 11. SETTINGS, UI SCALE, SETUP, UPDATES, TIPS, INIT
const UI_SCALE_STEPS = ['90', '100', '115', '130', '150', '175', '200'];
let savedUiScale = 'auto';

function uiScaleFactor() {
  const px = parseFloat(getComputedStyle(document.documentElement).fontSize) || 14;
  return Math.max(1, px / 14);
}
window.uiScaleFactor = uiScaleFactor;

function updateUiScaleReadout() {
  const info = $('set-ui-scale-info');
  if (!info) return;
  const px = Math.round((parseFloat(getComputedStyle(document.documentElement).fontSize) || 14) * 10) / 10;
  const pct = Math.round((px / 14) * 100);
  const mode = document.documentElement.dataset.uiScale || 'auto';
  info.textContent = `Window: ${window.innerWidth}×${window.innerHeight} (DPR ${(window.devicePixelRatio || 1).toFixed(2).replace(/\.00$/, '')}×) · Active text scale: ${px}px (${pct}%${mode === 'auto' ? ', Auto' : ''}). Shortcut: Ctrl + / Ctrl − / Ctrl 0.`;
}

function applyUiScale(val, remember = false) {
  const clean = UI_SCALE_STEPS.includes(String(val)) ? String(val) : 'auto';
  if (clean === 'auto') delete document.documentElement.dataset.uiScale;
  else document.documentElement.dataset.uiScale = clean;
  if ($('set-ui-scale')) $('set-ui-scale').value = clean;
  if (remember) {
    savedUiScale = clean;
    try { localStorage.setItem('bfme2_ui_scale', clean); } catch (_) {}
  }
  updateUiScaleReadout();
  requestAnimationFrame(() => {
    drawPlanOverlay();
    if (window.StudioEditor?.isEditing()) window.StudioEditor.renderCanvas();
  });
}

async function stepUiScale(dir) {
  let next = 'auto';
  if (dir !== 0) {
    const curMode = document.documentElement.dataset.uiScale || 'auto';
    let idx = UI_SCALE_STEPS.indexOf(curMode);
    if (idx < 0) {
      const curPct = Math.round(uiScaleFactor() * 100);
      idx = UI_SCALE_STEPS.reduce((best, s, i) => (Math.abs(parseInt(s, 10) - curPct) < Math.abs(parseInt(UI_SCALE_STEPS[best], 10) - curPct) ? i : best), 1);
    }
    idx = Math.max(0, Math.min(UI_SCALE_STEPS.length - 1, idx + (dir > 0 ? 1 : -1)));
    next = UI_SCALE_STEPS[idx];
  }
  applyUiScale(next, true);
  toast(next === 'auto' ? 'Interface scale: Auto (fits screen)' : `Interface scale: ${next}%`);
  try {
    await fetch('/api/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ui_scale: next }) });
  } catch (_) {}
}

window.addEventListener('resize', () => {
  if (!$('settings').classList.contains('hidden')) updateUiScaleReadout();
});

$('set-ui-scale')?.addEventListener('change', (e) => {
  applyUiScale(e.target.value, false);
});

$('settings-btn').onclick = async () => {
  const s = await (await fetch('/api/settings')).json();
  const st = await (await fetch('/api/status')).json();
  $('set-game').value = s.game_dir_override || '';
  $('set-game').placeholder = st.game_dir || 'Detected automatically';
  $('set-maps').value = s.user_maps_override || '';
  $('set-maps').placeholder = st.user_maps_dir || 'Detected automatically';
  $('set-maps-help').textContent = `Currently installing to: ${st.user_maps_dir}`;
  $('set-camera').value = s.camera_height || '';
  $('set-auto-update').checked = s.auto_install === true;
  if ($('set-studio-editor')) $('set-studio-editor').checked = s.studio_editor_enabled !== false;
  applyUiScale(s.ui_scale || 'auto', true);
  openOverlay('settings');
  updateUiScaleReadout();
};
$('settings-close').onclick = () => {
  applyUiScale(savedUiScale, false);
  closeOverlay('settings');
};
$('guide-btn').onclick = () => { if (!$('guide-frame').src) $('guide-frame').src = '/guide'; openOverlay('guide'); };
$('guide-close').onclick = () => closeOverlay('guide');
$('settings-save').onclick = async () => {
  const body = {
    game_dir_override: $('set-game').value.trim() || null,
    user_maps_override: $('set-maps').value.trim() || null,
    camera_height: parseFloat($('set-camera').value) || null,
    auto_install: $('set-auto-update').checked,
    studio_editor_enabled: $('set-studio-editor') ? $('set-studio-editor').checked : true,
    ui_scale: $('set-ui-scale') ? $('set-ui-scale').value : 'auto',
  };
  const res = await fetch('/api/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  $('settings-status').textContent = res.ok ? 'Saved.' : 'Could not save: ' + await res.text();
  if (res.ok) {
    applyUiScale(body.ui_scale, true);
    $('camera-height').value = body.camera_height || '';
    window.StudioEditor?.setEnabled(body.studio_editor_enabled);
    syncOverrides();
    refreshStatus();
  }
};

$('setup-btn').onclick = async () => {
  const path = $('setup-path').value.trim();
  if (!path) { $('setup-status').textContent = 'Enter the BFME2 install folder first.'; return; }
  $('setup-status').textContent = 'Reading the game data - this can take a minute the first time…';
  const response = await fetch('/api/setup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ game_dir: path }) });
  $('setup-status').textContent = await response.text();
  if (response.ok) setTimeout(() => location.reload(), 1200);
};

function shortMapsPath(dir) {
  if (!dir) return 'Maps';
  const parts = String(dir).replace(/\\/g, '/').split('/').filter(Boolean);
  return parts.length <= 2 ? parts.join('\\') : '…\\' + parts.slice(-2).join('\\');
}
async function refreshStatus() {
  const status = await (await fetch('/api/status')).json();
  const pill = $('status-pill');
  const txt = $('status-pill-text');
  if (status.ready) {
    txt.textContent = `Installs to ${shortMapsPath(status.user_maps_dir)}`;
    pill.title = `Game: ${status.game_dir}\nMaps: ${status.user_maps_dir}`;
    pill.className = 'pill ok';
  } else {
    txt.textContent = status.game_dir_error || 'Game not found';
    pill.title = status.game_dir_error || '';
    pill.className = 'pill bad';
  }
  $('setup-pane').classList.toggle('hidden', !!status.ready);
  if (status.game_dir) $('setup-path').value = status.game_dir;
  window.StudioEditor?.setEnabled(status.studio_editor_enabled !== false);
  if (status.ui_scale) applyUiScale(status.ui_scale, true);
  return status;
}

let changelogPending = false;

function renderChangelogMarkdown(md) {
  const raw = String(md || '').trim();
  if (!raw) {
    return '<p>Map Forge has been updated! See the GitHub release page below for full notes.</p>';
  }
  const lines = raw.replace(/\r\n/g, '\n').split('\n');
  const out = [];
  let inList = false;
  const fmtInline = (s) => escapeHtml(s)
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    .replace(/\*([^*]+)\*/g, '<em>$1</em>');
  const closeList = () => { if (inList) { out.push('</ul>'); inList = false; } };

  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) { closeList(); continue; }
    if (/^SHA-?256\b/i.test(trimmed)) continue;
    const h = trimmed.match(/^(#{1,4})\s+(.*)$/);
    if (h) {
      closeList();
      const tag = h[1].length <= 2 ? 'h3' : 'h4';
      out.push(`<${tag}>${fmtInline(h[2])}</${tag}>`);
      continue;
    }
    const li = trimmed.match(/^[-*•]\s+(.*)$/);
    if (li) {
      if (!inList) { out.push('<ul>'); inList = true; }
      out.push(`<li>${fmtInline(li[1])}</li>`);
      continue;
    }
    closeList();
    out.push(`<p>${fmtInline(trimmed)}</p>`);
  }
  closeList();
  return out.join('\n') || '<p>Updated successfully.</p>';
}

function openChangelogModal(info) {
  if (!info) return;
  changelogPending = !!info.pending;
  const ver = String(info.version || info.current || '').replace(/^v/, '');
  if ($('cl-title')) $('cl-title').textContent = info.title || `What's New in Map Forge v${ver}`;
  if ($('cl-badge')) {
    $('cl-badge').textContent = info.pending ? `Installed v${ver}` : `v${ver}`;
    $('cl-badge').classList.remove('hidden');
  }
  if ($('cl-body')) $('cl-body').innerHTML = renderChangelogMarkdown(info.body);
  if ($('cl-link')) {
    $('cl-link').href = info.notes_url || 'https://github.com/tylerb96/bfme2-map-forge/releases';
  }
  openOverlay('changelog-modal');
}

async function checkPendingChangelog() {
  try {
    const res = await fetch('/api/changelog');
    if (!res.ok) return;
    const data = await res.json();
    if (data && data.pending) openChangelogModal(data);
  } catch (_) {}
}

$('cl-close')?.addEventListener('click', () => closeOverlay('changelog-modal'));
$('cl-credits')?.addEventListener('click', (e) => {     // the guide's Credits and licences section
  e.preventDefault();
  closeOverlay('changelog-modal');
  $('guide-frame').src = '/guide#credits-and-licences';
  openOverlay('guide');
});
$('cl-ok')?.addEventListener('click', () => closeOverlay('changelog-modal'));
$('app-version')?.addEventListener('click', async () => {
  try {
    const res = await fetch('/api/changelog?show_current=1');
    if (res.ok) openChangelogModal(await res.json());
  } catch (_) {}
});
$('app-version')?.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); $('app-version').click(); }
});

const UPDATE_COUNTDOWN = 10;
let updateTimer = null;
async function checkForUpdate() {
  let u;
  try { const res = await fetch('/api/update'); if (!res.ok) return; u = await res.json(); } catch (_) { return; }
  if (!u || !u.available) return;
  $('update-notes').href = u.notes_url || u.releases_url;
  $('update-text').textContent = `Version ${u.version} is available (you have ${u.current}).`;
  if (u.can_install) {
    $('update-now').classList.remove('hidden');
    $('update-now').onclick = installUpdate;
  } else {
    $('update-notes').textContent = "What's new - download";
  }
  $('update-dismiss').onclick = () => { cancelUpdateCountdown(); $('update-bar').classList.add('hidden'); };
  $('update-cancel').onclick = () => { cancelUpdateCountdown(); $('update-text').textContent = `Version ${u.version} is available. Automatic update cancelled for now.`; };
  $('update-bar').classList.remove('hidden');
  if (u.can_install && u.auto_install) startUpdateCountdown(u.version);
}
function startUpdateCountdown(version) {
  let left = UPDATE_COUNTDOWN;
  const tick = () => {
    $('update-text').textContent = `Version ${version} is available - updating in ${left} s; Map Forge will restart.`;
    if (left <= 0) {
      if (!$('busy').classList.contains('hidden')) { updateTimer = setTimeout(tick, 2000); return; }
      cancelUpdateCountdown(); installUpdate(); return;
    }
    left -= 1; updateTimer = setTimeout(tick, 1000);
  };
  $('update-cancel').classList.remove('hidden'); tick();
}
function cancelUpdateCountdown() { clearTimeout(updateTimer); updateTimer = null; $('update-cancel').classList.add('hidden'); }
async function installUpdate() {
  cancelUpdateCountdown();
  const bar = $('update-bar');
  $('update-now').disabled = true; bar.classList.remove('err');
  $('update-text').textContent = 'Downloading & installing update… Map Forge will restart and show the changelog.';
  try {
    const res = await fetch('/api/update/install', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    const text = await errorText(res);
    $('update-text').textContent = res.ok ? text : 'Update failed: ' + text;
    bar.classList.toggle('err', !res.ok);
    if (!res.ok) $('update-now').disabled = false;
  } catch (_) {
    $('update-text').textContent = 'Update failed: could not reach the app.';
    bar.classList.add('err'); $('update-now').disabled = false;
  }
}

(function helpTips() {
  let pop = $('tip-pop');
  if (!pop) {
    pop = document.createElement('div');
    pop.id = 'tip-pop'; pop.className = 'tip-pop hidden'; pop.setAttribute('role', 'tooltip');
    document.body.appendChild(pop);
  }
  let owner = null;
  function hide() { pop.classList.add('hidden'); if (owner) owner.classList.remove('on'); owner = null; }
  function place() {
    if (!owner) return;
    const r = owner.getBoundingClientRect();
    const w = pop.offsetWidth;
    const left = Math.max(8, Math.min(window.innerWidth - w - 8, r.left + r.width / 2 - w / 2));
    let top = r.bottom + 8;
    if (top + pop.offsetHeight > window.innerHeight - 8) top = r.top - pop.offsetHeight - 8;
    pop.style.left = `${left + window.scrollX}px`;
    pop.style.top = `${top + window.scrollY}px`;
  }
  function showTip(btn) {
    if (owner === btn) { hide(); return; }
    hide(); owner = btn; btn.classList.add('on');
    pop.textContent = btn.dataset.tip;
    pop.classList.remove('hidden'); place();
  }
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('.tip');
    if (btn) { e.preventDefault(); e.stopPropagation(); showTip(btn); return; }
    if (!e.target.closest('#tip-pop')) hide();
  }, true);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && owner) { hide(); e.stopImmediatePropagation(); e.preventDefault(); }
  }, true);
  window.addEventListener('resize', hide);
  document.addEventListener('scroll', place, true);
}());

async function init() {
  try {
    const cachedScale = localStorage.getItem('bfme2_ui_scale');
    if (cachedScale) applyUiScale(cachedScale, true);
  } catch (_) {}
  buildSegs();
  syncTeams();
  syncSymVisuals();
  syncHudPlayers();
  shapeChanged();
  syncOverrides();
  updateForgeLabel();
  updateRoomNav();
  const status = await refreshStatus();
  if (status.camera_height) { $('camera-height').value = status.camera_height; syncOverrides(); }

  const [types, regionList, optRules] = await Promise.all([
    fetch('/api/types').then((r) => r.json()),
    fetch('/api/regions').then((r) => r.json()),
    fetch('/api/option-rules').then((r) => (r.ok ? r.json() : null)).catch(() => null),
  ]);
  if (optRules) OPTION_RULES = { ...OPTION_RULES, ...optRules };
  buildCounters('lair-inputs', types.lairs);
  buildCounters('site-inputs', types.sites);
  syncClashHints();
  syncMapSizeNote();
  regions = regionList;
  $('region-chips').innerHTML = regions.map((r) =>
    `<button type="button" class="chip" data-id="${r.id}" title="${(r.lore || '').replace(/"/g, '&quot;')}"><i class="dot" style="background:${r.color}"></i>${r.name}</button>`).join('');
  $('region-chips').querySelectorAll('.chip').forEach((c) => {
    c.onclick = () => pickRegion(c.dataset.id);
    c.onmouseenter = () => { hoveredRegionId = c.dataset.id; redraw(); };
    c.onmouseleave = () => { hoveredRegionId = null; redraw(); };
  });

  mapImage.onload = () => {
    canvas.height = Math.round(canvas.width * mapImage.naturalHeight / mapImage.naturalWidth);
    $('canvas-wrap').classList.remove('loading');
    redraw();
  };
  mapImage.onerror = () => { $('canvas-wrap').classList.remove('loading'); };
  mapImage.src = '/api/schematic.png?' + Date.now();

  // Initialize Interactive Studio Map Editor module (feature-gated via Settings)
  if (window.StudioEditor) {
    window.StudioEditor.init({
      getCurrent: () => current,
      planImgBox,
      planUv,
      redrawPlanOverlay: drawPlanOverlay,
      toast,
      ensurePlanView: () => {
        if (measureMode) toggleMeasure(false);
        if (!$('view-preview').classList.contains('active')) {
          activateViewerTab('preview', { fromEditor: true });
        }
      },
      ensure3dView: async () => {
        if (measureMode) toggleMeasure(false);
        if (!$('view-3d').classList.contains('active')) {
          activateViewerTab('3d', { fromEditor: true });
        }
        return open3d();
      },
      get3dHandle: () => (view3d && view3d.id === current?.project_id ? view3d.handle : null),
      is3dViewActive: () => $('view-3d').classList.contains('active'),
      onEdited: (data) => {
        if (!current) return;
        if (data.summary) current.summary = data.summary;
        if (data.stats) current.stats = data.stats;
        if (data.markers) current.markers = data.markers;
        current._editRev = `${data.rev}_${Date.now()}`;
        const bust = `?v=${current._editRev}`;
        const src = overlayShown ? `/api/projects/${current.project_id}/overlay/${overlayShown}.png` : current.preview_url;
        $('view-preview').src = src + bust;
        $('view-minimap').src = current.minimap_url + bust;
        if (current.source === 'library') {
          $('save-btn')?.classList.remove('hidden');
          $('save-later-btn')?.classList.remove('hidden');
        }
        if (view3d && view3d.id === current.project_id) {
          if (view3d.handle && $('view-3d').classList.contains('active')) {
            const id = current.project_id;
            view3d.stale = false;
            if (view3d.handle.isLive?.()) view3d.handle.liveOpen(id);   // the engine reads the edited map meanwhile
            view3d.handle.reload(`/api/projects/${id}/scene3d${bust}`, `/api/projects/${id}/scene3d.bin${bust}`)
              .then(() => {
                if (view3d?.handle && view3d.id === id) {
                  $('view3d-base').innerHTML = '<option value="">Go to base...</option>'
                    + (view3d.handle.scene.starts || []).map((b) => `<option value="${b.n}">Base ${b.n}</option>`).join('');
                  window.StudioEditor?.on3dReloaded?.(bust);
                }
              }).catch(() => { view3d.stale = true; });
          } else {
            view3d.stale = true;
          }
        }
        renderIntel(current);
        window._refreshHeroTags?.(current);
        window._refreshDossierDetails?.(current);
        renderHistory();
      },
      refreshTactics: () => { if (current) loadTactics(current); },
      onCloned: (newProj) => {
        history.unshift(newProj);
        window.StudioEditor.exit();
        show(newProj);
        toast(`Cloned variant "${newProj.title}" into Studio.`);
      },
    });
  }

  // Preload Map Library count quietly for the top bar badge
  loadMaps(null, true);
  checkPendingChangelog();
  checkForUpdate();
}

init();
