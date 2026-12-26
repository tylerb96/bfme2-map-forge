/* Interactive Forged Maps Studio Map Editor (Phases 1-3)
 * Self-contained module gated by Settings.studio_editor_enabled.
 * Communicates with /api/editor/* and /api/projects/{id}/editor/*.
 */
(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);

  let host = null;           // callbacks from app.js
  let enabled = true;
  let active = false;
  let busy = false;
  let catalog = null;
  let edState = null;        // latest /editor/state payload
  let projectId = null;

  // Active tool & parameters
  let tool = 'select';       // select | add_obj | add_lair | add_asset | brush | grove | erase_scenery | stamp_scene | stamp_landform | add_bridge | ramp_tool | carve_pass | pinch_choke | carve_ford | deepen_channel | draw_road | move_island | cavern | biome_brush
  let addTpl = 'Outpost';
  let brushMode = 'raise';
  let groveMode = 'trees';
  let landformKind = 'canyon';
  let cavernMode = 'carve_hall';
  let selectedAsset = 'ShireMill';
  let sceneVariant = null;
  let selectedSceneId = null;
  let sceneMatches = [];
  let sceneViewAll = false;
  let assetViewAll = false;
  const selectedCultures = new Set();
  const selectedKinds = new Set();
  const selectedAssetCats = new Set();
  let sceneSearchTimer = null;

  // Live 3D W3D Asset / Scene Diorama Previewer
  let preview3d = null;
  let preview3dLoading = null;
  let preview3dCollapsed = false;
  let lastPreviewKey = '';

  let selectedId = null;
  let hoveredId = null;
  let hoverUv = null;
  let dragStartUv = null;
  let dragCurUv = null;
  let pendingBridgeA = null;  // supports both click-A -> click-B AND drag-A -> B for bridges
  let strokePts = [];
  let draggingObj = null;
  let pointerDown = false;
  let tacticsTimer = null;

  // Multi-point Polyline Chaining + Post-Draw Live Smoothing state
  let polyPts = [];           // [{u, v}, ...] raw control vertices
  let polyPhase = 'idle';     // 'idle' | 'chaining' | 'review'
  let polySmoothing = 0.50;   // 0.0 (sharp) .. 1.0 (silky Chaikin spline)
  let polyDragIdx = -1;       // vertex index dragged in 'review' mode
  let polyDragMoved = false;
  let downClientPt = null;    // [clientX, clientY] to distinguish click vs quick-drag

  // Editor Map Zoom & Pan (1x..4x, crisp untransformed canvas over transformed preview image)
  let zoom = 1.0;
  let panX = 0.0;
  let panY = 0.0;
  let panning = false;
  let spacePan = false;
  let panStartPt = null;
  let panStartOff = null;

  const LINE_TOOLS = new Set([
    'add_bridge', 'ramp_tool', 'carve_pass', 'pinch_choke', 'draw_wall',
    'carve_ford', 'deepen_channel', 'move_island',
  ]);
  const POLYLINE_BASE_TOOLS = new Set([
    'draw_road', 'draw_wall', 'carve_ford', 'deepen_channel', 'carve_pass', 'pinch_choke', 'ramp_tool',
  ]);
  const STROKE_TOOLS = new Set(['brush', 'grove', 'erase_scenery', 'biome_brush', 'draw_road', 'paint_texture', 'add_pond', 'add_area']);

  function isPolylineTool() {
    if (POLYLINE_BASE_TOOLS.has(tool)) return true;
    if (tool === 'add_waypoints' && ($('ed-wp-kind')?.value || 'single') === 'path') return true;
    if (tool === 'stamp_landform' && (landformKind === 'ridge' || landformKind === 'canyon')) return true;
    if (tool === 'cavern' && (cavernMode === 'carve_tunnel' || cavernMode === 'carve_chasm')) return true;
    return false;
  }

  function isPocketTool() {
    return tool === 'stamp_landform' && landformKind === 'pocket';
  }

  function isLineTool() {
    if (LINE_TOOLS.has(tool)) return true;
    if (tool === 'cavern' && (cavernMode === 'carve_tunnel' || cavernMode === 'move_room' || cavernMode === 'carve_chasm')) return true;
    if (tool === 'stamp_landform') {
      const lf = catalog?.landforms?.find((x) => x.id === landformKind);
      return lf?.drag === 'line';
    }
    return false;
  }

  function isRadialDragTool() {
    if (tool === 'stamp_landform' && !isLineTool() && !isPocketTool()) return true;
    return false;
  }

  // Exact 1:1 JS match for Python studio_terrain.smooth_polyline (Chaikin corner-cutting)
  function smoothPolylineUv(pts, smoothing) {
    if (!pts || pts.length < 3 || smoothing <= 0.01) return (pts || []).slice();
    const s = Math.max(0, Math.min(1, smoothing));
    const passes = s < 0.35 ? 1 : (s < 0.72 ? 2 : 3);
    const w = 0.12 + 0.13 * s;
    let cur = pts.map((p) => ({ u: p.u, v: p.v }));
    for (let pass = 0; pass < passes; pass++) {
      const nxt = [cur[0]];
      for (let i = 0; i < cur.length - 1; i++) {
        const p0 = cur[i], p1 = cur[i + 1];
        if (i > 0) nxt.push({ u: p0.u * (1 - w) + p1.u * w, v: p0.v * (1 - w) + p1.v * w });
        if (i < cur.length - 2) nxt.push({ u: p0.u * w + p1.u * (1 - w), v: p0.v * w + p1.v * (1 - w) });
      }
      nxt.push(cur[cur.length - 1]);
      cur = nxt;
    }
    return cur;
  }

  function resetPolyline() {
    polyPts = [];
    polyPhase = 'idle';
    polyDragIdx = -1;
    polyDragMoved = false;
    syncPolyBar();
  }

  function syncPolyBar() {
    const bar = $('ed-poly-bar');
    if (!bar) return;
    const visible = active && polyPhase !== 'idle' && polyPts.length >= 1;
    bar.classList.toggle('hidden', !visible);
    if (!visible) return;
    const n = polyPts.length;
    const info = $('ed-poly-info');
    if (info) {
      info.textContent = polyPhase === 'chaining'
        ? `${n} pt${n === 1 ? '' : 's'} · Left-click next · Right-click to finish`
        : `${n} pts · Drag vertices or adjust smooth`;
    }
    $('ed-poly-smooth-wrap')?.classList.toggle('hidden', polyPhase !== 'review');
    $('ed-poly-more')?.classList.toggle('hidden', polyPhase !== 'review');
    $('ed-poly-apply')?.classList.toggle('hidden', polyPhase !== 'review');
    $('ed-poly-finish')?.classList.toggle('hidden', polyPhase !== 'chaining');
    if ($('ed-poly-finish')) $('ed-poly-finish').disabled = n < 2;
    if ($('ed-poly-smooth')) $('ed-poly-smooth').value = String(Math.round(polySmoothing * 100));
    if ($('ed-poly-smooth-out')) $('ed-poly-smooth-out').textContent = `${Math.round(polySmoothing * 100)}%`;
  }

  async function commitPolyline() {
    if (polyPts.length < 2) { resetPolyline(); renderCanvas(); return; }
    const pts = polyPts.map((p) => ({ u: p.u, v: p.v }));
    const sm = polySmoothing;
    resetPolyline();
    if (tool === 'draw_road') {
      await runAction('draw_road', { points: pts, smoothing: sm, style: $('ed-road-style')?.value || 'paved' });
    } else if (tool === 'add_waypoints') {
      await runAction('add_waypoints', { points: pts, name: $('ed-wp-name')?.value || 'Waypoint', link: true });
    } else if (tool === 'draw_wall') {
      await runAction('draw_wall', { points: pts, kind: $('ed-wall-kind')?.value || 'wall:men', gate: !!$('ed-wall-gate')?.checked });
    } else if (tool === 'stamp_landform') {
      await runAction('stamp_landform', {
        kind: landformKind,
        u: pts[0].u, v: pts[0].v, u1: pts[pts.length - 1].u, v1: pts[pts.length - 1].v,
        points: pts, smoothing: sm,
        radius: parseFloat($('ed-stamp-radius')?.value || '340'),
        intensity: parseFloat($('ed-stamp-int')?.value || '100') / 100,
      });
    } else if (tool === 'cavern') {
      await runAction('cavern_sculpt', {
        mode: cavernMode,
        u: pts[0].u, v: pts[0].v, u1: pts[pts.length - 1].u, v1: pts[pts.length - 1].v,
        points: pts, smoothing: sm,
        radius: parseFloat($('ed-world-radius')?.value || '220'),
      });
    } else {
      await runAction(tool, {
        u0: pts[0].u, v0: pts[0].v, u1: pts[pts.length - 1].u, v1: pts[pts.length - 1].v,
        points: pts, smoothing: sm,
        width: Math.max(95, parseFloat($('ed-radius')?.value || '150') * 0.8),
        height: Math.round(115 * (parseFloat($('ed-strength')?.value || '70') / 70)),
      });
    }
    renderCanvas();
  }

  function corridorWidthUnits() {
    if (tool === 'cavern') return Math.max(80, currentRadiusUnits() * 1.15);
    if (tool === 'stamp_landform') return Math.max(80, currentRadiusUnits() * 0.65);
    return Math.max(95, parseFloat($('ed-radius')?.value || '180') * 0.8);
  }

  function widthSliderForTool() {
    if (tool === 'grove' || tool === 'erase_scenery') return { id: 'ed-fol-radius', label: 'Brush radius' };
    if (tool === 'stamp_landform' && !isPocketTool()) return { id: 'ed-stamp-radius', label: 'Stamp size' };
    if (tool === 'biome_brush' || tool === 'cavern') return { id: 'ed-world-radius', label: tool === 'cavern' ? 'Cavern size' : 'Biome radius' };
    if (tool === 'paint_texture') return { id: 'ed-tex-radius', label: 'Texture brush' };
    if (tool === 'brush') return { id: 'ed-radius', label: 'Brush radius' };
    if (tool === 'pinch_choke') return { id: 'ed-radius', label: 'Pass width', isCorridor: true };
    if (tool === 'carve_pass' || tool === 'carve_ford' || tool === 'deepen_channel' || tool === 'ramp_tool') {
      return { id: 'ed-radius', label: 'Corridor width', isCorridor: true };
    }
    return null;
  }

  function isCorridorVisualTool() {
    if (tool === 'pinch_choke' || tool === 'carve_pass' || tool === 'carve_ford' || tool === 'deepen_channel' || tool === 'ramp_tool') return true;
    if (tool === 'stamp_landform' && (landformKind === 'canyon' || landformKind === 'ridge')) return true;
    if (tool === 'cavern' && (cavernMode === 'carve_tunnel' || cavernMode === 'carve_chasm')) return true;
    return false;
  }

  function currentRadiusUnits() {
    if (tool === 'stamp_landform') return parseFloat($('ed-stamp-radius')?.value || '340');
    if (tool === 'grove' || tool === 'erase_scenery') return parseFloat($('ed-fol-radius')?.value || '200');
    if (tool === 'biome_brush' || tool === 'cavern') return parseFloat($('ed-world-radius')?.value || '220');
    if (tool === 'paint_texture') return parseFloat($('ed-tex-radius')?.value || '160');
    return parseFloat($('ed-radius')?.value || '180');
  }

  function mirrorMode() { return $('ed-mirror')?.value || 'off'; }
  function angleRad() { return (parseFloat($('ed-angle')?.value || '0') * Math.PI) / 180; }

  function mirrorUvs(u, v) {
    return mirrorUvAngles(u, v, 0).map(([mu, mv]) => [mu, mv]);
  }

  function mirrorUvAngles(u, v, ang) {
    const mode = mirrorMode();
    const out = [[u, v, ang]];
    if (mode === 'off') return out;
    if (mode === '2way') out.push([1 - u, 1 - v, ang + Math.PI]);
    else if (mode === 'mirror_x') out.push([1 - u, v, Math.PI - ang]);
    else if (mode === 'mirror_y') out.push([u, 1 - v, -ang]);
    else if (mode === 'mirror_diag') out.push([1 - v, 1 - u, Math.PI * 0.5 - ang]);
    else if (mode === 'rotational') {
      const nBases = (edState?.editable_objects || []).filter((o) => o.kind === 'base').length;
      const k = Math.max(2, Math.min(8, nBases >= 2 ? nBases : 4));
      const du = u - 0.5, dy = v - 0.5;
      for (let i = 1; i < k; i++) {
        // World-space CCW rotation (matches Python studio_editor._raw_mirror_points to the pixel!)
        const th = (Math.PI * 2 * i) / k;
        const c = Math.cos(th), s = Math.sin(th);
        out.push([0.5 + du * c + dy * s, 0.5 - du * s + dy * c, ang + th]);
      }
    }
    return out;
  }

  function drawMirrorGuides(ctx, box) {
    const mode = mirrorMode();
    if (mode === 'off') return;
    ctx.save();
    ctx.strokeStyle = 'rgba(245, 194, 73, 0.28)';
    ctx.lineWidth = 1.2;
    ctx.setLineDash([6, 6]);
    const cx = box.x + box.w * 0.5, cy = box.y + box.h * 0.5;
    if (mode === 'mirror_x') {
      ctx.beginPath(); ctx.moveTo(cx, box.y); ctx.lineTo(cx, box.y + box.h); ctx.stroke();
    } else if (mode === 'mirror_y') {
      ctx.beginPath(); ctx.moveTo(box.x, cy); ctx.lineTo(box.x + box.w, cy); ctx.stroke();
    } else if (mode === 'mirror_diag') {
      ctx.beginPath(); ctx.moveTo(box.x, box.y + box.h); ctx.lineTo(box.x + box.w, box.y); ctx.stroke();
    } else {
      // 2way or N-way rotational: subtle center pivot crosshair
      ctx.beginPath();
      ctx.moveTo(cx - 18, cy); ctx.lineTo(cx + 18, cy);
      ctx.moveTo(cx, cy - 18); ctx.lineTo(cx, cy + 18);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.beginPath(); ctx.arc(cx, cy, 4, 0, Math.PI * 2);
      ctx.strokeStyle = 'rgba(245, 194, 73, 0.55)'; ctx.stroke();
    }
    ctx.restore();
  }

  function escapeHtml(s) {
    return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }

  // ------------------------------------------------------------------ CATALOG & UI BINDINGS
  async function loadCatalog() {
    if (catalog) return catalog;
    const res = await fetch('/api/editor/catalog');
    if (!res.ok) return null;
    catalog = await res.json();
    populateCatalogUi();
    return catalog;
  }

  function populateCatalogUi() {
    if (!catalog) return;
    // Lair select
    const lairSel = $('ed-lair-tpl');
    if (lairSel && !lairSel.options.length) {
      lairSel.innerHTML = catalog.lairs.map((l) => `<option value="${escapeHtml(l.template)}">${escapeHtml(l.label)}</option>`).join('');
    }
    // Bridge asset select
    const brSel = $('ed-bridge-tpl');
    if (brSel && brSel.options.length <= 1 && catalog.bridges) {
      brSel.innerHTML = '<option value="auto">Auto (by span)</option>'
        + catalog.bridges.map((b) => `<option value="${escapeHtml(b.template)}" title="${escapeHtml(b.hint)}">${escapeHtml(b.label)}</option>`).join('');
    }
    // Landform stamps grid
    const lfGrid = $('ed-landform-grid');
    if (lfGrid && !lfGrid.children.length) {
      lfGrid.innerHTML = catalog.landforms.map((lf) => (
        `<button type="button" class="ed-tool-btn" data-tool="stamp_landform" data-lf="${escapeHtml(lf.id)}" title="${escapeHtml(lf.hint)}">${escapeHtml(lf.label)}</button>`
      )).join('');
    }
    // Region dropdowns (foliage & biome)
    const regOpts = catalog.regions.map((r) => `<option value="${escapeHtml(r.id)}">${escapeHtml(r.name)}</option>`).join('');
    if ($('ed-foliage-region') && !$('ed-foliage-region').options.length) {
      $('ed-foliage-region').innerHTML = `<option value="">Match map region</option>${regOpts}`;
    }
    if ($('ed-biome-region') && !$('ed-biome-region').options.length) {
      $('ed-biome-region').innerHTML = regOpts;
    }
    // Multi-select dropdowns for Curated Scenes (Cultures & Types) + Asset Categories
    const cultureCounts = {};
    const kindCounts = {};
    Object.entries(catalog.scene_counts || {}).forEach(([kc, n]) => {
      const [k, c] = kc.split('|');
      if (c) cultureCounts[c] = (cultureCounts[c] || 0) + n;
      if (k) kindCounts[k] = (kindCounts[k] || 0) + n;
    });
    buildMultiSelect(
      'ed-ms-culture', 'Cultures',
      (catalog.scene_cultures || []).map((c) => ({ value: c, label: c[0].toUpperCase() + c.slice(1), count: cultureCounts[c] || 0 })),
      selectedCultures,
      () => { selectedSceneId = null; sceneVariant = null; fetchScenes(); },
    );
    buildMultiSelect(
      'ed-ms-kind', 'Types',
      (catalog.scene_kinds || []).map((k) => ({ value: k, label: k[0].toUpperCase() + k.slice(1), count: kindCounts[k] || 0 })),
      selectedKinds,
      () => { selectedSceneId = null; sceneVariant = null; fetchScenes(); },
    );
    const catCounts = {};
    (catalog.assets || []).forEach((a) => { catCounts[a.category] = (catCounts[a.category] || 0) + 1; });
    buildMultiSelect(
      'ed-ms-asset-cat', 'Categories',
      (catalog.asset_categories || Object.keys(catCounts)).map((cat) => ({ value: cat, label: cat, count: catCounts[cat] || 0 })),
      selectedAssetCats,
      () => renderAssetList($('ed-asset-search')?.value || ''),
    );
    fetchScenes();
    // Single asset list
    renderAssetList('');
    // Atmosphere buttons
    const atGrid = $('ed-atmo-grid');
    if (atGrid && !atGrid.children.length) {
      atGrid.innerHTML = catalog.atmospheres.map((a) => (
        `<button type="button" class="ed-atmo-btn ghost small-btn" data-atmo="${escapeHtml(a.id)}">${escapeHtml(a.label)}</button>`
      )).join('');
      atGrid.querySelectorAll('.ed-atmo-btn').forEach((btn) => {
        btn.onclick = () => runAction('set_atmosphere', { atmosphere: btn.dataset.atmo });
      });
    }
    wireToolButtons();
  }

  function closeAllMultiSelects(exceptId = null) {
    ['ed-ms-culture-pop', 'ed-ms-kind-pop', 'ed-ms-asset-cat-pop'].forEach((id) => {
      if (id !== exceptId) $(id)?.classList.add('hidden');
    });
  }

  function buildMultiSelect(prefix, title, options, selectedSet, onChange) {
    const btn = $(`${prefix}-btn`);
    const pop = $(`${prefix}-pop`);
    if (!btn || !pop) return;

    const refreshBtn = () => {
      const n = selectedSet.size;
      if (n === 0) {
        btn.textContent = `${title}: All`;
        btn.classList.remove('has-filter');
      } else if (n === 1) {
        const only = [...selectedSet][0];
        const opt = options.find((o) => o.value === only);
        btn.textContent = `${title}: ${opt ? opt.label : only}`;
        btn.classList.add('has-filter');
      } else {
        btn.textContent = `${title}: ${n} selected`;
        btn.classList.add('has-filter');
      }
    };

    const renderPop = () => {
      pop.innerHTML = `
        <div class="ed-ms-pop-head">
          <button type="button" class="ghost small-btn" data-ms-act="all">All</button>
          <button type="button" class="ghost small-btn" data-ms-act="clear">Clear</button>
        </div>
        <div class="ed-ms-pop-list">
          ${options.map((o) => `
            <label class="ed-ms-opt">
              <input type="checkbox" value="${escapeHtml(o.value)}" ${selectedSet.has(o.value) ? 'checked' : ''}>
              <span>${escapeHtml(o.label)}</span>
              ${o.count !== undefined ? `<em>${o.count}</em>` : ''}
            </label>`).join('')}
        </div>`;
      pop.querySelector('[data-ms-act="all"]').onclick = (e) => {
        e.stopPropagation();
        selectedSet.clear();
        renderPop();
        refreshBtn();
        onChange();
      };
      pop.querySelector('[data-ms-act="clear"]').onclick = (e) => {
        e.stopPropagation();
        selectedSet.clear();
        renderPop();
        refreshBtn();
        onChange();
      };
      pop.querySelectorAll('input[type="checkbox"]').forEach((cb) => {
        cb.onchange = (e) => {
          e.stopPropagation();
          if (cb.checked) selectedSet.add(cb.value);
          else selectedSet.delete(cb.value);
          refreshBtn();
          onChange();
        };
      });
    };

    btn.onclick = (e) => {
      e.stopPropagation();
      const willOpen = pop.classList.contains('hidden');
      closeAllMultiSelects(willOpen ? `${prefix}-pop` : null);
      if (willOpen) renderPop();
      pop.classList.toggle('hidden', !willOpen);
    };
    pop.onclick = (e) => e.stopPropagation();
    refreshBtn();
  }

  async function fetchScenes() {
    if (!catalog) return;
    const q = ($('ed-scene-search')?.value || '').trim();
    const qs = new URLSearchParams();
    if (selectedCultures.size) qs.set('cultures', [...selectedCultures].join(','));
    if (selectedKinds.size) qs.set('kinds', [...selectedKinds].join(','));
    if (q) qs.set('q', q);
    qs.set('limit', sceneViewAll ? '3500' : '80');
    try {
      const res = await fetch(`/api/editor/scenes?${qs.toString()}`);
      if (!res.ok) return;
      const data = await res.json();
      sceneMatches = data.items || [];
      if ($('ed-scene-count')) {
        $('ed-scene-count').textContent = `${data.total_matches} matches (${data.total_scenes} total)`;
      }
      if (!selectedSceneId || !sceneMatches.some((s) => s.id === selectedSceneId)) {
        selectedSceneId = sceneMatches.length ? sceneMatches[0].id : null;
      }
      renderSceneList(data.total_matches);
      if (tool === 'stamp_scene') syncAsset3DPreview();
    } catch (_) {}
  }

  function renderSceneList(totalMatches = sceneMatches.length) {
    const box = $('ed-scene-list');
    if (!box) return;
    box.classList.toggle('expanded', sceneViewAll);
    if ($('ed-scene-view-all')) {
      $('ed-scene-view-all').textContent = sceneViewAll ? 'Compact' : `View all (${totalMatches})`;
      $('ed-scene-view-all').classList.toggle('on', sceneViewAll);
    }
    if (!sceneMatches.length) {
      box.innerHTML = '<div class="muted small" style="padding:.4rem">No matching scenes — clear search or select more filters.</div>';
      return;
    }
    // Cap initial DOM nodes to 350 even in View All unless searching, with a Load More footer if huge
    const cap = sceneViewAll ? Math.min(sceneMatches.length, 450) : Math.min(sceneMatches.length, 80);
    const slice = sceneMatches.slice(0, cap);
    box.innerHTML = slice.map((s) => `
      <button type="button" class="ed-scene-item ${tool === 'stamp_scene' && selectedSceneId === s.id ? 'active' : ''}" data-sid="${escapeHtml(s.id)}">
        <div class="ed-scene-item-top">
          <span>${escapeHtml(s.label)}</span>
          <em class="muted small">${s.pieces} pcs · r${Math.round(s.radius)}u</em>
        </div>
        <div class="ed-scene-item-sub">${escapeHtml(s.summary || `${s.culture} ${s.kind}`)}</div>
      </button>`).join('')
      + (sceneMatches.length > cap
        ? `<div class="muted small" style="padding:.35rem;text-align:center">Showing ${cap} of ${totalMatches} matches — narrow with search or Cultures/Types filters</div>`
        : '');
    box.querySelectorAll('.ed-scene-item').forEach((btn) => {
      btn.onclick = () => {
        selectedSceneId = btn.dataset.sid;
        const sc = sceneMatches.find((x) => x.id === selectedSceneId);
        if (sc) {
          sceneVariant = sc.variant;
          if ($('ed-scene-var-lbl')) $('ed-scene-var-lbl').textContent = `#${sc.variant + 1}`;
        }
        setActiveTool('stamp_scene');
        renderSceneList(totalMatches);
        syncAsset3DPreview();
      };
    });
  }

  function renderAssetList(query) {
    const box = $('ed-asset-list');
    if (!box || !catalog) return;
    const tokens = (query || '').trim().toLowerCase().split(/\s+/).filter(Boolean);
    const list = catalog.assets.filter((a) => {
      if (selectedAssetCats.size && !selectedAssetCats.has(a.category)) return false;
      if (!tokens.length) return true;
      const blob = `${a.label} ${a.category} ${a.template}`.toLowerCase();
      return tokens.every((t) => blob.includes(t));
    });
    if ($('ed-asset-count')) {
      $('ed-asset-count').textContent = `${list.length} / ${catalog.assets.length} assets`;
    }
    box.classList.toggle('expanded', assetViewAll);
    if ($('ed-asset-view-all')) {
      $('ed-asset-view-all').textContent = assetViewAll ? 'Compact' : `View all (${catalog.assets.length})`;
      $('ed-asset-view-all').classList.toggle('on', assetViewAll);
    }
    box.innerHTML = list.map((a) => (
      `<button type="button" class="ed-asset-item ${tool === 'add_asset' && selectedAsset === a.template ? 'active' : ''}" data-tpl="${escapeHtml(a.template)}">`
      + `<span>${escapeHtml(a.label)}</span><em class="muted small">${escapeHtml(a.category)}</em></button>`
    )).join('') || '<div class="muted small" style="padding:.4rem">No matching assets.</div>';
    box.querySelectorAll('.ed-asset-item').forEach((b) => {
      b.onclick = () => {
        selectedAsset = b.dataset.tpl;
        setActiveTool('add_asset');
        renderAssetList($('ed-asset-search')?.value || '');
      };
    });
  }

  async function ensurePreview3D() {
    if (preview3d) return preview3d;
    if (preview3dLoading) return preview3dLoading;
    preview3dLoading = import('/static/asset_preview3d.js')
      .then((mod) => {
        preview3d = mod.mountAssetPreview({
          stageEl: $('ed-3d-stage'),
          titleEl: $('ed-3d-title'),
          metaEl: $('ed-3d-meta'),
          statusEl: $('ed-3d-status'),
        });
        return preview3d;
      })
      .catch(() => null);
    return preview3dLoading;
  }

  function resolveActivePreviewTarget() {
    // 1. Selected object on the map takes priority in Select mode
    if (tool === 'select' && selectedId) {
      const obj = (edState?.editable_objects || []).find((o) => o.id === selectedId);
      if (obj) {
        if (obj.kind === 'scene' && projectId) {
          return { mode: 'group', projectId, groupId: obj.id, label: obj.label, angle: obj.angle || 0 };
        }
        return { mode: 'template', template: obj.template, label: obj.label, angle: obj.angle || 0 };
      }
    }
    // 2. Active placement tools (before placing on the map!)
    if (tool === 'add_obj') {
      const tpl = addTpl === 'Player_Start' ? 'Player_1_Start' : addTpl;
      const lblMap = { Outpost: 'Outpost', Inn: 'Inn', SignalFire: 'Signal Fire', ShipWright: 'Port (ShipWright)', FarmTemplate: 'AI Farm Site', Player_1_Start: 'Player Fortress' };
      return { mode: 'template', template: tpl, label: lblMap[tpl] || tpl, angle: angleRad() };
    }
    if (tool === 'add_lair') {
      const sel = $('ed-lair-tpl');
      const tpl = sel?.value || 'WargLair';
      const lbl = sel?.selectedOptions?.[0]?.textContent || tpl;
      return { mode: 'template', template: tpl, label: lbl, angle: angleRad() };
    }
    if (tool === 'add_bridge') {
      const sel = $('ed-bridge-tpl');
      const raw = sel?.value || 'auto';
      const tpl = raw === 'auto' ? 'IronHillsBridge01' : raw;
      const lbl = raw === 'auto' ? 'Auto Bridge (Stone Span)' : (sel?.selectedOptions?.[0]?.textContent || tpl);
      return { mode: 'template', template: tpl, label: lbl, angle: 0 };
    }
    if (tool === 'add_asset' && selectedAsset) {
      const meta = (catalog?.assets || []).find((a) => a.template === selectedAsset);
      return { mode: 'template', template: selectedAsset, label: meta ? meta.label : selectedAsset, angle: angleRad() };
    }
    if (tool === 'stamp_scene' && selectedSceneId) {
      const sc = sceneMatches.find((s) => s.id === selectedSceneId);
      return { mode: 'scene', sceneId: selectedSceneId, label: sc ? sc.label : 'Curated Scene', angle: angleRad() };
    }
    if (tool === 'grove') {
      const sample = groveMode === 'trees' ? 'TreeShire01' : (groveMode === 'rocks' ? 'DarkRockGrey05' : 'OptBushLG06');
      const lbl = groveMode === 'trees' ? 'Grove Tree Brush' : (groveMode === 'rocks' ? 'Rock Scatter Brush' : 'Shrub & Cover Brush');
      return { mode: 'template', template: sample, label: lbl, angle: 0 };
    }
    return null;
  }

  async function syncAsset3DPreview(overrideTarget = null) {
    const card = $('ed-asset-3d-card');
    if (!card || !active) return;
    const target = overrideTarget || resolveActivePreviewTarget();
    if (!target) {
      card.classList.add('hidden');
      preview3d?.pause();
      lastPreviewKey = '';
      return;
    }
    card.classList.remove('hidden');
    $('ed-3d-body')?.classList.toggle('hidden', preview3dCollapsed);
    if (preview3dCollapsed) {
      if ($('ed-3d-title')) $('ed-3d-title').textContent = target.label || target.template || 'Selected Asset';
      preview3d?.pause();
      return;
    }
    const pv = await ensurePreview3D();
    if (!pv || !active) return;
    pv.resume();
    if (target.angle !== undefined) pv.setRotation(target.angle);
    const key = JSON.stringify([target.mode, target.template, target.sceneId, target.groupId]);
    if (key === lastPreviewKey) return;
    lastPreviewKey = key;
    if (target.mode === 'scene') {
      await pv.showScene(target.sceneId, target.label);
    } else if (target.mode === 'group') {
      await pv.showSceneGroup(target.projectId, target.groupId, target.label);
    } else {
      await pv.showTemplate(target.template, target.label);
    }
  }

  function setActiveTool(nextTool, extra = {}) {
    tool = nextTool;
    pendingBridgeA = null;
    resetPolyline();
    if (extra.tpl) addTpl = extra.tpl;
    if (extra.bmode) brushMode = extra.bmode;
    if (extra.gmode) groveMode = extra.gmode;
    if (extra.lf) landformKind = extra.lf;
    if (extra.cmode) cavernMode = extra.cmode;
    if (nextTool !== 'select') {
      selectedId = null;
      renderSelectedBox();
    }
    renderInspectBox();
    if (nextTool === 'paint_texture') texLoad(false);
    else if (tex.picking) tex.picking = '';
    if ($('ed-pocket-opts')) $('ed-pocket-opts').classList.toggle('hidden', !isPocketTool());
    syncAsset3DPreview();
    const toolHints = {
      add_bridge: 'Drag Bank A → Bank B (or click Bank A, then Bank B) to build the selected bridge asset.',
      ramp_tool: 'Drag A → B (or click-chain & right-click smooth) · Scroll wheel adjusts ramp width (Ctrl+Wheel zooms).',
      carve_pass: 'Drag A → B (or click-chain & right-click smooth) · Scroll wheel adjusts pass width (Ctrl+Wheel zooms).',
      pinch_choke: 'Draw the centerline down the open pass (drag or click-chain) · Twin ridges rise on both sides · Scroll wheel adjusts pass width!',
      carve_ford: 'Drag A → B across water (or click-chain & right-click smooth) · Scroll wheel adjusts ford width.',
      deepen_channel: 'Drag A → B (or click-chain & right-click smooth) · Scroll wheel adjusts channel width.',
      move_island: 'Click an island above water and drag it to a new ocean spot.',
      draw_road: 'Drag to sketch, or left-click chain points & right-click to edit road smoothing.',
      add_sound: 'Click to place the chosen point sound (the ring shows how far it is heard).',
      measure: 'Drag a line (or click one end, then the other) to measure it; hover for the ground\'s height.',
      add_waypoints: 'Click to place a waypoint (Path: click point after point, right-click, then Apply).',
      add_area: 'Drag a loop round the ground the area should cover.',
      draw_wall: 'Drag a straight line, or click corner after corner and right-click to finish (Enter builds it).',
      add_pond: 'Drag a loop round the ground that should hold the water (on higher ground than the map\'s own water).',
      paint_texture: 'Paint the chosen texture: click or drag · [ / ] or Shift+wheel resize · steep cliffs keep their cliff texture.',
      inspect: 'Click any object · Shift+click adds · drag a box for many · Ctrl+C / Ctrl+V copy & paste at the cursor · Del removes · Q/E turn.',
    };
    const lfHints = {
      canyon: 'Drag A → B, or left-click chain points & right-click to smooth a meandering canyon.',
      ridge: 'Drag A → B, or left-click chain points & right-click to smooth a curved mountain range.',
      pocket: 'Click to place (Q/E rotates opening), or drag from center toward where you want the fortified entrance to face.',
    };
    const cavernHints = {
      carve_hall: 'Click solid cavern rock to carve an asymmetric Moria hall.',
      carve_tunnel: 'Drag A → B, or left-click chain points & right-click to smooth a winding tunnel.',
      fill_wall: 'Click open cavern floor to seal it back into solid living rock.',
      carve_chasm: 'Click for a pit, drag A → B, or left-click chain & right-click to smooth an abyss rift.',
      move_room: 'Click inside an open chamber and drag to relocate it (auto-reconnects if detached).',
    };
    const hint = nextTool === 'cavern'
      ? cavernHints[cavernMode]
      : (nextTool === 'stamp_landform' ? lfHints[landformKind] : toolHints[nextTool]);
    if (hint && $('ed-status-msg')) $('ed-status-msg').textContent = hint;
    document.querySelectorAll('#editor-workbench .ed-tool-btn').forEach((b) => {
      let match = b.dataset.tool === tool;
      if (match && tool === 'add_obj') match = b.dataset.tpl === addTpl;
      if (match && tool === 'brush') match = b.dataset.bmode === brushMode;
      if (match && tool === 'grove') match = b.dataset.gmode === groveMode;
      if (match && tool === 'stamp_landform') match = b.dataset.lf === landformKind;
      if (match && tool === 'cavern') match = b.dataset.cmode === cavernMode;
      b.classList.toggle('active', match);
    });
    renderCanvas();
  }

  function wireToolButtons() {
    document.querySelectorAll('#editor-workbench .ed-tool-btn').forEach((b) => {
      if (b.dataset.wired) return;
      b.dataset.wired = '1';
      b.onclick = () => {
        setActiveTool(b.dataset.tool, {
          tpl: b.dataset.tpl,
          bmode: b.dataset.bmode,
          gmode: b.dataset.gmode,
          lf: b.dataset.lf,
          cmode: b.dataset.cmode,
        });
      };
    });
  }

  function switchEdTab(name) {
    document.querySelectorAll('.edtab').forEach((t) => t.classList.toggle('active', t.dataset.edtab === name));
    document.querySelectorAll('.edpanel').forEach((p) => p.classList.toggle('active', p.dataset.edpanel === name));
  }

  // ------------------------------------------------------------------ STATE & API CALLS
  function busyLabelFor(action, params = {}) {
    const map = {
      add_object: ['Placing object…', 'Grading pad & updating preview'],
      move_object: ['Moving object…', 'Re-sculpting pad & checking pathing'],
      rotate_object: ['Rotating object…', 'Updating orientation & preview'],
      delete_object: ['Removing object…', 'Healing ground & updating map'],
      swap_lair: ['Swapping lair…', 'Updating creep camp & preview'],
      swap_bridge: ['Swapping bridge…', 'Re-seating bridge deck & preview'],
      refit_farms: ['Refitting AI farms…', 'Placing buildable farm plots'],
      auto_fix_objectives: ['Fixing stranded objectives…', 'Nudging sites onto dry ground'],
      fix_all: ['Fixing up the map…', 'Reconnecting, rescuing sites, texturing cliffs, tidying'],
      fix_reconnect: ['Reconnecting fortresses…', 'Cutting a pass or a ramp'],
      fix_cliffs: ['Texturing cliffs…', 'Painting steep slopes'],
      fix_tidy: ['Tidying scenery…', 'Clearing water, cliffs and yards'],
      sculpt_brush: ['Sculpting terrain…', 'Blending slopes, textures & minimap'],
      stamp_landform: [`Stamping ${(params.kind || 'landform').replace('_', ' ')}…`, 'Integrating relief & re-texturing'],
      add_bridge: ['Building bridge…', 'Sculpting organic headlands & deck'],
      carve_pass: ['Carving valley pass…', 'Grading slopes & clearing corridor'],
      pinch_choke: ['Pinching chokepoint…', 'Raising twin flanking ridges'],
      ramp_tool: ['Grading ramp…', 'Smoothing climb slope & textures'],
      carve_ford: ['Building river ford…', 'Raising gravel shoal & grading banks'],
      deepen_channel: ['Deepening channel…', 'Carving riverbed & updating water'],
      draw_road: ['Laying road…', 'Placing paired road segments'],
      paint_grove: ['Painting foliage…', 'Scattering biome trees & shrubs'],
      erase_scenery: ['Erasing scenery…', 'Clearing selected foliage layers'],
      set_scenery_frequency: ['Adjusting map scenery…', 'Balancing trees, shrubs & rocks'],
      stamp_scene: ['Stamping scene…', 'Grading yard & placing props'],
      move_island: ['Relocating island…', 'Blending coastline & moving objects'],
      cavern_sculpt: ['Sculpting cavern…', 'Carving Moria halls & rock walls'],
      biome_brush: ['Painting biome…', 'Blending terrain textures'],
      paint_texture: ['Painting texture…', 'Blending the ground textures'],
      add_pond: ['Making the pond…', 'Carving its basin and filling it'],
      draw_wall: ['Building the wall…', 'Laying its pieces end to end'],
      add_waypoints: ['Placing…', 'Adding the waypoints'],
      add_area: ['Drawing the area…', 'Saving its outline'],
      set_global_biome: ['Swapping whole-map biome…', 'Re-texturing terrain & restyling flora'],
      set_atmosphere: ['Switching atmosphere…', 'Updating sky, lighting & weather'],
      set_water_level: ['Adjusting water level…', 'Updating shoreline & textures'],
      undo: ['Undoing edit…', 'Restoring previous map snapshot'],
      redo: ['Redoing edit…', 'Re-applying edit snapshot'],
      revert_edit: ['Reverting selected edit…', 'Replaying subsequent edits cleanly'],
      reset_all: ['Resetting map…', 'Restoring original unedited map'],
    };
    return map[action] || ['Applying edit…', 'Updating terrain, preview & minimap'];
  }

  function setBusy(on, title = 'Applying edit…', sub = 'Sculpting terrain & refreshing preview') {
    busy = on;
    $('ed-busy-dot')?.classList.toggle('hidden', !on);
    $('editor-topbar')?.classList.toggle('ed-working', on);
    $('viewer-frame')?.classList.toggle('ed-working', on);
    const ov = $('ed-working-overlay');
    if (ov) {
      if (on) {
        if ($('ed-working-title')) $('ed-working-title').textContent = title;
        if ($('ed-working-sub')) $('ed-working-sub').textContent = sub;
      }
      ov.classList.toggle('hidden', !on);
    }
  }

  async function refreshState() {
    if (!projectId || !enabled) return;
    setBusy(true, 'Loading Studio Editor…', 'Reading heightmap, textures & objects');
    try {
      const res = await fetch(`/api/projects/${projectId}/editor/state`);
      if (!res.ok) return;
      edState = await res.json();
      syncStateUi();
      renderCanvas();
    } finally {
      setBusy(false);
    }
  }

  async function runAction(action, params = {}) {
    if (!projectId || !enabled || busy) return null;
    const [bTitle, bSub] = busyLabelFor(action, params);
    setBusy(true, bTitle, bSub);
    try {
      const res = await fetch(`/api/projects/${projectId}/editor/apply`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          action,
          params: {
            ...params,
            mirror: mirrorMode(),
            protect_bases: $('ed-protect')?.checked !== false,
          },
        }),
      });
      if (!res.ok) {
        let msg = await res.text();
        try { msg = JSON.parse(msg).detail || msg; } catch (_) {}
        if ($('ed-status-msg')) $('ed-status-msg').textContent = msg;
        host?.toast?.(`Editor: ${msg}`, true);
        return null;
      }
      const data = await res.json();
      edState = data;
      syncStateUi();
      host?.onEdited?.(data);
      scheduleTacticsRefresh();
      renderCanvas();
      if (insp.sel.length && !String(action).startsWith('inspect_')) inspRefresh();
      return data;
    } catch (err) {
      host?.toast?.(`Editor error: ${err}`, true);
      return null;
    } finally {
      setBusy(false);
    }
  }

  function scheduleTacticsRefresh() {
    clearTimeout(tacticsTimer);
    tacticsTimer = setTimeout(() => { host?.refreshTactics?.(); }, 950);
  }

  function syncStateUi() {
    if (!edState) return;
    texLoad(false);
    lightLoad();
    markersList();
    soundLoad();
    $('ed-undo').disabled = !edState.can_undo;
    $('ed-redo').disabled = !edState.can_redo;
    $('ed-undo').title = edState.undo_label ? `Undo: ${edState.undo_label} (Ctrl+Z)` : 'Nothing to undo';
    $('ed-redo').title = edState.redo_label ? `Redo: ${edState.redo_label} (Ctrl+Y)` : 'Nothing to redo';

    // Guardrail pill & quick fixes
    const gr = edState.guardrail || {};
    const pill = $('ed-gr-pill');
    const fixes = $('ed-gr-fixes');
    if (pill) {
      if (gr.connected && !gr.stranded_count) {
        pill.className = 'ed-gr-pill ok';
        pill.textContent = `✓ Bases connected · ${Math.round((gr.start_buildable || 0) * 100)}% yard buildable`;
        fixes?.classList.add('hidden');
      } else {
        pill.className = 'ed-gr-pill warn';
        pill.textContent = `⚠ ${(gr.warnings && gr.warnings[0]) || 'Connectivity warning'}`;
        fixes?.classList.remove('hidden');
        $('ed-fix-pass')?.classList.toggle('hidden', !!gr.connected);
        $('ed-fix-connect')?.classList.toggle('hidden', !!gr.connected);
        $('ed-fix-bridge')?.classList.toggle('hidden', !!gr.connected);
        $('ed-fix-stranded')?.classList.toggle('hidden', !(gr.stranded_count > 0));
      }
    }
    if ($('ed-status-msg')) $('ed-status-msg').textContent = edState.message || '';

    // Budgets
    const bud = edState.budgets || {};
    const tEl = $('ed-bud-trees'), sEl = $('ed-bud-shrubs');
    // red once the game drops some (at its limit), amber close to it: a forged map fills to about 95% on purpose
    const mark = (el, n, cap) => {
      if (!el) return;
      el.textContent = n;
      el.parentElement.classList.toggle('over', n >= cap);
      el.parentElement.classList.toggle('near', n < cap && n >= cap * 0.9);
    };
    mark(tEl, bud.trees || 0, bud.tree_cap || 1200);
    mark(sEl, bud.shrubs || 0, bud.shrub_cap || 2000);
    const folBud = $('ed-fol-budgets');
    if (folBud) {
      const tPct = Math.min(100, Math.round(((bud.trees || 0) / (bud.tree_cap || 1200)) * 100));
      const sPct = Math.min(100, Math.round(((bud.shrubs || 0) / (bud.shrub_cap || 2000)) * 100));
      const tint = (pct, ok) => (pct >= 100 ? '#d9534f' : pct >= 90 ? '#e0a83a' : ok);
      folBud.innerHTML = `
        <div class="ed-meter"><span>Trees (${bud.trees || 0} / ${bud.tree_cap || 1200})</span><div class="ed-bar"><i style="width:${tPct}%;background:${tint(tPct, '#58a65c')}"></i></div></div>
        <div class="ed-meter"><span>Shrubs (${bud.shrubs || 0} / ${bud.shrub_cap || 2000})</span><div class="ed-bar"><i style="width:${sPct}%;background:${tint(sPct, '#58a65c')}"></i></div></div>`;
    }

    // Global Scenery Frequency sliders (Trees, Shrubs, Rocks)
    const sf = edState.scenery_freq || {};
    for (const cat of ['trees', 'shrubs', 'rocks']) {
      const info = sf[cat];
      const inp = $(`ed-freq-${cat}`);
      const out = $(`ed-freq-${cat}-out`);
      if (info && inp && out) {
        inp.value = String(info.pct);
        inp.dataset.ref = String(info.ref || info.base || 100);
        inp.dataset.cap = String(info.cap || 1200);
        out.textContent = `${info.pct}% (${info.count})`;
      }
    }

    // Chronological Edit History Log (Left Panel)
    renderHistoryLog();

    // Water controls
    if ($('ed-water-on')) $('ed-water-on').checked = !!edState.has_water;
    if ($('ed-water-lvl')) $('ed-water-lvl').disabled = !edState.has_water;
    if ($('ed-water-lvl') && edState.water_level != null) {
      const zMin = Math.max(2, Math.floor((edState.z_range?.[0] ?? 0) - 5));
      const zMax = Math.max(120, Math.ceil((edState.z_range?.[1] ?? 180) + 15));
      $('ed-water-lvl').min = zMin;
      $('ed-water-lvl').max = zMax;
      $('ed-water-lvl').value = Math.round(edState.water_level);
      if ($('ed-water-out')) $('ed-water-out').textContent = `${Math.round(edState.water_level)}u`;
    }
    // Atmosphere active highlight
    document.querySelectorAll('#ed-atmo-grid .ed-atmo-btn').forEach((b) => {
      b.classList.toggle('active', b.dataset.atmo === edState.atmosphere);
    });
    // Enable/dim realm-specific cards & buttons cleanly
    const isBelow = !!edState.below;
    $('ed-cavern-card')?.classList.toggle('ed-highlight-card', isBelow);
    $('ed-cavern-card')?.classList.toggle('ed-dim-card', !isBelow);
    document.querySelectorAll('#ed-cavern-card .ed-tool-btn').forEach((b) => { b.disabled = !isBelow; });
    const islandDisabled = isBelow || !edState.has_water;
    $('ed-island-card')?.classList.toggle('ed-dim-card', islandDisabled);
    document.querySelectorAll('#ed-island-card .ed-tool-btn').forEach((b) => { b.disabled = islandDisabled; });
    // Surface-only controls disabled cleanly on Underground maps so Moria stays intact
    $('ed-landforms-card')?.classList.toggle('ed-dim-card', isBelow);
    document.querySelectorAll('#ed-landforms-card .ed-tool-btn').forEach((b) => { b.disabled = isBelow; });
    $('ed-water-card')?.classList.toggle('ed-dim-card', isBelow);
    if ($('ed-water-on')) $('ed-water-on').disabled = isBelow;
    if ($('ed-water-apply')) $('ed-water-apply').disabled = isBelow;
    if ($('ed-water-lvl')) $('ed-water-lvl').disabled = isBelow || !edState.has_water;
    document.querySelectorAll('[data-bmode="carve_water"], [data-tool="carve_ford"], [data-tool="deepen_channel"], [data-tpl="ShipWright"]').forEach((b) => {
      b.disabled = isBelow;
    });
    // If active tool became disabled on realm change, fall back safely to Select
    const activeBtn = document.querySelector('#editor-workbench .ed-tool-btn.active');
    if (activeBtn && activeBtn.disabled) setActiveTool('select');

    // Keep selectedId valid
    if (selectedId && !(edState.editable_objects || []).some((o) => o.id === selectedId)) {
      selectedId = null;
    }
    renderSelectedBox();
  }

  function renderHistoryLog() {
    const list = $('ed-hist-list');
    if (!list || !edState) return;
    const entries = edState.history || [];
    if ($('ed-hist-count')) $('ed-hist-count').textContent = String(entries.length);
    const baseRow = `
      <div class="ed-hist-item base-row">
        <div class="ed-hist-meta">
          <span class="ed-hist-name"><span class="ed-hist-seq">0</span>Original Map</span>
          <span class="ed-hist-sub">Pre-edit baseline</span>
        </div>
        ${entries.length ? '<button type="button" class="ghost small-btn ed-hist-revert" id="ed-hist-reset-btn" title="Revert all edits back to original">Reset</button>' : ''}
      </div>`;
    const rows = entries.map((e, idx) => `
      <div class="ed-hist-item ${idx === entries.length - 1 ? 'latest' : ''}" data-eid="${e.id}" title="${escapeHtml(e.summary || e.label)}">
        <div class="ed-hist-meta">
          <span class="ed-hist-name"><span class="ed-hist-seq">#${e.seq}</span>${escapeHtml(e.label)}</span>
          <span class="ed-hist-sub">${escapeHtml(e.time || '')}${e.summary ? ` · ${escapeHtml(e.summary)}` : ''}</span>
        </div>
        <button type="button" class="ghost small-btn ed-hist-revert" data-revert-id="${e.id}" title="Revert ONLY this edit (#${e.seq})">Revert</button>
      </div>`).join('');
    list.innerHTML = baseRow + rows;
    $('ed-hist-reset-btn')?.addEventListener('click', () => runAction('reset_all'));
    list.querySelectorAll('[data-revert-id]').forEach((btn) => {
      btn.onclick = () => runAction('revert_edit', { entry_id: parseInt(btn.dataset.revertId, 10) });
    });
    list.scrollTop = list.scrollHeight;
  }

  function renderSelectedBox() {
    const box = $('ed-selected-box');
    if (!box) return;
    const obj = (edState?.editable_objects || []).find((o) => o.id === selectedId);
    if (!obj) {
      box.classList.add('hidden');
      box.innerHTML = '';
      syncAsset3DPreview();
      return;
    }
    box.classList.remove('hidden');
    const deg = Math.round((((obj.angle || 0) * 180) / Math.PI + 360) % 360);
    let extra = '';
    if (obj.kind === 'lair' && catalog?.lairs) {
      const opts = catalog.lairs.map((l) => `<option value="${escapeHtml(l.template)}" ${l.template === obj.template ? 'selected' : ''}>${escapeHtml(l.label)}</option>`).join('');
      extra = `<div class="ed-inline-row" style="margin-top:.35rem"><select id="ed-sel-swap-lair">${opts}</select><button type="button" id="ed-sel-swap-btn" class="ghost small-btn">Swap Lair</button></div>`;
    } else if (obj.kind === 'bridge' && catalog?.bridges) {
      const opts = catalog.bridges.map((b) => `<option value="${escapeHtml(b.template)}" ${b.template === obj.template ? 'selected' : ''}>${escapeHtml(b.label)}</option>`).join('');
      extra = `<div class="ed-inline-row" style="margin-top:.35rem"><select id="ed-sel-swap-bridge">${opts}</select><button type="button" id="ed-sel-swap-bridge-btn" class="ghost small-btn">Swap Style</button></div>`;
    } else if (obj.kind === 'base') {
      const nBases = (edState.editable_objects || []).filter((o) => o.kind === 'base').length;
      extra = `<div class="ed-inline-row" style="margin-top:.35rem"><button type="button" id="ed-sel-refit-btn" class="ghost small-btn">Refit AI Farms Here</button></div>
        <div class="muted small" style="margin-top:.3rem">${nBases > 2
          ? 'Drag to move it (its yard is graded again). Removing it renumbers the other players.'
          : 'A skirmish map needs at least 2 fortresses: add another (+ Fortress) before removing this one.'}</div>`;
    }
    const canDel = obj.kind !== 'base' || (edState.editable_objects || []).filter((o) => o.kind === 'base').length > 2;
    box.innerHTML = `
      <div class="ed-sel-head">
        <strong>${escapeHtml(obj.label)}</strong>
        <span class="muted small">${obj.x}, ${obj.y}</span>
      </div>
      <div class="ed-inline-row" style="margin-top:.35rem">
        <label class="ed-inline-ctrl" style="flex:1"><span>Angle <b id="ed-sel-ang-out">${deg}&deg;</b></span>
          <input type="range" id="ed-sel-ang" min="0" max="355" step="5" value="${deg}">
        </label>
        ${canDel ? `<button type="button" id="ed-sel-del" class="ghost small-btn danger">${obj.kind === 'base' ? 'Remove fortress' : 'Delete'}</button>` : ''}
      </div>
      ${extra}`;

    const angInput = $('ed-sel-ang');
    if (angInput) {
      angInput.oninput = () => {
        if ($('ed-sel-ang-out')) $('ed-sel-ang-out').textContent = `${angInput.value}°`;
        preview3d?.setRotation((parseFloat(angInput.value) * Math.PI) / 180);
      };
      angInput.onchange = () => runAction('rotate_object', { id: obj.id, angle: (parseFloat(angInput.value) * Math.PI) / 180 });
    }
    if ($('ed-sel-del')) $('ed-sel-del').onclick = () => runAction('delete_object', { id: obj.id });
    if ($('ed-sel-swap-lair')) {
      $('ed-sel-swap-lair').onchange = () => {
        const sel = $('ed-sel-swap-lair');
        syncAsset3DPreview({ mode: 'template', template: sel.value, label: sel.selectedOptions?.[0]?.textContent || sel.value, angle: obj.angle || 0 });
      };
    }
    if ($('ed-sel-swap-btn')) {
      $('ed-sel-swap-btn').onclick = () => runAction('swap_lair', { id: obj.id, template: $('ed-sel-swap-lair').value });
    }
    if ($('ed-sel-swap-bridge')) {
      $('ed-sel-swap-bridge').onchange = () => {
        const sel = $('ed-sel-swap-bridge');
        syncAsset3DPreview({ mode: 'template', template: sel.value, label: sel.selectedOptions?.[0]?.textContent || sel.value, angle: obj.angle || 0 });
      };
    }
    if ($('ed-sel-swap-bridge-btn')) {
      $('ed-sel-swap-bridge-btn').onclick = () => runAction('swap_bridge', { id: obj.id, template: $('ed-sel-swap-bridge').value });
    }
    if ($('ed-sel-refit-btn')) {
      $('ed-sel-refit-btn').onclick = () => runAction('refit_farms', { id: obj.id, count: parseInt($('ed-refit-count')?.value || '6', 10) });
    }
    syncAsset3DPreview();
  }

  function baseImgBox() {
    return host?.planImgBox?.() || { x: 0, y: 0, w: 1, h: 1 };
  }

  function clampPan() {
    const frame = $('viewer-frame');
    if (!frame || zoom <= 1.001) {
      zoom = 1.0;
      panX = 0.0;
      panY = 0.0;
      return;
    }
    const fw = Math.max(1, frame.clientWidth);
    const fh = Math.max(1, frame.clientHeight);
    const base = baseImgBox();
    const minX = Math.min(base.x, fw - (base.x + base.w) * zoom);
    const maxX = Math.max(0, base.x) - base.x * zoom;
    const minY = Math.min(base.y, fh - (base.y + base.h) * zoom);
    const maxY = Math.max(0, base.y) - base.y * zoom;
    panX = Math.max(Math.min(minX, maxX), Math.min(Math.max(minX, maxX), panX));
    panY = Math.max(Math.min(minY, maxY), Math.min(Math.max(minY, maxY), panY));
  }

  function applyZoomTransform() {
    clampPan();
    const img = $('view-preview');
    if (img) {
      if (active && zoom > 1.001) {
        img.style.transformOrigin = '0 0';
        img.style.transform = `translate(${panX.toFixed(1)}px, ${panY.toFixed(1)}px) scale(${zoom.toFixed(4)})`;
      } else {
        img.style.transform = '';
      }
    }
    const lbl = $('ed-zoom-reset');
    if (lbl) lbl.textContent = `${zoom === 1 ? '1' : zoom.toFixed(1).replace(/\.0$/, '')}×`;
    if ($('ed-zoom-out')) $('ed-zoom-out').disabled = zoom <= 1.001;
    if ($('ed-zoom-in')) $('ed-zoom-in').disabled = zoom >= 3.99;
  }

  function setZoom(nextZoom, anchorX = null, anchorY = null) {
    const frame = $('viewer-frame');
    if (!frame) return;
    const clamped = Math.max(1.0, Math.min(4.0, Math.round(nextZoom * 20) / 20));
    const oldZoom = zoom;
    if (clamped <= 1.001) {
      zoom = 1.0;
      panX = 0.0;
      panY = 0.0;
    } else {
      const ax = anchorX !== null ? anchorX : frame.clientWidth * 0.5;
      const ay = anchorY !== null ? anchorY : frame.clientHeight * 0.5;
      const ratio = clamped / oldZoom;
      panX = ax - (ax - panX) * ratio;
      panY = ay - (ay - panY) * ratio;
      zoom = clamped;
    }
    applyZoomTransform();
    if (active) renderCanvas();
  }

  function viewBox() {
    const base = baseImgBox();
    return {
      x: base.x * zoom + panX,
      y: base.y * zoom + panY,
      w: base.w * zoom,
      h: base.h * zoom,
    };
  }

  function rawPlanUv(e) {
    if (e && e._uv3d) return e._uv3d.slice();
    const frame = $('viewer-frame')?.getBoundingClientRect();
    const box = viewBox();
    if (!frame || !box || !box.w || !box.h) return [0.5, 0.5];
    return [
      (e.clientX - frame.left - box.x) / box.w,
      (e.clientY - frame.top - box.y) / box.h,
    ];
  }

  function clampedPlanUv(e) {
    const [u, v] = rawPlanUv(e);
    return [Math.max(0, Math.min(1, u)), Math.max(0, Math.min(1, v))];
  }

  function placementKindFor(t, tpl) {
    if (t === 'add_obj') {
      if (tpl === 'Player_Start') return 'base';
      if (tpl === 'ShipWright') return 'port';
      if (tpl === 'FarmTemplate') return 'farm';
      return 'site';
    }
    if (t === 'add_lair') return 'lair';
    if (t === 'add_asset') return (tpl === 'RuinedTower') ? 'site' : 'asset';
    if (t === 'stamp_scene') return ($('ed-scene-kind')?.value === 'dock') ? 'dock' : 'scene';
    return null;
  }

  function gridCodeAt(u, v) {
    const pg = edState?.play_grid;
    if (!pg || !pg.rows || !pg.size) return '0';
    const sz = pg.size;
    const gr = Math.max(0, Math.min(sz - 1, Math.floor(v * sz)));
    const gc = Math.max(0, Math.min(sz - 1, Math.floor(u * sz)));
    return pg.rows[gr]?.[gc] || '0';
  }

  function gapCodeAt(u, v) {
    const pg = edState?.play_grid;
    if (!pg || !pg.gap_rows || !pg.size) return '0';
    const sz = pg.size;
    const gr = Math.max(0, Math.min(sz - 1, Math.floor(v * sz)));
    const gc = Math.max(0, Math.min(sz - 1, Math.floor(u * sz)));
    return pg.gap_rows[gr]?.[gc] || '0';
  }

  // Exact 1:1 client-side match for studio_terrain.add_bridge_between + studio_editor.add_bridge
  // so the UI NEVER shows green for a bridge that the backend will reject!
  function checkBridgeLocal(aUv, bUv, reqTpl = 'auto') {
    const ex = edState?.extent?.[0] || 4000;
    const ey = edState?.extent?.[1] || 4000;
    const edge = 60.0;
    const MAX_SPAN = 1800.0;
    const MAX_GAP = 1550.0;
    const SHORE_SEARCH = 560.0;
    let ax = aUv[0] * ex, ay = (1 - aUv[1]) * ey;
    let bx = bUv[0] * ex, by = (1 - bUv[1]) * ey;
    const rawL = Math.hypot(bx - ax, by - ay);
    const toUv = (wx, wy) => [wx / Math.max(1, ex), 1 - wy / Math.max(1, ey)];
    const inPlay = (wx, wy) => wx >= edge && wx <= ex - edge && wy >= edge && wy <= ey - edge;

    const pickKit = (gapW) => {
      const kitList = catalog?.bridges || [];
      let k = kitList.find((x) => x.template === reqTpl);
      if (!k) {
        const autoTpl = (!edState?.below && gapW <= 235) ? 'ShireBridge' : 'IronHillsBridge01';
        k = kitList.find((x) => x.template === autoTpl) || {
          template: autoTpl,
          label: autoTpl === 'ShireBridge' ? 'Shire Arched Bridge' : 'Iron Hills Stone Bridge',
          length: autoTpl === 'ShireBridge' ? 258 : 474,
          width: autoTpl === 'ShireBridge' ? 124 : 167,
        };
      }
      return k;
    };

    const fail = (reason, spanU = rawL, kit = pickKit(rawL)) => ({
      ok: false, reason, spanU, gapW: spanU,
      snappedA: aUv, snappedB: bUv, deckA: aUv, deckB: bUv,
      width: kit.width || 167, label: kit.label || 'Bridge',
      template: kit.template || 'IronHillsBridge01', isShire: kit.template === 'ShireBridge',
      usedHeadlands: false,
    });

    if (rawL < 60) return fail('Drag or click Bank B across water (min 60u)');
    if (rawL > MAX_SPAN) return fail(`Crossing too wide (${Math.round(rawL)}u > ${MAX_SPAN}u)`);
    if (!inPlay(ax, ay) || !inPlay(bx, by)) return fail('Both bridge banks must stay inside playable map');

    const hasGapGrid = Boolean(edState?.play_grid?.gap_rows?.length);
    const isGap = (wx, wy) => hasGapGrid && gapCodeAt(wx / ex, 1 - wy / ey) === '1';
    const isDry = (wx, wy) => !hasGapGrid || gapCodeAt(wx / ex, 1 - wy / ey) === '0';

    let ux = (bx - ax) / rawL, uy = (by - ay) / rawL;
    if (isGap(ax, ay)) {
      let found = null;
      for (let step = 15; step <= SHORE_SEARCH; step += 15) {
        const tx = ax - ux * step, ty = ay - uy * step;
        if (!inPlay(tx, ty)) break;
        if (isDry(tx, ty)) {
          const tx2 = tx - ux * 40, ty2 = ty - uy * 40;
          found = (inPlay(tx2, ty2) && isDry(tx2, ty2)) ? [tx2, ty2] : [tx, ty];
          break;
        }
      }
      if (!found) return fail('No dry land behind Bank A — start closer to shore');
      ax = found[0]; ay = found[1];
    }
    if (isGap(bx, by)) {
      let found = null;
      for (let step = 15; step <= SHORE_SEARCH; step += 15) {
        const tx = bx + ux * step, ty = by + uy * step;
        if (!inPlay(tx, ty)) break;
        if (isDry(tx, ty)) {
          const tx2 = tx + ux * 40, ty2 = ty + uy * 40;
          found = (inPlay(tx2, ty2) && isDry(tx2, ty2)) ? [tx2, ty2] : [tx, ty];
          break;
        }
      }
      if (!found) return fail('No dry land behind Bank B — end closer to shore');
      bx = found[0]; by = found[1];
    }

    const L = Math.hypot(bx - ax, by - ay);
    if (L > MAX_SPAN) return fail(`Dry banks too far apart (${Math.round(L)}u > ${MAX_SPAN}u)`, L);
    ux = (bx - ax) / L; uy = (by - ay) / L;

    // Dominant contiguous water/chasm gap along A -> B (matches Python!)
    const samples = [];
    for (let s = 0; s <= L + 1; s += 10) samples.push(s);
    const intervals = [];
    let runS = -1;
    for (let i = 0; i < samples.length; i++) {
      const w = isGap(ax + ux * samples[i], ay + uy * samples[i]);
      if (w && runS < 0) runS = i;
      else if (!w && runS >= 0) { intervals.push([runS, i - 1]); runS = -1; }
    }
    if (runS >= 0) intervals.push([runS, samples.length - 1]);

    let g0 = L * 0.27, g1 = L * 0.73;
    if (intervals.length) {
      const merged = [intervals[0]];
      for (let i = 1; i < intervals.length; i++) {
        const prev = merged[merged.length - 1];
        if (samples[intervals[i][0]] - samples[prev[1]] <= 30) prev[1] = intervals[i][1];
        else merged.push(intervals[i]);
      }
      let best = merged[0], bestW = -1, bestDist = 1e9;
      for (const iv of merged) {
        const w = samples[iv[1]] - samples[iv[0]];
        const md = Math.abs(0.5 * (samples[iv[0]] + samples[iv[1]]) - 0.5 * L);
        if (w > bestW || (w === bestW && md < bestDist)) { best = iv; bestW = w; bestDist = md; }
      }
      g0 = samples[best[0]];
      g1 = samples[best[1]] + 10;
    }
    const gapW = Math.max(40, g1 - g0);
    const kit = pickKit(gapW);
    if (gapW > MAX_GAP) return fail(`Open water gap too wide (${Math.round(gapW)}u > ${MAX_GAP}u)`, L, kit);

    const sc = Math.max(0.85, Math.min(1.24, gapW / (0.68 * kit.length)));
    const deckLen = kit.length * sc;
    const deckWid = kit.width * sc;
    const half = deckLen * 0.5;
    const mid = 0.5 * (g0 + g1);
    const cx = ax + ux * mid, cy = ay + uy * mid;
    const dax = cx - ux * half, day = cy - uy * half;
    const dbx = cx + ux * half, dby = cy + uy * half;
    const usedHeadlands = gapW > 0.82 * deckLen;

    // Exact fortress clearance & bridge overlap check matching studio_editor.py!
    const baseClear = Math.min(165, Math.min(ex, ey) * 0.11);
    const objs = edState?.editable_objects || [];
    for (const o of objs) {
      if (o.kind === 'base') {
        const dMin = Math.min(
          Math.hypot(cx - o.x, cy - o.y),
          Math.hypot(dax - o.x, day - o.y),
          Math.hypot(dbx - o.x, dby - o.y),
        );
        if (dMin < baseClear) {
          return {
            ok: false, reason: `Too close to Player ${o.player || ''} fortress (keep ${Math.round(baseClear)}u clear)`,
            spanU: L, gapW, snappedA: toUv(ax, ay), snappedB: toUv(bx, by),
            deckA: toUv(dax, day), deckB: toUv(dbx, dby), cx, cy, deckLen, width: deckWid,
            label: kit.label, template: kit.template, isShire: kit.template === 'ShireBridge', usedHeadlands,
          };
        }
      } else if (o.kind === 'bridge') {
        if (Math.hypot(cx - o.x, cy - o.y) < 110) {
          return {
            ok: false, reason: 'Overlaps an existing bridge',
            spanU: L, gapW, snappedA: toUv(ax, ay), snappedB: toUv(bx, by),
            deckA: toUv(dax, day), deckB: toUv(dbx, dby), cx, cy, deckLen, width: deckWid,
            label: kit.label, template: kit.template, isShire: kit.template === 'ShireBridge', usedHeadlands,
          };
        }
      }
    }

    return {
      ok: true,
      reason: usedHeadlands
        ? `${kit.label} + smooth headlands · ${Math.round(L)}u`
        : `${kit.label} · ${Math.round(deckLen)}u`,
      spanU: L, gapW,
      snappedA: toUv(ax, ay), snappedB: toUv(bx, by),
      deckA: toUv(dax, day), deckB: toUv(dbx, dby),
      cx, cy, deckLen, width: deckWid, scale: sc,
      angle: Math.atan2(-ux, uy),
      label: kit.label, template: kit.template, isShire: kit.template === 'ShireBridge',
      usedHeadlands,
    };
  }

  function checkSpotLocal(kind, tpl, u, v, excludeId = null) {
    if (u < 0 || u > 1 || v < 0 || v > 1) return { ok: false, reason: 'Outside playable map boundary' };
    const ex = edState?.extent?.[0] || 4000;
    const ey = edState?.extent?.[1] || 4000;
    const wx = u * ex, wy = (1 - v) * ey;
    const insets = edState?.edge_insets || {};
    const inset = insets[kind] ?? insets.site ?? 240;
    if (wx < inset || wx > ex - inset || wy < inset || wy > ey - inset) {
      return { ok: false, reason: `Too close to map edge (${Math.round(inset)}u border)` };
    }
    if (kind === 'port' || tpl === 'ShipWright') {
      if (edState?.below) return { ok: false, reason: 'Ports are Surface only' };
      if (!edState?.has_water) return { ok: false, reason: 'Ports require water on map' };
      // Search nearby cells in play_grid for a shoreline cell ('5')
      const pg = edState?.play_grid;
      if (pg?.rows?.length) {
        const sz = pg.size;
        const gr0 = Math.floor(v * sz), gc0 = Math.floor(u * sz);
        const rad = Math.max(3, Math.ceil((550 / ex) * sz));
        let foundShore = false;
        for (let dr = -rad; dr <= rad && !foundShore; dr++) {
          for (let dc = -rad; dc <= rad && !foundShore; dc++) {
            const rr = gr0 + dr, cc = gc0 + dc;
            if (rr >= 0 && rr < sz && cc >= 0 && cc < sz && pg.rows[rr][cc] === '5') foundShore = true;
          }
        }
        if (!foundShore) return { ok: false, reason: 'Move closer to a lake or sea shoreline' };
      }
      return { ok: true, reason: 'Snaps to shoreline' };
    }
    const code = gridCodeAt(u, v);
    if (code === '4') return { ok: false, reason: 'Too close to map border' };
    if (code === '3') return { ok: false, reason: edState?.below ? 'Blocked: cavern rock / chasm' : 'Blocked: impassable cliff / rock' };
    const isShoreAsset = tpl === 'LB_LightHouse' || tpl === 'LBBoatRepairShack' || tpl === 'ElvenShipwreck01' || tpl === 'ShireMill' || kind === 'dock';
    if (!isShoreAsset && (code === '2' || code === '5')) {
      return { ok: false, reason: 'Blocked: water or shoreline' };
    }
    // Quick clearance against existing fortresses & sites/lairs
    const span = Math.min(ex, ey);
    const baseClear = (kind === 'site' || kind === 'lair') ? Math.min(480, span * 0.19) : (kind === 'base' ? Math.min(850, span * 0.32) : 0);
    const siteSep = Math.min(220, span * 0.10);
    for (const o of (edState?.editable_objects || [])) {
      if (excludeId && o.id === excludeId) continue;
      const d = Math.hypot(wx - o.x, wy - o.y);
      if (o.kind === 'base' && baseClear && d < baseClear) {
        return { ok: false, reason: 'Too close to player fortress' };
      }
      if ((o.kind === 'site' || o.kind === 'lair') && (kind === 'site' || kind === 'lair') && d < siteSep) {
        return { ok: false, reason: 'Too close to another site / lair' };
      }
      if (o.kind === 'farm' && kind === 'farm' && d < Math.min(210, span * 0.10)) {
        return { ok: false, reason: 'Too close to another farm site' };
      }
    }
    return { ok: true, reason: 'Valid · will grade ground' };
  }

  function drawCursorTag(ctx, px, py, text, ok, fw) {
    ctx.save();
    const uSc = window.uiScaleFactor ? window.uiScaleFactor() : 1;
    const fSz = Math.round(10.5 * uSc * 10) / 10;
    const bh = Math.round(20 * uSc);
    ctx.font = `600 ${fSz}px system-ui, sans-serif`;
    const padX = Math.round(7 * uSc);
    const tw = ctx.measureText(text).width + padX * 2;
    const lx = Math.max(6, Math.min(fw - tw - 6, px - tw / 2));
    const ly = py > bh + 18 ? py - bh - 10 : py + Math.round(18 * uSc);
    ctx.fillStyle = ok ? 'rgba(14, 28, 16, 0.92)' : 'rgba(42, 12, 10, 0.94)';
    ctx.strokeStyle = ok ? '#6de079' : '#ff645c';
    ctx.lineWidth = Math.max(1.2, 1.15 * uSc);
    ctx.beginPath();
    ctx.roundRect(lx, ly, tw, bh, Math.round(4 * uSc));
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = ok ? '#d8ffd8' : '#ffd5d2';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, lx + tw / 2, ly + bh / 2);
    ctx.restore();
  }

  function drawPlayableMarginBox(ctx, box, kind) {
    const ex = edState?.extent?.[0] || 4000;
    const ey = edState?.extent?.[1] || 4000;
    const inset = (edState?.edge_insets || {})[kind] ?? 240;
    const ix = (inset / Math.max(1, ex)) * box.w;
    const iy = (inset / Math.max(1, ey)) * box.h;
    ctx.save();
    ctx.strokeStyle = 'rgba(245, 194, 73, 0.34)';
    ctx.setLineDash([6, 4]);
    ctx.lineWidth = 1.2;
    ctx.strokeRect(box.x + ix, box.y + iy, Math.max(0, box.w - ix * 2), Math.max(0, box.h - iy * 2));
    ctx.restore();
  }

  // ------------------------------------------------------------------ CANVAS RENDERING (60 FPS)
  function ptSegDist(px, py, ax, ay, bx, by) {
    const vx = bx - ax, vy = by - ay;
    const l2 = vx * vx + vy * vy || 1e-9;
    const t = Math.max(0, Math.min(1, ((px - ax) * vx + (py - ay) * vy) / l2));
    return Math.hypot(px - (ax + vx * t), py - (ay + vy * t));
  }

  function hitTestObject(u, v, box) {
    const objs = edState?.editable_objects || [];
    if (is3d()) return last3dClient ? h3d.pickEditableObject(last3dClient[0], last3dClient[1], objs) : null;
    const hitPx = 15;
    const cx = u * box.w, cy = v * box.h;
    let best = null, bestD = hitPx;
    // Prioritize bases/sites/lairs/bridges/scenes over tiny farm markers
    const prio = { base: 0, site: 1, lair: 2, bridge: 3, scene: 4, asset: 5, farm: 6 };
    for (const o of objs) {
      let d = Math.hypot(o.u * box.w - cx, o.v * box.h - cy);
      if (o.kind === 'bridge' && o.a_uv && o.b_uv) {
        d = Math.min(d, ptSegDist(cx, cy, o.a_uv[0] * box.w, o.a_uv[1] * box.h, o.b_uv[0] * box.w, o.b_uv[1] * box.h));
      }
      if (d < bestD || (best && d < hitPx && (prio[o.kind] ?? 9) < (prio[best.kind] ?? 9) && d < bestD * 1.35)) {
        best = o;
        bestD = d;
      }
    }
    return best;
  }

  function drawBridgeDeck(ctx, ax, ay, bx, by, widthPx, isShire, isGhost, valid, isSel, isHov) {
    const dx = bx - ax, dy = by - ay;
    const len = Math.hypot(dx, dy);
    if (len < 3) return;
    const ang = Math.atan2(dy, dx);
    const w = Math.max(8, widthPx);
    ctx.save();
    ctx.translate((ax + bx) * 0.5, (ay + by) * 0.5);
    ctx.rotate(ang);
    if (isSel || isHov) {
      ctx.fillStyle = isSel ? 'rgba(255, 225, 125, 0.32)' : 'rgba(255, 225, 125, 0.18)';
      ctx.strokeStyle = isSel ? '#ffe17d' : 'rgba(255, 225, 125, 0.72)';
      ctx.lineWidth = isSel ? 2.4 : 1.5;
      ctx.fillRect(-len * 0.5 - 4, -w * 0.5 - 4, len + 8, w + 8);
      ctx.strokeRect(-len * 0.5 - 4, -w * 0.5 - 4, len + 8, w + 8);
    }
    if (isGhost) {
      ctx.globalAlpha = 0.88;
      ctx.fillStyle = valid ? 'rgba(222, 198, 152, 0.72)' : 'rgba(235, 76, 68, 0.45)';
      ctx.strokeStyle = valid ? '#ffd666' : '#ff5e57';
      ctx.lineWidth = 2.2;
      ctx.fillRect(-len * 0.5, -w * 0.5, len, w);
      ctx.strokeRect(-len * 0.5, -w * 0.5, len, w);
      // Deck plank ticks
      ctx.strokeStyle = valid ? 'rgba(40, 28, 16, 0.55)' : 'rgba(80, 12, 10, 0.6)';
      ctx.lineWidth = 1;
      for (let x = -len * 0.42; x <= len * 0.42; x += Math.max(8, len / 7)) {
        ctx.beginPath(); ctx.moveTo(x, -w * 0.45); ctx.lineTo(x, w * 0.45); ctx.stroke();
      }
    } else {
      // Parapets + warm stone / Shire timber deck
      ctx.fillStyle = '#2d2318';
      ctx.fillRect(-len * 0.5, -w * 0.5, len, w);
      ctx.fillStyle = isShire ? '#cca975' : '#dfd0b4';
      ctx.fillRect(-len * 0.5 + 1.5, -w * 0.34, Math.max(2, len - 3), w * 0.68);
      ctx.strokeStyle = 'rgba(54, 42, 28, 0.55)';
      ctx.lineWidth = 1;
      for (let x = -len * 0.38; x <= len * 0.38; x += Math.max(7, len / 6)) {
        ctx.beginPath(); ctx.moveTo(x, -w * 0.34); ctx.lineTo(x, w * 0.34); ctx.stroke();
      }
    }
    ctx.restore();
  }

  const OBJ_STYLE = {
    base: { col: '#f5c249', bg: '#261a0c', r: 9, tag: (o) => `P${o.player || ''}` },
    site: { col: '#69c8ff', bg: '#0c2233', r: 7, tag: (o) => ({ Outpost: 'O', Inn: 'I', SignalFire: 'S', ShipWright: 'P' }[o.template] || 'S') },
    lair: { col: '#ff6b52', bg: '#30120c', r: 6.5, tag: () => 'L' },
    farm: { col: '#8de065', bg: '#15290d', r: 4.2, tag: () => '' },
    bridge: { col: '#e2c598', bg: '#2c2214', r: 7, tag: () => 'B' },
    scene: { col: '#d29bff', bg: '#251433', r: 8, tag: () => 'V' },
    asset: { col: '#e6b87a', bg: '#2b1e10', r: 5.5, tag: () => 'A' },
  };

  function renderCanvas() {
    if (!active || !host) return;
    if (viewMode === '3d') { render3d(); return; }
    const cv = $('plan-overlay-canvas');
    const frame = $('viewer-frame');
    if (!cv || !frame) return;
    const box = viewBox();
    const dpr = window.devicePixelRatio || 1;
    const fw = Math.max(1, Math.round(frame.clientWidth));
    const fh = Math.max(1, Math.round(frame.clientHeight));
    if (cv.width !== Math.round(fw * dpr) || cv.height !== Math.round(fh * dpr)) {
      cv.width = Math.round(fw * dpr);
      cv.height = Math.round(fh * dpr);
    }
    const ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, fw, fh);
    if (!box.w || !box.h) return;

    const toPx = (u, v) => [box.x + u * box.w, box.y + v * box.h];
    const ex = edState?.extent?.[0] || 4000;
    const ey = edState?.extent?.[1] || 4000;
    const pxPerUnit = box.w / Math.max(1, ex);

    // 0. Subtle symmetry mirror axis guides whenever Mirror Mode is ON
    drawMirrorGuides(ctx, box);

    drawInspectPlan(ctx, toPx);
    drawMarkersPlan(ctx, toPx);
    drawMeasurePlan(ctx, toPx);
    drawSoundsPlan(ctx, toPx);

    // 1. Draw all editable objects
    const objs = edState?.editable_objects || [];
    for (const o of objs) {
      const stObj = OBJ_STYLE[o.kind] || OBJ_STYLE.asset;
      const [px, py] = toPx(o.u, o.v);
      const isSel = o.id === selectedId;
      const isHov = o.id === hoveredId && tool === 'select';

      // Oriented bridge deck drawn directly across water / chasm
      if (o.kind === 'bridge' && o.a_uv && o.b_uv) {
        const [ax, ay] = toPx(o.a_uv[0], o.a_uv[1]);
        const [bx, by] = toPx(o.b_uv[0], o.b_uv[1]);
        drawBridgeDeck(ctx, ax, ay, bx, by, (o.width || 150) * pxPerUnit, o.template === 'ShireBridge', false, true, isSel, isHov);
      }

      // Scene group radius ring
      if (o.kind === 'scene' && o.radius) {
        ctx.save();
        ctx.strokeStyle = isSel ? '#ffe28c' : 'rgba(210, 155, 255, 0.55)';
        ctx.setLineDash([4, 3]);
        ctx.lineWidth = isSel ? 2 : 1.2;
        ctx.beginPath();
        ctx.arc(px, py, Math.max(10, o.radius * pxPerUnit), 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
      }

      // Facing vector for bases, sites, scenes (bridges already show full oriented deck!)
      if (o.kind !== 'bridge' && (isSel || o.kind === 'base')) {
        const ang = -(o.angle || 0); // canvas y is inverted vs world y
        const len = o.kind === 'base' ? 16 : 12;
        ctx.strokeStyle = isSel ? '#fff3c4' : stObj.col;
        ctx.lineWidth = 1.6;
        ctx.beginPath();
        ctx.moveTo(px, py);
        ctx.lineTo(px + Math.cos(ang) * len, py + Math.sin(ang) * len);
        ctx.stroke();
      }

      const uSc = window.uiScaleFactor ? window.uiScaleFactor() : 1;
      const rad = stObj.r * Math.min(1.45, uSc);
      if (isSel || isHov) {
        ctx.beginPath();
        ctx.arc(px, py, rad + Math.round(5 * uSc), 0, Math.PI * 2);
        ctx.strokeStyle = isSel ? '#ffe17d' : 'rgba(255,225,125,0.65)';
        ctx.lineWidth = (isSel ? 2.4 : 1.6) * Math.min(1.35, uSc);
        ctx.stroke();
      }

      ctx.beginPath();
      ctx.arc(px, py, rad, 0, Math.PI * 2);
      ctx.fillStyle = stObj.bg;
      ctx.fill();
      ctx.strokeStyle = stObj.col;
      ctx.lineWidth = (isSel ? 2.2 : 1.5) * Math.min(1.35, uSc);
      ctx.stroke();

      const t = stObj.tag(o);
      if (t) {
        ctx.fillStyle = stObj.col;
        ctx.font = `700 ${Math.round(8.5 * Math.min(1.45, uSc) * 10) / 10}px system-ui, sans-serif`;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(t, px, py + 0.5);
      }
    }

    // 2. Dragging a selected object ghost (with live GREEN/RED generator playability validation!)
    if (draggingObj && dragCurUv) {
      if (draggingObj.kind === 'bridge') {
        const u = Math.max(0, Math.min(1, dragCurUv[0])), v = Math.max(0, Math.min(1, dragCurUv[1]));
        const inMap = dragCurUv[0] >= 0.04 && dragCurUv[0] <= 0.96 && dragCurUv[1] >= 0.04 && dragCurUv[1] <= 0.96;
        const [dx, dy] = toPx(u, v);
        const effAng = draggingObj.eff_angle ?? draggingObj.angle ?? 0;
        const ux = -Math.sin(effAng), uy = Math.cos(effAng);
        const hl = 0.5 * (draggingObj.length || 360) * pxPerUnit;
        const ax = dx - ux * hl, ay = dy + uy * hl;
        const bx = dx + ux * hl, by = dy - uy * hl;
        drawBridgeDeck(ctx, ax, ay, bx, by, (draggingObj.width || 150) * pxPerUnit, draggingObj.template === 'ShireBridge', true, inMap, true, false);
        drawCursorTag(ctx, dx, dy, inMap ? '✓ Re-seat bridge here' : '✕ Inside playable map only', inMap, fw);
        return;
      }
      const dKind = draggingObj.template === 'ShipWright' ? 'port' : draggingObj.kind;
      drawPlayableMarginBox(ctx, box, dKind);
      const chk = checkSpotLocal(dKind, draggingObj.template, dragCurUv[0], dragCurUv[1], draggingObj.id);
      const [sx, sy] = toPx(draggingObj.u, draggingObj.v);
      const [dx, dy] = toPx(Math.max(0, Math.min(1, dragCurUv[0])), Math.max(0, Math.min(1, dragCurUv[1])));
      const col = chk.ok ? '#6be878' : '#ff5e57';
      ctx.save();
      ctx.strokeStyle = col;
      ctx.setLineDash([5, 4]);
      ctx.lineWidth = 2;
      ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(dx, dy); ctx.stroke();
      ctx.setLineDash([]);
      const padR = dKind === 'base' ? Math.max(14, 220 * pxPerUnit) : (dKind === 'scene' ? Math.max(12, (draggingObj.radius || 110) * pxPerUnit) : Math.max(10, 110 * pxPerUnit));
      ctx.beginPath(); ctx.arc(dx, dy, padR, 0, Math.PI * 2);
      ctx.fillStyle = chk.ok ? 'rgba(92, 220, 108, 0.16)' : 'rgba(255, 86, 78, 0.20)';
      ctx.fill();
      ctx.strokeStyle = col; ctx.lineWidth = 2; ctx.stroke();
      if (!chk.ok) {
        ctx.beginPath();
        ctx.moveTo(dx - 6, dy - 6); ctx.lineTo(dx + 6, dy + 6);
        ctx.moveTo(dx + 6, dy - 6); ctx.lineTo(dx - 6, dy + 6);
        ctx.strokeStyle = '#ff6b63'; ctx.lineWidth = 2.4; ctx.stroke();
      }
      ctx.restore();
      drawCursorTag(ctx, dx, dy, chk.ok ? `✓ ${chk.reason}` : `✕ ${chk.reason}`, chk.ok, fw);
      return;
    }

    // Helper: draw rich geometric corridor footprint (exact centerline + open lane + flanking ridge walls for pinch_choke!)
    const drawCorridorFootprint = (ptsPx, idx, validSpan = true) => {
      if (!ptsPx || ptsPx.length < 2) return;
      // Densify 2-point lines so tapered envelopes (sin(pi * t)) look smooth and organic
      let pts = ptsPx;
      if (pts.length === 2) {
        const [a, b] = pts;
        const steps = 14;
        pts = [];
        for (let k = 0; k <= steps; k++) {
          const f = k / steps;
          pts.push([a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f]);
        }
      }
      // Compute cumulative arc length & smooth vertex normals
      const cum = [0];
      for (let i = 1; i < pts.length; i++) {
        cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
      }
      const totalPx = Math.max(1, cum[cum.length - 1]);
      const normals = pts.map((_, i) => {
        const p0 = pts[Math.max(0, i - 1)];
        const p1 = pts[Math.min(pts.length - 1, i + 1)];
        const dx = p1[0] - p0[0], dy = p1[1] - p0[1];
        const l = Math.hypot(dx, dy) || 1;
        return [-dy / l, dx / l];
      });

      const strokePoly = (arr) => {
        ctx.beginPath();
        arr.forEach(([px, py], k) => { if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py); });
        ctx.stroke();
      };
      const fillBand = (innerOff, outerOff, fillCol, strokeCol) => {
        const inner = [], outer = [];
        for (let i = 0; i < pts.length; i++) {
          const t = cum[i] / totalPx;
          const [px, py] = pts[i];
          const [nx, ny] = normals[i];
          const oIn = typeof innerOff === 'function' ? innerOff(t) : innerOff;
          const oOut = typeof outerOff === 'function' ? outerOff(t) : outerOff;
          inner.push([px + nx * oIn, py + ny * oIn]);
          outer.push([px + nx * oOut, py + ny * oOut]);
        }
        ctx.beginPath();
        inner.forEach(([px, py], k) => { if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py); });
        for (let i = outer.length - 1; i >= 0; i--) ctx.lineTo(outer[i][0], outer[i][1]);
        ctx.closePath();
        ctx.fillStyle = fillCol;
        ctx.fill();
        if (strokeCol) {
          ctx.strokeStyle = strokeCol;
          ctx.lineWidth = idx === 0 ? 1.5 : 1.0;
          ctx.stroke();
        }
      };

      const wUnits = corridorWidthUnits();
      const halfPx = Math.max(6, wUnits * 0.5 * pxPerUnit);
      ctx.save();
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';

      if (tool === 'pinch_choke') {
        // Exact visual match for studio_terrain.apply_pinch_choke:
        //  - Open walkable pass down the center: +-corridor (corridor = max(55, gapWidth / 2))
        //  - Twin tapered flanking mountain ridges on BOTH sides: inner=corridor, crest=corridor+125u, outer=corridor+225u
        const passHalf = Math.max(55, wUnits * 0.5) * pxPerUnit;
        const ridgeW = 215 * pxPerUnit;
        const crestOff = 115 * pxPerUnit;
        const env = (t) => Math.pow(Math.max(0, Math.sin(Math.PI * t)), 0.72);
        const ridgeFill = validSpan
          ? (idx === 0 ? 'rgba(235, 134, 48, 0.34)' : 'rgba(235, 134, 48, 0.16)')
          : 'rgba(255, 86, 78, 0.25)';
        const ridgeEdge = validSpan
          ? (idx === 0 ? 'rgba(255, 184, 92, 0.85)' : 'rgba(255, 184, 92, 0.40)')
          : 'rgba(255, 94, 87, 0.75)';
        // Left & right twin mountain crag lobes
        for (const sgn of [-1, 1]) {
          fillBand(
            (t) => sgn * passHalf,
            (t) => sgn * (passHalf + ridgeW * env(t)),
            ridgeFill,
            ridgeEdge,
          );
          // Ridge crest spine inside each flanking lobe
          const crestPts = pts.map(([px, py], i) => {
            const e = env(cum[i] / totalPx);
            return [px + normals[i][0] * sgn * (passHalf + crestOff * e), py + normals[i][1] * sgn * (passHalf + crestOff * e)];
          });
          ctx.strokeStyle = validSpan ? (idx === 0 ? 'rgba(255, 224, 150, 0.88)' : 'rgba(255, 224, 150, 0.38)') : '#ff6b63';
          ctx.lineWidth = idx === 0 ? 1.8 : 1.1;
          ctx.setLineDash([4, 3]);
          strokePoly(crestPts);
          ctx.setLineDash([]);
        }
        // Open pass lane down the center (walkable corridor!)
        fillBand(-passHalf, passHalf, idx === 0 ? 'rgba(107, 232, 120, 0.16)' : 'rgba(107, 232, 120, 0.08)', null);
        // Pass boundary rails
        for (const sgn of [-1, 1]) {
          const edgePts = pts.map(([px, py], i) => [px + normals[i][0] * sgn * passHalf, py + normals[i][1] * sgn * passHalf]);
          ctx.strokeStyle = validSpan ? (idx === 0 ? 'rgba(124, 238, 138, 0.90)' : 'rgba(124, 238, 138, 0.42)') : '#ff5e57';
          ctx.lineWidth = idx === 0 ? 1.8 : 1.1;
          ctx.setLineDash([5, 3]);
          strokePoly(edgePts);
        }
        ctx.setLineDash([]);
        // Bright pass centerline
        ctx.strokeStyle = validSpan ? (idx === 0 ? '#7ce886' : 'rgba(124, 232, 134, 0.50)') : '#ff5e57';
        ctx.lineWidth = idx === 0 ? 2.4 : 1.5;
        strokePoly(pts);

        // Midpoint caliper showing exact pass gap width between the twin ridges (primary copy)
        if (idx === 0 && totalPx >= 26) {
          const midI = Math.floor(pts.length / 2);
          const [mx, my] = pts[midI];
          const [nx, ny] = normals[midI];
          ctx.strokeStyle = '#ffffff';
          ctx.lineWidth = 1.6;
          ctx.beginPath();
          ctx.moveTo(mx - nx * passHalf, my - ny * passHalf);
          ctx.lineTo(mx + nx * passHalf, my + ny * passHalf);
          ctx.stroke();
          // Tiny inward arrows on both ridge walls showing the pinch!
          for (const sgn of [-1, 1]) {
            const rx = mx + nx * sgn * (passHalf + Math.min(26, ridgeW * 0.45));
            const ry = my + ny * sgn * (passHalf + Math.min(26, ridgeW * 0.45));
            const tx = mx + nx * sgn * (passHalf + 3);
            const ty = my + ny * sgn * (passHalf + 3);
            ctx.strokeStyle = '#ffd080';
            ctx.lineWidth = 2.0;
            ctx.beginPath();
            ctx.moveTo(rx, ry);
            ctx.lineTo(tx, ty);
            ctx.stroke();
          }
        }
      } else {
        // Color-coded corridor ribbon + outer boundary rails + centerline for Pass, Ford, Channel, Ramp, Canyon, Ridge, Cavern
        const palette = {
          carve_pass: { fill: 'rgba(107, 232, 120, 0.22)', edge: 'rgba(124, 238, 138, 0.85)', line: '#7ce886' },
          ramp_tool: { fill: 'rgba(148, 224, 112, 0.24)', edge: 'rgba(182, 240, 140, 0.85)', line: '#b6f08c' },
          carve_ford: { fill: 'rgba(124, 226, 255, 0.28)', edge: 'rgba(156, 236, 255, 0.90)', line: '#7ce2ff' },
          deepen_channel: { fill: 'rgba(56, 152, 255, 0.30)', edge: 'rgba(110, 188, 255, 0.90)', line: '#6ebcff' },
          canyon: { fill: 'rgba(218, 118, 66, 0.28)', edge: 'rgba(246, 162, 104, 0.88)', line: '#f6a268' },
          ridge: { fill: 'rgba(245, 180, 97, 0.30)', edge: 'rgba(255, 214, 130, 0.90)', line: '#ffd682' },
          cavern: { fill: 'rgba(116, 214, 240, 0.24)', edge: 'rgba(156, 232, 255, 0.85)', line: '#9ce8ff' },
        };
        const pKey = tool === 'stamp_landform' ? landformKind : (tool === 'cavern' ? 'cavern' : tool);
        const pal = palette[pKey] || { fill: 'rgba(255, 214, 102, 0.24)', edge: 'rgba(255, 214, 102, 0.82)', line: '#ffd666' };
        fillBand(
          -halfPx, halfPx,
          validSpan ? (idx === 0 ? pal.fill : 'rgba(255, 214, 102, 0.10)') : 'rgba(255, 94, 87, 0.22)',
          validSpan ? (idx === 0 ? pal.edge : 'rgba(255, 214, 102, 0.38)') : '#ff5e57',
        );
        ctx.strokeStyle = validSpan ? (idx === 0 ? pal.line : 'rgba(255, 214, 102, 0.50)') : '#ff5e57';
        ctx.lineWidth = idx === 0 ? 2.6 : 1.6;
        if (idx > 0) ctx.setLineDash([5, 4]);
        strokePoly(pts);
        ctx.setLineDash([]);
        // For Ramp tool, draw directional arrows along the centerline showing slope A -> B
        if (tool === 'ramp_tool' && idx === 0 && totalPx >= 36) {
          for (const frac of [0.33, 0.67]) {
            const idxA = Math.min(pts.length - 2, Math.max(0, Math.floor(frac * (pts.length - 1))));
            const [x0, y0] = pts[idxA], [x1, y1] = pts[idxA + 1];
            const ang = Math.atan2(y1 - y0, x1 - x0);
            const mx = (x0 + x1) * 0.5, my = (y0 + y1) * 0.5;
            ctx.beginPath();
            ctx.moveTo(mx - Math.cos(ang - 0.5) * 9, my - Math.sin(ang - 0.5) * 9);
            ctx.lineTo(mx, my);
            ctx.lineTo(mx - Math.cos(ang + 0.5) * 9, my - Math.sin(ang + 0.5) * 9);
            ctx.stroke();
          }
        }
      }
      ctx.restore();
    };

    // 2b. Active Multi-Point Polyline Chaining & Smoothing Review Overlay
    if (polyPhase !== 'idle' && polyPts.length >= 1) {
      const liveRaw = (polyPhase === 'chaining' && hoverUv)
        ? [...polyPts, { u: Math.max(0, Math.min(1, hoverUv[0])), v: Math.max(0, Math.min(1, hoverUv[1])) }]
        : polyPts;
      const curve = polyPhase === 'review' ? smoothPolylineUv(polyPts, polySmoothing) : liveRaw;
      const firstM = mirrorUvs(curve[0].u, curve[0].v);
      const mirCurves = firstM.map(() => []);
      curve.forEach((p) => {
        const mp = mirrorUvs(p.u, p.v);
        for (let mi = 0; mi < Math.min(mirCurves.length, mp.length); mi++) mirCurves[mi].push(mp[mi]);
      });
      mirCurves.forEach((mpath, idx) => {
        if (mpath.length < 2) return;
        const ptsPx = mpath.map(([mu, mv]) => toPx(mu, mv));
        if (isCorridorVisualTool()) {
          drawCorridorFootprint(ptsPx, idx, true);
        } else {
          ctx.save();
          ctx.lineCap = 'round';
          ctx.lineJoin = 'round';
          ctx.strokeStyle = idx === 0 ? 'rgba(242, 199, 119, 0.28)' : 'rgba(242, 199, 119, 0.12)';
          ctx.lineWidth = 10;
          ctx.beginPath();
          ptsPx.forEach(([px, py], k) => { if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py); });
          ctx.stroke();
          ctx.strokeStyle = idx === 0 ? '#f2c777' : 'rgba(242, 199, 119, 0.55)';
          ctx.lineWidth = idx === 0 ? 2.8 : 1.8;
          if (idx > 0) ctx.setLineDash([5, 4]);
          ctx.beginPath();
          ptsPx.forEach(([px, py], k) => { if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py); });
          ctx.stroke();
          ctx.restore();
        }
      });
      // Control hull guide in review mode when smoothed
      if (polyPhase === 'review' && polyPts.length >= 3 && polySmoothing > 0.02) {
        ctx.save();
        ctx.strokeStyle = 'rgba(255, 255, 255, 0.26)';
        ctx.lineWidth = 1.2;
        ctx.setLineDash([4, 4]);
        ctx.beginPath();
        polyPts.forEach((p, k) => { const [px, py] = toPx(p.u, p.v); if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py); });
        ctx.stroke();
        ctx.restore();
      }
      // Numbered interactive vertex dots
      const uScP = window.uiScaleFactor ? Math.min(1.45, window.uiScaleFactor()) : 1;
      polyPts.forEach((p, k) => {
        const [px, py] = toPx(p.u, p.v);
        const isDrag = k === polyDragIdx;
        ctx.save();
        ctx.beginPath();
        ctx.arc(px, py, (isDrag ? 8 : (polyPhase === 'review' ? 6.5 : 5.5)) * uScP, 0, Math.PI * 2);
        ctx.fillStyle = polyPhase === 'review' ? '#ffe078' : '#f49f3a';
        ctx.fill();
        ctx.strokeStyle = '#1b1208';
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.fillStyle = '#1b1208';
        ctx.font = `700 ${Math.round(8.5 * uScP * 10) / 10}px system-ui, sans-serif`;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.fillText(String(k + 1), px, py + 0.5);
        ctx.restore();
      });
      if (polyPhase === 'chaining' && hoverUv) {
        const [hx, hy] = toPx(Math.max(0, Math.min(1, hoverUv[0])), Math.max(0, Math.min(1, hoverUv[1])));
        const wNote = isCorridorVisualTool() ? `${tool === 'pinch_choke' ? 'Pass' : 'Width'} ${Math.round(corridorWidthUnits())}u (Wheel) · ` : '';
        drawCursorTag(ctx, hx, hy, polyPts.length >= 2 ? `${wNote}Click: add · Right-click: smooth` : `${wNote}Click next point`, true, fw);
      } else if (polyPhase === 'review' && polyPts.length >= 2) {
        const midP = polyPts[Math.floor(polyPts.length / 2)];
        const [mx, my] = toPx(midP.u, midP.v);
        if (isCorridorVisualTool()) {
          drawCursorTag(ctx, mx, my, `${tool === 'pinch_choke' ? 'Pass' : 'Width'} ${Math.round(corridorWidthUnits())}u · Scroll wheel to resize · Right-click to Apply`, true, fw);
        }
      }
      return;
    }

    // 3. Live drag line / radius / Fortified Pocket preview (+ two-click Add Bridge preview with 1:1 backend validation!)
    const bridgeA = tool === 'add_bridge' ? (pointerDown && dragStartUv ? dragStartUv : pendingBridgeA) : null;
    const bridgeB = tool === 'add_bridge' ? (pointerDown && dragCurUv ? dragCurUv : (pendingBridgeA && hoverUv ? [Math.max(0, Math.min(1, hoverUv[0])), Math.max(0, Math.min(1, hoverUv[1]))] : null)) : null;
    if (tool === 'add_bridge' && bridgeA && bridgeB) {
      const reqTpl = $('ed-bridge-tpl')?.value || 'auto';
      const chk = checkBridgeLocal(bridgeA, bridgeB, reqTpl);
      const valid = chk.ok;
      const aMir = mirrorUvs(chk.deckA[0], chk.deckA[1]);
      const bMir = mirrorUvs(chk.deckB[0], chk.deckB[1]);
      const saMir = mirrorUvs(chk.snappedA[0], chk.snappedA[1]);
      const sbMir = mirrorUvs(chk.snappedB[0], chk.snappedB[1]);
      const pairs = aMir.length === bMir.length ? aMir.map((a, i) => [a, bMir[i], saMir[i] || a, sbMir[i] || bMir[i]]) : [[chk.deckA, chk.deckB, chk.snappedA, chk.snappedB]];
      pairs.forEach(([da, db, sa, sb], idx) => {
        const [dax, day] = toPx(da[0], da[1]);
        const [dbx, dby] = toPx(db[0], db[1]);
        const [sax, say] = toPx(sa[0], sa[1]);
        const [sbx, sby] = toPx(sb[0], sb[1]);
        // Show natural headland causeway approaches when crossing wide water
        if (chk.usedHeadlands && valid) {
          ctx.save();
          ctx.strokeStyle = idx === 0 ? 'rgba(218, 178, 108, 0.72)' : 'rgba(218, 178, 108, 0.35)';
          ctx.lineWidth = Math.max(8, chk.width * 0.85 * pxPerUnit);
          ctx.lineCap = 'round';
          ctx.setLineDash([7, 6]);
          ctx.beginPath();
          ctx.moveTo(sax, say); ctx.lineTo(dax, day);
          ctx.moveTo(dbx, dby); ctx.lineTo(sbx, sby);
          ctx.stroke();
          ctx.restore();
        }
        drawBridgeDeck(ctx, dax, day, dbx, dby, chk.width * pxPerUnit, chk.isShire, true, valid, idx === 0, false);
        ctx.save();
        ctx.beginPath(); ctx.arc(sax, say, 5.5, 0, Math.PI * 2); ctx.arc(sbx, sby, 5.5, 0, Math.PI * 2);
        ctx.fillStyle = valid ? '#ffd666' : '#ff5e57'; ctx.fill();
        ctx.strokeStyle = '#1d140a'; ctx.lineWidth = 1.5; ctx.stroke();
        ctx.restore();
      });
      const [bx0, by0] = toPx(bridgeB[0], bridgeB[1]);
      drawCursorTag(ctx, bx0, by0, valid ? `✓ ${chk.reason}` : `✕ ${chk.reason}`, valid, fw);
      return;
    }

    // Helper: draw directional Fortified Pocket horseshoe preview (inner yard + scalable wall ring + opening arrow!)
    const drawPocketPreview = (cu, cv, openWorldRad, idx) => {
      const rU = currentRadiusUnits();
      const wt = parseFloat($('ed-pk-thick')?.value || '100') / 100;
      const mouthDeg = parseFloat($('ed-pk-mouth')?.value || '60');
      const openHalf = (mouthDeg * Math.PI) / 360;
      const [px, py] = toPx(cu, cv);
      const innerR = Math.max(8, rU * 0.56 * pxPerUnit);
      const ringW = Math.max(5, rU * 0.22 * wt * pxPerUnit);
      const ringR = innerR + ringW * 1.05;
      // Canvas Y is inverted vs World Y -> canvas angle = -worldRad
      const cAng = -openWorldRad;
      ctx.save();
      // Thick encircling mountain wall arc (open across the gateway mouth!)
      ctx.beginPath();
      ctx.arc(px, py, ringR, cAng + openHalf, cAng + Math.PI * 2 - openHalf);
      ctx.strokeStyle = idx === 0 ? 'rgba(245, 194, 73, 0.34)' : 'rgba(245, 194, 73, 0.16)';
      ctx.lineWidth = ringW * 2.0;
      ctx.lineCap = 'round';
      ctx.stroke();
      // Crisp ridge crest line
      ctx.beginPath();
      ctx.arc(px, py, ringR, cAng + openHalf, cAng + Math.PI * 2 - openHalf);
      ctx.strokeStyle = idx === 0 ? '#ffd666' : 'rgba(255, 214, 102, 0.5)';
      ctx.lineWidth = idx === 0 ? 2.2 : 1.3;
      ctx.stroke();
      // Inner buildable yard dashed circle
      ctx.beginPath();
      ctx.arc(px, py, innerR, 0, Math.PI * 2);
      ctx.strokeStyle = idx === 0 ? 'rgba(124, 232, 134, 0.72)' : 'rgba(124, 232, 134, 0.35)';
      ctx.setLineDash([4, 3]);
      ctx.lineWidth = 1.4;
      ctx.stroke();
      ctx.setLineDash([]);
      // Bright gateway arrow pointing straight out the opening mouth
      const arrowLen = ringR + ringW + 14;
      const ax = px + Math.cos(cAng) * arrowLen;
      const ay = py + Math.sin(cAng) * arrowLen;
      ctx.strokeStyle = '#7ce886';
      ctx.lineWidth = 2.4;
      ctx.beginPath();
      ctx.moveTo(px + Math.cos(cAng) * (innerR * 0.25), py + Math.sin(cAng) * (innerR * 0.25));
      ctx.lineTo(ax, ay);
      ctx.lineTo(ax - Math.cos(cAng - 0.45) * 9, ay - Math.sin(cAng - 0.45) * 9);
      ctx.moveTo(ax, ay);
      ctx.lineTo(ax - Math.cos(cAng + 0.45) * 9, ay - Math.sin(cAng + 0.45) * 9);
      ctx.stroke();
      ctx.restore();
    };

    if (pointerDown && dragStartUv && dragCurUv && isPocketTool()) {
      const dxW = (dragCurUv[0] - dragStartUv[0]) * ex;
      const dyW = -(dragCurUv[1] - dragStartUv[1]) * ey;
      const dragU = Math.hypot(dxW, dyW);
      const sliderRad = (parseFloat($('ed-pk-angle')?.value || '0') * Math.PI) / 180;
      const openRad = dragU >= 30 ? Math.atan2(dyW, dxW) : sliderRad;
      mirrorUvAngles(dragStartUv[0], dragStartUv[1], openRad).forEach(([mu, mv, mAng], idx) => {
        drawPocketPreview(mu, mv, mAng, idx);
      });
      const degNow = Math.round(((openRad * 180) / Math.PI + 360) % 360);
      const [ex_, ey_] = toPx(dragCurUv[0], dragCurUv[1]);
      drawCursorTag(ctx, ex_, ey_, `✓ Fortified Pocket · opening ${degNow}° · wall ${$('ed-pk-thick')?.value || 100}%`, true, fw);
      return;
    }
    if (pointerDown && dragStartUv && dragCurUv) {
      if (STROKE_TOOLS.has(tool) && strokePts.length >= 1) {
        const strokeCol = tool === 'draw_road' ? '#f2c777' : tool === 'add_pond' ? '#58c0ff' : tool === 'add_area' ? '#ff9de2'
          : (tool === 'erase_scenery' ? '#ff7066'
            : (tool === 'grove' ? '#70e075'
              : (tool === 'biome_brush' ? '#b88cff'
                : (tool === 'brush' && brushMode === 'impassable' ? '#ff5555'
                  : (tool === 'brush' && brushMode === 'carve_water' ? '#58c0ff' : '#ffd666')))));
        const firstM = mirrorUvs(strokePts[0].u, strokePts[0].v);
        const mirPaths = firstM.map(() => []);
        strokePts.forEach((p) => {
          const mp = mirrorUvs(p.u, p.v);
          for (let mi = 0; mi < Math.min(mirPaths.length, mp.length); mi++) mirPaths[mi].push(mp[mi]);
        });
        const rPx = tool === 'draw_road' || tool === 'add_pond' || tool === 'add_area' ? 5 : Math.max(6, currentRadiusUnits() * pxPerUnit);
        mirPaths.forEach((path, idx) => {
          ctx.save();
          ctx.lineCap = 'round';
          ctx.lineJoin = 'round';
          if ((tool === 'add_pond' || tool === 'add_area') && path.length >= 3) {   // the outline, closed and filled
            ctx.beginPath();
            path.forEach(([pu, pv], k) => { const [px, py] = toPx(pu, pv); if (k) ctx.lineTo(px, py); else ctx.moveTo(px, py); });
            ctx.closePath();
            ctx.fillStyle = tool === 'add_area' ? 'rgba(255,157,226,.18)' : (idx === 0 ? 'rgba(88,192,255,.28)' : 'rgba(88,192,255,.14)');
            ctx.fill();
          }
          if (tool === 'draw_road' || tool === 'add_pond' || tool === 'add_area') {
            ctx.strokeStyle = idx === 0 ? strokeCol : 'rgba(242, 199, 119, 0.55)';
            ctx.lineWidth = idx === 0 ? 4.5 : 3;
            ctx.beginPath();
            path.forEach(([mu, mv], k) => {
              const [px, py] = toPx(mu, mv);
              if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
            });
            ctx.stroke();
          } else {
            ctx.globalAlpha = idx === 0 ? 0.24 : 0.13;
            ctx.strokeStyle = strokeCol;
            ctx.lineWidth = rPx * 2;
            ctx.beginPath();
            path.forEach(([mu, mv], k) => {
              const [px, py] = toPx(mu, mv);
              if (k === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
            });
            if (path.length === 1) {
              const [px, py] = toPx(path[0][0], path[0][1]);
              ctx.lineTo(px + 0.1, py);
            }
            ctx.stroke();
            // Crisp head ring at current stroke end
            const [hx, hy] = toPx(path[path.length - 1][0], path[path.length - 1][1]);
            ctx.globalAlpha = idx === 0 ? 0.95 : 0.55;
            ctx.lineWidth = idx === 0 ? 2 : 1.3;
            ctx.beginPath(); ctx.arc(hx, hy, rPx, 0, Math.PI * 2); ctx.stroke();
          }
          ctx.restore();
        });
        return;
      }
      if (isLineTool()) {
        const spanU = Math.hypot((dragCurUv[0] - dragStartUv[0]) * ex, (dragCurUv[1] - dragStartUv[1]) * ey);
        const aMir = mirrorUvs(dragStartUv[0], dragStartUv[1]);
        const bMir = mirrorUvs(dragCurUv[0], dragCurUv[1]);
        const pairs = aMir.length === bMir.length ? aMir.map((a, i) => [a, bMir[i]]) : [[dragStartUv, dragCurUv]];
        const validSpan = (tool === 'cavern' && cavernMode === 'carve_chasm') ? true : spanU >= 40;
        ctx.save();
        pairs.forEach(([a, b], idx) => {
          const [ax, ay] = toPx(a[0], a[1]);
          const [bx, by] = toPx(b[0], b[1]);
          if (isCorridorVisualTool() && Math.hypot(bx - ax, by - ay) > 4) {
            drawCorridorFootprint([[ax, ay], [bx, by]], idx, validSpan);
          } else {
            ctx.strokeStyle = validSpan ? (idx === 0 ? '#ffd666' : 'rgba(255, 214, 102, 0.55)') : '#ff5e57';
            ctx.lineWidth = 2.6;
            ctx.setLineDash(idx === 0 ? [] : [5, 4]);
            ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
            ctx.setLineDash([]);
          }
          ctx.beginPath(); ctx.arc(ax, ay, 5, 0, Math.PI * 2); ctx.arc(bx, by, 5, 0, Math.PI * 2);
          ctx.fillStyle = validSpan ? '#ffd666' : '#ff5e57'; ctx.fill();
        });
        ctx.restore();
        const [bx0, by0] = toPx(dragCurUv[0], dragCurUv[1]);
        const lbl = tool === 'cavern' ? cavernMode.replace('_', ' ') : (tool === 'stamp_landform' ? landformKind : tool.replace('_', ' '));
        const wU = Math.round(corridorWidthUnits());
        const tag = !validSpan
          ? `Drag further (${Math.round(spanU)}u < 40u)`
          : (tool === 'cavern' && cavernMode === 'carve_chasm' && spanU < 45
            ? `✓ Pit chasm · r=${Math.round(currentRadiusUnits())}u (Wheel: size)`
            : (tool === 'pinch_choke'
              ? `✓ Pinch Choke · Pass ${wU}u · ${Math.round(spanU)}u long (Wheel: width)`
              : (isCorridorVisualTool()
                ? `✓ ${lbl} · ${wU}u wide · ${Math.round(spanU)}u (Wheel: width)`
                : `✓ ${lbl} · ${Math.round(spanU)}u`)));
        drawCursorTag(ctx, bx0, by0, tag, validSpan, fw);
        return;
      }
      if (isRadialDragTool()) {
        const [cx, cy] = toPx(dragStartUv[0], dragStartUv[1]);
        const [ex_, ey_] = toPx(dragCurUv[0], dragCurUv[1]);
        const dragU = Math.hypot((dragCurUv[0] - dragStartUv[0]) * ex, (dragCurUv[1] - dragStartUv[1]) * ey);
        const effU = dragU >= 70 ? dragU : currentRadiusUnits();
        const rPx = Math.max(12, effU * pxPerUnit);
        mirrorUvs(dragStartUv[0], dragStartUv[1]).forEach(([mu, mv], idx) => {
          const [mx, my] = toPx(mu, mv);
          ctx.save();
          ctx.beginPath(); ctx.arc(mx, my, rPx, 0, Math.PI * 2);
          ctx.fillStyle = idx === 0 ? 'rgba(245, 194, 73, 0.16)' : 'rgba(245, 194, 73, 0.08)';
          ctx.fill();
          ctx.strokeStyle = idx === 0 ? '#ffd666' : 'rgba(255,214,102,0.5)';
          ctx.lineWidth = 2; ctx.stroke();
          ctx.restore();
        });
        drawCursorTag(ctx, ex_, ey_, `✓ ${landformKind} · r=${Math.round(effU)}u`, true, fw);
        return;
      }
    }

    // 4. Live brush / placement hover cursor (+ per-ghost mirrored validation, Fortified Pocket preview & mirrored arrows!)
    if (hoverUv && tool !== 'select') {
      if (isPocketTool()) {
        const openRad = (parseFloat($('ed-pk-angle')?.value || '0') * Math.PI) / 180;
        mirrorUvAngles(hoverUv[0], hoverUv[1], openRad).forEach(([mu, mv, mAng], idx) => {
          drawPocketPreview(mu, mv, mAng, idx);
        });
        const [px0, py0] = toPx(Math.max(0, Math.min(1, hoverUv[0])), Math.max(0, Math.min(1, hoverUv[1])));
        drawCursorTag(ctx, px0, py0, `Pocket · ${$('ed-pk-angle')?.value || 0}° · wall ${$('ed-pk-thick')?.value || 100}% (drag to aim)`, true, fw);
        return;
      }
      // Helpful cross-section preview BEFORE dragging for Pinch Choke & Corridor tools!
      if (isCorridorVisualTool() && tool !== 'stamp_landform' && tool !== 'cavern') {
        const cu = Math.max(0, Math.min(1, hoverUv[0])), cv = Math.max(0, Math.min(1, hoverUv[1]));
        const [px0, py0] = toPx(cu, cv);
        const wU = Math.round(corridorWidthUnits());
        const halfPx = Math.max(6, (tool === 'pinch_choke' ? Math.max(55, wU * 0.5) : wU * 0.5) * pxPerUnit);
        ctx.save();
        if (tool === 'pinch_choke') {
          const ridgeW = 215 * pxPerUnit;
          // Twin mountain shoulder arcs flanking the green open pass gauge!
          ctx.beginPath();
          ctx.arc(px0, py0, halfPx + ridgeW * 0.48, 0, Math.PI * 2);
          ctx.strokeStyle = 'rgba(235, 134, 48, 0.34)';
          ctx.lineWidth = ridgeW * 0.85;
          ctx.stroke();
          ctx.beginPath();
          ctx.arc(px0, py0, halfPx, 0, Math.PI * 2);
          ctx.fillStyle = 'rgba(107, 232, 120, 0.16)';
          ctx.fill();
          ctx.strokeStyle = '#7ce886';
          ctx.lineWidth = 2;
          ctx.setLineDash([4, 3]);
          ctx.stroke();
          ctx.setLineDash([]);
          drawCursorTag(ctx, px0, py0, `Pinch Choke · Pass ${wU}u (Scroll wheel: width · Drag or click-chain)`, true, fw);
        } else {
          const col = tool === 'carve_ford' ? '#7ce2ff' : (tool === 'deepen_channel' ? '#6ebcff' : '#7ce886');
          ctx.beginPath();
          ctx.arc(px0, py0, halfPx, 0, Math.PI * 2);
          ctx.fillStyle = tool === 'carve_ford' ? 'rgba(124,226,255,0.18)' : (tool === 'deepen_channel' ? 'rgba(56,152,255,0.20)' : 'rgba(107,232,120,0.16)');
          ctx.fill();
          ctx.strokeStyle = col;
          ctx.lineWidth = 2;
          ctx.stroke();
          const tName = { carve_pass: 'Carve Pass', carve_ford: 'Carve Ford', deepen_channel: 'Deepen Channel', ramp_tool: 'Ramp' }[tool] || tool;
          drawCursorTag(ctx, px0, py0, `${tName} · ${wU}u wide (Scroll wheel: width · Drag or click-chain)`, true, fw);
        }
        ctx.restore();
        return;
      }
      const pKind = placementKindFor(tool, tool === 'add_lair' ? ($('ed-lair-tpl')?.value || 'WargLair') : (tool === 'add_asset' ? selectedAsset : addTpl));
      if (pKind) drawPlayableMarginBox(ctx, box, pKind);
      const pTpl = tool === 'add_lair' ? ($('ed-lair-tpl')?.value || 'WargLair') : (tool === 'add_asset' ? selectedAsset : (tool === 'stamp_scene' ? ($('ed-scene-kind')?.value || 'village') : addTpl));
      const pCheck = pKind ? checkSpotLocal(pKind, pTpl, hoverUv[0], hoverUv[1]) : null;
      const mPts = mirrorUvAngles(hoverUv[0], hoverUv[1], angleRad());
      const isBrush = (STROKE_TOOLS.has(tool) && tool !== 'add_pond' && tool !== 'add_area') || tool === 'stamp_landform' || tool === 'cavern';
      const rPx = isBrush ? Math.max(6, currentRadiusUnits() * pxPerUnit)
        : (pKind === 'base' ? Math.max(14, 220 * pxPerUnit)
          : (tool === 'stamp_scene' ? Math.max(14, 110 * pxPerUnit) : Math.max(10, 110 * pxPerUnit)));
      const baseCol = tool === 'erase_scenery' ? '#ff7066'
        : (tool === 'grove' ? '#70e075'
          : (tool === 'biome_brush' ? '#b88cff'
            : (tool === 'brush' && brushMode === 'impassable' ? '#ff5555'
              : (tool === 'brush' && brushMode === 'carve_water' ? '#58c0ff' : '#ffd666'))));
      mPts.forEach(([mu, mv, mAng], idx) => {
        const [px, py] = toPx(mu, mv);
        const gChk = pKind ? (idx === 0 ? pCheck : checkSpotLocal(pKind, pTpl, mu, mv)) : null;
        const gCol = gChk ? (gChk.ok ? '#6be878' : '#ff5e57') : baseCol;
        ctx.save();
        ctx.beginPath();
        ctx.arc(px, py, rPx, 0, Math.PI * 2);
        if (gChk) {
          ctx.fillStyle = gChk.ok ? (idx === 0 ? 'rgba(92, 220, 108, 0.14)' : 'rgba(92, 220, 108, 0.08)')
            : (idx === 0 ? 'rgba(255, 86, 78, 0.18)' : 'rgba(255, 86, 78, 0.12)');
          ctx.fill();
        }
        ctx.strokeStyle = idx === 0 ? gCol : (gChk ? gCol : 'rgba(255, 220, 130, 0.52)');
        ctx.lineWidth = idx === 0 ? 2 : 1.4;
        if (idx > 0 || tool === 'stamp_scene') ctx.setLineDash([4, 3]);
        ctx.stroke();
        if (tool === 'stamp_scene' || tool === 'add_obj' || tool === 'add_lair' || tool === 'add_asset') {
          const ang = -mAng;
          ctx.setLineDash([]);
          ctx.beginPath();
          ctx.moveTo(px, py);
          ctx.lineTo(px + Math.cos(ang) * (rPx + 8), py + Math.sin(ang) * (rPx + 8));
          ctx.stroke();
        }
        ctx.restore();
      });
      if (pCheck) {
        const [px0, py0] = toPx(Math.max(0, Math.min(1, hoverUv[0])), Math.max(0, Math.min(1, hoverUv[1])));
        drawCursorTag(ctx, px0, py0, pCheck.ok ? `✓ ${pCheck.reason}` : `✕ ${pCheck.reason}`, pCheck.ok, fw);
      }
    }
  }

  // ------------------------------------------------------------------ POINTER EVENTS
  function onPointerDown(e) {
    if (!active || busy) return;
    // Right-click or Middle-click:
    //  - If Polyline Chaining: Right-click finishes chaining and opens live Smoothing Review!
    //  - If Polyline Review: Right-click applies the smoothed polyline cleanly!
    //  - If pendingBridgeA: Right-click cancels Bank A.
    //  - Otherwise when zoomed: pans the map.
    if (e.button === 1 || e.button === 2) {
      e.preventDefault();
      if (e.button === 2 && polyPhase === 'chaining') {
        if (polyPts.length >= 2) {
          polyPhase = 'review';
          syncPolyBar();
          if ($('ed-status-msg')) $('ed-status-msg').textContent = 'Adjust smoothing or drag vertices, then click Apply (Enter) or Right-click again.';
        } else {
          resetPolyline();
          if ($('ed-status-msg')) $('ed-status-msg').textContent = 'Polyline cancelled (add at least 2 points).';
        }
        renderCanvas();
        return;
      }
      if (e.button === 2 && polyPhase === 'review') {
        commitPolyline();
        return;
      }
      if (e.button === 2 && pendingBridgeA) {
        pendingBridgeA = null;
        if ($('ed-status-msg')) $('ed-status-msg').textContent = 'Bridge placement cancelled.';
        renderCanvas();
        return;
      }
      if (zoom > 1.001) {
        panning = true;
        panStartPt = [e.clientX, e.clientY];
        panStartOff = [panX, panY];
        $('viewer-frame')?.classList.add('panning');
        if (!e._uv3d) $('plan-overlay-canvas')?.setPointerCapture?.(e.pointerId);
      }
      return;
    }
    if (e.button !== 0) return;
    if (spacePan && zoom > 1.001) {
      e.preventDefault();
      panning = true;
      panStartPt = [e.clientX, e.clientY];
      panStartOff = [panX, panY];
      $('viewer-frame')?.classList.add('panning');
      if (!e._uv3d) $('plan-overlay-canvas')?.setPointerCapture?.(e.pointerId);
      return;
    }
    const uv = clampedPlanUv(e);
    const box = viewBox();
    downClientPt = [e.clientX, e.clientY];

    // Polyline Review Mode: grab & drag any control vertex live on the map!
    if (polyPhase === 'review') {
      const [exW, eyW] = ext();
      const sx = is3d() ? exW : box.w, sy = is3d() ? eyW : box.h;
      const cx = uv[0] * sx, cy = uv[1] * sy;
      let hitIdx = -1, bestD = is3d() ? 70 : 16;
      polyPts.forEach((p, idx) => {
        const d = Math.hypot(p.u * sx - cx, p.v * sy - cy);
        if (d < bestD) { bestD = d; hitIdx = idx; }
      });
      if (hitIdx >= 0) {
        polyDragIdx = hitIdx;
        polyDragMoved = false;
        pointerDown = true;
        if (!e._uv3d) $('plan-overlay-canvas')?.setPointerCapture?.(e.pointerId);
        renderCanvas();
      }
      return;
    }

    // Already chaining a polyline: left-click immediately appends the next vertex
    if (polyPhase === 'chaining' && isPolylineTool()) {
      polyPts.push({ u: uv[0], v: uv[1] });
      syncPolyBar();
      renderCanvas();
      return;
    }

    pointerDown = true;
    dragStartUv = uv;
    dragCurUv = uv;
    strokePts = [{ u: uv[0], v: uv[1] }];
    if (!e._uv3d) $('plan-overlay-canvas')?.setPointerCapture?.(e.pointerId);

    if (tool === 'select') {
      const hit = hitTestObject(uv[0], uv[1], box);
      selectedId = hit ? hit.id : null;
      draggingObj = hit || null;
      renderSelectedBox();
      renderCanvas();
      return;
    }
    renderCanvas();
  }

  function onPointerMove(e) {
    if (!active) return;
    if (panning && panStartPt && panStartOff) {
      panX = panStartOff[0] + (e.clientX - panStartPt[0]);
      panY = panStartOff[1] + (e.clientY - panStartPt[1]);
      applyZoomTransform();
      renderCanvas();
      return;
    }
    const rawUv = rawPlanUv(e);
    const uv = clampedPlanUv(e);
    const box = viewBox();
    hoverUv = rawUv;
    if (tool === 'measure') { measureHover(rawUv); if (meas.pending) renderCanvas(); }
    if (polyPhase === 'review' && polyDragIdx >= 0 && pointerDown) {
      polyPts[polyDragIdx] = { u: uv[0], v: uv[1] };
      polyDragMoved = true;
      renderCanvas();
      return;
    }
    if (!pointerDown) {
      if (tool === 'select') {
        const hit = hitTestObject(uv[0], uv[1], box);
        hoveredId = hit ? hit.id : null;
      } else {
        hoveredId = null;
      }
      renderCanvas();
      return;
    }
    dragCurUv = draggingObj ? rawUv : uv;
    if (STROKE_TOOLS.has(tool)) {
      const prev = strokePts[strokePts.length - 1];
      if (!prev || Math.hypot(uv[0] - prev.u, uv[1] - prev.v) >= 0.015) {
        strokePts.push({ u: uv[0], v: uv[1] });
      }
    }
    renderCanvas();
  }

  async function onPointerUp(e) {
    if (panning) {
      panning = false;
      panStartPt = null;
      panStartOff = null;
      $('viewer-frame')?.classList.remove('panning');
      return;
    }
    if (polyPhase === 'review' && polyDragIdx >= 0) {
      polyDragIdx = -1;
      pointerDown = false;
      renderCanvas();
      return;
    }
    if (!active || !pointerDown) return;
    pointerDown = false;
    const rawEnd = rawPlanUv(e);
    const endUv = clampedPlanUv(e);
    const startUv = dragStartUv || endUv;
    const movePx = downClientPt ? Math.hypot(e.clientX - downClientPt[0], e.clientY - downClientPt[1]) : 999;
    downClientPt = null;
    dragStartUv = null;
    dragCurUv = null;
    if (measurePointerUp(startUv, endUv, movePx)) return;

    // Polyline-capable tools: a clean click (<14px movement) begins multi-point Polyline Chaining!
    // (Quick drags >= 14px continue to apply directly for fast 1-stroke workflow.)
    if (isPolylineTool() && polyPhase === 'idle' && movePx < 14) {
      polyPts = [{ u: endUv[0], v: endUv[1] }];
      polyPhase = 'chaining';
      strokePts = [];
      syncPolyBar();
      if ($('ed-status-msg')) $('ed-status-msg').textContent = 'Point 1 pinned — left-click to chain more points, right-click when done to adjust smoothing.';
      renderCanvas();
      return;
    }

    if (tool === 'select') {
      const obj = draggingObj;
      draggingObj = null;
      if (obj && Math.hypot(rawEnd[0] - obj.u, rawEnd[1] - obj.v) >= 0.01) {
        if (obj.kind !== 'bridge') {
          const dKind = obj.template === 'ShipWright' ? 'port' : obj.kind;
          const chk = checkSpotLocal(dKind, obj.template, rawEnd[0], rawEnd[1], obj.id);
          if (!chk.ok) {
            if ($('ed-status-msg')) $('ed-status-msg').textContent = `Move blocked: ${chk.reason}`;
            host?.toast?.(`Move blocked: ${chk.reason}`, true);
            renderCanvas();
            return;
          }
        }
        await runAction('move_object', { id: obj.id, u: rawEnd[0], v: rawEnd[1] });
      } else {
        renderCanvas();
      }
      return;
    }

    if (tool === 'paint_texture' && tex.picking) {
      await texPick(endUv);
      renderCanvas();
      return;
    }
    if (tool === 'inspect') {
      await inspPointerUp(startUv, rawEnd, movePx, !!e.shiftKey);
      renderCanvas();
      return;
    }

    const pKind = placementKindFor(tool, tool === 'add_lair' ? ($('ed-lair-tpl')?.value || 'WargLair') : (tool === 'add_asset' ? selectedAsset : addTpl));
    if (pKind) {
      const pTpl = tool === 'add_lair' ? ($('ed-lair-tpl')?.value || 'WargLair') : (tool === 'add_asset' ? selectedAsset : (tool === 'stamp_scene' ? ($('ed-scene-kind')?.value || 'village') : addTpl));
      const chk = checkSpotLocal(pKind, pTpl, rawEnd[0], rawEnd[1]);
      if (!chk.ok) {
        if ($('ed-status-msg')) $('ed-status-msg').textContent = `Blocked: ${chk.reason}`;
        host?.toast?.(`Cannot place here: ${chk.reason}`, true);
        renderCanvas();
        return;
      }
    }

    if (tool === 'add_obj') {
      await runAction('add_object', { template: addTpl, u: rawEnd[0], v: rawEnd[1], angle: angleRad() });
    } else if (tool === 'add_lair') {
      await runAction('add_object', { template: $('ed-lair-tpl')?.value || 'WargLair', u: rawEnd[0], v: rawEnd[1], angle: angleRad() });
    } else if (tool === 'add_asset') {
      await runAction('add_object', { template: selectedAsset, u: rawEnd[0], v: rawEnd[1], angle: angleRad() });
    } else if (tool === 'stamp_scene') {
      const sc = sceneMatches.find((s) => s.id === selectedSceneId) || sceneMatches[0];
      await runAction('stamp_scene', {
        u: rawEnd[0], v: rawEnd[1], angle: angleRad(),
        scene_id: sc ? sc.id : (selectedSceneId || ''),
        kind: sc ? sc.kind : ([...selectedKinds][0] || 'village'),
        culture: sc ? sc.culture : ([...selectedCultures][0] || 'rohan'),
        variant: sc ? sc.variant : sceneVariant,
      });
    } else if (tool === 'brush') {
      const mode = (brushMode === 'impassable' || brushMode === 'passable') ? 'passability' : brushMode;
      await runAction('sculpt_brush', {
        mode,
        pass_val: brushMode === 'passable' ? -1 : 1,
        points: strokePts.length ? strokePts : [{ u: endUv[0], v: endUv[1] }],
        radius: parseFloat($('ed-radius')?.value || '180'),
        strength: parseFloat($('ed-strength')?.value || '70') / 100,
        falloff: $('ed-falloff')?.value || 'soft',
      });
    } else if (tool === 'grove') {
      await runAction('paint_grove', {
        mode: groveMode,
        points: strokePts.length ? strokePts : [{ u: endUv[0], v: endUv[1] }],
        radius: parseFloat($('ed-fol-radius')?.value || '200'),
        density: parseFloat($('ed-fol-density')?.value || '100') / 100,
        region: $('ed-foliage-region')?.value || '',
      });
    } else if (tool === 'erase_scenery') {
      const cats = [...document.querySelectorAll('.ed-er-cat:checked')].map((c) => c.value);
      await runAction('erase_scenery', {
        points: strokePts.length ? strokePts : [{ u: endUv[0], v: endUv[1] }],
        radius: parseFloat($('ed-fol-radius')?.value || '200'),
        categories: cats,
      });
    } else if (tool === 'draw_wall') {
      if (Math.hypot(endUv[0] - startUv[0], endUv[1] - startUv[1]) > 0.01) {
        await runAction('draw_wall', { points: [{ u: startUv[0], v: startUv[1] }, { u: endUv[0], v: endUv[1] }],
          kind: $('ed-wall-kind')?.value || 'wall:men', gate: !!$('ed-wall-gate')?.checked });
      }
    } else if (tool === 'add_sound') {
      await runAction('add_sound', { u: endUv[0], v: endUv[1], template: $('ed-sd-point')?.value || '',
        range: parseFloat($('ed-sd-range')?.value || '0') });
    } else if (tool === 'add_waypoints') {
      const wk = $('ed-wp-kind')?.value || 'single';
      await runAction('add_waypoints', { points: [{ u: endUv[0], v: endUv[1] }], kind: wk === 'gollum' ? 'gollum' : 'custom',
        name: $('ed-wp-name')?.value || 'Waypoint', link: false });
    } else if (tool === 'add_area') {
      if (strokePts.length < 6) {
        if ($('ed-status-msg')) $('ed-status-msg').textContent = 'Drag a loop round the ground the area should cover.';
      } else {
        await runAction('add_area', { points: strokePts, name: $('ed-area-name')?.value || 'Area' });
      }
    } else if (tool === 'add_pond') {
      if (strokePts.length < 6) {
        if ($('ed-status-msg')) $('ed-status-msg').textContent = 'Drag a loop round the ground that should become the pond.';
      } else {
        const lv = $('ed-pond-level-on')?.checked ? parseFloat($('ed-pond-level')?.value || '') : NaN;
        await runAction('add_pond', {
          points: strokePts, depth: parseFloat($('ed-pond-depth')?.value || '28'),
          level: Number.isFinite(lv) ? lv : null,
        });
      }
    } else if (tool === 'paint_texture') {
      await texPaint(strokePts.length ? strokePts : [{ u: endUv[0], v: endUv[1] }]);
    } else if (tool === 'biome_brush') {
      await runAction('biome_brush', {
        points: strokePts.length ? strokePts : [{ u: endUv[0], v: endUv[1] }],
        radius: parseFloat($('ed-world-radius')?.value || '220'),
        region: $('ed-biome-region')?.value || 'rohan',
      });
    } else if (tool === 'draw_road') {
      const pts = strokePts.length >= 2 ? strokePts : [{ u: startUv[0], v: startUv[1] }, { u: endUv[0], v: endUv[1] }];
      await runAction('draw_road', { points: pts, style: $('ed-road-style')?.value || 'paved' });
    } else if (tool === 'stamp_landform') {
      const ex = edState?.extent?.[0] || 4000;
      const ey = edState?.extent?.[1] || ex;
      const dxW = (endUv[0] - startUv[0]) * ex;
      const dyW = -(endUv[1] - startUv[1]) * ey;
      const dragDist = Math.hypot(dxW, dyW);
      const radius = isRadialDragTool() && dragDist >= 70 ? dragDist : parseFloat($('ed-stamp-radius')?.value || '340');
      const params = {
        kind: landformKind,
        u: startUv[0], v: startUv[1],
        radius,
        intensity: parseFloat($('ed-stamp-int')?.value || '100') / 100,
      };
      if (isPocketTool()) {
        params.wall_thickness = parseFloat($('ed-pk-thick')?.value || '100') / 100;
        params.opening_width = parseFloat($('ed-pk-mouth')?.value || '60');
        if (dragDist >= 30) {
          const degAim = Math.round(((Math.atan2(dyW, dxW) * 180) / Math.PI + 360) % 360);
          params.angle_deg = degAim;
          params.u1 = endUv[0];
          params.v1 = endUv[1];
          if ($('ed-pk-angle')) $('ed-pk-angle').value = String(degAim);
          if ($('ed-pk-ang-out')) $('ed-pk-ang-out').textContent = `${degAim}°`;
        } else {
          params.angle_deg = parseFloat($('ed-pk-angle')?.value || '0');
        }
      } else if (isLineTool() && dragDist >= 45) {
        params.u1 = endUv[0];
        params.v1 = endUv[1];
      }
      await runAction('stamp_landform', params);
    } else if (tool === 'add_bridge') {
      const ex = edState?.extent?.[0] || 4000;
      const ey = edState?.extent?.[1] || 4000;
      const dragU = Math.hypot((endUv[0] - startUv[0]) * ex, (endUv[1] - startUv[1]) * ey);
      let ptA = startUv, ptB = endUv;
      if (dragU < 55) {
        if (!pendingBridgeA) {
          pendingBridgeA = endUv;
          if ($('ed-status-msg')) $('ed-status-msg').textContent = 'Bank A pinned — click Bank B across water/chasm (Esc or Right-click to cancel).';
          renderCanvas();
          return;
        }
        ptA = pendingBridgeA;
        ptB = endUv;
        pendingBridgeA = null;
      } else {
        pendingBridgeA = null;
      }
      const brChk = checkBridgeLocal(ptA, ptB, $('ed-bridge-tpl')?.value || 'auto');
      if (!brChk.ok) {
        if ($('ed-status-msg')) $('ed-status-msg').textContent = `Bridge blocked: ${brChk.reason}`;
        host?.toast?.(`Cannot place bridge: ${brChk.reason}`, true);
        renderCanvas();
        return;
      }
      await runAction('add_bridge', {
        u0: ptA[0], v0: ptA[1], u1: ptB[0], v1: ptB[1],
        template: $('ed-bridge-tpl')?.value || 'auto',
        width: Math.max(95, parseFloat($('ed-radius')?.value || '150') * 0.8),
      });
    } else if (LINE_TOOLS.has(tool)) {
      await runAction(tool, {
        u0: startUv[0], v0: startUv[1], u1: endUv[0], v1: endUv[1],
        width: Math.max(95, parseFloat($('ed-radius')?.value || '150') * 0.8),
        height: Math.round(115 * (parseFloat($('ed-strength')?.value || '70') / 70)),
      });
    } else if (tool === 'cavern') {
      const params = { mode: cavernMode, u: startUv[0], v: startUv[1], radius: parseFloat($('ed-world-radius')?.value || '220') };
      const ex = edState?.extent?.[0] || 4000;
      const dragU = Math.hypot((endUv[0] - startUv[0]) * ex, (endUv[1] - startUv[1]) * (edState?.extent?.[1] || ex));
      if (cavernMode === 'carve_tunnel' || cavernMode === 'move_room' || (cavernMode === 'carve_chasm' && dragU >= 45)) {
        params.u1 = endUv[0]; params.v1 = endUv[1];
      }
      await runAction('cavern_sculpt', params);
    }
    strokePts = [];
    renderCanvas();
  }

  function onWheel(e) {
    if (!active) return;
    if (isPocketTool() && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      const el = $('ed-pk-angle');
      if (!el) return;
      const cur = parseInt(el.value || '0', 10);
      const next = (cur + (e.deltaY > 0 ? 15 : -15) + 360) % 360;
      el.value = String(next);
      if ($('ed-pk-ang-out')) $('ed-pk-ang-out').textContent = `${next}°`;
      renderCanvas();
      return;
    }
    const isRotTool = (tool === 'stamp_scene' || tool === 'add_obj' || tool === 'add_lair' || tool === 'add_asset');
    if (isRotTool && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      const el = $('ed-angle');
      if (!el) return;
      const cur = parseInt(el.value || '0', 10);
      const next = (cur + (e.deltaY > 0 ? 15 : -15) + 360) % 360;
      el.value = String(next);
      if ($('ed-ang-out')) $('ed-ang-out').textContent = `${next}°`;
      renderCanvas();
      return;
    }
    // Plain scroll wheel resizes active brush / corridor / pinch-choke / landform width live (even mid-drag or polyline review!)
    const wSpec = (!e.ctrlKey && !e.metaKey) ? widthSliderForTool() : null;
    if (wSpec) {
      const el = $(wSpec.id);
      if (el) {
        e.preventDefault();
        const step = Math.max(10, parseInt(el.step || '10', 10));
        const delta = e.deltaY < 0 ? step * 2 : -step * 2;
        const minV = parseInt(el.min || '40', 10);
        const maxV = parseInt(el.max || '600', 10);
        const next = Math.max(minV, Math.min(maxV, parseInt(el.value || '180', 10) + delta));
        if (String(next) !== el.value) {
          el.value = String(next);
          el.dispatchEvent(new Event('input'));
        }
        const shown = wSpec.isCorridor ? Math.round(corridorWidthUnits()) : next;
        if ($('ed-status-msg')) $('ed-status-msg').textContent = `${wSpec.label}: ${shown}u (Ctrl+Wheel to zoom)`;
        renderCanvas();
        return;
      }
    }
    // Smooth zoom toward cursor (Ctrl+Wheel always zooms; plain Wheel zooms in select/bridge/road/island tools)
    e.preventDefault();
    const frame = $('viewer-frame')?.getBoundingClientRect();
    const ax = frame ? (e.clientX - frame.left) : null;
    const ay = frame ? (e.clientY - frame.top) : null;
    const factor = e.deltaY < 0 ? 1.25 : 0.8;
    setZoom(zoom * factor, ax, ay);
  }

  // ------------------------------------------------------------------ 3D BUILDER
  // The same tools as the 2D Plan, used straight on the 3D terrain: view3d.js forwards the left button
  // (in Tool Mode) and hover here; each event is turned into a ground pick (u, v) that the 2D handlers
  // read through rawPlanUv, so every tool runs the very same checks and actions in both views.
  let viewMode = '2d';
  let h3d = null;
  let cursor3d = null;
  let last3dClient = null;
  let brushPreviewOn = false;
  let overlay3d = '';
  let grid3d = false;

  function is3d() { return viewMode === '3d' && !!h3d; }

  function proxy3d(e) {
    last3dClient = [e.clientX, e.clientY];
    const p = h3d?.pickGround?.(e.clientX, e.clientY);
    if (!p) return null;
    cursor3d = p;
    return {
      _uv3d: [p.u, p.v],
      button: e.button ?? 0,
      clientX: e.clientX,
      clientY: e.clientY,
      pointerId: e.pointerId,
      shiftKey: e.shiftKey, ctrlKey: e.ctrlKey, altKey: e.altKey, metaKey: e.metaKey,
      preventDefault: () => e.preventDefault?.(),
    };
  }

  function ext() {
    const ex = edState?.extent?.[0] || 4000;
    return [ex, edState?.extent?.[1] || ex];
  }

  function uvToW(u, v) {
    const [ex, ey] = ext();
    return [u * ex, (1 - v) * ey];
  }

  function updateHud() {
    const hud = $('ed3d-cursor-hud');
    if (!hud) return;
    hud.classList.toggle('hidden', !is3d() || !cursor3d);
    if (!cursor3d) return;
    const p = cursor3d;
    const water = p.underWater ? ` · ${Math.round(p.waterDepth)}u under water` : '';
    if ($('ed3d-coords')) $('ed3d-coords').textContent = `X ${Math.round(p.x)} · Y ${Math.round(p.y)} · Z ${Math.round(p.z)}u · ${Math.round(p.slopeDeg)}°${water}`;
    const tb = document.querySelector(`.ed-tool-btn.active`);
    if ($('ed3d-tool-tag')) $('ed3d-tool-tag').textContent = tb?.textContent?.trim() || tool;
  }

  function callbacks3d() {
    return {
      onPointerDown: (e) => {
        const p = proxy3d(e);
        if (!p) return;
        onPointerDown(p);
        if (tool === 'brush' && pointerDown && brushMode !== 'impassable' && brushMode !== 'passable' && cursor3d) {
          brushPreviewOn = true;
          h3d.previewBrushStroke?.(cursor3d.x, cursor3d.y, currentRadiusUnits(), brushMode,
            parseFloat($('ed-strength')?.value || '70') / 100, $('ed-falloff')?.value || 'soft', true);
        }
      },
      onPointerMove: (e) => {
        const p = proxy3d(e);
        updateHud();
        if (!p) return;
        const before = strokePts.length;
        onPointerMove(p);
        if (brushPreviewOn && pointerDown && strokePts.length > before && cursor3d) {
          h3d.previewBrushStroke?.(cursor3d.x, cursor3d.y, currentRadiusUnits(), brushMode,
            parseFloat($('ed-strength')?.value || '70') / 100, $('ed-falloff')?.value || 'soft', false);
        }
      },
      onPointerUp: async (e) => {
        const p = proxy3d(e) || { ...(e || {}), _uv3d: hoverUv ? [Math.max(0, Math.min(1, hoverUv[0])), Math.max(0, Math.min(1, hoverUv[1]))] : [0.5, 0.5], preventDefault: () => {} };
        const hadPreview = brushPreviewOn;
        brushPreviewOn = false;
        const rev = edState?.rev;
        await onPointerUp(p);
        // A refused or empty stroke leaves the previewed bumps behind: put the ground back.
        if (hadPreview && edState?.rev === rev) h3d?.resetBrushPreview?.();
      },
      onRightClick: (e) => {
        const p = proxy3d(e);
        if (!p) return;
        p.button = 2;
        onPointerDown(p);
      },
      onPointerLeave: () => {
        cursor3d = null;
        hoverUv = null;
        hoveredId = null;
        updateHud();
        render3d();
      },
      onShiftWheel: (e) => {
        onWheel({
          deltaY: e.deltaY, ctrlKey: false, metaKey: false,
          clientX: e.clientX, clientY: e.clientY, preventDefault: () => e.preventDefault?.(),
        });
      },
      wantsQE: () => (tool === 'stamp_scene' || tool === 'add_obj' || tool === 'add_lair' || tool === 'add_asset'),
    };
  }


  // ------------------------------------------------------------------ Object inspector
  // Any object on the map (trees, rocks, buildings, props), as Worldbuilder's object properties: click one, Shift+click
  // to add, drag a box for many, or find them by name; type to change them, Ctrl+C / Ctrl+V to copy and paste at the
  // cursor (also onto another map), Delete to remove, Q/E to turn. Gameplay objects show, locked to their own tools.
  const insp = { sel: [], copied: null };
  try { insp.copied = JSON.parse(localStorage.getItem('forgeObjectClipboard') || 'null'); } catch (_) { insp.copied = null; }
  const INSPECT_MAX_RINGS = 400;
  const degOf = (rad) => Math.round(((((rad || 0) * 180) / Math.PI) % 360 + 360) % 360);

  async function inspFetch(query) {
    if (!projectId) return null;
    try {
      const r = await fetch(`/api/projects/${projectId}/editor/objects?${new URLSearchParams(query)}`);
      if (!r.ok) {
        let msg = await r.text();
        try { msg = JSON.parse(msg).detail || msg; } catch (_) {}
        host?.toast?.(`Inspector: ${msg}`, true);
        return null;
      }
      return await r.json();
    } catch (err) {
      host?.toast?.(`Inspector: ${err}`, true);
      return null;
    }
  }

  function inspSet(rows, add) {
    if (add) {
      const have = new Map(insp.sel.map((o) => [o.id, o]));
      for (const o of rows) {
        if (have.has(o.id) && rows.length === 1) have.delete(o.id);     // Shift+click on a picked one drops it
        else have.set(o.id, o);
      }
      insp.sel = [...have.values()];
    } else {
      insp.sel = rows;
    }
    renderInspectBox();
    renderCanvas();
  }

  async function inspRefresh() {
    if (!insp.sel.length) return;
    const data = await inspFetch({ ids: insp.sel.map((o) => o.id).join(','), limit: 5000 });
    if (data) { insp.sel = data.objects; renderInspectBox(); renderCanvas(); }
  }

  async function inspPointerUp(startUv, endUv, movePx, add) {
    const [ex] = ext();
    if (movePx < 6) {
      const [x, y] = uvToW(endUv[0], endUv[1]);
      const box = viewBox();
      const r = is3d() ? 45 : Math.max(20, (16 * ex) / Math.max(1, box.w));
      const data = await inspFetch({ x, y, r, limit: 1 });
      if (!data) return;
      if (!data.objects.length) {
        if (!add) inspSet([], false);
        if ($('ed-status-msg')) $('ed-status-msg').textContent = 'No object there. Drag a box to pick everything inside it.';
        return;
      }
      inspSet(data.objects.slice(0, 1), add);
      return;
    }
    const [x0, y0] = uvToW(startUv[0], startUv[1]);
    const [x1, y1] = uvToW(endUv[0], endUv[1]);
    const data = await inspFetch({ box: [x0, y0, x1, y1].map((n) => n.toFixed(1)).join(','), limit: 2000 });
    if (!data) return;
    inspSet(data.objects, add);
    if (data.total > data.objects.length && $('ed-status-msg')) {
      $('ed-status-msg').textContent = `${data.total} objects in the box; the first ${data.objects.length} are picked.`;
    }
  }

  function inspFree() { return insp.sel.filter((o) => !o.locked); }

  async function inspApply(set, delta) {
    const free = inspFree();
    if (!free.length) { host?.toast?.('Only gameplay objects are picked: move those with Select.', true); return; }
    const data = await runAction('inspect_edit', { ids: free.map((o) => o.id), set, delta });
    if (data) await inspRefresh();
  }

  async function inspDelete() {
    const free = inspFree();
    if (!free.length) { host?.toast?.('Only gameplay objects are picked: delete those with Select.', true); return; }
    const data = await runAction('inspect_delete', { ids: free.map((o) => o.id) });
    if (data) inspSet(insp.sel.filter((o) => o.locked), false);
  }

  function inspCopy() {
    const free = inspFree();
    if (!free.length) { host?.toast?.('Pick some objects first (gameplay objects are not copied).', true); return; }
    const cx = free.reduce((a, o) => a + o.x, 0) / free.length;
    const cy = free.reduce((a, o) => a + o.y, 0) / free.length;
    insp.copied = free.map((o) => ({ template: o.template, dx: +(o.x - cx).toFixed(1), dy: +(o.y - cy).toFixed(1), z: o.z, angle: o.angle, scale: o.scale }));
    try { localStorage.setItem('forgeObjectClipboard', JSON.stringify(insp.copied)); } catch (_) {}
    host?.toast?.(`Copied ${free.length} object${free.length === 1 ? '' : 's'}: Ctrl+V pastes them at the cursor.`);
    renderInspectBox();
  }

  async function inspPaste() {
    if (!insp.copied?.length) { host?.toast?.('Nothing copied yet: pick objects and press Ctrl+C.', true); return; }
    const uv = hoverUv && hoverUv[0] >= 0 && hoverUv[0] <= 1 && hoverUv[1] >= 0 && hoverUv[1] <= 1 ? hoverUv : [0.5, 0.5];
    const [x, y] = uvToW(uv[0], uv[1]);
    const data = await runAction('inspect_paste', { x, y, items: insp.copied });
    if (data?.last_pasted?.length) {
      const got = await inspFetch({ ids: data.last_pasted.join(','), limit: 5000 });
      if (got) inspSet(got.objects, false);
    }
  }

  async function inspFind() {
    const q = ($('ed-insp-q')?.value || '').trim();
    const out = $('ed-insp-found');
    if (!out) return;
    if (!q) { out.classList.add('hidden'); out.innerHTML = ''; return; }
    const data = await inspFetch({ q, limit: 1 });
    if (!data) return;
    out.classList.remove('hidden');
    if (!data.templates.length) { out.innerHTML = '<p class="muted small">No object on this map matches.</p>'; return; }
    out.innerHTML = `<p class="muted small">${data.total} match${data.total === 1 ? '' : 'es'} · click a name to pick them all (Shift adds)</p>` +
      data.templates.slice(0, 40).map((t) => `<button type="button" class="ed-insp-tpl" data-tpl="${escapeHtml(t.template)}">` +
        `<span>${escapeHtml(t.template)}</span><span class="muted small">${escapeHtml(t.kind)} · ${t.count}</span></button>`).join('');
    out.querySelectorAll('[data-tpl]').forEach((b) => {
      b.onclick = async (ev) => {
        const got = await inspFetch({ q: b.dataset.tpl, limit: 5000 });
        if (!got) return;
        if (tool !== 'inspect') setActiveTool('inspect');
        inspSet(got.objects.filter((o) => o.template === b.dataset.tpl), ev.shiftKey);
      };
    });
  }

  function inspNum(id) {
    const el = $(id);
    if (!el || el.value.trim() === '') return null;
    const n = parseFloat(el.value);
    return Number.isFinite(n) ? n : null;
  }

  function renderInspectBox() {
    const box = $('ed-insp-box');
    if (!box) return;
    const sel = insp.sel;
    const copied = insp.copied?.length ? `${insp.copied.length} copied · Ctrl+V pastes at the cursor` : '';
    if (!sel.length) {
      box.classList.toggle('hidden', !copied);
      box.innerHTML = copied ? `<p class="muted small" style="margin:0">Nothing picked · ${copied}</p>` : '';
      return;
    }
    box.classList.remove('hidden');
    const free = inspFree();
    const locked = sel.length - free.length;
    const lockNote = locked ? `<p class="muted small ed-insp-lock">${sel.length === 1 ? `This is ${escapeHtml(sel[0].locked)}.` : `${locked} gameplay object${locked === 1 ? '' : 's'} picked: left to their own tools.`}</p>` : '';
    const copiedNote = copied ? `<p class="muted small" style="margin:.3rem 0 0">${copied}</p>` : '';
    const buttons = `<div class="ed-inline-row" style="margin-top:.4rem;gap:.3rem;flex-wrap:wrap">
        <button type="button" id="ed-insp-apply" class="primary small-btn" ${free.length ? '' : 'disabled'} title="Enter">Apply</button>
        <button type="button" id="ed-insp-copy" class="ghost small-btn" ${free.length ? '' : 'disabled'} title="Ctrl+C">Copy</button>
        <button type="button" id="ed-insp-paste" class="ghost small-btn" ${insp.copied?.length ? '' : 'disabled'} title="Ctrl+V pastes at the cursor">Paste</button>
        <button type="button" id="ed-insp-del" class="ghost small-btn danger" ${free.length ? '' : 'disabled'} title="Delete">Delete</button>
        <button type="button" id="ed-insp-clear" class="ghost small-btn" title="Esc">Clear</button>
      </div>`;
    if (sel.length === 1) {
      const o = sel[0];
      const dis = o.locked ? 'disabled' : '';
      box.innerHTML = `
        <div class="ed-sel-head"><strong>${escapeHtml(o.template)}</strong><span class="muted small">${escapeHtml(o.kind)}${o.owner ? ` · ${escapeHtml(o.owner)}` : ''}</span></div>
        ${lockNote}
        <div class="ed-insp-grid">
          <label class="wide">Object<input id="ed-insp-tpl" type="text" value="${escapeHtml(o.template)}" ${dis} spellcheck="false"></label>
          <label>X<input id="ed-insp-x" type="number" step="1" value="${o.x}" ${dis}></label>
          <label>Y<input id="ed-insp-y" type="number" step="1" value="${o.y}" ${dis}></label>
          <label>Height<input id="ed-insp-z" type="number" step="1" value="${o.z}" ${dis} title="Above the ground"></label>
          <label>Angle °<input id="ed-insp-ang" type="number" step="5" value="${degOf(o.angle)}" ${dis}></label>
          <label>Scale<input id="ed-insp-scale" type="number" step="0.05" min="0.1" max="10" value="${o.scale}" ${dis}></label>
        </div>${copiedNote}${buttons}`;
    } else {
      const counts = new Map();
      for (const o of sel) counts.set(o.template, (counts.get(o.template) || 0) + 1);
      const list = [...counts.entries()].sort((a, b) => b[1] - a[1]).slice(0, 8)
        .map(([t, n]) => `<li><span>${escapeHtml(t)}</span><span class="muted">${n}</span></li>`).join('');
      box.innerHTML = `
        <div class="ed-sel-head"><strong>${sel.length} objects</strong><span class="muted small">${counts.size} kind${counts.size === 1 ? '' : 's'}</span></div>
        <ul class="ed-insp-list">${list}${counts.size > 8 ? `<li class="muted">and ${counts.size - 8} more</li>` : ''}</ul>
        ${lockNote}
        <div class="ed-insp-grid">
          <label>Move X by<input id="ed-insp-dx" type="number" step="10" placeholder="0"></label>
          <label>Move Y by<input id="ed-insp-dy" type="number" step="10" placeholder="0"></label>
          <label>Turn by °<input id="ed-insp-dang" type="number" step="15" placeholder="0"></label>
          <label>Scale ×<input id="ed-insp-dscale" type="number" step="0.1" min="0.1" max="10" placeholder="1"></label>
          <label class="wide">Replace all with<input id="ed-insp-tpl" type="text" placeholder="another object's name" spellcheck="false"></label>
        </div>${copiedNote}${buttons}`;
    }
    $('ed-insp-apply').onclick = () => {
      const set = {};
      const delta = {};
      const tpl = ($('ed-insp-tpl')?.value || '').trim();
      if (sel.length === 1) {
        const o = sel[0];
        if (tpl && tpl !== o.template) set.template = tpl;
        const x = inspNum('ed-insp-x'), y = inspNum('ed-insp-y'), z = inspNum('ed-insp-z');
        const a = inspNum('ed-insp-ang'), sc = inspNum('ed-insp-scale');
        if (x !== null && Math.abs(x - o.x) > 0.05) set.x = x;
        if (y !== null && Math.abs(y - o.y) > 0.05) set.y = y;
        if (z !== null && Math.abs(z - o.z) > 0.05) set.z = z;
        if (a !== null && a !== degOf(o.angle)) set.angle = (a * Math.PI) / 180;
        if (sc !== null && Math.abs(sc - o.scale) > 1e-3) set.scale = sc;
      } else {
        if (tpl) set.template = tpl;
        const dx = inspNum('ed-insp-dx'), dy = inspNum('ed-insp-dy'), da = inspNum('ed-insp-dang'), ds = inspNum('ed-insp-dscale');
        if (dx) delta.x = dx;
        if (dy) delta.y = dy;
        if (da) delta.angle = (da * Math.PI) / 180;
        if (ds && ds !== 1) delta.scale = ds;
      }
      if (!Object.keys(set).length && !Object.keys(delta).length) { host?.toast?.('Nothing changed yet: type a new value first.'); return; }
      inspApply(set, delta);
    };
    box.querySelectorAll('.ed-insp-grid input').forEach((el) => {
      el.onkeydown = (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); $('ed-insp-apply')?.click(); } };
    });
    $('ed-insp-copy').onclick = inspCopy;
    $('ed-insp-paste').onclick = inspPaste;
    $('ed-insp-del').onclick = inspDelete;
    $('ed-insp-clear').onclick = () => inspSet([], false);
  }

  function drawInspectPlan(ctx, toPx) {
    if (tool !== 'inspect') return;
    const [ex, ey] = ext();
    ctx.save();
    ctx.lineWidth = 1.5;
    for (const o of insp.sel.slice(0, 3000)) {
      const [px, py] = toPx(o.x / ex, 1 - o.y / ey);
      ctx.strokeStyle = o.locked ? 'rgba(255,190,90,.95)' : 'rgba(127,211,255,.95)';
      ctx.beginPath();
      ctx.arc(px, py, 5, 0, Math.PI * 2);
      ctx.stroke();
    }
    if (pointerDown && dragStartUv && dragCurUv) {
      const [ax, ay] = toPx(dragStartUv[0], dragStartUv[1]);
      const [bx, by] = toPx(dragCurUv[0], dragCurUv[1]);
      ctx.setLineDash([5, 4]);
      ctx.strokeStyle = 'rgba(127,211,255,.95)';
      ctx.fillStyle = 'rgba(127,211,255,.10)';
      ctx.fillRect(Math.min(ax, bx), Math.min(ay, by), Math.abs(bx - ax), Math.abs(by - ay));
      ctx.strokeRect(Math.min(ax, bx), Math.min(ay, by), Math.abs(bx - ax), Math.abs(by - ay));
    }
    ctx.restore();
  }

  function inspect3d(spec) {
    if (tool !== 'inspect') return;
    for (const o of insp.sel.slice(0, INSPECT_MAX_RINGS)) {
      spec.rings.push({ x: o.x, y: o.y, r: Math.max(18, 22 * (o.scale || 1)), color: o.locked ? 0xffbe5a : 0x7fd3ff });
    }
    if (pointerDown && dragStartUv && dragCurUv) {
      const [ax, ay] = uvToW(dragStartUv[0], dragStartUv[1]);
      const [bx, by] = uvToW(dragCurUv[0], dragCurUv[1]);
      spec.lines.push({ pts: [[ax, ay], [bx, ay], [bx, by], [ax, by], [ax, ay]], color: 0x7fd3ff, dashed: true });
    }
  }

  function inspectKeys(e) {
    if (tool !== 'inspect') return false;
    const mod = e.ctrlKey || e.metaKey;
    const k = e.key.toLowerCase();
    if (mod && k === 'c') { e.preventDefault(); inspCopy(); return true; }
    if (mod && k === 'v') { e.preventDefault(); inspPaste(); return true; }
    if (mod && k === 'a') {
      e.preventDefault();
      const [ex, ey] = ext();
      inspFetch({ box: `0,0,${ex},${ey}`, limit: 5000 }).then((d) => d && inspSet(d.objects, false));
      return true;
    }
    if ((e.key === 'Delete' || e.key === 'Backspace') && insp.sel.length) { e.preventDefault(); inspDelete(); return true; }
    if (e.key === 'Escape' && insp.sel.length) { e.preventDefault(); inspSet([], false); return true; }
    if ((k === 'q' || k === 'e') && !mod && inspFree().length) {
      e.preventDefault();
      inspApply({}, { angle: ((k === 'e' ? 15 : -15) * Math.PI) / 180 });
      return true;
    }
    return false;
  }


  // ------------------------------------------------------------------ Ground texture painting
  // Worldbuilder's texture brush: any of the game's ground textures painted along a stroke, a natural or hard edge,
  // optionally only over one texture; "Pick from map" reads the texture under the next click.
  const tex = { list: null, name: '', only: '', picking: '', loading: null, pid: null };

  async function texLoad(force) {
    if (!projectId) return null;
    if (tex.pid !== projectId) { tex.pid = projectId; tex.list = null; tex.name = ''; tex.only = ''; }
    if (tex.list && !force) return tex.list;
    if (tex.loading) return tex.loading;
    tex.loading = fetch(`/api/projects/${projectId}/editor/textures`).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    const data = await tex.loading;
    tex.loading = null;
    if (data) {
      tex.list = data;
      if (!tex.name) tex.name = (data.map.find((t) => !t.cliff) || data.map[0] || {}).name || '';
      texRender();
    }
    return data;
  }

  function texSwatch(name, sub, cls) {
    const enc = encodeURIComponent(name);
    return `<button type="button" class="ed-tex-sw ${cls}" data-tex="${escapeHtml(name)}" title="${escapeHtml(name)}">` +
      `<img loading="lazy" src="/api/terrain-textures/${enc}.jpg" alt="">` +
      `<span class="ed-tex-name">${escapeHtml(name)}</span>${sub ? `<span class="ed-tex-sub">${sub}</span>` : ''}</button>`;
  }

  function texRender() {
    const grid = $('ed-tex-grid');
    if (!grid || !tex.list) return;
    const q = ($('ed-tex-q')?.value || '').trim().toLowerCase();
    const match = (n) => !q || q.split(/\s+/).every((w) => n.toLowerCase().includes(w));
    const onMap = tex.list.map.filter((t) => match(t.name));
    const mapNames = new Set(tex.list.map.map((t) => t.name.toLowerCase()));
    const game = tex.list.game.filter((t) => !mapNames.has(t.name.toLowerCase()) && match(t.name));
    const sel = (n) => (n === tex.name ? 'on' : '');
    let html = `<div class="ed-tex-head">On this map · ${tex.list.map.length}/${tex.list.max}</div><div class="ed-tex-row">` +
      onMap.map((t) => texSwatch(t.name, t.cliff ? 'cliffs' : `${(t.share * 100).toFixed(t.share < 0.01 ? 1 : 0)}%`, sel(t.name))).join('') + '</div>';
    if (game.length) {
      let group = '';
      html += '<div class="ed-tex-head">The game\'s textures</div>';
      for (const t of game.slice(0, q ? 200 : 400)) {
        if (t.group !== group) { group = t.group; html += `<div class="ed-tex-group">${escapeHtml(group)}</div>`; }
        html += texSwatch(t.name, '', sel(t.name));
      }
    } else if (!tex.list.game.length) {
      html += '<p class="muted small">The game\'s texture list needs the game\'s files; the map\'s own textures can still be painted.</p>';
    }
    grid.innerHTML = html;
    grid.querySelectorAll('[data-tex]').forEach((b) => {
      b.onclick = () => {
        tex.name = b.dataset.tex;
        if (tool !== 'paint_texture') setActiveTool('paint_texture');
        texRender();
      };
    });
    if ($('ed-tex-cur')) $('ed-tex-cur').textContent = tex.name || '—';
    if ($('ed-tex-only-name')) $('ed-tex-only-name').textContent = tex.only || 'a texture picked from the map';
  }

  async function texPick(uv) {
    const [x, y] = uvToW(uv[0], uv[1]);
    try {
      const r = await fetch(`/api/projects/${projectId}/editor/textures?x=${x.toFixed(1)}&y=${y.toFixed(1)}`);
      const d = r.ok ? await r.json() : null;
      if (d?.texture) {
        if (tex.picking === 'only') { tex.only = d.texture; if ($('ed-tex-only')) $('ed-tex-only').checked = true; }
        else tex.name = d.texture;
        if ($('ed-status-msg')) $('ed-status-msg').textContent = `Picked ${d.texture}.`;
      }
    } catch (_) {}
    tex.picking = '';
    document.querySelectorAll('#ed-tex-pick, #ed-tex-pick-only').forEach((b) => b.classList.remove('active'));
    texRender();
  }

  async function texPaint(points) {
    if (!tex.name) { host?.toast?.('Pick a texture to paint first.', true); return; }
    const data = await runAction('paint_texture', {
      points, radius: parseFloat($('ed-tex-radius')?.value || '160'), texture: tex.name,
      edge: $('ed-tex-edge')?.value || 'soft', only: $('ed-tex-only')?.checked && tex.only ? tex.only : '',
    });
    if (data) texLoad(true);
  }

  function texWire() {
    $('ed-tex-q')?.addEventListener('input', () => texRender());
    const pick = (mode) => () => {
      tex.picking = tex.picking === mode ? '' : mode;
      if (tex.picking && tool !== 'paint_texture') setActiveTool('paint_texture');
      $('ed-tex-pick')?.classList.toggle('active', tex.picking === 'name');
      $('ed-tex-pick-only')?.classList.toggle('active', tex.picking === 'only');
      if (tex.picking && $('ed-status-msg')) $('ed-status-msg').textContent = 'Click the map to pick the texture there.';
    };
    $('ed-tex-pick')?.addEventListener('click', pick('name'));
    $('ed-tex-pick-only')?.addEventListener('click', pick('only'));
    const rad = $('ed-tex-radius');
    rad?.addEventListener('input', () => { if ($('ed-trad-out')) $('ed-trad-out').textContent = rad.value; renderCanvas(); });
  }


  // ------------------------------------------------------------------ Sun and light
  // The map's sun: presets (dawn ... night) and its bearing, height and colours; the 3D view previews before Apply.
  const light = { data: null, pid: null };
  const hexOf = (rgb) => '#' + rgb.map((v) => Math.round(Math.max(0, Math.min(1, v)) * 255).toString(16).padStart(2, '0')).join('');
  const rgbOf = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);

  function lightValues() {
    return {
      azimuth: parseFloat($('ed-light-az')?.value || '230'), elevation: parseFloat($('ed-light-el')?.value || '38'),
      sun: rgbOf($('ed-light-sun')?.value || '#c7b89e'), ambient: rgbOf($('ed-light-amb')?.value || '#33363d'),
    };
  }

  function lightShow(v) {
    if ($('ed-light-az')) $('ed-light-az').value = String(Math.round(v.azimuth));
    if ($('ed-light-el')) $('ed-light-el').value = String(Math.round(v.elevation));
    if ($('ed-light-sun')) $('ed-light-sun').value = hexOf(v.sun);
    if ($('ed-light-amb')) $('ed-light-amb').value = hexOf(v.ambient);
    lightLabels();
  }

  function lightLabels() {
    const az = Math.round(parseFloat($('ed-light-az')?.value || '0'));
    const compass = ['N', 'NE', 'E', 'SE', 'S', 'SW', 'W', 'NW'][Math.round(az / 45) % 8];
    if ($('ed-light-az-out')) $('ed-light-az-out').textContent = `${az}° (${compass})`;
    if ($('ed-light-el-out')) $('ed-light-el-out').textContent = `${Math.round(parseFloat($('ed-light-el')?.value || '0'))}°`;
  }

  function lightPreview() {
    const v = lightValues();
    const a = (v.azimuth * Math.PI) / 180, e = (Math.max(2, v.elevation) * Math.PI) / 180;
    const dir = [-Math.sin(a) * Math.cos(e), -Math.cos(a) * Math.cos(e), -Math.sin(e)];
    const sun = { terrain: { ambient: v.ambient, diffuse: v.sun, direction: dir },
      objects: { ambient: v.ambient, diffuse: v.sun.map((c) => Math.min(1, c * 1.1)), direction: dir } };
    (h3d || (typeof view3d !== 'undefined' ? view3d?.handle : null))?.previewSun?.(sun);
  }

  async function lightLoad() {
    if (!projectId) return;
    if (light.pid === projectId && light.data) return;
    try {
      const r = await fetch(`/api/projects/${projectId}/editor/lighting`);
      if (!r.ok) return;
      light.data = await r.json();
      light.pid = projectId;
    } catch (_) { return; }
    const box = $('ed-light-presets');
    if (box) {
      box.innerHTML = Object.keys(light.data.presets).map((k) => `<button type="button" class="ghost small-btn" data-light="${k}">${k[0].toUpperCase() + k.slice(1)}</button>`).join('');
      box.querySelectorAll('[data-light]').forEach((b) => {
        b.onclick = () => { lightShow(light.data.presets[b.dataset.light]); lightPreview(); light.preset = b.dataset.light; };
      });
    }
    lightShow(light.data);
  }

  function lightWire() {
    ['ed-light-az', 'ed-light-el', 'ed-light-sun', 'ed-light-amb'].forEach((id) => {
      $(id)?.addEventListener('input', () => { light.preset = ''; lightLabels(); lightPreview(); });
    });
    $('ed-light-apply')?.addEventListener('click', async () => {
      const data = await runAction('set_lighting', { ...lightValues(), preset: light.preset || '' });
      if (data) { light.data = null; light.pid = null; lightLoad(); }
    });
    $('ed-light-reset')?.addEventListener('click', () => { if (light.data) lightShow(light.data); (h3d || (typeof view3d !== 'undefined' ? view3d?.handle : null))?.previewSun?.(null); });
  }


  // ------------------------------------------------------------------ Waypoints and areas
  // Shown while either tool is in hand: waypoints (players' starts grey, Gollum's purple, the map maker's gold),
  // the links of paths, and the named areas; the card lists the map maker's own with a remove button each.
  const MARKER_TOOLS = new Set(['add_waypoints', 'add_area']);
  const markerLabel = (w) => (w.gollum ? `Gollum ${w.name.split('_').pop()}` : (w.locked ? w.name.replace(/^Player_(\d+)_Start$/, 'Start $1') : w.name));
  function markerColour(w) { return w.locked ? '#c9c9c9' : (w.gollum ? '#c38cff' : '#ffd666'); }

  function drawMarkersPlan(ctx, toPx) {
    if (!MARKER_TOOLS.has(tool) || !edState?.marks) return;
    const [ex, ey] = ext();
    const mk = edState.marks;
    const at = (x, y) => toPx(x / ex, 1 - y / ey);
    const byId = new Map(mk.waypoints.map((w) => [w.id, w]));
    ctx.save();
    ctx.font = '11px system-ui, sans-serif';
    for (const a of mk.areas) {
      ctx.beginPath();
      a.points.forEach(([x, y], k) => { const [px, py] = at(x, y); if (k) ctx.lineTo(px, py); else ctx.moveTo(px, py); });
      ctx.closePath();
      ctx.fillStyle = 'rgba(255,157,226,.12)'; ctx.fill();
      ctx.setLineDash([6, 4]); ctx.strokeStyle = 'rgba(255,157,226,.95)'; ctx.lineWidth = 2; ctx.stroke(); ctx.setLineDash([]);
      const cx = a.points.reduce((t, p) => t + p[0], 0) / a.points.length;
      const cy = a.points.reduce((t, p) => t + p[1], 0) / a.points.length;
      const [px, py] = at(cx, cy);
      ctx.fillStyle = '#ffd3f1'; ctx.textAlign = 'center'; ctx.fillText(a.name, px, py);
    }
    ctx.strokeStyle = 'rgba(255,214,102,.9)'; ctx.lineWidth = 2;
    for (const [a, b] of mk.links) {
      const wa = byId.get(a), wb = byId.get(b);
      if (!wa || !wb) continue;
      const [ax, ay] = at(wa.x, wa.y), [bx, by] = at(wb.x, wb.y);
      ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke();
      const ang = Math.atan2(by - ay, bx - ax), mx = (ax + bx) / 2, my = (ay + by) / 2;
      ctx.beginPath(); ctx.moveTo(mx + 6 * Math.cos(ang), my + 6 * Math.sin(ang));
      ctx.lineTo(mx + 6 * Math.cos(ang + 2.5), my + 6 * Math.sin(ang + 2.5));
      ctx.lineTo(mx + 6 * Math.cos(ang - 2.5), my + 6 * Math.sin(ang - 2.5)); ctx.closePath();
      ctx.fillStyle = 'rgba(255,214,102,.9)'; ctx.fill();
    }
    ctx.textAlign = 'left';
    for (const w of mk.waypoints) {
      const [px, py] = at(w.x, w.y);
      ctx.beginPath(); ctx.moveTo(px, py - 6); ctx.lineTo(px + 6, py); ctx.lineTo(px, py + 6); ctx.lineTo(px - 6, py); ctx.closePath();
      ctx.fillStyle = markerColour(w); ctx.fill(); ctx.strokeStyle = 'rgba(0,0,0,.7)'; ctx.lineWidth = 1; ctx.stroke();
      ctx.fillStyle = 'rgba(0,0,0,.6)'; ctx.fillText(markerLabel(w), px + 9, py + 5);
      ctx.fillStyle = markerColour(w); ctx.fillText(markerLabel(w), px + 8, py + 4);
    }
    ctx.restore();
  }

  function markers3d(spec) {
    if (!MARKER_TOOLS.has(tool) || !edState?.marks) return;
    const mk = edState.marks;
    const byId = new Map(mk.waypoints.map((w) => [w.id, w]));
    for (const w of mk.waypoints) spec.rings.push({ x: w.x, y: w.y, r: 16, color: hexCol(markerColour(w)) });
    for (const [a, b] of mk.links) {
      const wa = byId.get(a), wb = byId.get(b);
      if (wa && wb) spec.lines.push({ pts: [[wa.x, wa.y], [wb.x, wb.y]], color: 0xffd666 });
    }
    for (const a of mk.areas) spec.lines.push({ pts: [...a.points, a.points[0]], color: 0xff9de2, dashed: true });
  }

  function markersList() {
    const box = $('ed-mk-list');
    if (!box || !edState?.marks) return;
    const mk = edState.marks;
    const rows = [
      ...mk.waypoints.filter((w) => !w.locked).map((w) => ({ kind: 'waypoint', name: w.name, label: markerLabel(w), tag: w.gollum ? 'spawn point' : 'waypoint' })),
      ...mk.areas.map((a) => ({ kind: 'area', name: a.name, label: a.name, tag: 'area' })),
    ];
    box.innerHTML = rows.length
      ? rows.map((r) => `<div class="ed-mk-row"><span title="${escapeHtml(r.name)}">${escapeHtml(r.label)}</span><span class="muted small">${r.tag}</span><button type="button" class="ghost small-btn" data-mk-kind="${r.kind}" data-mk-name="${escapeHtml(r.name)}" title="Remove">&#10005;</button></div>`).join('')
      : '<div class="muted small">None yet. The players\' starts are not listed: they move with their fortresses.</div>';
    box.querySelectorAll('[data-mk-name]').forEach((b) => {
      b.onclick = () => runAction('delete_marker', { kind: b.dataset.mkKind, name: b.dataset.mkName });
    });
  }


  // ------------------------------------------------------------------ Measure and height probe
  // Hover: the ground's height, slope and kind under the cursor. Drag (or click A then B): the line's length, the walk
  // round water and cliffs, its rise and steepest stretch, march times, and a height profile in the card.
  const meas = { line: null, data: null, hoverT: 0, hoverBusy: false, hover: null };

  function measureHover(uv) {
    if (tool !== 'measure' || !uv || meas.hoverBusy) return;
    const now = performance.now();
    if (now - meas.hoverT < 110) return;
    meas.hoverT = now;
    meas.hoverBusy = true;
    const [x, y] = uvToW(Math.max(0, Math.min(1, uv[0])), Math.max(0, Math.min(1, uv[1])));
    fetch(`/api/projects/${projectId}/editor/probe?x0=${x.toFixed(1)}&y0=${y.toFixed(1)}`)
      .then((r) => (r.ok ? r.json() : null)).then((d) => {
        meas.hover = d?.a || null;
        if (meas.hover && $('ed-ms-hover')) {
          const h = meas.hover;
          $('ed-ms-hover').textContent = `Height ${h.z} · ${h.ground}${h.water_depth ? ` (${h.water_depth} deep)` : ''} · slope ${h.slope}° · ${h.texture || ''}`;
        }
        renderCanvas();
      }).catch(() => {}).finally(() => { meas.hoverBusy = false; });
  }

  async function measureLine(a, b) {
    const [x0, y0] = uvToW(a[0], a[1]);
    const [x1, y1] = uvToW(b[0], b[1]);
    meas.line = [a, b];
    meas.data = null;
    renderCanvas();
    try {
      const r = await fetch(`/api/projects/${projectId}/editor/probe?x0=${x0.toFixed(1)}&y0=${y0.toFixed(1)}&x1=${x1.toFixed(1)}&y1=${y1.toFixed(1)}`);
      meas.data = r.ok ? await r.json() : null;
    } catch (_) { meas.data = null; }
    measureShow();
    renderCanvas();
  }

  const fmtS = (s) => (s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`);

  function measureShow() {
    const d = meas.data;
    const out = $('ed-ms-out');
    if (!out) return;
    if (!d) {
      out.textContent = 'Drag on the map (or click one end, then the other).';
      $('ed-ms-profile')?.classList.add('hidden');      // the height chart shows once there is a line to draw
      return;
    }
    const walk = d.walk == null ? 'no way round on foot' : (d.walk > d.distance * 1.03 ? `${d.walk} walking round` : 'a straight walk');
    out.innerHTML = `<b>${d.distance}</b> straight · ${walk}<br>`
      + `Rise <b>${d.rise > 0 ? '+' : ''}${d.rise}</b> (${d.a.z} → ${d.b.z}) · steepest ${d.steepest}°`
      + `${d.blocked_share ? ` · ${Math.round(d.blocked_share * 100)}% of the line can't be walked` : ''}<br>`
      + `March: soldiers ${fmtS(d.foot_s)} · cavalry ${fmtS(d.horse_s)}`;
    const cv = $('ed-ms-profile');
    if (!cv) return;
    cv.classList.remove('hidden');                       // shown before it is sized: a hidden canvas has no width
    const ctx = cv.getContext('2d');
    const W = cv.width = cv.clientWidth * (window.devicePixelRatio || 1) || 300;
    const H = cv.height = cv.clientHeight * (window.devicePixelRatio || 1) || 70;
    ctx.clearRect(0, 0, W, H);
    const p = d.profile;
    const wl = edState?.water_level;
    let lo = Math.min(...p, wl ?? Infinity), hi = Math.max(...p, wl ?? -Infinity);
    if (hi - lo < 20) { const m = (hi + lo) / 2; lo = m - 10; hi = m + 10; }
    const X = (i) => (i / (p.length - 1)) * W, Y = (z) => H - 4 - ((z - lo) / (hi - lo)) * (H - 8);
    if (wl != null && !edState?.below) {
      ctx.fillStyle = 'rgba(88,192,255,.25)';
      ctx.fillRect(0, Y(wl), W, H - Y(wl));
    }
    ctx.beginPath(); ctx.moveTo(0, H);
    p.forEach((z, i) => ctx.lineTo(X(i), Y(z)));
    ctx.lineTo(W, H); ctx.closePath();
    ctx.fillStyle = 'rgba(200,170,110,.35)'; ctx.fill();
    ctx.beginPath(); p.forEach((z, i) => (i ? ctx.lineTo(X(i), Y(z)) : ctx.moveTo(X(i), Y(z))));
    ctx.strokeStyle = '#f2c777'; ctx.lineWidth = 2 * (window.devicePixelRatio || 1); ctx.stroke();
  }

  function drawMeasurePlan(ctx, toPx) {
    if (tool !== 'measure') return;
    const line = pointerDown && dragStartUv && dragCurUv ? [dragStartUv, dragCurUv] : (meas.pending ? [meas.pending, hoverUv || meas.pending] : meas.line);
    if (!line) return;
    const [ax, ay] = toPx(line[0][0], line[0][1]);
    const [bx, by] = toPx(line[1][0], line[1][1]);
    ctx.save();
    ctx.strokeStyle = '#f8d468'; ctx.lineWidth = 2.5; ctx.setLineDash([7, 5]);
    ctx.beginPath(); ctx.moveTo(ax, ay); ctx.lineTo(bx, by); ctx.stroke(); ctx.setLineDash([]);
    for (const [px, py] of [[ax, ay], [bx, by]]) { ctx.beginPath(); ctx.arc(px, py, 4, 0, Math.PI * 2); ctx.fillStyle = '#f8d468'; ctx.fill(); }
    const d = line === meas.line ? meas.data : null;
    const [ex, ey] = ext();
    const len = Math.round(Math.hypot((line[1][0] - line[0][0]) * ex, (line[1][1] - line[0][1]) * ey));
    const label = d ? `${d.distance}${d.walk == null ? ' · no way round' : (d.walk > d.distance * 1.03 ? ` · walk ${d.walk}` : '')} · rise ${d.rise > 0 ? '+' : ''}${d.rise}` : `${len}`;
    ctx.font = 'bold 12px system-ui, sans-serif';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'alphabetic';
    const tw = ctx.measureText(label).width + 10;
    const mx = (ax + bx) / 2 - tw / 2, my = (ay + by) / 2 - 22;
    ctx.fillStyle = 'rgba(18,14,10,.85)'; ctx.fillRect(mx, my, tw, 18);
    ctx.fillStyle = '#f8d468'; ctx.fillText(label, mx + 5, my + 13);
    ctx.restore();
  }

  function measure3d(spec) {
    if (tool !== 'measure') return;
    const line = pointerDown && dragStartUv && dragCurUv ? [dragStartUv, dragCurUv] : meas.line;
    if (!line) return;
    spec.lines.push({ pts: [uvToW(line[0][0], line[0][1]), uvToW(line[1][0], line[1][1])], color: 0xf8d468, dashed: true });
    for (const p of line) { const [x, y] = uvToW(p[0], p[1]); spec.rings.push({ x, y, r: 14, color: 0xf8d468 }); }
  }

  function measurePointerUp(startUv, endUv, movePx) {
    if (tool !== 'measure') return false;
    if (movePx >= 10) { meas.pending = null; measureLine(startUv, endUv); return true; }
    if (meas.pending) { const a = meas.pending; meas.pending = null; measureLine(a, endUv); return true; }
    meas.pending = endUv;
    meas.line = null; meas.data = null;
    if ($('ed-ms-out')) $('ed-ms-out').textContent = 'Now click the other end.';
    renderCanvas();
    return true;
  }


  // ------------------------------------------------------------------ Ambient sound
  // The map's sound bed (one, over the whole map) and its point sounds; shown with their ranges while placing.
  const snd = { list: null };

  function soundLoad() {
    if (snd.list) { soundShow(); return; }
    fetch('/api/editor/sounds').then((r) => (r.ok ? r.json() : null)).then((d) => {
      if (!d) return;
      snd.list = d;
      const pt = $('ed-sd-point');
      if (pt) {
        pt.innerHTML = d.groups.map((g) => `<optgroup label="${escapeHtml(g.name)}">${g.sounds.map((n) => `<option value="${escapeHtml(n)}">${escapeHtml(n.replace(/^Amb_/, ''))}</option>`).join('')}</optgroup>`).join('');
      }
      soundShow();
    }).catch(() => {});
  }

  function soundShow() {
    const s = edState?.sounds;
    const bed = $('ed-sd-bed');
    if (bed && snd.list) {
      const cur = s?.bed || '';
      bed.innerHTML = `<option value="">(none)</option>` + snd.list.beds.map((n) => `<option value="${escapeHtml(n)}"${n === cur ? ' selected' : ''}>${escapeHtml(n.replace(/^AmbStream_/, ''))}</option>`).join('');
    }
    if ($('ed-sd-info') && s) $('ed-sd-info').textContent = `${s.points.length} point sound${s.points.length === 1 ? '' : 's'} on this map. Inspect Objects moves or removes them.`;
  }

  function soundWire() {
    $('ed-sd-bed')?.addEventListener('change', () => runAction('set_sound_bed', { template: $('ed-sd-bed').value }));
    $('ed-sd-range')?.addEventListener('input', () => {
      const v = parseFloat($('ed-sd-range').value || '0');
      if ($('ed-sd-range-out')) $('ed-sd-range-out').textContent = v > 0 ? `${v}` : 'game default';
      renderCanvas();
    });
  }

  function drawSoundsPlan(ctx, toPx) {
    if (tool !== 'add_sound' || !edState?.sounds) return;
    const [ex, ey] = ext();
    const pxPer = Math.abs(toPx(1, 0)[0] - toPx(0, 0)[0]) / ex;
    ctx.save();
    for (const p of edState.sounds.points) {
      const [px, py] = toPx(p.x / ex, 1 - p.y / ey);
      if (p.range) {
        ctx.beginPath(); ctx.arc(px, py, p.range * pxPer, 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(140,220,200,.35)'; ctx.lineWidth = 1; ctx.stroke();
      }
      ctx.beginPath(); ctx.arc(px, py, 3.5, 0, Math.PI * 2);
      ctx.fillStyle = 'rgba(140,220,200,.95)'; ctx.fill();
    }
    const r = parseFloat($('ed-sd-range')?.value || '0');
    if (hoverUv && r > 0) {
      const [hx, hy] = toPx(hoverUv[0], hoverUv[1]);
      ctx.setLineDash([5, 4]); ctx.beginPath(); ctx.arc(hx, hy, r * pxPer, 0, Math.PI * 2);
      ctx.strokeStyle = 'rgba(140,220,200,.9)'; ctx.lineWidth = 1.5; ctx.stroke();
    }
    ctx.restore();
  }

  function sounds3d(spec) {
    if (tool !== 'add_sound' || !edState?.sounds) return;
    for (const p of edState.sounds.points.slice(0, 400)) spec.rings.push({ x: p.x, y: p.y, r: Math.max(14, p.range || 0), color: 0x8cdcc8, dashed: !!p.range });
  }

  function hexCol(css) {
    return parseInt(String(css || '#ffd666').replace('#', '').slice(0, 6), 16);
  }

  function render3d() {
    if (!is3d()) return;
    const spec = { rings: [], lines: [], ribbons: [], beacons: [], bridges: [], w3dGhost: null };
    const objs = edState?.editable_objects || [];
    const ring = (u, v, r, color, dashed = false) => {
      const [x, y] = uvToW(u, v);
      spec.rings.push({ x, y, r, color, dashed });
    };
    const ptsW = (pts) => pts.map((p) => uvToW(p.u, p.v));
    const bridgeSpec = (chk, primary) => {
      const [ax, ay] = uvToW(chk.deckA[0], chk.deckA[1]);
      const [bx, by] = uvToW(chk.deckB[0], chk.deckB[1]);
      return { ax, ay, bx, by, width: chk.width || 120, valid: !!chk.ok, primary, headlandA: !!chk.usedHeadlands, headlandB: !!chk.usedHeadlands };
    };

    // Selection & hover
    for (const id of [selectedId, hoveredId]) {
      const o = id && objs.find((x) => x.id === id);
      if (!o) continue;
      const r = o.kind === 'base' ? 150 : (o.kind === 'bridge' ? 90 : (o.kind === 'scene' ? 120 : 60));
      spec.rings.push({ x: o.x, y: o.y, r, color: id === selectedId ? 0x7fd3ff : 0xffffff, dashed: id !== selectedId });
    }
    inspect3d(spec);
    markers3d(spec);
    measure3d(spec);
    sounds3d(spec);
    if (tool === 'select' && pointerDown && draggingObj && dragCurUv) {
      const [tx, ty] = uvToW(dragCurUv[0], dragCurUv[1]);
      const dKind = draggingObj.template === 'ShipWright' ? 'port' : draggingObj.kind;
      const ok = draggingObj.kind === 'bridge' || checkSpotLocal(dKind, draggingObj.template, dragCurUv[0], dragCurUv[1], draggingObj.id).ok;
      spec.lines.push({ pts: [[draggingObj.x, draggingObj.y], [tx, ty]], color: ok ? 0x74f584 : 0xff5b54, dashed: true });
      spec.rings.push({ x: tx, y: ty, r: 70, color: ok ? 0x74f584 : 0xff5b54 });
    }

    const radiusTool = ['brush', 'grove', 'erase_scenery', 'biome_brush', 'cavern', 'paint_texture'].includes(tool)
      || (tool === 'stamp_landform' && !isLineTool());
    const brushCol = tool === 'brush' && brushMode === 'impassable' ? 0xff5555
      : (tool === 'brush' && brushMode === 'carve_water' ? 0x58c0ff : 0xffd666);
    if (radiusTool && hoverUv && !(polyPhase !== 'idle')) {
      const [hu, hv] = hoverUv;
      mirrorUvs(hu, hv).forEach(([mu, mv], k) => ring(mu, mv, currentRadiusUnits(), brushCol, k > 0));
    }
    if (STROKE_TOOLS.has(tool) && pointerDown && strokePts.length >= 2) {
      const pts = ptsW(strokePts);
      if (tool === 'add_pond' || tool === 'add_area') pts.push(pts[0]);
      spec.lines.push({ pts, color: tool === 'add_pond' ? 0x58c0ff : (tool === 'add_area' ? 0xff9de2 : brushCol) });
    }

    // Placement tools: a live 3D model ghost (mirrored copies fainter), green where it may go.
    const placeTpl = tool === 'add_lair' ? ($('ed-lair-tpl')?.value || 'WargLair') : (tool === 'add_asset' ? selectedAsset : (tool === 'add_obj' ? addTpl : null));
    if ((placeTpl || tool === 'stamp_scene') && hoverUv) {
      const pKind = placementKindFor(tool, placeTpl || ($('ed-scene-kind')?.value || 'village'));
      const chk = pKind ? checkSpotLocal(pKind, placeTpl || ($('ed-scene-kind')?.value || 'village'), hoverUv[0], hoverUv[1]) : { ok: true };
      const col = chk.ok ? 0x74f584 : 0xff5b54;
      const inst = mirrorUvAngles(hoverUv[0], hoverUv[1], angleRad()).map(([mu, mv, ma], k) => {
        const [x, y] = uvToW(mu, mv);
        spec.rings.push({ x, y, r: tool === 'stamp_scene' ? 160 : 55, color: col, dashed: k > 0 });
        return { x, y, angle: ma, scale: 1.0, primary: k === 0 };
      });
      if (placeTpl && tool !== 'stamp_scene') spec.w3dGhost = { template: placeTpl, valid: !!chk.ok, instances: inst };
    }

    // Bridges: the same check as the plan (and the server), drawn as a deck on the water.
    if (tool === 'add_bridge') {
      let a = null, b = null;
      if (pointerDown && dragStartUv && dragCurUv) { a = dragStartUv; b = dragCurUv; }
      else if (pendingBridgeA && hoverUv) { a = pendingBridgeA; b = hoverUv; }
      if (pendingBridgeA) ring(pendingBridgeA[0], pendingBridgeA[1], 40, 0xffd666);
      if (a && b) {
        const [ex, ey] = ext();
        if (Math.hypot((b[0] - a[0]) * ex, (b[1] - a[1]) * ey) >= 30) {
          const chk = checkBridgeLocal(a, b, $('ed-bridge-tpl')?.value || 'auto');
          spec.bridges.push(bridgeSpec(chk, true));
          spec.lines.push({ pts: [uvToW(a[0], a[1]), uvToW(b[0], b[1])], color: chk.ok ? 0x74f584 : 0xff5b54, dashed: true });
          if ($('ed-status-msg')) $('ed-status-msg').textContent = chk.ok ? `${chk.label}: ${Math.round(chk.gapW)}u gap — release to build` : `Bridge blocked: ${chk.reason}`;
        }
      }
    } else if (isLineTool() && !isPolylineTool() && pointerDown && dragStartUv && dragCurUv) {
      const pts = [uvToW(dragStartUv[0], dragStartUv[1]), uvToW(dragCurUv[0], dragCurUv[1])];
      spec.ribbons.push({ pts, halfWidth: corridorWidthUnits() / 2, color: 0xffd666 });
      spec.lines.push({ pts, color: 0xffd666 });
    }

    // Polylines (roads, passes, fords, ridges, tunnels): pins, the chain so far, the smoothed result.
    if (isPolylineTool() && (polyPhase !== 'idle' || (pointerDown && dragStartUv && dragCurUv))) {
      let pts = polyPhase === 'idle' ? [{ u: dragStartUv[0], v: dragStartUv[1] }, { u: dragCurUv[0], v: dragCurUv[1] }] : polyPts.slice();
      if (polyPhase === 'chaining' && hoverUv) pts = pts.concat([{ u: Math.max(0, Math.min(1, hoverUv[0])), v: Math.max(0, Math.min(1, hoverUv[1])) }]);
      const shown = polyPhase === 'review' ? smoothPolylineUv(pts, polySmoothing) : pts;
      if (shown.length >= 2) {
        const w = ptsW(shown);
        if (isCorridorVisualTool()) spec.ribbons.push({ pts: w, halfWidth: corridorWidthUnits() / 2, color: 0x74f584 });
        spec.lines.push({ pts: w, color: tool === 'draw_road' ? 0xe8c88a : 0xffd666 });
        if (polyPhase === 'review') spec.lines.push({ pts: ptsW(pts), color: 0xffffff, dashed: true, opacity: 0.5 });
      }
      polyPts.forEach((p, k) => {
        const [x, y] = uvToW(p.u, p.v);
        spec.beacons.push({ x, y, color: k === polyDragIdx ? 0x7fd3ff : 0xffe078, size: 10, poleH: 30 });
      });
    }
    h3d.setEditorVisuals?.(spec);
    updateHud();
  }

  function overlayUrl3d() {
    if (!overlay3d || !projectId) return null;
    return `/api/projects/${projectId}/overlay/${overlay3d}.png?v=${edState?.rev ?? 0}_${Date.now()}`;
  }

  function syncModeUi() {
    $('ed-mode-2d')?.classList.toggle('on', viewMode === '2d');
    $('ed-mode-3d')?.classList.toggle('on', viewMode === '3d');
    $('ed3d-toolbar')?.classList.toggle('hidden', viewMode !== '3d' || !active);
    $('ed3d-cursor-hud')?.classList.toggle('hidden', viewMode !== '3d' || !active || !cursor3d);
    const cam = $('ed3d-cam-toggle');
    if (cam) {
      const camOnly = !!h3d?.isCameraOnly?.();
      cam.classList.toggle('on', camOnly);
      cam.innerHTML = camOnly ? '&#9978; Camera Mode' : '&#9874; Tool Mode';
    }
    $('ed3d-grid-btn')?.classList.toggle('on', grid3d);
  }

  function clearPlanCanvas() {
    const cv = $('plan-overlay-canvas');
    if (cv) cv.getContext('2d').clearRect(0, 0, cv.width, cv.height);
  }

  // Switch the editor between the 2D Plan and the 3D Builder (the edit session itself is shared).
  async function setViewMode(mode) {
    const want = mode === '3d' ? '3d' : '2d';
    if (!active) { viewMode = want; return; }
    pointerDown = false;
    draggingObj = null;
    if (want === '3d') {
      setZoom(1.0);
      viewMode = '3d';
      clearPlanCanvas();
      let handle = null;
      try { handle = await host?.ensure3dView?.(); } catch (_) { handle = null; }
      handle = handle || host?.get3dHandle?.();
      if (!active || viewMode !== '3d') return;
      if (!handle || !handle.setEditorMode) {
        viewMode = '2d';
        host?.toast?.('The 3D view could not be opened here — staying on the 2D Plan.', true);
        host?.ensurePlanView?.();
        syncModeUi();
        renderCanvas();
        return;
      }
      h3d = handle;
      h3d.setEditorMode(true, callbacks3d());
      h3d.setGrid?.(grid3d);
      if (overlay3d) h3d.setOverlay?.(overlayUrl3d());
      syncModeUi();
      render3d();
      if ($('ed-status-msg')) $('ed-status-msg').textContent = '3D Builder: left-click uses the tool · right-drag orbits · wheel zooms · Shift+Wheel sizes the brush.';
    } else {
      if (h3d) {
        h3d.setEditorMode(false);
        h3d.resetBrushPreview?.();
        h3d.setOverlay?.(null);
        h3d.setGrid?.(false);
      }
      h3d = null;
      cursor3d = null;
      viewMode = '2d';
      host?.ensurePlanView?.();
      syncModeUi();
      requestAnimationFrame(() => { applyZoomTransform(); renderCanvas(); });
    }
  }

  // The 3D scene was rebuilt after an edit: re-attach (a reload keeps the handle) and redraw.
  function on3dReloaded() {
    if (!active || viewMode !== '3d') return;
    const handle = host?.get3dHandle?.();
    if (handle && handle !== h3d) {
      h3d = handle;
      h3d.setEditorMode(true, callbacks3d());
    }
    if (h3d) {
      h3d.setGrid?.(grid3d);
      if (overlay3d) h3d.setOverlay?.(overlayUrl3d());
    }
    render3d();
  }

  function wire3dToolbar() {
    $('ed-mode-2d')?.addEventListener('click', () => setViewMode('2d'));
    $('ed-mode-3d')?.addEventListener('click', () => setViewMode('3d'));
    $('ed3d-cam-toggle')?.addEventListener('click', () => {
      if (!h3d) return;
      h3d.setCameraOnly?.(!h3d.isCameraOnly?.());
      syncModeUi();
    });
    document.querySelectorAll('#ed3d-toolbar [data-cam-preset]').forEach((b) => {
      b.addEventListener('click', () => h3d?.setPreset?.(b.dataset.camPreset));
    });
    $('ed3d-grid-btn')?.addEventListener('click', () => {
      grid3d = !grid3d;
      h3d?.setGrid?.(grid3d);
      syncModeUi();
    });
    $('ed3d-overlay-sel')?.addEventListener('change', (e) => {
      overlay3d = e.target.value || '';
      h3d?.setOverlay?.(overlayUrl3d());
    });
  }

  // ------------------------------------------------------------------ ENTER / EXIT / PUBLIC API
  async function enter() {
    if (!enabled) {
      host?.toast?.('Studio Map Editor is disabled in Settings.', true);
      return;
    }
    const cur = host?.getCurrent?.();
    if (!cur) return;
    projectId = cur.project_id;
    // Start in the view that is showing: the 3D tab opens the 3D Builder, anything else the 2D Plan.
    const start3d = !!host?.is3dViewActive?.();
    if (!start3d) host?.ensurePlanView?.();
    viewMode = '2d';
    active = true;
    pendingBridgeA = null;
    resetPolyline();
    setZoom(1.0);
    $('result-pane')?.classList.add('editing-mode');
    $('ruler-readout')?.classList.add('hidden');
    $('edit-map-btn')?.classList.add('on');
    $('viewer-frame')?.classList.add('editing');
    $('editor-history-panel')?.classList.remove('hidden');
    $('ed-hist-toggle')?.classList.toggle('hidden', !$('result-pane')?.classList.contains('hist-collapsed'));
    $('editor-topbar')?.classList.remove('hidden');
    $('editor-guardrail-bar')?.classList.remove('hidden');
    $('editor-workbench')?.classList.remove('hidden');
    if ($('editor-workbench')) $('editor-workbench').dataset.ready = '0';
    if ($('ed-gr-pill')) { $('ed-gr-pill').className = 'ed-gr-pill ok'; $('ed-gr-pill').textContent = 'Loading editor…'; }
    $('dossier-tabs')?.classList.add('hidden');
    document.querySelector('.dossier-body')?.classList.add('hidden');
    setActiveTool('select');
    await Promise.all([loadCatalog(), refreshState()]);
    if ($('editor-workbench') && active) $('editor-workbench').dataset.ready = '1';
    if (start3d && active) await setViewMode('3d');
    else syncModeUi();
    requestAnimationFrame(() => { applyZoomTransform(); renderCanvas(); });
  }

  function exit() {
    if (!active) return;
    if (h3d) {
      h3d.setEditorMode(false);
      h3d.resetBrushPreview?.();
      h3d.setOverlay?.(null);
      h3d.setGrid?.(false);
    }
    h3d = null;
    cursor3d = null;
    viewMode = '2d';
    active = false;
    pointerDown = false;
    panning = false;
    pendingBridgeA = null;
    resetPolyline();
    draggingObj = null;
    selectedId = null;
    zoom = 1.0;
    panX = 0.0;
    panY = 0.0;
    applyZoomTransform();
    $('result-pane')?.classList.remove('editing-mode');
    $('edit-map-btn')?.classList.remove('on');
    $('viewer-frame')?.classList.remove('editing', 'panning');
    preview3d?.pause();
    closeAllMultiSelects();
    $('editor-history-panel')?.classList.add('hidden');
    $('ed-hist-toggle')?.classList.add('hidden');
    $('editor-topbar')?.classList.add('hidden');
    $('editor-guardrail-bar')?.classList.add('hidden');
    $('editor-workbench')?.classList.add('hidden');
    if ($('editor-workbench')) $('editor-workbench').dataset.ready = '0';
    $('ed-compare-box')?.classList.add('hidden');
    $('dossier-tabs')?.classList.remove('hidden');
    document.querySelector('.dossier-body')?.classList.remove('hidden');
    syncModeUi();
    host?.redrawPlanOverlay?.();
  }

  function setEnabled(flag) {
    enabled = flag !== false;
    if (!enabled && active) exit();
    $('edit-map-btn')?.classList.toggle('hidden', !enabled);
  }

  async function toggleCompare() {
    const box = $('ed-compare-box');
    if (!box || !projectId) return;
    if (!box.classList.contains('hidden')) { box.classList.add('hidden'); return; }
    const res = await fetch(`/api/projects/${projectId}/editor/compare`);
    if (!res.ok) return;
    const data = await res.json();
    const d = data.deltas || {};
    const fmt = (n, unit = '') => (n === 0 ? '0' : `${n > 0 ? '+' : ''}${n}${unit}`);
    box.innerHTML = `
      <div class="ed-cmp-head">
        <strong>Edited vs Original</strong>
        <button type="button" class="ghost small-btn" id="ed-cmp-close">&times;</button>
      </div>
      <div class="ed-cmp-pills">
        <span>Infantry rush: <b>${data.current.infantry_sec}s</b> (${fmt(d.infantry_sec, 's')})</span>
        <span>Buildable yard: <b>${Math.round(data.current.start_buildable * 100)}%</b> (${fmt(d.buildable_pct, '%')})</span>
        <span>Sites: <b>${data.current.sites}</b> (${fmt(d.sites)})</span>
        <span>Lairs: <b>${data.current.lairs}</b> (${fmt(d.lairs)})</span>
        <span>Farms: <b>${data.current.farms}</b> (${fmt(d.farms)})</span>
        <span>Bridges: <b>${data.current.bridges}</b> (${fmt(d.bridges)})</span>
        <span>Trees: <b>${data.current.trees}</b> (${fmt(d.trees)})</span>
      </div>`;
    box.classList.remove('hidden');
    $('ed-cmp-close').onclick = () => box.classList.add('hidden');
  }

  async function cloneVariant() {
    if (!projectId || busy) return;
    const cur = host?.getCurrent?.();
    const defName = `${cur?.title || 'Map'} Variant`;
    setBusy(true, 'Cloning variant…', 'Forking map copy into Studio');
    try {
      const res = await fetch(`/api/projects/${projectId}/editor/clone`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: defName }),
      });
      if (!res.ok) { host?.toast?.('Could not clone variant.', true); return; }
      const newProj = await res.json();
      host?.onCloned?.(newProj);
    } finally {
      setBusy(false);
    }
  }

  function handleKeyDown(e) {
    if (!active) return false;
    const activeTag = document.activeElement?.tagName;
    if (activeTag === 'INPUT' || activeTag === 'TEXTAREA' || activeTag === 'SELECT') return false;
    if ((e.key === 'm' || e.key === 'M') && !e.ctrlKey && !e.metaKey && !e.altKey) {     // the measure tool
      e.preventDefault();
      setActiveTool(tool === 'measure' ? 'select' : 'measure');
      return true;
    }
    if (e.code === 'Space' && zoom > 1.001) {
      e.preventDefault();
      spacePan = true;
      $('viewer-frame')?.classList.add('panning');
      return true;
    }
    const mod = e.ctrlKey || e.metaKey;
    if (mod && e.key.toLowerCase() === 'z') {
      e.preventDefault();
      runAction(e.shiftKey ? 'redo' : 'undo');
      return true;
    }
    if (mod && e.key.toLowerCase() === 'y') {
      e.preventDefault();
      runAction('redo');
      return true;
    }
    if (inspectKeys(e)) return true;
    if (e.key === 'Enter' && polyPhase !== 'idle') {
      e.preventDefault();
      if (polyPhase === 'chaining' && polyPts.length >= 2) {
        polyPhase = 'review';
        syncPolyBar();
        renderCanvas();
      } else if (polyPhase === 'review') {
        commitPolyline();
      }
      return true;
    }
    if (e.key === 'Backspace' && polyPhase === 'chaining') {
      e.preventDefault();
      polyPts.pop();
      if (!polyPts.length) resetPolyline();
      else syncPolyBar();
      renderCanvas();
      return true;
    }
    if (e.key === 'Escape') {
      e.preventDefault();
      if (polyPhase !== 'idle') { resetPolyline(); renderCanvas(); }
      else if (pendingBridgeA) { pendingBridgeA = null; renderCanvas(); }
      else if (selectedId) { selectedId = null; renderSelectedBox(); renderCanvas(); }
      else exit();
      return true;
    }
    if (e.key === '=' || e.key === '+') {
      e.preventDefault();
      setZoom(zoom * 1.35);
      return true;
    }
    if (e.key === '-') {
      e.preventDefault();
      setZoom(zoom / 1.35);
      return true;
    }
    if (e.key === '0') {
      e.preventDefault();
      setZoom(1.0);
      return true;
    }
    if (e.key === 'Delete') {
      e.preventDefault();
      if (selectedId) runAction('delete_object', { id: selectedId });
      else if ($('ed-status-msg')) $('ed-status-msg').textContent = 'Select an object first to delete it (exit Edit Mode to discard the map).';
      return true;
    }
    if (e.key === '[' || e.key === ']') {
      e.preventDefault();
      const id = (tool === 'grove' || tool === 'erase_scenery') ? 'ed-fol-radius'
        : (tool === 'stamp_landform' ? 'ed-stamp-radius'
          : ((tool === 'biome_brush' || tool === 'cavern') ? 'ed-world-radius' : (tool === 'paint_texture' ? 'ed-tex-radius' : 'ed-radius')));
      const el = $(id);
      if (el) {
        const step = parseInt(el.step || '10', 10);
        const v = Math.max(parseInt(el.min, 10), Math.min(parseInt(el.max, 10), parseInt(el.value, 10) + (e.key === ']' ? step * 2 : -step * 2)));
        el.value = String(v);
        el.dispatchEvent(new Event('input'));
      }
      return true;
    }
    if (e.key.toLowerCase() === 'q' || e.key.toLowerCase() === 'e') {
      const deltaDeg = e.key.toLowerCase() === 'e' ? 15 : -15;
      if (tool === 'select' && selectedId) {
        const obj = (edState?.editable_objects || []).find((o) => o.id === selectedId);
        if (obj) {
          e.preventDefault();
          const curDeg = Math.round((((obj.angle || 0) * 180) / Math.PI + 360) % 360);
          const nextDeg = (curDeg + deltaDeg + 360) % 360;
          runAction('rotate_object', { id: obj.id, angle: (nextDeg * Math.PI) / 180 });
          return true;
        }
      }
      if (isPocketTool()) {
        const pkEl = $('ed-pk-angle');
        if (pkEl) {
          e.preventDefault();
          const cur = parseInt(pkEl.value || '0', 10);
          const next = (cur + deltaDeg + 360) % 360;
          pkEl.value = String(next);
          if ($('ed-pk-ang-out')) $('ed-pk-ang-out').textContent = `${next}°`;
          renderCanvas();
          return true;
        }
      }
      const el = $('ed-angle');
      if (el && (tool === 'stamp_scene' || tool === 'add_obj' || tool === 'add_lair' || tool === 'add_asset')) {
        e.preventDefault();
        const cur = parseInt(el.value || '0', 10);
        const next = (cur + deltaDeg + 360) % 360;
        el.value = String(next);
        if ($('ed-ang-out')) $('ed-ang-out').textContent = `${next}°`;
        preview3d?.setRotation((next * Math.PI) / 180);
        renderCanvas();
        return true;
      }
    }
    return false;
  }

  function init(callbacks) {
    host = callbacks;
    wire3dToolbar();
    const cv = $('plan-overlay-canvas');
    if (cv) {
      cv.addEventListener('pointerdown', onPointerDown);
      cv.addEventListener('pointermove', onPointerMove);
      cv.addEventListener('pointerup', onPointerUp);
      cv.addEventListener('pointerleave', () => { hoverUv = null; hoveredId = null; if (active) renderCanvas(); });
      cv.addEventListener('wheel', onWheel, { passive: false });
      cv.addEventListener('contextmenu', (e) => { if (active) e.preventDefault(); });
    }
    $('ed-zoom-in')?.addEventListener('click', () => setZoom(zoom * 1.35));
    $('ed-zoom-out')?.addEventListener('click', () => setZoom(zoom / 1.35));
    $('ed-zoom-reset')?.addEventListener('click', () => setZoom(1.0));
    $('edit-map-btn')?.addEventListener('click', () => (active ? exit() : enter()));
    $('ed-exit-btn')?.addEventListener('click', exit);
    $('ed-undo')?.addEventListener('click', () => runAction('undo'));
    $('ed-insp-find')?.addEventListener('click', () => inspFind());
    texWire();
    lightWire();
    soundWire();
    fetch('/api/editor/walls').then((r) => (r.ok ? r.json() : null)).then((d) => {
      const sel = $('ed-wall-kind');
      if (!d || !sel) return;
      sel.innerHTML = '<optgroup label="Walls">' + d.walls.map((w) => `<option value="${escapeHtml(w.id)}">${escapeHtml(w.label)}</option>`).join('') + '</optgroup>'
        + (d.fences.length ? '<optgroup label="Fences, barricades and hedges">' + d.fences.map((f) => `<option value="${escapeHtml(f.id)}">${escapeHtml(f.label)}</option>`).join('') + '</optgroup>' : '');
    }).catch(() => {});
    { const d = $('ed-pond-depth'); d?.addEventListener('input', () => { if ($('ed-pond-depth-out')) $('ed-pond-depth-out').textContent = d.value; }); }
    $('ed-insp-q')?.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); inspFind(); } });
    $('ed-redo')?.addEventListener('click', () => runAction('redo'));
    $('ed-reset-btn')?.addEventListener('click', () => runAction('reset_all'));
    $('ed-compare-btn')?.addEventListener('click', toggleCompare);
    $('ed-clone-btn')?.addEventListener('click', cloneVariant);
    $('ed-refit-all-btn')?.addEventListener('click', () => runAction('refit_farms', { count: parseInt($('ed-refit-count')?.value || '6', 10) }));
    $('ed-fix-pass')?.addEventListener('click', () => { switchEdTab('sculpt'); setActiveTool('carve_pass'); });
    $('ed-fix-bridge')?.addEventListener('click', () => { switchEdTab('sculpt'); setActiveTool('add_bridge'); });
    $('ed-fix-stranded')?.addEventListener('click', () => runAction('auto_fix_objectives'));
    $('ed-fix-connect')?.addEventListener('click', () => runAction('fix_reconnect'));
    $('ed-fixall-btn')?.addEventListener('click', () => runAction('fix_all'));
    document.querySelectorAll('[data-fix]').forEach((b) => b.addEventListener('click', () => runAction(b.dataset.fix)));

    document.querySelectorAll('.edtab').forEach((t) => {
      t.onclick = () => switchEdTab(t.dataset.edtab);
    });

    // Live slider readouts
    const bindOut = (id, outId, suf = '') => {
      const el = $(id);
      if (!el) return;
      el.addEventListener('input', () => {
        if ($(outId)) $(outId).textContent = `${el.value}${suf}`;
        if (active) renderCanvas();
      });
    };
    bindOut('ed-radius', 'ed-rad-out');
    bindOut('ed-strength', 'ed-str-out', '%');
    bindOut('ed-stamp-radius', 'ed-st-rad-out');
    bindOut('ed-stamp-int', 'ed-st-int-out', '%');
    bindOut('ed-fol-radius', 'ed-fol-rad-out');
    bindOut('ed-fol-density', 'ed-fol-den-out', '%');
    bindOut('ed-angle', 'ed-ang-out', '°');
    bindOut('ed-water-lvl', 'ed-water-out', 'u');
    bindOut('ed-world-radius', 'ed-wrad-out');
    bindOut('ed-pk-angle', 'ed-pk-ang-out', '°');
    bindOut('ed-pk-thick', 'ed-pk-thick-out', '%');
    bindOut('ed-pk-mouth', 'ed-pk-mouth-out', '°');

    // Left Chronological Edit Log collapse / expand
    $('ed-hist-collapse')?.addEventListener('click', () => {
      $('result-pane')?.classList.add('hist-collapsed');
      $('ed-hist-toggle')?.classList.remove('hidden');
      requestAnimationFrame(() => { applyZoomTransform(); renderCanvas(); });
    });
    $('ed-hist-toggle')?.addEventListener('click', () => {
      $('result-pane')?.classList.remove('hist-collapsed');
      $('ed-hist-toggle')?.classList.add('hidden');
      requestAnimationFrame(() => { applyZoomTransform(); renderCanvas(); });
    });

    // Floating Polyline Smoothing & Review Bar controls
    $('ed-poly-smooth')?.addEventListener('input', (e) => {
      polySmoothing = parseFloat(e.target.value || '50') / 100;
      if ($('ed-poly-smooth-out')) $('ed-poly-smooth-out').textContent = `${e.target.value}%`;
      renderCanvas();
    });
    $('ed-poly-finish')?.addEventListener('click', () => {
      if (polyPts.length >= 2) {
        polyPhase = 'review';
        syncPolyBar();
        renderCanvas();
      }
    });
    $('ed-poly-more')?.addEventListener('click', () => {
      polyPhase = 'chaining';
      syncPolyBar();
      renderCanvas();
    });
    $('ed-poly-apply')?.addEventListener('click', () => commitPolyline());
    $('ed-poly-cancel')?.addEventListener('click', () => { resetPolyline(); renderCanvas(); });

    // Global Foliage & Rock Frequency Sliders (live target readout on drag, commits on release)
    for (const cat of ['trees', 'shrubs', 'rocks']) {
      const inp = $(`ed-freq-${cat}`);
      const out = $(`ed-freq-${cat}-out`);
      if (!inp) continue;
      inp.addEventListener('input', () => {
        const pct = parseInt(inp.value || '100', 10);
        const ref = parseFloat(inp.dataset.ref || '100');
        const cap = parseInt(inp.dataset.cap || '1200', 10);
        const est = Math.min(cap, Math.round((ref * pct) / 100));
        if (out) out.textContent = `${pct}% (~${est})`;
      });
      inp.addEventListener('change', () => {
        const scale = parseFloat(inp.value || '100') / 100;
        runAction('set_scenery_frequency', {
          category: cat,
          scale,
          region: $('ed-foliage-region')?.value || '',
        });
      });
    }

    // Global Whole-Map Biome Swap
    $('ed-biome-global-btn')?.addEventListener('click', () => {
      runAction('set_global_biome', {
        region: $('ed-biome-region')?.value || 'rohan',
        restyle_scenery: $('ed-biome-restyle')?.checked !== false,
      });
    });

    $('ed-bridge-tpl')?.addEventListener('change', () => { renderCanvas(); syncAsset3DPreview(); });
    $('ed-lair-tpl')?.addEventListener('change', () => { setActiveTool('add_lair'); syncAsset3DPreview(); });
    $('ed-angle')?.addEventListener('input', () => preview3d?.setRotation(angleRad()));
    $('ed-water-on')?.addEventListener('change', () => {
      if ($('ed-water-lvl')) $('ed-water-lvl').disabled = !$('ed-water-on').checked;
    });

    // 3D Asset Previewer controls
    $('ed-3d-spin-btn')?.addEventListener('click', () => {
      if (!preview3d) return;
      const next = !preview3d.isSpinning();
      preview3d.setSpin(next);
      $('ed-3d-spin-btn')?.classList.toggle('on', next);
    });
    $('ed-3d-collapse-btn')?.addEventListener('click', () => {
      preview3dCollapsed = !preview3dCollapsed;
      $('ed-3d-body')?.classList.toggle('hidden', preview3dCollapsed);
      if ($('ed-3d-collapse-btn')) $('ed-3d-collapse-btn').textContent = preview3dCollapsed ? 'Show' : 'Hide';
      if (preview3dCollapsed) preview3d?.pause();
      else syncAsset3DPreview();
    });

    $('ed-mirror')?.addEventListener('change', () => renderCanvas());
    $('ed-scene-search')?.addEventListener('input', () => {
      clearTimeout(sceneSearchTimer);
      sceneSearchTimer = setTimeout(() => {
        selectedSceneId = null;
        fetchScenes();
      }, 120);
    });
    $('ed-scene-view-all')?.addEventListener('click', () => {
      sceneViewAll = !sceneViewAll;
      if (sceneViewAll) {
        if ($('ed-scene-search')) $('ed-scene-search').value = '';
        selectedCultures.clear();
        selectedKinds.clear();
        if ($('ed-ms-culture-btn')) { $('ed-ms-culture-btn').textContent = 'Cultures: All'; $('ed-ms-culture-btn').classList.remove('has-filter'); }
        if ($('ed-ms-kind-btn')) { $('ed-ms-kind-btn').textContent = 'Types: All'; $('ed-ms-kind-btn').classList.remove('has-filter'); }
      }
      fetchScenes();
    });
    $('ed-scene-roll')?.addEventListener('click', () => {
      if (sceneMatches.length) {
        const curIdx = sceneMatches.findIndex((s) => s.id === selectedSceneId);
        const pickIdx = sceneMatches.length > 1
          ? (curIdx + 1 + Math.floor(Math.random() * (sceneMatches.length - 1))) % sceneMatches.length
          : 0;
        const pick = sceneMatches[pickIdx];
        selectedSceneId = pick.id;
        sceneVariant = pick.variant;
        if ($('ed-scene-var-lbl')) $('ed-scene-var-lbl').textContent = `#${pick.variant + 1}`;
        setActiveTool('stamp_scene');
        renderSceneList(sceneMatches.length);
        syncAsset3DPreview();
      } else {
        sceneVariant = sceneVariant === null ? 1 : (sceneVariant + 1) % 9999;
        if ($('ed-scene-var-lbl')) $('ed-scene-var-lbl').textContent = `#${(sceneVariant % 99) + 1}`;
        setActiveTool('stamp_scene');
      }
    });
    $('ed-asset-search')?.addEventListener('input', (e) => renderAssetList(e.target.value));
    $('ed-asset-view-all')?.addEventListener('click', () => {
      assetViewAll = !assetViewAll;
      if (assetViewAll) {
        if ($('ed-asset-search')) $('ed-asset-search').value = '';
        selectedAssetCats.clear();
        if ($('ed-ms-asset-cat-btn')) { $('ed-ms-asset-cat-btn').textContent = 'Categories: All'; $('ed-ms-asset-cat-btn').classList.remove('has-filter'); }
      }
      renderAssetList($('ed-asset-search')?.value || '');
    });
    document.addEventListener('click', () => closeAllMultiSelects());

    $('ed-water-apply')?.addEventListener('click', () => {
      runAction('set_water_level', {
        enabled: $('ed-water-on')?.checked,
        level: parseFloat($('ed-water-lvl')?.value || '40'),
      });
    });

    $('ed-hm-export')?.addEventListener('click', () => {
      if (!projectId) return;
      window.open(`/api/projects/${projectId}/editor/heightmap.png`, '_blank');
    });
    $('ed-hm-import')?.addEventListener('change', async (e) => {
      const file = e.target.files?.[0];
      e.target.value = '';
      if (!file || !projectId) return;
      setBusy(true, 'Importing heightmap PNG…', 'Applying elevations & re-texturing');
      try {
        const res = await fetch(`/api/projects/${projectId}/editor/heightmap`, {
          method: 'POST', headers: { 'Content-Type': 'image/png' }, body: await file.arrayBuffer(),
        });
        if (!res.ok) { host?.toast?.(`Heightmap import failed: ${await res.text()}`, true); return; }
        edState = await res.json();
        syncStateUi();
        host?.onEdited?.(edState);
        renderCanvas();
      } finally {
        setBusy(false);
      }
    });

    window.addEventListener('keyup', (e) => {
      if (e.code === 'Space') {
        spacePan = false;
        if (!panning) $('viewer-frame')?.classList.remove('panning');
      }
    });
    window.addEventListener('blur', () => {
      spacePan = false;
      panning = false;
      $('viewer-frame')?.classList.remove('panning');
    });
    window.addEventListener('resize', () => { if (active) { applyZoomTransform(); renderCanvas(); } });
    wireToolButtons();
  }

  function onProjectShown(result) {
    if (!result) { exit(); return; }
    if (active && result.project_id !== projectId) {
      projectId = result.project_id;
      selectedId = null;
      pendingBridgeA = null;
      setZoom(1.0);
      refreshState();
    } else {
      projectId = result.project_id;
    }
  }

  window.StudioEditor = {
    init,
    setViewMode,
    on3dReloaded,
    getViewMode: () => viewMode,
    enter,
    exit,
    setEnabled,
    isEditing: () => active,
    isEnabled: () => enabled,
    onProjectShown,
    renderCanvas,
    handleKeyDown,
    runAction,
    setActiveTool,
  };
})();
