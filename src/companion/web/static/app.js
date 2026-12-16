// Map Forge GUI. Points are normalised [0,1] map-space, y south->north (canvas y flipped).
const $ = (id) => document.getElementById(id);
const canvas = $('map-canvas');
const ctx = canvas.getContext('2d');
const mapImage = new Image();

let points = [];
let closed = false;
let spot = null;             // single-point mode: the chosen [x, y]
let regions = [];
let hoverFirst = false;
let current = null;          // the result being shown
const history = [];          // results generated this session
// Random mode: the spot stays hidden until the result - each map of a
// Forge draws its own, so ten maps come from ten places.
let randomMode = false;
let stopRequested = false;   // "Stop after this map" during a run of variations
const state = {};            // segmented-control values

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

// ---------------------------------------------------------------- drawing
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

// A random spot, drawn by the server (blend.random_spot): mostly a region,
// each with the same chance, big or small; sometimes the borderland between
// two; now and then anywhere, and the wilds as often as any one region. randomPoint is the offline
// fallback: a region, equal chance, anywhere within most of its reach.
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
  } catch (e) { /* fall back below */ }
  return randomPoint();
}
// "Random spot" doesn't reveal where: the map says Random, and Forge draws
// the spot (a new one for every map) - the result shows where it came from.
function randomSpot() {
  if (!regions.length) return;
  points = []; closed = false; spot = null;
  randomMode = true;
  markRegionChip(null);
  shapeChanged();
}
function leaveRandom() { randomMode = false; }

function toCanvas([x, y]) { return [x * canvas.width, (1 - y) * canvas.height]; }

function redraw() { drawMap(); drawRandomBadge(); }
function drawMap() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  if (mapImage.complete && mapImage.naturalWidth) ctx.drawImage(mapImage, 0, 0, canvas.width, canvas.height);
  if (spot) {
    const [px, py] = toCanvas(spot);
    ctx.save();
    ctx.shadowColor = 'rgba(0,0,0,.6)';
    ctx.shadowBlur = 8;
    ctx.fillStyle = '#f0c75a';
    ctx.strokeStyle = '#2a2010';
    ctx.lineWidth = 2;
    ctx.beginPath();                                   // a map pin
    ctx.moveTo(px, py);
    ctx.bezierCurveTo(px - 14, py - 18, px - 10, py - 34, px, py - 34);
    ctx.bezierCurveTo(px + 10, py - 34, px + 14, py - 18, px, py);
    ctx.fill();
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(px, py - 24, 4.5, 0, 2 * Math.PI);
    ctx.fillStyle = '#2a2010';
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
  ctx.shadowColor = 'rgba(0,0,0,.6)';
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
    ctx.strokeStyle = '#2a2010';
    ctx.lineWidth = 1.5;
    ctx.stroke();
  });
  ctx.restore();
}

function canvasPoint(event) {
  const rect = canvas.getBoundingClientRect();
  return [(event.clientX - rect.left) / rect.width, 1 - (event.clientY - rect.top) / rect.height];
}

function nearFirst([x, y]) {
  if (points.length < 3) return false;
  const [fx, fy] = points[0];
  return Math.hypot((x - fx) * canvas.width, (y - fy) * canvas.height) < 16;
}

canvas.addEventListener('click', (event) => {
  leaveRandom();
  if (state.pick === 'point') { markRegionChip(null); setSpot(canvasPoint(event)); return; }
  if (closed) return;
  const p = canvasPoint(event);
  if (nearFirst(p)) { closeShape(); return; }
  points.push(p);
  shapeChanged();
});
canvas.addEventListener('mousemove', (event) => {
  const h = !closed && nearFirst(canvasPoint(event));
  if (h !== hoverFirst) { hoverFirst = h; redraw(); }
});

function closeShape() {
  if (points.length < 3) return;
  closed = true;
  shapeChanged();
}
function clearShape() { points = []; closed = false; spot = null; leaveRandom(); markRegionChip(null); shapeChanged(); }
function undoPoint() {
  if (spot) { clearShape(); return; }
  if (closed) closed = false; else points.pop();
  shapeChanged();
}

$('clear-polygon').onclick = clearShape;
$('random-spot').onclick = randomSpot;
$('undo-point').onclick = undoPoint;
$('close-shape').onclick = closeShape;

document.addEventListener('keydown', (e) => {
  const typing = ['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName);
  if (typing) return;
  // Over the forge, the map manager and Your maps take the keys: Esc closes the top one, nothing else acts.
  if (!$('manage').classList.contains('hidden')) {
    if (e.key === 'Escape') $('manage').classList.add('hidden');
    return;
  }
  if (!$('maps').classList.contains('hidden')) {
    if (e.key === 'Escape') $('maps').classList.add('hidden');
    return;
  }
  if (e.key === 'Enter' && !closed && points.length >= 3) closeShape();
  else if (e.key === 'Backspace') { e.preventDefault(); undoPoint(); }
  else if (e.key === 'r' || e.key === 'R') randomSpot();
  else if (e.key === 'Escape') {
    if (!$('settings').classList.contains('hidden')) $('settings').classList.add('hidden'); else clearShape();
  }
});

let coverageTimer = null;
const isReady = () => randomMode || (closed && points.length >= 3);
function drawRandomBadge() {
  if (!randomMode) return;
  ctx.save();
  ctx.fillStyle = 'rgba(12, 10, 8, .55)';
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.font = '600 56px Georgia, serif';
  ctx.textAlign = 'center';
  ctx.fillStyle = '#f0c75a';
  ctx.fillText('Random', canvas.width / 2, canvas.height / 2);
  ctx.font = '22px Georgia, serif';
  ctx.fillStyle = '#e8dcc0';
  ctx.fillText('a spot is drawn when you forge - a new one for every map', canvas.width / 2, canvas.height / 2 + 40);
  ctx.restore();
}
function shapeChanged() {
  redraw();
  const ready = isReady();
  $('create-btn').disabled = !ready;
  const pointMode = state.pick === 'point';
  $('close-shape').classList.toggle('hidden', pointMode);
  $('close-shape').disabled = closed || points.length < 3;
  $('undo-point').disabled = !points.length;
  $('canvas-hint').textContent = randomMode ? 'Random spot - drawn when you forge. Click the map or a region to choose instead.'
    : spot ? 'Map will be drawn from this spot - click elsewhere to move it'
    : pointMode ? 'Click anywhere to choose the spot the map is drawn from'
      : closed ? `Shape closed - ${points.length} points`
        : points.length ? `${points.length} point${points.length > 1 ? 's' : ''} - click the first point or press Enter to close`
          : 'Click to place points · click the first point or press Enter to close';
  $('ready-note').textContent = randomMode ? 'Ready: each map comes from a random spot.' : ready ? 'Ready when you are.'
    : pointMode ? 'Click a spot on the map, or pick a region, to begin.' : 'Draw a shape or pick a region to begin.';
  clearTimeout(coverageTimer);
  if (ready && !randomMode) coverageTimer = setTimeout(updateCoverage, 120); else $('coverage').classList.add('hidden');
}

// Underground maps ignore the surface settings: grey them out. The Caverns
// row shows when the map is set underground, or could go underground (Auto
// over Moria or Erebor).
let lastMix = [];
function syncRealm() {
  const realm = state.realm;
  const below = realm === 'underground';
  const delvable = lastMix.some((r) => (r.id === 'moria' || r.id === 'erebor') && r.share > 0.02);
  $('cave-row').classList.toggle('hidden', !(below || (realm === 'auto' && delvable)));
  $('cave-help').textContent = below ? 'The heart of the delving.' : 'Used if Auto takes this map underground.';
  document.querySelectorAll('.surface-only').forEach((f) => {
    f.classList.toggle('inactive', below);
    f.querySelectorAll('button:not(.tip), input').forEach((el) => { el.disabled = below; });
  });
  document.querySelectorAll('.underground-note').forEach((n) => n.classList.toggle('hidden', !below));
}

async function updateCoverage() {
  try {
    const res = await fetch('/api/coverage', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ polygon: points }) });
    const mix = await res.json();
    lastMix = mix;
    syncRealm();
    if (!mix.length) {
      $('coverage-bar').innerHTML = '';
      $('coverage-legend').innerHTML = '<span>Outside the known regions: the wilds (neutral country).</span>';
    } else renderMix(mix, 'coverage-bar', 'coverage-legend');
    $('coverage').querySelector('.label').textContent = spot ? 'This spot is' : 'This shape covers';
    showWhatsHere();
    $('coverage').classList.remove('hidden');
  } catch (_) { /* coverage is a nicety */ }
}

// What lies around the spot (or the middle of a drawn shape): why Auto leans the way it does.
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

// --------------------------------------------------------------- regions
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

// --------------------------------------------------------------- controls
function buildSegs() {
  document.querySelectorAll('.seg').forEach((seg) => {
    const name = seg.dataset.name;
    const opts = seg.dataset.options.split(',').map((o) => o.split(':'));
    seg.innerHTML = '';
    opts.forEach(([value, label]) => {
      const b = document.createElement('button');
      b.type = 'button';
      b.textContent = label;
      b.dataset.value = value;
      b.onclick = () => setSeg(name, value);
      seg.appendChild(b);
    });
    setSeg(name, opts[0][0]);
  });
}
function setSeg(name, value) {
  state[name] = value;
  document.querySelectorAll(`.seg[data-name="${name}"] button`).forEach((b) => b.classList.toggle('on', b.dataset.value === value));
  if (name === 'layout') { $('team-row').classList.toggle('hidden', value !== 'team'); syncTeams(); }
  if (name === 'landform') $('landform-help').textContent = LANDFORM_HELP[value] || LANDFORM_HELP.auto;
  if (name === 'realm') syncRealm();
  if (name === 'pick' && typeof shapeChanged === 'function' && canvas) {
    if (value === 'point' && points.length && !spot) clearShape();
    else if (value === 'area' && spot) clearShape();
    else shapeChanged();
  }
}

function bindRange(id, outId, fmt) {
  const input = $(id), out = $(outId);
  const update = () => { out.textContent = fmt(parseInt(input.value, 10)); };
  input.addEventListener('input', update);
  update();
  return update;
}
const refreshPlayers = bindRange('player-count', 'players-out', (v) => v);
const SYM = ['terrain', 'bases', 'lairs', 'sites'];
const refreshSym = SYM.map((k) => bindRange(`sym-${k}`, `sym-${k}-out`, (v) => v));
function setSymmetry(v) {
  SYM.forEach((k, i) => { $(`sym-${k}`).value = v; refreshSym[i](); });
}
document.querySelectorAll('#sym-presets .chip').forEach((c) => {
  c.onclick = () => {
    setSymmetry(parseInt(c.dataset.sym, 10));
    // Mirror match means exact copies; the others leave the look to Auto.
    setSeg('look', c.dataset.sym === '90' ? 'mirrored' : 'auto');
  };
});
const refreshForest = bindRange('forest', 'forest-out', (v) => (v < 0 ? 'Auto' : `${v}%`));
const refreshGeography = bindRange('geography', 'geography-out', (v) => v);
const refreshSettlements = bindRange('settlements', 'settlements-out', (v) => `${v}%`);
const refreshRuins = bindRange('ruins', 'ruins-out', (v) => `${v}%`);
$('player-count').addEventListener('input', syncTeams);

function teamOptions(n) {
  const out = [];
  if (n % 2 === 0) out.push(`${n / 2},${n / 2}`);
  if (n % 3 === 0 && n >= 6) out.push(Array(3).fill(n / 3).join(','));
  if (n % 4 === 0 && n >= 8) out.push('2,2,2,2');
  // A few people against more computer players - the common uneven games (2v4, 2v5, 3v5).
  if (n === 6 || n === 7) out.push(`${n - 2},2`);
  if (n === 8) out.push('5,3');
  if (n === 7 || n === 8) out.push(`3,${n - 5},2`);   // 2v2v3, 2v3v3
  if (n >= 3) out.push(`${n - 1},1`);
  if (n >= 5 && n % 2 === 1) out.push(`${Math.ceil(n / 2)},${Math.floor(n / 2)}`);
  return [...new Set(out)];
}
function syncTeams() {
  const n = parseInt($('player-count').value, 10);
  const opts = teamOptions(n);
  const sum = $('team-sizes').value.split(',').map((s) => parseInt(s, 10) || 0).reduce((a, b) => a + b, 0);
  if (sum !== n && opts.length) $('team-sizes').value = opts[0];
  $('team-presets').innerHTML = opts.map((o) => `<button type="button" class="chip" data-teams="${o}">${o.split(',').join(' v ')}</button>`).join('');
  $('team-presets').querySelectorAll('.chip').forEach((c) => { c.onclick = () => { $('team-sizes').value = c.dataset.teams; syncUnderdog(); }; });
  syncUnderdog();
}
// "Help for the smaller side" means something only when the teams are uneven.
$('team-sizes').addEventListener('input', () => syncUnderdog());
function syncUnderdog() {
  const teamRow = $('team-row');
  const sizes = $('team-sizes').value.split(',').map((s) => parseInt(s, 10)).filter((n) => n > 0);
  const uneven = teamRow && !teamRow.classList.contains('hidden') && sizes.length > 1 && new Set(sizes).size > 1;
  $('underdog-row').classList.toggle('hidden', !uneven);
  syncBaseLayout();
}
// Base layout: the free-for-all patterns for a free-for-all, the team patterns for a team game.
function syncBaseLayout() {
  const teamRow = $('team-row');
  const team = teamRow && !teamRow.classList.contains('hidden');
  const sel = $('base-layout');
  if (!sel) return;
  $('base-layout-ffa').hidden = team; $('base-layout-ffa').disabled = team;
  $('base-layout-team').hidden = !team; $('base-layout-team').disabled = !team;
  const opt = sel.selectedOptions[0];
  if (opt && opt.parentElement && opt.parentElement.disabled) sel.value = 'auto';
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
  types.forEach((t) => {
    const row = document.createElement('label');
    row.className = 'counter';
    const pretty = t.replace(/([a-z])([A-Z])/g, '$1 $2').replace('Lair', ' lair').replace('  ', ' ');
    row.innerHTML = `<span title="${t}">${pretty}</span>`;
    const input = document.createElement('input');
    input.type = 'number'; input.min = '0'; input.max = '15'; input.placeholder = '–';
    input.dataset.type = t;
    row.appendChild(input);
    container.appendChild(row);
  });
}
function collectCounts(containerId) {
  const out = {};
  document.querySelectorAll(`#${containerId} input`).forEach((i) => { if (i.value !== '') out[i.dataset.type] = parseInt(i.value, 10); });
  return out;
}

$('dice-btn').onclick = () => { $('seed-input').value = Math.floor(Math.random() * 2 ** 31); };

// --------------------------------------------------------------- presets
const PRESETS = {
  duel: { players: 2, layout: 'ffa', map_size: 'small' },
  ffa4: { players: 4, layout: 'ffa', map_size: 'auto' },
  teams: { players: 4, layout: 'team', teams: '2,2' },
  lake: { water: 'lakes', landform: 'basin', realm: 'surface' },
  highlands: { landform: 'ridges', relief: 'hilly', realm: 'surface' },
  delve: { realm: 'underground', cave: 'auto', region: 'moria' },
};
function resetAll() {
  ['layout', 'map_size', 'landform', 'landmass', 'rock', 'relief', 'water', 'realm', 'cave', 'atmosphere', 'roads'].forEach((n) => {
    const first = document.querySelector(`.seg[data-name="${n}"] button`);
    if (first) setSeg(n, first.dataset.value);
  });
  $('player-count').value = 4; refreshPlayers();
  $('forest').value = -1; refreshForest();
  $('settlements').value = 100; refreshSettlements();
  $('ruins').value = 100; refreshRuins();
  setSymmetry(60);
  $('geography').value = 50; refreshGeography();
  setSeg('look', 'auto');
  $('farm-min').value = '6';
  $('max-lairs').value = '16';
  $('nests').value = 'auto';
  $('towers').value = 'auto';
  $('max-nests').value = '4';
  $('ai-expansion').value = 'on';
  $('cave-rules').value = 'on';
  $('underdog').value = 'auto';
  $('base-layout').value = 'auto';
  $('seed-input').value = '';
  document.querySelectorAll('.counter input').forEach((i) => { i.value = ''; });
  syncTeams();
}
// Random: every setting drawn at random - players and teams, the four
// symmetry dials, every choice on the Land, World and Players tabs, forests,
// settlements, ruins, farm sites - and a secret random spot. The seed and the
// exact lair/site counts stay blank, so each Forge is new.
function randomizeAll() {
  const pick = (xs) => xs[Math.floor(Math.random() * xs.length)];
  const roll = (lo, hi) => lo + Math.floor(Math.random() * (hi - lo + 1));
  resetAll();
  $('player-count').value = roll(2, 8); refreshPlayers();
  const n = parseInt($('player-count').value, 10);
  const teamsOk = teamOptions(n);
  if (teamsOk.length && Math.random() < .4) { setSeg('layout', 'team'); syncTeams(); $('team-sizes').value = pick(teamsOk); syncUnderdog(); }
  else setSeg('layout', 'ffa');
  SYM.forEach((k, i) => { $(`sym-${k}`).value = roll(0, 100); refreshSym[i](); });
  $('geography').value = Math.random() < .75 ? roll(30, 90) : roll(0, 100); refreshGeography();
  ['map_size', 'landform', 'landmass', 'rock', 'relief', 'water', 'atmosphere', 'roads', 'look'].forEach((name) => {
    const opts = [...document.querySelectorAll(`.seg[data-name="${name}"] button`)].map((b) => b.dataset.value);
    if (opts.length) setSeg(name, pick(opts));
  });
  // Underground now and then (it greys out the surface choices).
  setSeg('realm', Math.random() < .15 ? 'underground' : 'surface');
  const caves = [...document.querySelectorAll('.seg[data-name="cave"] button')].map((b) => b.dataset.value);
  if (caves.length) setSeg('cave', pick(caves));
  $('forest').value = Math.random() < .3 ? -1 : roll(0, 100); refreshForest();
  $('settlements').value = roll(0, 300); refreshSettlements();
  $('ruins').value = roll(0, 300); refreshRuins();
  $('farm-min').value = pick(['random', '2', '3', '4', '5', '6', '6', '7', '8', '9', '10']);
  randomSpot();
}
document.querySelectorAll('#preset-chips .chip').forEach((chip) => {
  chip.onclick = () => {
    const name = chip.dataset.preset;
    if (name === 'reset') { resetAll(); return; }
    if (name === 'random') {
      randomizeAll();
      chip.classList.add('on');
      setTimeout(() => chip.classList.remove('on'), 600);
      toast('Everything drawn at random - Forge when ready (or press Random again).');
      return;
    }
    const p = PRESETS[name];
    // A preset starts from a clean slate for the landscape, so one preset's
    // lake or ridges don't linger into the next. Players and fairness stay
    // unless the preset sets them.
    ['map_size', 'landform', 'landmass', 'rock', 'relief', 'water', 'realm', 'cave', 'atmosphere', 'roads'].forEach((n) => {
      const first = document.querySelector(`.seg[data-name="${n}"] button`);
      if (first) setSeg(n, first.dataset.value);
    });
    $('forest').value = -1; refreshForest();
    $('settlements').value = 100; refreshSettlements();
    $('ruins').value = 100; refreshRuins();
    if (p.players) { $('player-count').value = p.players; refreshPlayers(); syncTeams(); }
    ['layout', 'map_size', 'landform', 'relief', 'water', 'realm', 'cave'].forEach((k) => { if (p[k]) setSeg(k, p[k]); });
    if (p.teams) { $('team-sizes').value = p.teams; syncUnderdog(); }
    if (p.region && !closed) pickRegion(p.region);
    chip.classList.add('on');
    setTimeout(() => chip.classList.remove('on'), 600);
  };
});

// Your own presets, kept by the app (presets.json in its settings folder).
// A preset is about settings, not place: it keeps what Forge sends minus the
// spot and the seed, and loading one leaves both as they are.
let userPresets = [];
function presetSettings() {
  const s = requestBody();
  delete s.polygon; delete s.seed;
  return s;
}
async function loadUserPresets() {
  try {
    const res = await fetch('/api/presets');
    if (res.ok) userPresets = await res.json();
  } catch (_) { /* the built-in presets still work */ }
  renderUserPresets();
}
// "Last forge" (owner 2026-11-29): the settings of the most recent Forge, kept automatically as a preset
// (under this reserved name in presets.json), shown first - before the ready-made ones and your own.
const LAST_FORGE = 'Last forge';
function renderLastForge() {
  const last = userPresets.find((p) => p.name === LAST_FORGE);
  let chip = $('last-forge-chip');
  if (!last) { chip?.remove(); return; }
  if (!chip) {
    chip = document.createElement('button');
    chip.type = 'button'; chip.id = 'last-forge-chip'; chip.className = 'chip last-forge';
    chip.textContent = LAST_FORGE;
    chip.title = 'The settings of your most recent Forge (the spot and seed stay as they are)';
    chip.onclick = () => {
      const p = userPresets.find((x) => x.name === LAST_FORGE);
      if (!p) return;
      applySettings(p.settings);
      toast('Last forge loaded - the spot and seed are as they were.');
    };
    $('preset-chips').prepend(chip);
  }
}
function rememberLastForge(settings) {
  fetch(`/api/presets/${encodeURIComponent(LAST_FORGE)}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ settings }) })
    .then((res) => { if (res.ok) loadUserPresets(); }).catch(() => { /* not kept this time; nothing else depends on it */ });
}
function renderUserPresets() {
  renderLastForge();
  $('user-presets').innerHTML = userPresets.filter((p) => p.name !== LAST_FORGE).map((p) => {
    const n = escapeHtml(p.name);
    return `<span class="chip user-preset"><button type="button" class="up-load" data-name="${n}" title="Load these settings (the spot and seed stay)">${n}</button>`
      + `<button type="button" class="up-del" data-name="${n}" aria-label="Delete preset ${n}" title="Delete this preset">×</button></span>`;
  }).join('') + '<button type="button" class="chip add" id="save-preset">Save as preset…</button>';
}
async function errorText(res) {
  let m = await res.text();
  try { m = JSON.parse(m).detail || m; } catch (_) { /* plain text */ }
  return m;
}
async function savePreset() {
  const name = (prompt('Name this preset (up to 40 characters):') || '').trim();
  if (!name) return;
  if (name.length > 40 || /[/\\:*?"<>|]/.test(name)) { alert('A preset name is up to 40 characters, without / \\ : * ? " < > |'); return; }
  if (userPresets.some((p) => p.name === name) && !confirm(`You already have a preset called "${name}". Replace it with the current settings?`)) return;
  const res = await fetch(`/api/presets/${encodeURIComponent(name)}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ settings: presetSettings() }) });
  if (!res.ok) { alert(`Couldn't save the preset: ${await errorText(res)}`); return; }
  await loadUserPresets();
  toast(`Preset "${name}" saved.`);
}
async function deletePreset(name) {
  if (!confirm(`Delete your preset "${name}"?`)) return;
  const res = await fetch(`/api/presets/${encodeURIComponent(name)}`, { method: 'DELETE' });
  if (!res.ok && res.status !== 404) { alert(`Couldn't delete the preset: ${await errorText(res)}`); return; }
  await loadUserPresets();
}
$('user-presets').addEventListener('click', (e) => {
  const btn = e.target.closest('button');
  if (!btn) return;
  if (btn.id === 'save-preset') { savePreset(); return; }
  const p = userPresets.find((x) => x.name === btn.dataset.name);
  if (btn.classList.contains('up-del')) { deletePreset(btn.dataset.name); return; }
  if (!p) return;
  applySettings(p.settings);
  const chip = btn.closest('.chip');
  chip.classList.add('on');
  setTimeout(() => chip.classList.remove('on'), 600);
  toast(`Preset "${p.name}" loaded - the spot and seed are as they were.`);
});
loadUserPresets();

// --------------------------------------------------------------- generate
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
// Several maps side by side: a bar for each, with what it is doing (batch.py's per-map progress).
function renderBusyMaps(maps, workers) {
  clearInterval(stageTimer);
  const box = $('busy-maps');
  $('busy-stage').classList.add('hidden');
  box.classList.remove('hidden');
  const done = maps.filter((m) => m.state === 'done').length;
  $('busy-count').textContent = `${done} of ${maps.length} forged`;
  $('busy-hint').textContent = `${workers} at a time - usually 20–60 seconds a map side by side`;
  if (!stopRequested && !$('busy-stop').dataset.stopping) $('busy-stop').textContent = 'Stop - finish the maps under way';
  if (box.children.length !== maps.length) {
    box.innerHTML = maps.map((_, k) => `<div class="bm-row"><span class="bm-name">Map ${k + 1}</span>`
      + '<div class="bm-bar"><i></i></div><span class="bm-stage"></span></div>').join('');
  }
  maps.forEach((m, k) => {
    const row = box.children[k];
    row.className = `bm-row ${m.state}`;
    row.querySelector('.bm-bar i').style.width = `${Math.round((m.state === 'done' ? 1 : m.fraction) * 100)}%`;
    row.querySelector('.bm-stage').textContent = m.state === 'waiting' ? 'Waiting for a free worker'
      : m.state === 'dropped' ? 'Not made (stopped)' : m.stage;
  });
}
// One map of a run: restart the stage messages and say which map it is.
function busyCount(k, total) {
  clearInterval(stageTimer);
  $('busy-count').textContent = `Map ${k} of ${total}`;
  let s = 0;
  $('busy-stage').textContent = STAGES[0];
  stageTimer = setInterval(() => { s = Math.min(s + 1, STAGES.length - 1); $('busy-stage').textContent = STAGES[s]; }, 2600);
}

// Everything the forge needs, as /api/generate takes it. Presets save this
// minus the spot and seed; Your maps restore it through applySettings.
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
    map_size: state.map_size, relief: state.relief, water: state.water, roads: state.roads,
    landform: state.landform, rock: state.rock, landmass: state.landmass, realm: state.realm, cave: state.cave, atmosphere: state.atmosphere,
    forest: forest < 0 ? null : forest,
    settlements: parseInt($('settlements').value, 10),
    ruins: parseInt($('ruins').value, 10),
    camera_height: parseFloat($('camera-height').value) || null,
    farm_min: $('farm-min').value === 'random' ? 'random' : parseInt($('farm-min').value, 10),
    max_lairs: Number.isNaN(parseInt($('max-lairs').value, 10)) ? 16 : Math.max(0, Math.min(40, parseInt($('max-lairs').value, 10))),
    nests: $('nests').value === 'auto' ? 'auto' : parseInt($('nests').value, 10),
    towers: $('towers').value === 'auto' ? 'auto' : parseInt($('towers').value, 10),
    max_nests: parseInt($('max-nests').value, 10),
    ai_expansion: $('ai-expansion').value !== 'off',
    cave_rules: $('cave-rules').value !== 'off',
    underdog: $('underdog').value,
    base_layout: $('base-layout').value,
    geography: parseInt($('geography').value, 10),
  };
}

// Forge `count` maps from the current settings: one alone, or several side
// by side (createSeveral). Each goes into the session strip as it is made;
// the first stays on screen. With a seed typed in, map k uses seed + k, so
// the set can be made again.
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
  const lastSettings = presetSettings();          // kept as "Last forge" once the first map is made
  try {
    if (total > 1) { await createSeveral(seedOverride, total, made, lastSettings); return; }
    for (let k = 0; k < total && !stopRequested; k++) {
      const body = requestBody(seedOverride);
      if (randomMode) body.polygon = spotPolygon(await drawRandomSpot());
      if (body.seed !== null && body.seed !== undefined && k > 0) body.seed += k;
      busyCount(k + 1, total);
      const response = await fetch('/api/generate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
      if (!response.ok) {
        let msg = await response.text();
        try { msg = JSON.parse(msg).detail || msg; } catch (_) { /* plain text */ }
        showResultPane();
        toast('Generation failed: ' + msg, true);
        break;
      }
      const result = await response.json();
      if (!made.length) rememberLastForge(lastSettings);
      made.push(result);
      history.splice(made.length - 1, 0, result);     // this run's maps first, in the order made
      if (made.length === 1) show(result); else renderHistory();
    }
  } finally {
    busy(false);
    $('create-btn').disabled = !isReady();
  }
  if (made.length > 1) toast(`${made.length} maps forged - page through them below (or with the arrow keys).`);
}
// Several maps side by side (/api/generate/batch): as many at once as the cores and free memory allow;
// each goes into the session strip as it is made, the first stays on screen. Stop drops the ones not
// yet started.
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
  if (!response.ok) {
    let msg = await response.text();
    try { msg = JSON.parse(msg).detail || msg; } catch (_) { /* plain text */ }
    showResultPane();
    toast('Generation failed: ' + msg, true);
    return;
  }
  const started = await response.json();
  batchId = started.batch_id;
  toast(`Forging ${total} maps, ${started.workers} at a time.`);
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
      if (made.length === 1) show(result); else renderHistory();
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
  if (made.length > 1) toast(`${made.length} maps forged - page through them below (or with the arrow keys).`);
}
$('create-btn').onclick = () => create();
$('reroll-btn').onclick = () => create(null, 1);
$('busy-stop').onclick = () => { stopRequested = true; $('busy-stop').textContent = 'Stopping after this map…'; };
$('keep-seed-btn').onclick = () => {
  if (!current) return;
  $('seed-input').value = current.seed;
  toast(`Seed ${current.seed} kept - the next Forge with the same settings and shape gives this map again.`);
};

function showResultPane() {
  $('result-pane').classList.remove('hidden');
}

const pretty = (s) => s.replace(/([a-z])([A-Z])/g, '$1 $2');
function listItems(obj, empty) {
  const entries = Object.entries(obj || {}).filter(([, v]) => v);
  if (!entries.length) return `<li class="none">${empty}</li>`;
  return entries.map(([k, v]) => `<li><span>${pretty(k)}</span><b>${v}</b></li>`).join('');
}

// Fill the result pane from a forged map: pictures, summary, warnings, and
// the name box. keepScroll: a variation switch, not a new map.
function show(result, keepScroll) {
  current = result;
  const s = result.summary;
  showResultPane();
  $('action-status').classList.add('hidden');
  $('result-title').textContent = result.title;
  // The map's own description (describe.text: written from the map as made, and into the map itself).
  $('result-description').textContent = result.description || '';
  $('result-description').classList.toggle('hidden', !result.description);
  $('map-name').value = result.name || result.title;
  const cap = (x) => (x ? x[0].toUpperCase() + x.slice(1) : x);
  const water = { auto: null, braided: 'Braided river', pools: 'Pools', marsh: 'Marshland', lake: 'Great lake', lakes: 'Lakes', cave: null }[s.waterform];
  const atmo = String(s.atmosphere).startsWith('sun:') ? `Shadow of Mordor (${s.atmosphere.slice(4)} sun)` : cap(s.atmosphere);
  const sea = { island_realm: 'Island realm', inland_sea: 'Inland sea', islands: 'Islands', island_chain: 'Island chain', coast: 'Coast', isthmus: 'Isthmus', bay: 'Bay' }[s.landmass];
  const pocket = s.pocket ? [`Defensible pocket - ${s.pocket} pass${s.pocket > 1 ? 'es' : ''}`] : [];
  const tags = [`${s.players} players`, cap(s.landform), ...(sea ? [sea] : []), ...pocket, ...(water ? [water] : []), cap(s.realm), atmo, `seed ${s.seed}`];
  $('result-tags').innerHTML = tags.map((t) => `<span class="tag">${t}</span>`).join('');

  const bust = `?${Date.now()}`;
  $('view-preview').src = result.preview_url + bust;
  setOverlay('');                     // a new map opens on the plan as drawn
  loadMarkers(result);
  $('view-minimap').src = result.minimap_url + bust;
  $('view-origin').src = result.origin_url + bust;
  // The 3D tab follows the map shown: rebuilt now if it's open, else on its next opening.
  if (view3d && view3d.id !== result.project_id) close3d();
  if ($('view-3d').classList.contains('active')) open3d();
  gameView.result = result;           // the game view follows the map shown
  if ($('view-game').classList.contains('active')) openGame();

  renderMix(s.regions, 'mix-bar', 'mix-legend');

  const badges = [];
  badges.push(s.connected ? ['ok', 'All bases connected'] : ['bad', 'Bases cut off']);
  badges.push(s.unreachable_farms ? ['warn', `${s.unreachable_farms} farm sites unreachable`] : ['ok', 'Every farm site reachable']);
  badges.push(s.buildable >= 0.95 ? ['ok', `${Math.round(s.buildable * 100)}% buildable at bases`] : ['warn', `${Math.round(s.buildable * 100)}% buildable at bases`]);
  if (s.territory_spread !== null && s.territory_spread !== undefined) {
    badges.push(s.territory_spread <= 0.15 ? ['ok', `Territory within ${Math.round(s.territory_spread * 100)}%`] : ['warn', `Territory off by ${Math.round(s.territory_spread * 100)}%`]);
  }
  $('badges').innerHTML = badges.map(([c, t]) => `<span class="badge ${c}">${t}</span>`).join('');

  const maxFarms = Math.max(9, ...s.farms_per_base);
  $('farm-bars').innerHTML = s.farms_per_base.map((n, i) =>
    `<div class="bar ${n < 7 ? 'low' : ''}" title="Base ${i + 1}: ${n} farm sites"><i style="height:${(n / maxFarms) * 70}%"></i>${n}</div>`).join('');

  $('lair-list').innerHTML = listItems(s.lairs, 'None');
  $('site-list').innerHTML = listItems(s.sites, 'None');
  const feats = { ...s.features };
  // Where the map couldn't fit everything the sliders asked for, say so.
  Object.entries(s.planned || {}).forEach(([k, want]) => {
    const got = feats[k] || 0;
    if (want > got) feats[k] = `${got} of ${want}`;
  });
  if (s.houses) feats.houses = s.houses;
  s.water.forEach((w) => { feats[w.kind + 's'] = (feats[w.kind + 's'] || 0) + 1; });
  if (s.lakes) feats.lakes = s.lakes;
  if (s.road_segments) feats[s.road ? 'road pieces' : 'road'] = s.road_segments;
  if (s.trail_segments) feats['trail pieces'] = s.trail_segments;
  $('feature-list').innerHTML = listItems(feats, 'None');
  if (s.set_pieces) feats['terrain set pieces'] = s.set_pieces;
  $('feature-list').innerHTML = listItems(feats, 'None');
  $('life-list').innerHTML = listItems({ trees: s.trees, shrubs: s.shrubs, 'ambient sounds': s.sounds, crows: s.crows }, 'None');
  if (s.sound_bed) $('life-list').innerHTML += `<li><span>Sound bed</span><b>${pretty(s.sound_bed.replace('AmbStream_', ''))}</b></li>`;

  $('result-warnings').innerHTML = result.warnings.map((w) => `<li>${w}</li>`).join('');
  $('result-stats').innerHTML = result.stats.map((x) => `<li>${x}</li>`).join('');
  renderHistory();
  if (!keepScroll) $('result-pane').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function renderHistory() {
  $('history-wrap').classList.toggle('hidden', history.length < 2);
  $('history').innerHTML = '';
  history.forEach((r) => {
    const b = document.createElement('button');
    b.className = r === current ? 'current' : '';
    b.innerHTML = `<img src="${r.preview_url}" alt=""><span>${r.title}</span>`;
    b.onclick = () => show(r);
    $('history').appendChild(b);
  });
  const i = history.indexOf(current);
  $('history-pos').textContent = i >= 0 ? `${i + 1} of ${history.length}` : '';
  $('hist-prev').disabled = i <= 0;
  $('hist-next').disabled = i < 0 || i >= history.length - 1;
  const on = $('history').querySelector('.current');
  if (on) on.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}
function stepHistory(d) {
  const i = history.indexOf(current) + d;
  if (i >= 0 && i < history.length) show(history[i], true);
}
$('hist-prev').onclick = () => stepHistory(-1);
$('hist-next').onclick = () => stepHistory(1);
document.addEventListener('keydown', (e) => {
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) return;
  if ($('result-pane').classList.contains('hidden') || !$('map-modal').classList.contains('hidden') || !$('maps').classList.contains('hidden')) return;
  if (e.key === 'ArrowLeft') stepHistory(-1);
  else if (e.key === 'ArrowRight') stepHistory(1);
});

document.querySelectorAll('.vtab').forEach((t) => {
  t.onclick = () => {
    document.querySelectorAll('.vtab').forEach((x) => x.classList.toggle('active', x === t));
    $('view-preview').classList.toggle('active', t.dataset.view === 'preview');
    $('view-minimap-wrap').classList.toggle('active', t.dataset.view === 'minimap');
    $('view-origin').classList.toggle('active', t.dataset.view === 'origin');
    $('view-3d').classList.toggle('active', t.dataset.view === '3d');
    $('view-game').classList.toggle('active', t.dataset.view === 'game');
    $('plan-key').classList.toggle('hidden', t.dataset.view !== 'preview');
    $('overlay-bar').classList.toggle('hidden', t.dataset.view !== 'preview');
    $('overlay-key').classList.toggle('hidden', t.dataset.view !== 'preview' || !overlayShown);
    $('enlarge-btn').classList.toggle('hidden', t.dataset.view === '3d' || t.dataset.view === 'game');
    if (t.dataset.view === '3d') open3d(); else view3d?.handle?.hide();
    if (t.dataset.view === 'game') openGame();
  };
});

// The game view tab: pictures of the map as the game engine draws it
// (engine_view.py), made in the background after Forge. A spinner with the
// progress until the first pictures arrive, then a gallery; if the engine
// isn't set up here, what to do instead (the 3D tab works meanwhile).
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
function captionOf(shot) {
  if (!shot) return '';
  return shot.name.startsWith('base') ? `${shot.caption} - the fortress stands here once a game starts` : shot.caption;
}
// Cycle through the pictures: the arrows on the picture, or the Left/Right keys while the tab is open.
function stepShot(by) {
  const thumbs = [...$('game-thumbs').querySelectorAll('img')];
  if (!thumbs.length) return;
  const at = thumbs.findIndex((i) => i.classList.contains('on'));
  thumbs[(at + by + thumbs.length) % thumbs.length].click();
}
$('game-prev').onclick = () => stepShot(-1);
$('game-next').onclick = () => stepShot(1);
document.addEventListener('keydown', (e) => {
  if (!$('game-main') || $('game-main').classList.contains('hidden') || !$('game-main').offsetParent) return;
  if (['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) return;
  if (e.key === 'ArrowLeft') { stepShot(-1); e.preventDefault(); }
  if (e.key === 'ArrowRight') { stepShot(1); e.preventDefault(); }
});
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

// The 3D tab (static/view3d.js, loaded the first time it's opened): the
// forged map's ground with the game's own textures, water, light and the
// map's bases, lairs, sites, buildings and trees. Built for the map on
// show; a new map replaces it.
let view3d = null;        // { id, handle } or { id, loading }
async function open3d() {
  if (!current) return;
  const id = current.project_id;
  if (view3d?.id === id) { view3d.handle?.show(); return; }
  close3d();
  view3d = { id, loading: true };
  const frame = $('view-3d'), status = $('view3d-status');
  frame.querySelectorAll('.view3d-stage').forEach((el) => el.remove());
  const stage = document.createElement('div');
  stage.className = 'view3d-stage';
  frame.prepend(stage);
  status.textContent = 'Building the 3D view...';
  status.classList.remove('hidden', 'err');
  const started = performance.now();
  try {
    const mod = await import('/static/view3d.js');
    const handle = await mod.open(stage, `/api/projects/${id}/scene3d`, `/api/projects/${id}/scene3d.bin`,
      (name) => `/api/terrain-textures/${encodeURIComponent(name)}.jpg`,
      { onProgress: (text) => { status.textContent = text; } });
    if (view3d?.id !== id) { handle.dispose(); return; }      // another map was shown meanwhile
    view3d = { id, handle, seconds: (performance.now() - started) / 1000 };
    status.classList.add('hidden');
    const pick = $('view3d-base');
    pick.innerHTML = '<option value="">Go to base...</option>' +
      handle.scene.starts.map((b) => `<option value="${b.n}">Base ${b.n}</option>`).join('');
    if (!$('view-3d').classList.contains('active')) handle.hide();
  } catch (error) {
    if (view3d?.id !== id) return;
    view3d = { id, failed: true };
    status.textContent = error.message || String(error);
    status.classList.add('err');
  }
}
function close3d() {
  view3d?.handle?.dispose();
  view3d = null;
  $('view-3d').classList.remove('full');
  document.body.classList.remove('view3d-full');
}
$('view3d-reset').onclick = () => view3d?.handle?.reset();
$('view3d-base').onchange = (e) => { if (e.target.value) view3d?.handle?.focusBase(Number(e.target.value)); e.target.value = ''; };
$('view3d-full').onclick = () => {
  const full = !$('view-3d').classList.contains('full');
  $('view-3d').classList.toggle('full', full);
  document.body.classList.toggle('view3d-full', full);
  view3d?.handle?.canvas?.focus();
};
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && $('view-3d').classList.contains('full')) $('view3d-full').click();
});

function toast(text, isError) {
  const el = $('action-status');
  el.textContent = text;
  el.classList.toggle('err', !!isError);
  el.classList.remove('hidden');
}

async function projectAction(path, method, pending, body) {
  if (!current) return false;
  if (pending) toast(pending);
  const init = { method };
  if (body) { init.headers = { 'Content-Type': 'application/json' }; init.body = JSON.stringify(body); }
  const response = await fetch(`/api/projects/${current.project_id}${path}`, init);
  const text = await response.text();
  toast(response.ok ? text : 'Error: ' + text, !response.ok);
  return response.ok;
}
function chosenName() {
  const name = $('map-name').value.trim();
  if (current && name) { current.name = name; current.title = name; $('result-title').textContent = name; renderHistory(); }
  return { name: name || null };
}
$('save-btn').onclick = () => projectAction('/save', 'POST', 'Installing…', chosenName());
$('run-btn').onclick = () => projectAction('/run', 'POST', 'Installing and launching BFME2…', chosenName());
// Export: a .zip of the map for the other players. In the app window it's
// saved through a Save As dialog (the window's web view doesn't download);
// in a browser it downloads as usual.
$('export-btn').onclick = async () => {
  if (!current) return;
  const { name } = chosenName();
  const api = window.pywebview && window.pywebview.api;
  if (api && api.export_map) {
    const out = await api.export_map(current.project_id, name);
    if (!out) { toast('Export cancelled.'); return; }
    if (out.error) { toast('Export failed: ' + out.error, true); return; }
    toast('');
    const el = $('action-status');
    el.innerHTML = `Saved to <b>${escapeHtml(out.path)}</b> - send it to the other players to Import (Your maps) before you play online, so the game never has to transfer it. <button type="button" class="ghost small-btn" id="show-export">Show in folder</button>`;
    $('show-export').onclick = () => api.show_in_folder(out.path);
    return;
  }
  window.location.href = `/api/projects/${current.project_id}/download${name ? `?name=${encodeURIComponent(name)}` : ''}`;
  toast("Exported - the .zip is in your browser's Downloads folder. Send it to the other players to Import (Your maps) before you play online, so the game never has to transfer it.");
};
$('name-dice').onclick = async () => {
  if (!current) return;
  const res = await fetch(`/api/projects/${current.project_id}/suggest-name`);
  if (res.ok) { $('map-name').value = (await res.json()).name; $('map-name').focus(); }
};
$('map-name').addEventListener('keydown', (e) => { if (e.key === 'Enter') $('save-btn').click(); });
$('discard-btn').onclick = async () => {
  if (!current) return;
  if (await projectAction('', 'DELETE')) {
    const i = history.indexOf(current);
    if (i >= 0) history.splice(i, 1);
    if (history.length) show(history[0]); else { $('result-pane').classList.add('hidden'); current = null; }
  }
};

// --------------------------------------------------------------- settings & setup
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
  $('settings').classList.remove('hidden');
};
$('settings-close').onclick = () => $('settings').classList.add('hidden');
// The guide opens over the forge (the current map stays as it is).
$('guide-btn').onclick = () => {
  if (!$('guide-frame').src) $('guide-frame').src = '/guide';
  $('guide').classList.remove('hidden');
};
$('guide-close').onclick = () => $('guide').classList.add('hidden');
$('settings-save').onclick = async () => {
  const body = {
    game_dir_override: $('set-game').value.trim() || null,
    user_maps_override: $('set-maps').value.trim() || null,
    camera_height: parseFloat($('set-camera').value) || null,
    auto_install: $('set-auto-update').checked,
  };
  const res = await fetch('/api/settings', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  $('settings-status').textContent = res.ok ? 'Saved.' : 'Could not save: ' + await res.text();
  if (res.ok) { $('camera-height').value = body.camera_height || ''; refreshStatus(); }
};

$('setup-btn').onclick = async () => {
  const path = $('setup-path').value.trim();
  if (!path) { $('setup-status').textContent = 'Enter the BFME2 install folder first.'; return; }
  $('setup-status').textContent = 'Reading the game data - this can take a minute the first time…';
  const response = await fetch('/api/setup', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ game_dir: path }) });
  $('setup-status').textContent = await response.text();
  if (response.ok) setTimeout(() => location.reload(), 1200);
};

async function refreshStatus() {
  const status = await (await fetch('/api/status')).json();
  const pill = $('status-pill');
  if (status.ready) {
    pill.textContent = `Installs to ${status.user_maps_dir}`;
    pill.title = `Game: ${status.game_dir}\nMaps: ${status.user_maps_dir}`;
    pill.className = 'pill ok';
  } else {
    pill.textContent = status.game_dir_error || 'Game not found';
    pill.className = 'pill bad';
  }
  $('setup-pane').classList.toggle('hidden', !!status.ready);
  if (status.game_dir) $('setup-path').value = status.game_dir;
  return status;
}

// Build the controls, restore the settings, load the map of Middle-earth and
// the lair/site lists; the update check runs on its own, never in the way.
async function init() {
  buildSegs();
  syncTeams();
  shapeChanged();
  const status = await refreshStatus();
  if (status.camera_height) $('camera-height').value = status.camera_height;

  const [types, regionList] = await Promise.all([
    fetch('/api/types').then((r) => r.json()),
    fetch('/api/regions').then((r) => r.json()),
  ]);
  buildCounters('lair-inputs', types.lairs);
  buildCounters('site-inputs', types.sites);
  regions = regionList;
  $('region-chips').innerHTML = regions.map((r) =>
    `<button type="button" class="chip" data-id="${r.id}" title="${(r.lore || '').replace(/"/g, '&quot;')}"><i class="dot" style="background:${r.color}"></i>${r.name}</button>`).join('');
  $('region-chips').querySelectorAll('.chip').forEach((c) => { c.onclick = () => pickRegion(c.dataset.id); });

  mapImage.onload = () => {
    // The canvas takes the picture's shape (the board is 5:4), so map space isn't stretched.
    canvas.height = Math.round(canvas.width * mapImage.naturalHeight / mapImage.naturalWidth);
    redraw();
  };
  mapImage.src = '/api/schematic.png?' + Date.now();
}

init();

// --------------------------------------------------------------- updates
// A newer release shows a slim bar. The installed app can update itself:
// with "Update automatically" on, it starts after a short countdown the
// player can cancel. Asked in the background; any failure stays in the bar.
const UPDATE_COUNTDOWN = 10;
let updateTimer = null;

// Ask the app once whether a newer release is out. Installed copies offer
// Update now; nothing installs unless the player clicks it, or has turned on
// Settings -> Install updates automatically (a cancellable countdown). A
// source checkout only links to the releases page.
async function checkForUpdate() {
  let u;
  try {
    const res = await fetch('/api/update');
    if (!res.ok) return;
    u = await res.json();
  } catch (e) { return; }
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
  $('update-cancel').onclick = () => {
    cancelUpdateCountdown();
    $('update-text').textContent = `Version ${u.version} is available. Automatic update cancelled for now.`;
  };
  $('update-bar').classList.remove('hidden');
  if (u.can_install && u.auto_install) startUpdateCountdown(u.version);
}

function startUpdateCountdown(version) {
  let left = UPDATE_COUNTDOWN;
  const tick = () => {
    $('update-text').textContent = `Version ${version} is available - updating in ${left} s; Map Forge will restart.`;
    if (left <= 0) {
      // Never in the middle of forging: wait for the map to finish.
      if (!$('busy').classList.contains('hidden')) { updateTimer = setTimeout(tick, 2000); return; }
      cancelUpdateCountdown();
      installUpdate();
      return;
    }
    left -= 1;
    updateTimer = setTimeout(tick, 1000);
  };
  $('update-cancel').classList.remove('hidden');
  tick();
}

function cancelUpdateCountdown() {
  clearTimeout(updateTimer);
  updateTimer = null;
  $('update-cancel').classList.add('hidden');
}

async function installUpdate() {
  cancelUpdateCountdown();
  const bar = $('update-bar');
  $('update-now').disabled = true;
  bar.classList.remove('err');
  $('update-text').textContent = 'Downloading the update… Map Forge will close and restart when it is installed.';
  try {
    const res = await fetch('/api/update/install', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
    let text = await res.text();
    try { text = JSON.parse(text).detail || text; } catch (e) { /* plain text */ }
    $('update-text').textContent = res.ok ? text : 'Update failed: ' + text;
    bar.classList.toggle('err', !res.ok);
    if (!res.ok) $('update-now').disabled = false;
  } catch (e) {
    $('update-text').textContent = 'Update failed: could not reach the app.';
    bar.classList.add('err');
    $('update-now').disabled = false;
  }
}
checkForUpdate();

// --------------------------------------------------------------- help tips
// Every setting has a small "?" beside its name: click it for a one- or
// two-sentence explanation; click again, elsewhere, or press Esc to close.
(function helpTips() {
  let pop = $('tip-pop');
  if (!pop) {
    pop = document.createElement('div');
    pop.id = 'tip-pop';
    pop.className = 'tip-pop hidden';
    pop.setAttribute('role', 'tooltip');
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
  function show(btn) {
    if (owner === btn) { hide(); return; }
    hide();
    owner = btn;
    btn.classList.add('on');
    pop.textContent = btn.dataset.tip;
    pop.classList.remove('hidden');
    place();
  }
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('.tip');
    if (btn) { e.preventDefault(); e.stopPropagation(); show(btn); return; }
    if (!e.target.closest('#tip-pop')) hide();
  }, true);
  // Esc closes an open tip - and only the tip (it would otherwise also clear
  // the chosen spot on the map).
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && owner) { hide(); e.stopImmediatePropagation(); e.preventDefault(); }
  }, true);
  window.addEventListener('resize', hide);
  document.addEventListener('scroll', place, true);     // the bubble follows its "?" as the page scrolls
}());


// --------------------------------------------------------------- plan: hover details and enlarge
// The plan is a picture; the server lists what is where on it (bases, lairs,
// sites, farm sites, hamlets and ruins, fords, lakes and rivers) as fractions
// of the picture, and hovering finds the nearest one under the pointer.
const mapTip = document.createElement('div');
mapTip.className = 'map-tip hidden';
document.body.appendChild(mapTip);
const HIT_PX = { base: 16, lair: 11, site: 11, place: 11, ford: 9, farm: 7 };
const PRIORITY = { base: 0, lair: 1, site: 2, place: 3, ford: 4, farm: 5 };

async function loadMarkers(result) {
  if (result.markers) return;
  try {
    const res = await fetch(`/api/projects/${result.project_id}/markers`);
    if (res.ok) result.markers = await res.json();
  } catch (_) { /* hover details are a nicety */ }
}

// The marker (base, lair, site...) under the pointer on the plan picture,
// for its tooltip: markers come in picture fractions, so it holds at any size.
function markerAt(img, event) {
  const markers = (current && current.markers) || [];
  const r = img.getBoundingClientRect();
  if (!r.width) return null;
  const u = (event.clientX - r.left) / r.width;
  const v = (event.clientY - r.top) / r.height;
  let best = null;
  markers.forEach((m) => {
    if (m.kind === 'water') return;
    const d = Math.hypot((m.at[0] - u) * r.width, (m.at[1] - v) * r.height);
    if (d > (HIT_PX[m.kind] || 9)) return;
    const rank = PRIORITY[m.kind] * 1000 + d;
    if (!best || rank < best.rank) best = { m, rank };
  });
  if (best) return best.m;
  // Water: inside a lake (or on a moat's ring), or on a river's course.
  let water = null;
  markers.forEach((m) => {
    if (m.kind !== 'water') return;
    const d = Math.hypot(m.at[0] - u, m.at[1] - v);
    const pad = 3 / r.width;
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
  img.addEventListener('mousemove', (e) => showMapTip(markerAt(img, e), e));
  img.addEventListener('mouseleave', () => mapTip.classList.add('hidden'));
});

// Plan overlays (overlays.py): the plan with buildable ground, walkable ground, elevation or water depth
// laid over it, drawn by the app from the map itself. Same size as the plan, so hovering still works.
var OVERLAY_KEYS = {
  buildable: [['#3fbf5a', 'Buildable (buildings, farms)'], ['#d9a43a', 'Walkable, too steep to build'], ['#c8423a', 'Impassable']],
  walkable: [['#4aa3df', 'Open to armies'], ['#7fd6d0', 'Wadeable water'], ['#c8423a', 'Impassable: cliffs, rock, deep water']],
  elevation: [['#1f5f73', 'Low'], ['#6aa84f', ''], ['#e8d26a', ''], ['#f4f1ea', 'High'], ['#141414', 'Contour lines']],
  water: [['#7fd6d0', 'Shallow: armies wade'], ['#1d3f8f', 'Deep: ships only']],
};
var overlayShown = '';     // (var: show() may run before this line on a restored history)
function setOverlay(kind) {
  overlayShown = kind;
  document.querySelectorAll('#overlay-bar .ovl').forEach((b) => b.classList.toggle('active', b.dataset.overlay === kind));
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
  $('modal-preview').src = $('view-preview').src;
  $('map-modal').classList.remove('hidden');
}
function closePlan() {
  $('map-modal').classList.add('hidden');
  mapTip.classList.add('hidden');
}
$('enlarge-btn').onclick = openPlan;
$('view-preview').addEventListener('click', openPlan);
$('map-modal-close').onclick = closePlan;
$('map-modal').addEventListener('click', (e) => { if (e.target === e.currentTarget || e.target.classList.contains('map-modal-body')) closePlan(); });
// Esc closes the enlarged plan - and only that (it would also clear the chosen spot).
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !$('map-modal').classList.contains('hidden')) {
    closePlan(); e.stopImmediatePropagation(); e.preventDefault();
  }
}, true);

// --------------------------------------------------------------- your maps
// The maps in the game's Maps folder: install one a friend sent (.zip),
// change its camera zoom-out or falling weather, or forge again from the
// settings a map made here carries.
let mapsCache = [];
let mapShown = null;
function mapsStatus(text, isError) {
  $('maps-status').textContent = text || '';
  $('maps-status').style.color = isError ? '#e08a7a' : '';
}
async function loadMaps(select, keepStatus) {
  const res = await fetch('/api/maps');
  mapsCache = res.ok ? await res.json() : [];
  renderMaps();
  if (select) showMap(select, keepStatus);
}
function renderMaps() {
  const q = $('maps-filter').value.trim().toLowerCase();
  const list = mapsCache.filter((m) => !q || m.title.toLowerCase().includes(q) || m.folder.toLowerCase().includes(q));
  $('maps-list').innerHTML = '';
  list.forEach((m) => {
    const b = document.createElement('button');
    b.className = m.folder === mapShown ? 'on' : '';
    b.dataset.folder = m.folder;
    b.innerHTML = `<img loading="lazy" src="/api/maps/${encodeURIComponent(m.folder)}/picture.png" alt="" onerror="this.style.visibility='hidden'">
      <span>${escapeHtml(m.title)}${m.forged ? '<br><span class="forged">made with Map Forge</span>' : ''}</span>`;
    b.onclick = () => showMap(m.folder);
    $('maps-list').appendChild(b);
  });
  if (!list.length) $('maps-list').innerHTML = '<p class="muted">No maps found.</p>';
}
function escapeHtml(t) {
  return String(t).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

// Your maps: show one installed map's pictures, details and saved settings.
async function showMap(folder, keepStatus) {
  mapShown = folder;
  renderMaps();
  if (!keepStatus) mapsStatus('');
  const res = await fetch(`/api/maps/${encodeURIComponent(folder)}`);
  if (!res.ok) { mapsStatus(await res.text(), true); return; }
  const d = await res.json();
  const weatherNames = { none: 'None', rain: 'Light rain', snow: 'Snow' };
  $('map-detail').innerHTML = `
    <h3>${escapeHtml(d.title)}</h3>
    <img src="/api/maps/${encodeURIComponent(d.folder)}/picture.png?${Date.now()}" alt="" onerror="this.style.display='none'">
    <div class="facts muted">${d.players} players · ${d.width} x ${d.height} cells · folder ${escapeHtml(d.folder)}</div>
    <div class="row"><span>Camera zoom-out height</span>
      <input type="number" id="md-camera" min="200" max="2000" step="10" value="${d.camera_height || ''}" placeholder="game default">
      <button type="button" class="tip" aria-label="What is this?" data-tip="How far the camera can zoom out in game. Community maps use 650; stock maps 300.">?</button></div>
    <div class="row"><span>Falling weather</span>
      <select id="md-falling">${['none', 'rain', 'snow'].map((w) => `<option value="${w}" ${w === d.falling ? 'selected' : ''}>${weatherNames[w]}</option>`).join('')}</select>
      <button type="button" class="tip" aria-label="What is this?" data-tip="Rain or snow falling, or none. The light (a rainy map's dim light, say) was set when the map was forged and stays: to change it, use the map's settings and forge it again with another atmosphere.">?</button></div>
    <div class="row"><button id="md-save" class="primary">Save changes</button></div>
    <p class="help">Changed a map you play online? Send it to your friends again (Export on a forged map, or zip this folder): everyone needs the same copy.</p>
    <div class="row">${d.settings ? '<button id="md-use" class="ghost">Use these settings</button><span class="muted small">Loads how this map was made into the forge: Forge then makes it again (same seed) - or clear the seed for a new one like it.</span>'
      : '<span class="muted small">This map wasn\'t made with Map Forge (or was made before maps remembered their settings), so there are no settings to load.</span>'}</div>`;
  $('md-save').onclick = () => saveMap(d);
  if (d.settings) $('md-use').onclick = () => useSettings(d.settings);
}
async function saveMap(d) {
  const body = {};
  const cam = parseFloat($('md-camera').value);
  if (cam && cam !== d.camera_height) body.camera_height = cam;
  if ($('md-falling').value !== d.falling) body.falling = $('md-falling').value;
  if (!Object.keys(body).length) { mapsStatus('Nothing changed.'); return; }
  const res = await fetch(`/api/maps/${encodeURIComponent(d.folder)}`, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!res.ok) { let m = await res.text(); try { m = JSON.parse(m).detail || m; } catch (_) { /* text */ } mapsStatus(m, true); return; }
  mapsStatus(`Saved "${d.title}".`);
  showMap(d.folder, true);
}
// Put recorded settings back into the controls - everything Forge sends
// except the spot and the seed, which stay as they are.
function applySettings(s) {
  const segs = ['map_size', 'landform', 'landmass', 'rock', 'relief', 'water', 'realm', 'cave', 'atmosphere', 'roads', 'look'];
  segs.forEach((n) => { if (s[n] && document.querySelector(`.seg[data-name="${n}"] button[data-value="${s[n]}"]`)) setSeg(n, s[n]); });
  $('player-count').value = s.player_count; refreshPlayers();
  setSeg('layout', s.teams ? 'team' : 'ffa');
  if (s.teams) $('team-sizes').value = s.teams.join(','); syncUnderdog();
  const dial = (k, v) => { if (v !== null && v !== undefined) { $(`sym-${k}`).value = v; } };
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
  $('towers').value = String(s.towers ?? 'auto');
  $('max-nests').value = String(s.max_nests ?? 4);
  $('ai-expansion').value = s.ai_expansion === false ? 'off' : 'on';
  $('cave-rules').value = s.cave_rules === false ? 'off' : 'on';
  $('underdog').value = s.underdog || 'auto';
  $('base-layout').value = s.base_layout || 'auto';
  // setSeg('layout') re-syncs the team chips, which may reset the sizes.
  syncTeams();
  if (s.teams) $('team-sizes').value = s.teams.join(','); syncUnderdog();
}
// A map's recorded settings back into the forge, with its seed and the spot
// or area it came from - Forge then makes the same map again.
function useSettings(s) {
  applySettings(s);
  $('seed-input').value = s.seed ?? '';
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
  $('maps').classList.add('hidden');
  toast(`Settings loaded - Forge makes this map again (seed ${s.seed}); clear the seed in Advanced for a new one like it.`);
  showResultPane();
  window.scrollTo({ top: 0, behavior: 'smooth' });
}
$('maps-btn').onclick = () => { $('maps').classList.remove('hidden'); loadMaps(mapShown); };

// The map manager: every custom map in the Maps folder, picked several at a time.
const manageSel = new Set();
function manageStatus(text, isError) {
  $('manage-status').textContent = text || '';
  $('manage-status').style.color = isError ? '#e08a7a' : '';
}
async function errorText(res) {
  let m = await res.text();
  try { m = JSON.parse(m).detail || m; } catch (_) { /* text */ }
  return m;
}
function manageVisible() {
  const q = $('manage-filter').value.trim().toLowerCase();
  return mapsCache.filter((m) => !q || m.title.toLowerCase().includes(q) || m.folder.toLowerCase().includes(q));
}
function renderManage() {
  const have = new Set(mapsCache.map((m) => m.folder));
  [...manageSel].forEach((f) => { if (!have.has(f)) manageSel.delete(f); });
  const list = manageVisible();
  $('manage-list').innerHTML = '';
  list.forEach((m) => {
    const row = document.createElement('label');
    row.className = manageSel.has(m.folder) ? 'on' : '';
    row.dataset.folder = m.folder;
    row.innerHTML = `<input type="checkbox" ${manageSel.has(m.folder) ? 'checked' : ''}>
      <img loading="lazy" src="/api/maps/${encodeURIComponent(m.folder)}/picture.png" alt="" onerror="this.style.visibility='hidden'">
      <span class="name" title="${escapeHtml(m.folder)}">${escapeHtml(m.folder)}${m.forged ? '<br><span class="forged">made with Map Forge</span>' : ''}</span>`;
    row.querySelector('input').onchange = (e) => {
      if (e.target.checked) manageSel.add(m.folder); else manageSel.delete(m.folder);
      row.className = e.target.checked ? 'on' : '';
      manageCount();
    };
    $('manage-list').appendChild(row);
  });
  if (!list.length) $('manage-list').innerHTML = '<p class="muted">No maps found.</p>';
  manageCount();
}
function manageCount() {
  const n = manageSel.size;
  $('mg-count').textContent = `${n} selected`;
  ['mg-view', 'mg-rename', 'mg-use', 'mg-name'].forEach((id) => { $(id).disabled = n !== 1; });
  const [one] = manageSel;
  if (document.activeElement !== $('mg-name')) $('mg-name').value = n === 1 ? one : '';
  ['mg-prefix-add', 'mg-prefix-remove', 'mg-export', 'mg-delete'].forEach((id) => { $(id).disabled = n === 0; });
}
async function reloadManage(keepStatus) {
  const res = await fetch('/api/maps');
  mapsCache = res.ok ? await res.json() : [];
  renderManage();
  renderMaps();
  loadTrash();
  if (!keepStatus) manageStatus('');
}
async function loadTrash() {
  const res = await fetch('/api/maps-trash');
  const items = res.ok ? await res.json() : [];
  $('mg-trash-count').textContent = items.length ? `(${items.length})` : '';
  $('mg-trash-list').innerHTML = items.length ? '' : '<p class="muted small">Nothing deleted.</p>';
  items.forEach((it) => {
    const row = document.createElement('div');
    row.className = 'row';
    row.innerHTML = `<span>${escapeHtml(it.folder)}</span><span class="muted small">deleted ${new Date(it.deleted * 1000).toLocaleString()}</span>
      <button class="ghost small-btn">Restore</button>`;
    row.querySelector('button').onclick = async () => {
      const r = await fetch(`/api/maps-trash/${encodeURIComponent(it.id)}/restore`, { method: 'POST' });
      if (!r.ok) { manageStatus(await errorText(r), true); return; }
      const { folder } = await r.json();
      manageStatus(`Restored "${folder}".`);
      reloadManage(true);
    };
    $('mg-trash-list').appendChild(row);
  });
}
async function postJson(url, body) {
  return fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
}
$('manage-btn').onclick = () => { $('manage').classList.remove('hidden'); reloadManage(); };
$('manage-close').onclick = () => $('manage').classList.add('hidden');
$('manage-filter').oninput = renderManage;
$('mg-all').onclick = () => { manageVisible().forEach((m) => manageSel.add(m.folder)); renderManage(); };
$('mg-none').onclick = () => { manageSel.clear(); renderManage(); };
$('mg-view').onclick = () => {
  const [folder] = manageSel;
  $('manage').classList.add('hidden');
  $('maps').classList.remove('hidden');
  loadMaps(folder);
};
$('mg-rename').onclick = async () => {
  const [folder] = manageSel;
  const name = $('mg-name').value;
  if (!name.trim() || name.trim() === folder) { manageStatus('Type the new name in the box first.', true); return; }
  const res = await postJson(`/api/maps/${encodeURIComponent(folder)}/rename`, { name: name.trim() });
  if (!res.ok) { manageStatus(await errorText(res), true); return; }
  const out = await res.json();
  manageSel.clear(); manageSel.add(out.folder);
  if (mapShown === folder) mapShown = out.folder;
  manageStatus(`Renamed "${folder}" to "${out.folder}". Online, everyone needs the renamed copy.`);
  reloadManage(true);
};
$('mg-use').onclick = async () => {
  const [folder] = manageSel;
  const res = await fetch(`/api/maps/${encodeURIComponent(folder)}`);
  if (!res.ok) { manageStatus(await errorText(res), true); return; }
  const d = await res.json();
  if (!d.settings) { manageStatus(`"${folder}" wasn't made with Map Forge (or before maps remembered their settings) - no settings to load.`, true); return; }
  $('manage').classList.add('hidden');
  useSettings(d.settings);
};
async function managePrefix(remove) {
  const text = $('mg-prefix').value;
  if (!text.trim()) { manageStatus('Type the prefix first.', true); return; }
  const res = await postJson(`/api/maps/batch/prefix?remove=${remove}`, { folders: [...manageSel], prefix: text });
  if (!res.ok) { manageStatus(await errorText(res), true); return; }
  const out = await res.json();
  const n = Object.keys(out.renamed).length;
  manageSel.clear(); Object.entries(out.renamed).forEach(([, nw]) => manageSel.add(nw));
  manageStatus(`${remove ? 'Removed the prefix from' : 'Added the prefix to'} ${n} map${n === 1 ? '' : 's'}.` +
    (out.problems.length ? ` Not renamed: ${out.problems.join('; ')}` : ''), out.problems.length > 0);
  reloadManage(true);
}
$('mg-prefix-add').onclick = () => managePrefix(false);
$('mg-prefix-remove').onclick = () => managePrefix(true);
$('mg-delete').onclick = async () => {
  const n = manageSel.size;
  if (!confirm(`Move ${n} map${n === 1 ? '' : 's'} to Map Forge's trash? They leave the game's map list, and can be restored from "Recently deleted" for 30 days.`)) return;
  const res = await postJson('/api/maps/batch/delete', { folders: [...manageSel] });
  if (!res.ok) { manageStatus(await errorText(res), true); return; }
  manageSel.clear();
  manageStatus(`Moved ${n} map${n === 1 ? '' : 's'} to the trash - "Recently deleted" below brings them back.`);
  reloadManage(true);
};
$('mg-export').onclick = async () => {
  const folders = [...manageSel];
  const api = window.pywebview && window.pywebview.api;
  if (api && api.export_maps) {
    const out = await api.export_maps(folders);
    if (!out) return;
    if (out.error) { manageStatus(out.error, true); return; }
    manageStatus(`Saved ${folders.length} map${folders.length === 1 ? '' : 's'} to ${out.path} - friends install them with Import.`);
    return;
  }
  const res = await postJson('/api/maps/batch/export', { folders });
  if (!res.ok) { manageStatus(await errorText(res), true); return; }
  const blob = await res.blob();
  const name = (res.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name ? name[1] : 'maps.zip';
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  manageStatus(`Exported ${folders.length} map${folders.length === 1 ? '' : 's'} - the .zip is in your Downloads folder.`);
};
$('mg-import').onchange = async (e) => {
  const files = [...e.target.files];
  e.target.value = '';
  const got = [], problems = [];
  for (const file of files) {
    manageStatus(`Installing ${file.name}…`);
    let res = await fetch('/api/maps/import', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file });
    if (res.status === 400) {
      const m = await errorText(res);
      if (/Already installed/.test(m) && confirm(`${file.name}: ${m} Replace with the copy in this file?`)) {
        res = await fetch('/api/maps/import?overwrite=true', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file });
      } else { problems.push(`${file.name}: ${m}`); continue; }
    }
    if (!res.ok) { problems.push(`${file.name}: ${await errorText(res)}`); continue; }
    got.push(...(await res.json()).folders);
  }
  manageSel.clear(); got.forEach((f) => manageSel.add(f));
  manageStatus((got.length ? `Installed ${got.length} map${got.length === 1 ? '' : 's'}.` : '') +
    (problems.length ? ` Not installed: ${problems.join('; ')}` : ''), problems.length > 0);
  reloadManage(true);
};
$('maps-close').onclick = () => $('maps').classList.add('hidden');
$('maps-filter').oninput = renderMaps;
$('maps-import').onchange = async (e) => {
  const file = e.target.files[0];
  e.target.value = '';
  if (!file) return;
  mapsStatus(`Installing ${file.name}…`);
  let res = await fetch('/api/maps/import', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file });
  let text = await res.text();
  if (res.status === 400 && /already installed/.test(text) && confirm('A map with that folder name is already installed. Replace it with this one?')) {
    res = await fetch('/api/maps/import?overwrite=true', { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file });
    text = await res.text();
  }
  if (!res.ok) { let m = text; try { m = JSON.parse(m).detail || m; } catch (_) { /* text */ } mapsStatus(m, true); return; }
  const { folder } = JSON.parse(text);
  mapsStatus(`Installed "${folder}" - it's in the skirmish map list the next time the game scans its maps.`);
  loadMaps(folder, true);
};
