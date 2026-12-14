// Live Procedural Blueprint Visualizer v2 for the War Table.
// Renders a deterministic, seed-driven medieval cartographic schematic reflecting
// every Sculptor setting: 2D topographic noise & contours, all 13 landforms, all 8
// landmasses, underground Moria caverns, 1.0 team formations & two-sided fronts,
// uneven-team mountain pockets, predicted clash-zone ember glow, forests, hamlets,
// ruins, lair nests, capturable sites, atmosphere, and scale bar.
(function (global) {
  const TEAM_COLORS = ['#e05a52', '#4f9be6', '#5ec26a', '#eab93b', '#b26ee0', '#4bc4c4', '#eb8f3e', '#e8e2d4'];

  function mulberry(seed) {
    let a = (seed >>> 0) || 1337;
    return () => {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function hashStr(str) {
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 16777619);
    }
    return (h >>> 0) || 1337;
  }

  function hexToRgb(hex) {
    const clean = (hex || '#7c6f46').replace('#', '');
    const n = parseInt(clean.length === 3 ? clean.replace(/(.)/g, '$1$1') : clean, 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }

  function clamp(v, lo, hi) { return v < lo ? lo : (v > hi ? hi : v); }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function smoothstep(a, b, x) {
    const t = clamp((x - a) / (b - a || 1e-6), 0, 1);
    return t * t * (3 - 2 * t);
  }

  // Fast seeded 2D value noise (3-octave fBm) for real topographic elevation & organic coastlines
  function makeNoise(seed) {
    const perm = new Uint8Array(512);
    const vals = new Float32Array(256);
    const r = mulberry(seed);
    for (let i = 0; i < 256; i++) { perm[i] = i; vals[i] = r(); }
    for (let i = 255; i > 0; i--) {
      const j = Math.floor(r() * (i + 1));
      const tmp = perm[i]; perm[i] = perm[j]; perm[j] = tmp;
    }
    for (let i = 0; i < 256; i++) perm[i + 256] = perm[i];

    function n2(x, y) {
      const xi = Math.floor(x) & 255, yi = Math.floor(y) & 255;
      const xf = x - Math.floor(x), yf = y - Math.floor(y);
      const u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
      const aa = vals[perm[perm[xi] + yi]];
      const ba = vals[perm[perm[xi + 1] + yi]];
      const ab = vals[perm[perm[xi] + yi + 1]];
      const bb = vals[perm[perm[xi + 1] + yi + 1]];
      return lerp(lerp(aa, ba, u), lerp(ab, bb, u), v);
    }

    return function fbm(x, y, oct = 3) {
      let sum = 0, amp = 0.55, freq = 1, norm = 0;
      for (let i = 0; i < oct; i++) {
        sum += n2(x * freq, y * freq) * amp;
        norm += amp;
        amp *= 0.5;
        freq *= 2.05;
      }
      return (sum / norm) * 2 - 1; // [-1, 1]
    };
  }

  // Estimate playable map cells from map_size & player count (mirrors terrain.default_extent)
  function estimateCells(cfg) {
    const map = { small: 400, medium: 500, large: 600, huge: 720 };
    if (map[cfg.mapSize]) return map[cfg.mapSize];
    const p = cfg.players || 4;
    return p <= 2 ? 400 : p <= 4 ? 500 : p <= 6 ? 600 : 700;
  }

  function drawBlueprint(canvas, cfg) {
    if (!canvas) return {};
    const ctx = canvas.getContext('2d');
    const W = canvas.width, H = canvas.height;
    const cx = W / 2, cy = H / 2;

    const explicitSeed = cfg.seed !== null && cfg.seed !== undefined && cfg.seed !== '' && !Number.isNaN(Number(cfg.seed))
      ? (Number(cfg.seed) >>> 0) : null;
    const cfgHash = hashStr(JSON.stringify([
      cfg.landmass, cfg.landform, cfg.water, cfg.rock, cfg.relief, cfg.realm, cfg.cave,
      cfg.players, cfg.layout, cfg.teams, cfg.symTerrain, cfg.symBases, cfg.forest,
      cfg.settlements, cfg.ruins, cfg.regionId, cfg.mapSize, cfg.underdog,
    ]));
    const masterSeed = explicitSeed !== null ? explicitSeed : cfgHash;

    // Independent seeded streams (mirroring pipeline.py's own-dice streams)
    const rLayout = mulberry((masterSeed + 3320) >>> 0);
    const rFront = mulberry((masterSeed + 8150) >>> 0);
    const rDetail = mulberry((masterSeed + 5101) >>> 0);
    const fbm = makeNoise((masterSeed + 1013) >>> 0);

    const underground = cfg.realm === 'underground';
    const hasLandmass = !!(cfg.landmass && cfg.landmass !== 'auto');
    const hasLandform = !!(cfg.landform && cfg.landform !== 'auto');
    const hasRelief = !!(cfg.relief && cfg.relief !== 'auto');
    const hasWater = !!(cfg.water && cfg.water !== 'auto');
    const hasRock = !!(cfg.rock && cfg.rock !== 'auto');
    const hasCave = !!(cfg.cave && cfg.cave !== 'auto');
    const hasAtmo = !!(cfg.atmosphere && cfg.atmosphere !== 'auto');
    const hasRoads = !!(cfg.roads && cfg.roads !== 'auto');
    const hasBaseLayout = !!(cfg.baseLayout && cfg.baseLayout !== 'auto');
    const hasForest = cfg.forest !== undefined && cfg.forest >= 0;
    const hasSettlements = cfg.settlements !== undefined && cfg.settlements !== 100;
    const hasRuins = cfg.ruins !== undefined && cfg.ruins !== 100;
    const hasLairs = (cfg.lairCount || 0) > 0;
    const hasSites = (cfg.siteCount || 0) > 0;
    const hasNests = !!(cfg.nests && cfg.nests !== 'auto');
    const hasRegion = !!cfg.regionId;

    const landmass = hasLandmass ? cfg.landmass : 'continent';
    const landform = hasLandform ? cfg.landform : 'open';
    const water = hasWater ? cfg.water : 'none';
    const atmo = hasAtmo ? cfg.atmosphere : 'clear';
    const reliefMult = { auto: 0.72, flat: 0.25, rolling: 0.65, hilly: 1.15, mountainous: 1.65 }[cfg.relief] ?? 0.72;
    const symT = cfg.symTerrain ?? 60;
    const symB = cfg.symBases ?? 60;
    const mirror = symT >= 85;
    const cells = estimateCells(cfg);

    // Map play-frame inside the canvas (slightly scaled by map_size for visual size feel)
    const padX = cells <= 400 ? 28 : cells <= 500 ? 22 : cells <= 600 ? 17 : 13;
    const padY = Math.round(padX * 0.72);
    const innerW = W - padX * 2, innerH = H - padY * 2;
    const halfW = innerW / 2, halfH = innerH / 2;

    const n = Math.max(2, Math.min(8, cfg.players || 4));
    const teamSizes = (cfg.layout === 'team' && cfg.teams && cfg.teams.length > 1) ? cfg.teams : null;
    const uneven = !!(teamSizes && new Set(teamSizes).size > 1);

    const hasAnyShape = underground || hasLandmass || hasLandform || hasRelief || hasWater || hasRock
      || hasCave || hasAtmo || hasRoads || hasBaseLayout || hasForest || hasSettlements || hasRuins
      || hasLairs || hasSites || hasNests || mirror || uneven;

    // ==================== 0. HONEST "ALL AUTO / UNCHARTED" PARCHMENT STATE ====================
    // When no landscape, world, or layout constraints are locked, never invent fake rivers,
    // hills, woods, or fortress positions that would mislead the player about what Auto forges.
    if (!hasAnyShape) {
      ctx.fillStyle = '#0c0907';
      ctx.fillRect(0, 0, W, H);

      const regRgb = cfg.regionColor ? hexToRgb(cfg.regionColor) : [118, 96, 62];
      const bg = ctx.createRadialGradient(cx, cy, 18, cx, cy, W * 0.62);
      if (hasRegion) {
        bg.addColorStop(0, `rgba(${Math.round(lerp(56, regRgb[0] * 0.55, 0.45))}, ${Math.round(lerp(46, regRgb[1] * 0.55, 0.45))}, ${Math.round(lerp(34, regRgb[2] * 0.55, 0.45))}, 1)`);
      } else {
        bg.addColorStop(0, '#272017');
      }
      bg.addColorStop(1, '#120e0a');
      ctx.fillStyle = bg;
      ctx.fillRect(padX, padY, innerW, innerH);

      // Subtle engraved cartographer's rhumb lines & compass rings
      ctx.save();
      ctx.beginPath();
      ctx.rect(padX, padY, innerW, innerH);
      ctx.clip();
      ctx.strokeStyle = 'rgba(226, 184, 108, 0.075)';
      ctx.lineWidth = 1;
      for (let x = padX + 46; x < W - padX; x += 52) { ctx.beginPath(); ctx.moveTo(x, padY); ctx.lineTo(x, H - padY); ctx.stroke(); }
      for (let y = padY + 40; y < H - padY; y += 48) { ctx.beginPath(); ctx.moveTo(padX, y); ctx.lineTo(W - padX, y); ctx.stroke(); }

      // Radial compass spokes (rotated deterministically when a seed is rolled!)
      const rotSeed = explicitSeed !== null ? rLayout() * Math.PI * 2 : 0;
      const spokeCount = explicitSeed !== null ? 16 : 8;
      ctx.strokeStyle = 'rgba(232, 188, 108, 0.085)';
      for (let i = 0; i < spokeCount; i++) {
        const a = rotSeed + (i / spokeCount) * Math.PI * 2;
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(a) * 26, cy - 10 + Math.sin(a) * 26);
        ctx.lineTo(cx + Math.cos(a) * 195, cy - 10 + Math.sin(a) * 195);
        ctx.stroke();
      }
      ctx.setLineDash([4, 5]);
      ctx.strokeStyle = 'rgba(232, 188, 108, 0.16)';
      ctx.beginPath(); ctx.arc(cx, cy - 10, 56, 0, Math.PI * 2); ctx.stroke();
      ctx.beginPath(); ctx.arc(cx, cy - 10, 96, 0, Math.PI * 2); ctx.stroke();
      ctx.setLineDash([]);

      // Central engraved compass starburst emblem (shifts geometry subtly per seed!)
      const starR = 20;
      ctx.save();
      ctx.translate(cx, cy - 34);
      ctx.rotate(explicitSeed !== null ? rotSeed : 0);
      ctx.fillStyle = 'rgba(235, 185, 82, 0.22)';
      ctx.strokeStyle = 'rgba(242, 200, 110, 0.62)';
      ctx.lineWidth = 1.2;
      ctx.beginPath();
      for (let i = 0; i < 8; i++) {
        const a = (i / 8) * Math.PI * 2 - Math.PI / 2;
        const rr = i % 2 === 0 ? starR : starR * 0.36;
        i === 0 ? ctx.moveTo(Math.cos(a) * rr, Math.sin(a) * rr) : ctx.lineTo(Math.cos(a) * rr, Math.sin(a) * rr);
      }
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.beginPath(); ctx.arc(0, 0, 3.2, 0, Math.PI * 2);
      ctx.fillStyle = '#f5cb6e'; ctx.fill();
      ctx.restore();

      // Honest cartographer's title & subtitle
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillStyle = '#f2d394';
      ctx.font = '700 11.5px Georgia, serif';
      ctx.fillText(explicitSeed !== null ? `SEED #${explicitSeed} · ALL AUTO` : 'UNCHARTED · ALL AUTO', cx, cy + 4);

      ctx.fillStyle = 'rgba(222, 206, 178, 0.78)';
      ctx.font = '500 10.5px Segoe UI, sans-serif';
      const spotTxt = hasRegion && cfg.regionName
        ? `Terrain, water & layout shaped from ${cfg.regionName}`
        : 'Terrain, water & layout shaped by Middle-earth on Forge';
      ctx.fillText(spotTxt, cx, cy + 23);

      ctx.fillStyle = 'rgba(196, 176, 144, 0.56)';
      ctx.font = '500 9.5px Segoe UI, sans-serif';
      ctx.fillText('Pick any Sculptor option to sketch it here', cx, cy + 40);

      // Purely factual centered player/team medallions below subtitle (zero overlap with bottom-left badge!)
      const pillY = cy + 62;
      const totalItems = teamSizes ? teamSizes.reduce((a, b) => a + b, 0) : n;
      const vsCount = teamSizes ? Math.max(0, teamSizes.length - 1) : 0;
      const rowW = totalItems * 16 + vsCount * 10 - 16;
      let pillX = cx - rowW / 2;
      const drawPip = (num, col) => {
        ctx.beginPath(); ctx.arc(pillX, pillY, 6.5, 0, Math.PI * 2);
        ctx.fillStyle = col; ctx.fill();
        ctx.lineWidth = 1.2; ctx.strokeStyle = 'rgba(255, 246, 220, 0.85)'; ctx.stroke();
        ctx.fillStyle = '#140c06'; ctx.font = '700 8px Segoe UI, sans-serif';
        ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        ctx.fillText(String(num), pillX, pillY + 0.5);
        pillX += 16;
      };
      if (teamSizes) {
        let pNum = 0;
        teamSizes.forEach((sz, tIdx) => {
          if (tIdx > 0) {
            ctx.fillStyle = 'rgba(220, 200, 165, 0.55)';
            ctx.font = '600 8.5px Segoe UI, sans-serif';
            ctx.textAlign = 'center';
            ctx.fillText('v', pillX - 2, pillY + 0.5);
            pillX += 10;
          }
          for (let k = 0; k < sz; k++) drawPip(++pNum, TEAM_COLORS[tIdx % TEAM_COLORS.length]);
        });
      } else {
        for (let i = 0; i < n; i++) drawPip(i + 1, TEAM_COLORS[i % TEAM_COLORS.length]);
      }

      ctx.restore();

      // Engraved iron map border
      ctx.strokeStyle = 'rgba(201, 143, 46, 0.45)';
      ctx.lineWidth = 1.5;
      ctx.strokeRect(padX + 0.5, padY + 0.5, innerW - 1, innerH - 1);

      // Corner compass rose
      const rxC = W - padX - 18, ryC = padY + 18;
      ctx.save();
      ctx.translate(rxC, ryC);
      ctx.strokeStyle = 'rgba(246, 214, 146, 0.58)'; ctx.lineWidth = 1.1;
      ctx.beginPath(); ctx.arc(0, 0, 10, 0, Math.PI * 2); ctx.stroke();
      ctx.fillStyle = '#e8b654';
      ctx.beginPath(); ctx.moveTo(0, -9); ctx.lineTo(3, 0); ctx.lineTo(0, -2); ctx.lineTo(-3, 0); ctx.closePath(); ctx.fill();
      ctx.fillStyle = 'rgba(246, 214, 146, 0.78)'; ctx.font = '700 8px Georgia, serif'; ctx.textAlign = 'center';
      ctx.fillText('N', 0, -11.5);
      ctx.restore();

      // Scale bar in bottom-right corner
      const sbW = 54, sbX = W - padX - sbW - 10, sbY = H - padY - 12;
      ctx.save();
      ctx.fillStyle = 'rgba(10, 8, 6, 0.76)';
      ctx.fillRect(sbX - 5, sbY - 11, sbW + 10, 17);
      ctx.strokeStyle = '#ebb952'; ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.moveTo(sbX, sbY - 2); ctx.lineTo(sbX, sbY + 2);
      ctx.lineTo(sbX + sbW, sbY + 2); ctx.lineTo(sbX + sbW, sbY - 2);
      ctx.stroke();
      ctx.fillStyle = '#fbe4a6'; ctx.font = '600 8.5px Segoe UI, sans-serif'; ctx.textAlign = 'center';
      ctx.fillText(`~${cells}×${cells}c`, sbX + sbW / 2, sbY - 2.5);
      ctx.restore();

      return { formation: null, frontKind: null, cells, seed: explicitSeed, uncharted: true };
    }

    // Seeded rotation angle & feature orientation
    const startAngle = (explicitSeed !== null ? (rLayout() * Math.PI * 2 - Math.PI) : -Math.PI / 2);
    const driftAngle = rLayout() * Math.PI;
    const offCenterX = symT < 55 ? (rLayout() - 0.5) * 0.24 : 0;
    const offCenterY = symT < 55 ? (rLayout() - 0.5) * 0.22 : 0;

    // ==================== 1. PLAYER FORTRESSES & 1.0 TEAM FORMATIONS ====================
    const twoSided = (teamSizes && teamSizes.length === 2) || (!teamSizes && n === 2);
    const jitter = (1 - symB / 100) * 26;

    // Base layout: honor explicit cfg.baseLayout or draw by seed (mirrors layouts.py & team_layouts.py)
    const wantLayout = cfg.baseLayout && cfg.baseLayout !== 'auto' ? cfg.baseLayout : null;
    const teamMap = { arcs: 'facing', front: 'front', staggered: 'staggered', corners: 'corners', camps: 'camps', mixed: 'mixed', crossed: 'crossed' };
    const ffaSet = new Set(['ring', 'free', 'grid', 'dice', 'rows']);
    let formation = teamSizes ? 'facing' : 'ring';
    if (teamSizes && !underground && landmass !== 'islands' && landmass !== 'island_chain') {
      if (wantLayout && teamMap[wantLayout]) {
        formation = teamMap[wantLayout];
      } else {
        const fRoll = rLayout();
        if (teamSizes.length === 2 && !uneven) {
          if (symB < 55) {
            formation = fRoll < 0.2 ? 'facing' : fRoll < 0.42 ? 'front' : fRoll < 0.56 ? 'staggered'
              : fRoll < 0.72 ? 'corners' : fRoll < 0.88 ? 'mixed' : 'crossed';
          } else {
            formation = fRoll < 0.3 ? 'facing' : fRoll < 0.56 ? 'front' : fRoll < 0.78 ? 'staggered' : 'corners';
          }
        } else if (teamSizes.length === 2 && uneven) {
          formation = fRoll < 0.48 ? 'facing' : fRoll < 0.8 ? 'front' : 'mixed';
        } else {
          formation = fRoll < 0.35 ? 'facing' : fRoll < 0.52 ? 'staggered' : 'camps';
        }
      }
    } else if (!teamSizes && !underground) {
      if (wantLayout && ffaSet.has(wantLayout)) {
        formation = wantLayout;
      } else if (explicitSeed !== null && n >= 4 && symB < 85) {
        const fr = rLayout();
        formation = fr < 0.28 ? 'ring' : fr < 0.52 ? 'free' : fr < 0.68 && (n === 4 || n === 6 || n === 8) ? 'grid'
          : fr < 0.84 ? 'dice' : 'rows';
      }
    }

    const bases = [];
    const rxBase = halfW * 0.68, ryBase = halfH * 0.68;
    const clampBase = (bx, by) => [
      clamp(bx, padX + 24, W - padX - 24),
      clamp(by, padY + 22, H - padY - 22),
    ];

    if (teamSizes) {
      let pIdx = 0;
      const tCount = teamSizes.length;
      const minTeam = Math.min(...teamSizes);
      const axis = explicitSeed !== null ? startAngle : 0; // horizontal teams by default, rotated by seed!
      const ux = Math.cos(axis), uy = Math.sin(axis);
      const tx = -uy, ty = ux;

      teamSizes.forEach((size, tIdx) => {
        const isSmall = uneven && size === minTeam;
        if (tCount === 2 && (formation === 'front' || (formation === 'mixed' && tIdx === 0))) {
          const side = tIdx === 0 ? -1 : 1;
          const dist = 0.64;
          const span = Math.min(0.68, 0.24 * Math.max(1, size - 1));
          for (let k = 0; k < size; k++) {
            const frac = size === 1 ? 0 : (k / (size - 1) - 0.5) * 2;
            let bx = cx + (ux * side * dist + tx * frac * span) * halfW + (rLayout() - 0.5) * jitter;
            let by = cy + (uy * side * dist + ty * frac * span) * halfH + (rLayout() - 0.5) * jitter;
            [bx, by] = clampBase(bx, by);
            bases.push({ x: bx, y: by, team: tIdx, player: ++pIdx, smallSide: isSmall });
          }
        } else if (tCount === 2 && formation === 'corners') {
          const diag = (explicitSeed !== null && rLayout() > 0.5) ? 0.72 : -0.72;
          const side = tIdx === 0 ? -1 : 1;
          const anchorX = cx + Math.cos(diag) * side * halfW * 0.62;
          const anchorY = cy + Math.sin(diag) * side * halfH * 0.58;
          for (let k = 0; k < size; k++) {
            const a = (k / Math.max(1, size)) * Math.PI * 2 + diag;
            const spread = size === 1 ? 0 : (size <= 2 ? 24 : 32);
            let bx = anchorX + Math.cos(a) * spread + (rLayout() - 0.5) * jitter * 0.7;
            let by = anchorY + Math.sin(a) * spread * 0.8 + (rLayout() - 0.5) * jitter * 0.7;
            [bx, by] = clampBase(bx, by);
            bases.push({ x: bx, y: by, team: tIdx, player: ++pIdx, smallSide: isSmall });
          }
        } else if (formation === 'camps' && tCount >= 3) {
          const campAng = axis + tIdx * ((Math.PI * 2) / tCount) + (rLayout() - 0.5) * 0.45;
          const campRad = 0.54 + (rLayout() - 0.5) * 0.16;
          const anchorX = cx + Math.cos(campAng) * halfW * campRad;
          const anchorY = cy + Math.sin(campAng) * halfH * campRad;
          for (let k = 0; k < size; k++) {
            const a = campAng + (k / Math.max(1, size)) * Math.PI * 2;
            const spread = size === 1 ? 0 : 22;
            let bx = anchorX + Math.cos(a) * spread + (rLayout() - 0.5) * jitter * 0.6;
            let by = anchorY + Math.sin(a) * spread * 0.85 + (rLayout() - 0.5) * jitter * 0.6;
            [bx, by] = clampBase(bx, by);
            bases.push({ x: bx, y: by, team: tIdx, player: ++pIdx, smallSide: isSmall });
          }
        } else if (tCount === 2 && formation === 'crossed') {
          for (let k = 0; k < size; k++) {
            const slot = k * 2 + tIdx;
            const a = (slot / n) * Math.PI * 2 + axis;
            let bx = cx + Math.cos(a) * rxBase + (rLayout() - 0.5) * jitter;
            let by = cy + Math.sin(a) * ryBase + (rLayout() - 0.5) * jitter;
            [bx, by] = clampBase(bx, by);
            bases.push({ x: bx, y: by, team: tIdx, player: ++pIdx, smallSide: isSmall });
          }
        } else {
          const sector = (Math.PI * 2) / tCount;
          const baseAng = axis + Math.PI + tIdx * sector;
          for (let k = 0; k < size; k++) {
            const frac = size === 1 ? 0 : (k / (size - 1) - 0.5);
            const ang = baseAng + frac * Math.min(1.18, sector * 0.66);
            const depth = formation === 'staggered' ? (k % 2 === 0 ? 0.84 : 1.07) : 1.0;
            let bx = cx + Math.cos(ang) * rxBase * depth + (rLayout() - 0.5) * jitter;
            let by = cy + Math.sin(ang) * ryBase * depth + (rLayout() - 0.5) * jitter;
            [bx, by] = clampBase(bx, by);
            bases.push({ x: bx, y: by, team: tIdx, player: ++pIdx, smallSide: isSmall });
          }
        }
      });
    } else if (formation === 'grid' && (n === 4 || n === 6 || n === 8)) {
      const cols = n === 4 ? 2 : (n === 6 ? 3 : 4);
      const rows = 2;
      let idxP = 0;
      for (let ry = 0; ry < rows; ry++) {
        for (let rx = 0; rx < cols; rx++) {
          let bx = padX + innerW * ((rx + 0.5) / cols) + (rLayout() - 0.5) * jitter * 0.45;
          let by = padY + innerH * ((ry + 0.5) / rows) + (rLayout() - 0.5) * jitter * 0.45;
          [bx, by] = clampBase(bx, by);
          bases.push({ x: bx, y: by, team: idxP, player: ++idxP, smallSide: false });
        }
      }
    } else if (formation === 'dice' && n >= 4) {
      const loX = padX + innerW * 0.2, hiX = padX + innerW * 0.8;
      const loY = padY + innerH * 0.22, hiY = padY + innerH * 0.78;
      const corners = [[loX, loY], [hiX, loY], [hiX, hiY], [loX, hiY]];
      const sides = [[cx, loY], [hiX, cy], [cx, hiY], [loX, cy]];
      const odd = n % 2 === 1;
      const k = n - (odd ? 1 : 0);
      let pts = k === 4 ? corners : k === 6 ? [...corners, sides[0], sides[2]] : [...corners, ...sides];
      if (odd) pts = [...pts, [cx, cy]];
      pts.forEach(([px, py], i) => {
        const [bx, by] = clampBase(px + (rLayout() - 0.5) * jitter * 0.4, py + (rLayout() - 0.5) * jitter * 0.4);
        bases.push({ x: bx, y: by, team: i, player: i + 1, smallSide: false });
      });
    } else if (formation === 'rows' && n >= 4) {
      const top = Math.ceil(n / 2), bot = n - top;
      const loX = padX + innerW * 0.18, hiX = padX + innerW * 0.82;
      const yTop = padY + innerH * 0.24, yBot = padY + innerH * 0.76;
      const pts = [];
      for (let i = 0; i < top; i++) pts.push([loX + (hiX - loX) * (i + 0.25) / Math.max(top - 0.5, 1), yTop]);
      for (let i = 0; i < bot; i++) pts.push([loX + (hiX - loX) * (i + 0.75) / Math.max(top - 0.5, 1), yBot]);
      pts.forEach(([px, py], i) => {
        const [bx, by] = clampBase(px + (rLayout() - 0.5) * jitter * 0.45, py + (rLayout() - 0.5) * jitter * 0.45);
        bases.push({ x: bx, y: by, team: i, player: i + 1, smallSide: false });
      });
    } else if (formation === 'free' && n >= 3) {
      // Spread non-ring points organically across the canvas
      for (let i = 0; i < n; i++) {
        let best = [cx, cy], bestD = -1;
        for (let t = 0; t < 18; t++) {
          const px = padX + 34 + rLayout() * (innerW - 68);
          const py = padY + 30 + rLayout() * (innerH - 60);
          const md = bases.length ? Math.min(...bases.map((b) => Math.hypot(b.x - px, b.y - py))) : 999;
          if (md > bestD) { bestD = md; best = [px, py]; }
        }
        const [bx, by] = clampBase(best[0], best[1]);
        bases.push({ x: bx, y: by, team: i, player: i + 1, smallSide: false });
      }
    } else {
      for (let i = 0; i < n; i++) {
        const ang = (i / n) * Math.PI * 2 + startAngle;
        const radJitter = (rLayout() - 0.5) * (1 - symB / 100) * 0.24;
        let bx = cx + Math.cos(ang) * rxBase * (1 + radJitter) + (rLayout() - 0.5) * jitter;
        let by = cy + Math.sin(ang) * ryBase * (1 + radJitter) + (rLayout() - 0.5) * jitter;
        [bx, by] = clampBase(bx, by);
        bases.push({ x: bx, y: by, team: i, player: i + 1, smallSide: false });
      }
    }

    // Two-sided strategic front is rolled dynamically by the engine; do not invent unrequested barriers on the schematic.
    const frontKind = null;

    // ==================== 2. 2D TOPOGRAPHIC ELEVATION & WATER FIELD ====================
    const drawTopo = underground || hasLandmass || hasLandform || hasRelief;
    const GW = 115, GH = 71;
    const elev = new Float32Array(GW * GH);
    const seaMask = new Uint8Array(GW * GH);
    const sandbarMask = new Uint8Array(GW * GH);

    // Base palette tinted by region & atmosphere (scorched medieval parchment / iron-slate tones)
    const regRgb = cfg.regionColor ? hexToRgb(cfg.regionColor) : [114, 102, 66];
    let landLow, landMid, landHigh, deepCol, shallowCol;
    if (underground) {
      landLow = [34, 28, 24]; landMid = [58, 49, 41]; landHigh = [96, 82, 68];
      deepCol = [16, 26, 36]; shallowCol = [36, 78, 102];
    } else if (atmo === 'snow') {
      landLow = [94, 108, 114]; landMid = [148, 160, 166]; landHigh = [212, 220, 224];
      deepCol = [18, 38, 56]; shallowCol = [68, 126, 152];
    } else if (atmo === 'shadow') {
      landLow = [54, 34, 26]; landMid = [88, 52, 34]; landHigh = [142, 84, 46];
      deepCol = [28, 18, 22]; shallowCol = [74, 42, 36];
    } else if (atmo === 'dusk') {
      landLow = [68, 56, 54]; landMid = [116, 94, 72]; landHigh = [172, 138, 96];
      deepCol = [20, 28, 48]; shallowCol = [56, 94, 128];
    } else {
      // Scorched warm cartographer's parchment blended subtly with region tone
      landLow = [lerp(88, regRgb[0] * 0.72, 0.35), lerp(76, regRgb[1] * 0.72, 0.35), lerp(50, regRgb[2] * 0.72, 0.35)];
      landMid = [lerp(136, regRgb[0] * 0.95, 0.32), lerp(116, regRgb[1] * 0.95, 0.32), lerp(78, regRgb[2] * 0.95, 0.32)];
      landHigh = [lerp(194, 210, 0.4), lerp(168, 184, 0.4), lerp(118, 134, 0.4)];
      deepCol = [18, 42, 62]; shallowCol = [52, 116, 140];
    }

    // Group island centers for islands / island_chain
    const islandCenters = [];
    if (landmass === 'islands' || landmass === 'island_chain') {
      if (teamSizes) {
        for (let t = 0; t < teamSizes.length; t++) {
          const tb = bases.filter((b) => b.team === t);
          if (tb.length) {
            islandCenters.push({
              nx: (tb.reduce((a, b) => a + b.x, 0) / tb.length - cx) / halfW,
              ny: (tb.reduce((a, b) => a + b.y, 0) / tb.length - cy) / halfH,
              r: tb.length > 1 ? 0.56 : 0.44,
            });
          }
        }
      } else {
        bases.forEach((b) => islandCenters.push({ nx: (b.x - cx) / halfW, ny: (b.y - cy) / halfH, r: n <= 4 ? 0.45 : 0.36 }));
      }
    }

    const cosD = Math.cos(driftAngle), sinD = Math.sin(driftAngle);
    const foldN = mirror ? (teamSizes && new Set(teamSizes).size === 1 ? teamSizes.length : (!teamSizes ? n : 1)) : 1;

    for (let gy = 0; gy < GH; gy++) {
      const ny0 = (gy / (GH - 1) - 0.5) * 2; // [-1, 1]
      for (let gx = 0; gx < GW; gx++) {
        const nx0 = (gx / (GW - 1) - 0.5) * 2;
        const idx = gy * GW + gx;

        // Apply rotational symmetry folding when Mirror Match (Terrain 85+)
        let sx = nx0, sy = ny0;
        if (foldN > 1) {
          const ang = Math.atan2(ny0, nx0);
          const rad = Math.hypot(nx0, ny0);
          const sec = (Math.PI * 2) / foldN;
          let fa = ((ang % sec) + sec) % sec;
          if (fa > sec / 2) fa = sec - fa;
          sx = Math.cos(fa) * rad;
          sy = Math.sin(fa) * rad;
        }

        const fx = sx - offCenterX, fy = sy - offCenterY;
        const rCenter = Math.hypot(fx, fy);
        const baseN = fbm(sx * 2.4 + 4.1, sy * 2.4 - 2.7, 3);
        const fineN = fbm(sx * 5.6 - 1.3, sy * 5.6 + 3.2, 2);

        // Landmass sea mask
        let isSea = false;
        let isBar = false;
        if (!underground) {
          const wob = baseN * 0.14;
          if (landmass === 'island_realm') {
            isSea = Math.hypot(nx0 * 0.96, ny0 * 1.02) + wob > 0.86;
          } else if (landmass === 'inland_sea') {
            const ir = Math.hypot(fx, fy) + wob * 0.85;
            isSea = ir < 0.48 && ir > 0.13; // lobed sea with central islet!
          } else if (landmass === 'islands' || landmass === 'island_chain') {
            let best = 99;
            for (const ic of islandCenters) {
              const d = Math.hypot((nx0 - ic.nx) * 0.95, (ny0 - ic.ny) * 1.05) - ic.r + wob * 0.65;
              if (d < best) best = d;
            }
            isSea = best > 0;
            if (isSea && landmass === 'island_chain') {
              // Curved shallow sandbar crossings between adjacent islands
              for (let i = 0; i < islandCenters.length; i++) {
                const a = islandCenters[i], b = islandCenters[(i + 1) % islandCenters.length];
                const abx = b.nx - a.nx, aby = b.ny - a.ny;
                const ab2 = abx * abx + aby * aby || 1;
                const t = clamp(((nx0 - a.nx) * abx + (ny0 - a.ny) * aby) / ab2, 0, 1);
                const px = a.nx + abx * t + Math.sin(t * Math.PI) * 0.08;
                const py = a.ny + aby * t;
                if (Math.hypot(nx0 - px, ny0 - py) < 0.068 + fineN * 0.015) { isBar = true; break; }
              }
            }
          } else if (landmass === 'coast') {
            const rotX = nx0 * Math.cos(startAngle) + ny0 * Math.sin(startAngle);
            isSea = rotX + wob > 0.56;
          } else if (landmass === 'isthmus') {
            const rotY = -nx0 * Math.sin(startAngle) + ny0 * Math.cos(startAngle);
            const neck = 0.28 + Math.abs(nx0 * Math.cos(startAngle) + ny0 * Math.sin(startAngle)) * 0.52;
            isSea = Math.abs(rotY) + wob * 0.7 > neck;
          } else if (landmass === 'bay') {
            const rotX = nx0 * Math.cos(startAngle) + ny0 * Math.sin(startAngle);
            const rotY = -nx0 * Math.sin(startAngle) + ny0 * Math.cos(startAngle);
            isSea = rotX > -0.18 + wob && Math.abs(rotY) < 0.36 + wob * 0.6;
          }
        }
        seaMask[idx] = isSea ? 1 : 0;
        sandbarMask[idx] = isBar ? 1 : 0;

        // Elevation value [0..1] shaped ONLY when terrain/relief/landform is chosen (neutral flat parchment otherwise!)
        let h = drawTopo ? (0.42 + baseN * 0.24 * reliefMult + fineN * 0.07 * reliefMult) : 0.42;
        if (!underground && hasLandform) {
          const rx = fx * cosD + fy * sinD;
          const ry = -fx * sinD + fy * cosD;
          if (landform === 'hill') {
            h += smoothstep(0.68, 0.08, rCenter) * 0.56;
          } else if (landform === 'plateau') {
            h += smoothstep(0.56, 0.38, rCenter + baseN * 0.08) * 0.62;
          } else if (landform === 'crater') {
            const ring = Math.exp(-(((rCenter - 0.5) / 0.14) ** 2));
            h += ring * 0.62 - smoothstep(0.36, 0.05, rCenter) * 0.28;
          } else if (landform === 'basin') {
            h -= smoothstep(0.62, 0.12, rCenter) * 0.44;
          } else if (landform === 'ridges') {
            h += Math.abs(Math.sin(rx * 5.2 + baseN * 1.4)) * 0.44 * reliefMult;
          } else if (landform === 'vales') {
            const spokes = Math.cos(Math.atan2(fy, fx) * n);
            h += (0.3 + 0.32 * spokes) * smoothstep(0.18, 0.75, rCenter);
          } else if (landform === 'highground') {
            h += smoothstep(0.28, 0.88, rCenter) * 0.52;
          } else if (landform === 'canyon') {
            const gorge = Math.abs(ry + Math.sin(rx * 2.6) * 0.22);
            h -= smoothstep(0.24, 0.04, gorge) * 0.52;
          } else if (landform === 'terraces') {
            h = Math.round(clamp(h + smoothstep(0.85, 0.1, rCenter) * 0.4, 0, 1) * 4) / 4;
          } else if (landform === 'badlands') {
            h += (Math.abs(fineN) > 0.22 ? 0.36 : -0.18) * reliefMult;
          } else if (landform === 'drumlins') {
            h += Math.max(0, Math.sin(rx * 6.5) * Math.cos(ry * 13.0)) * 0.34;
          } else if (landform === 'dunes') {
            h += Math.sin(rx * 11.5 + baseN * 1.8) * 0.22;
          }
        }
        elev[idx] = clamp(h, 0.02, 1.0);
      }
    }

    // ==================== 3. RENDER PIXEL-SHADED TOPOGRAPHY ====================
    ctx.fillStyle = '#0c0907';
    ctx.fillRect(0, 0, W, H);

    const off = document.createElement('canvas');
    off.width = GW; off.height = GH;
    const octx = off.getContext('2d');
    const imgData = octx.createImageData(GW, GH);
    const px = imgData.data;

    for (let gy = 0; gy < GH; gy++) {
      for (let gx = 0; gx < GW; gx++) {
        const idx = gy * GW + gx;
        const h = elev[idx];
        const hx = elev[gy * GW + Math.min(GW - 1, gx + 1)] - elev[gy * GW + Math.max(0, gx - 1)];
        const hy = elev[Math.min(GH - 1, gy + 1) * GW + gx] - elev[Math.max(0, gy - 1) * GW + gx];
        const shade = clamp(0.84 + (-hx * 2.8 - hy * 2.4), 0.45, 1.32);

        let r, g, b;
        if (seaMask[idx]) {
          if (sandbarMask[idx]) {
            r = 166; g = 148; b = 104;
          } else {
            const sh = clamp(0.65 + h * 0.4, 0, 1);
            r = lerp(deepCol[0], shallowCol[0], sh * 0.45);
            g = lerp(deepCol[1], shallowCol[1], sh * 0.45);
            b = lerp(deepCol[2], shallowCol[2], sh * 0.45);
          }
        } else {
          if (h < 0.5) {
            const t = h * 2;
            r = lerp(landLow[0], landMid[0], t);
            g = lerp(landLow[1], landMid[1], t);
            b = lerp(landLow[2], landMid[2], t);
          } else {
            const t = (h - 0.5) * 2;
            r = lerp(landMid[0], landHigh[0], t);
            g = lerp(landMid[1], landHigh[1], t);
            b = lerp(landMid[2], landHigh[2], t);
          }
          // Basin water fill
          if (!underground && landform === 'basin' && h < 0.25) {
            r = lerp(r, shallowCol[0], 0.72);
            g = lerp(g, shallowCol[1], 0.72);
            b = lerp(b, shallowCol[2], 0.72);
          }
          r *= shade; g *= shade; b *= shade;
        }
        // Subtle cartographic parchment paper grain
        const grain = ((gx * 37 + gy * 17 + masterSeed) & 15) - 7;
        const p4 = idx * 4;
        px[p4] = clamp(r + grain * 0.85, 0, 255);
        px[p4 + 1] = clamp(g + grain * 0.75, 0, 255);
        px[p4 + 2] = clamp(b + grain * 0.65, 0, 255);
        px[p4 + 3] = 255;
      }
    }
    octx.putImageData(imgData, 0, 0);

    // Draw scaled topography inside the map frame
    ctx.save();
    ctx.beginPath();
    ctx.rect(padX, padY, innerW, innerH);
    ctx.clip();
    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(off, padX, padY, innerW, innerH);

    // Hand-inked topographic contour lines & coastline strokes
    const levels = cfg.relief === 'flat' ? 3 : cfg.relief === 'mountainous' ? 7 : 5;
    const cellW = innerW / (GW - 1), cellH = innerH / (GH - 1);
    ctx.fillStyle = underground ? 'rgba(220, 178, 102, 0.18)' : 'rgba(28, 18, 8, 0.34)';
    for (let gy = 0; gy < GH - 1; gy++) {
      for (let gx = 0; gx < GW - 1; gx++) {
        const idx = gy * GW + gx;
        const s0 = seaMask[idx];
        // Crisp coastline ink border
        if (s0 !== seaMask[idx + 1] || s0 !== seaMask[idx + GW]) {
          ctx.fillStyle = 'rgba(246, 214, 146, 0.65)';
          ctx.fillRect(padX + gx * cellW, padY + gy * cellH, Math.ceil(cellW), Math.ceil(cellH));
          ctx.fillStyle = underground ? 'rgba(220, 178, 102, 0.18)' : 'rgba(28, 18, 8, 0.34)';
          continue;
        }
        if (s0 || !drawTopo) continue;
        const b0 = Math.floor(elev[idx] * levels);
        if (b0 !== Math.floor(elev[idx + 1] * levels) || b0 !== Math.floor(elev[idx + GW] * levels)) {
          ctx.fillRect(padX + gx * cellW, padY + gy * cellH, 1.8, 1.8);
        }
      }
    }

    // Subtle cartographer rhumb / compass grid
    ctx.strokeStyle = 'rgba(255, 224, 152, 0.08)';
    ctx.lineWidth = 1;
    for (let x = padX + 46; x < W - padX; x += 54) { ctx.beginPath(); ctx.moveTo(x, padY); ctx.lineTo(x, H - padY); ctx.stroke(); }
    for (let y = padY + 42; y < H - padY; y += 54) { ctx.beginPath(); ctx.moveTo(padX, y); ctx.lineTo(W - padX, y); ctx.stroke(); }

    // Helper: organic polygon
    function blob(bx, by, rx, ry, wob, pts = 18) {
      ctx.beginPath();
      for (let i = 0; i <= pts; i++) {
        const a = (i / pts) * Math.PI * 2;
        const k = 1 + wob * Math.sin(a * 3 + bx * 0.06) + wob * 0.55 * Math.cos(a * 5 + by * 0.05);
        const x = bx + Math.cos(a) * rx * k, y = by + Math.sin(a) * ry * k;
        i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
      }
      ctx.closePath();
    }

    // ==================== 4. UNDERGROUND HALLS OR SURFACE WATER & FRONTIERS ====================
    const clashPoints = [];
    if (underground) {
      // Moria stone pillar colonnades + dark carved chambers
      ctx.fillStyle = '#0d0a08';
      ctx.strokeStyle = 'rgba(226, 178, 92, 0.35)';
      ctx.lineWidth = 1.2;
      for (let x = padX + 44; x <= W - padX - 44; x += 54) {
        for (let y = padY + 38; y <= H - padY - 38; y += 50) {
          if (Math.hypot(x - cx, y - cy) < 52) continue;
          ctx.fillRect(x - 5, y - 5, 10, 10);
          ctx.strokeRect(x - 5, y - 5, 10, 10);
        }
      }
      const cave = hasCave ? cfg.cave : null;
      if (cave === 'lake') {
        blob(cx, cy, 76, 48, 0.1);
        ctx.fillStyle = 'rgba(26, 78, 114, 0.85)'; ctx.fill();
        ctx.strokeStyle = '#7ac3e3'; ctx.lineWidth = 1.5; ctx.stroke();
      } else if (cave === 'abyss') {
        // Volcanic abyss chasm + arched stone bridges
        ctx.fillStyle = '#070403';
        ctx.strokeStyle = 'rgba(244, 120, 36, 0.72)'; ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.moveTo(cx - 108, padY);
        ctx.bezierCurveTo(cx - 24, cy - 26, cx + 24, cy + 26, cx + 98, H - padY);
        ctx.lineTo(cx + 58, H - padY);
        ctx.bezierCurveTo(cx - 6, cy + 26, cx - 48, cy - 26, cx - 140, padY);
        ctx.closePath(); ctx.fill(); ctx.stroke();
        [[cx - 38, cy - 42], [cx + 2, cy + 4], [cx + 38, cy + 48]].forEach(([bx, by]) => {
          ctx.save(); ctx.translate(bx, by); ctx.rotate(-0.62);
          ctx.fillStyle = '#5a4a38'; ctx.strokeStyle = '#f2c868'; ctx.lineWidth = 1.4;
          ctx.fillRect(-24, -7, 48, 14); ctx.strokeRect(-24, -7, 48, 14);
          ctx.restore();
          clashPoints.push([bx, by]);
        });
      } else if (!hasCave) {
        ctx.save();
        ctx.fillStyle = 'rgba(224, 198, 152, 0.42)';
        ctx.font = '600 9.5px Segoe UI, sans-serif';
        ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        ctx.fillText('Cavern style: Auto', cx, cy);
        ctx.restore();
      }
    } else {
      // Surface water character
      ctx.save();
      const rivAng = driftAngle + 0.55;
      const rCos = Math.cos(rivAng), rSin = Math.sin(rivAng);
      const rStart = [cx - rCos * innerW * 0.56, cy - rSin * innerH * 0.56];
      const rEnd = [cx + rCos * innerW * 0.56, cy + rSin * innerH * 0.56];
      const bend = (rDetail() - 0.5) * 90;

      if (water === 'streams' || water === 'rivers' || water === 'lakes') {
        ctx.strokeStyle = water === 'streams' ? 'rgba(92, 178, 218, 0.78)' : '#3d99c7';
        ctx.lineWidth = water === 'streams' ? 2.6 : 6.8;
        ctx.lineCap = 'round';
        ctx.beginPath();
        ctx.moveTo(rStart[0], rStart[1]);
        ctx.bezierCurveTo(cx - rSin * bend, cy + rCos * bend, cx + rSin * bend * 0.8, cy - rCos * bend * 0.8, rEnd[0], rEnd[1]);
        ctx.stroke();
        if (water === 'lakes') {
          blob(cx + offCenterX * 55, cy + offCenterY * 45, 52, 34, 0.12);
          ctx.fillStyle = 'rgba(26, 86, 126, 0.78)'; ctx.fill();
          ctx.strokeStyle = '#7ac6e8'; ctx.lineWidth = 1.6; ctx.stroke();
        }
      } else if (water === 'braided') {
        ctx.strokeStyle = 'rgba(86, 174, 214, 0.72)'; ctx.lineWidth = 2.1;
        [-13, 0, 13].forEach((offB) => {
          ctx.beginPath();
          ctx.moveTo(rStart[0] + offB, rStart[1]);
          ctx.bezierCurveTo(cx + offB * 1.4, cy - 20, cx - offB * 1.4, cy + 20, rEnd[0] - offB, rEnd[1]);
          ctx.stroke();
        });
      } else if (water === 'lake') {
        blob(cx + offCenterX * 50, cy + offCenterY * 40, 78, 52, 0.1);
        ctx.fillStyle = 'rgba(22, 74, 114, 0.82)'; ctx.fill();
        ctx.strokeStyle = '#7ecae8'; ctx.lineWidth = 1.8; ctx.stroke();
      } else if (water === 'pools' || water === 'marsh') {
        const cnt = water === 'marsh' ? 10 : 5;
        for (let k = 0; k < cnt; k++) {
          blob(padX + 46 + rDetail() * (innerW - 92), padY + 34 + rDetail() * (innerH - 68),
            16 + rDetail() * 14, 10 + rDetail() * 9, 0.14, 12);
          ctx.fillStyle = water === 'marsh' ? 'rgba(54, 112, 92, 0.58)' : 'rgba(42, 118, 164, 0.62)';
          ctx.fill();
        }
      }
      ctx.restore();

      // Two-sided 1.0 Strategic Frontier (front.py): ridge with 2-3 ways, flanks crag, or river front!
      if (frontKind && frontKind !== 'natural') {
        const side0 = bases.filter((b) => b.team === bases[0].team);
        const side1 = bases.filter((b) => b.team !== bases[0].team);
        if (side0.length && side1.length) {
          const a0 = [side0.reduce((s, b) => s + b.x, 0) / side0.length, side0.reduce((s, b) => s + b.y, 0) / side0.length];
          const a1 = [side1.reduce((s, b) => s + b.x, 0) / side1.length, side1.reduce((s, b) => s + b.y, 0) / side1.length];
          const fmx = (a0[0] + a1[0]) / 2, fmy = (a0[1] + a1[1]) / 2;
          const dx = a1[0] - a0[0], dy = a1[1] - a0[1];
          const L = Math.hypot(dx, dy) || 1;
          const fnx = -dy / L, fny = dx / L; // along the frontier
          const span = Math.min(innerW, innerH) * 0.44;
          ctx.save();
          if (frontKind === 'flanks') {
            // Bold crag massif across the middle; armies swing around both flanks
            [-0.22, 0, 0.22].forEach((t) => {
              const px0 = fmx + fnx * span * t, py0 = fmy + fny * span * t;
              blob(px0, py0, 22, 16, 0.24, 9);
              ctx.fillStyle = 'rgba(22, 17, 13, 0.88)'; ctx.fill();
              ctx.strokeStyle = 'rgba(218, 178, 108, 0.65)'; ctx.lineWidth = 1.4; ctx.stroke();
            });
            clashPoints.push([fmx + fnx * span * 0.52, fmy + fny * span * 0.52]);
            clashPoints.push([fmx - fnx * span * 0.52, fmy - fny * span * 0.52]);
          } else if (frontKind === 'river') {
            // Deep river frontier + 2-3 pale wide fords
            ctx.strokeStyle = '#266d9c'; ctx.lineWidth = 9; ctx.lineCap = 'round';
            ctx.beginPath();
            ctx.moveTo(fmx - fnx * span * 1.15, fmy - fny * span * 1.15);
            ctx.quadraticCurveTo(fmx + (dx / L) * 16, fmy + (dy / L) * 16, fmx + fnx * span * 1.15, fmy + fny * span * 1.15);
            ctx.stroke();
            [-0.45, 0.45].forEach((t) => {
              const fx0 = fmx + fnx * span * t, fy0 = fmy + fny * span * t;
              ctx.fillStyle = '#c8b382';
              ctx.beginPath(); ctx.arc(fx0, fy0, 7.5, 0, Math.PI * 2); ctx.fill();
              clashPoints.push([fx0, fy0]);
            });
          } else {
            // Ridge wall along frontier with 2 or 3 gaps/passes
            const gaps = frontKind === 'three' ? [-0.52, 0, 0.52] : [-0.42, 0.42];
            const segs = frontKind === 'three' ? [[-0.95, -0.72], [-0.32, -0.18], [0.18, 0.32], [0.72, 0.95]]
              : [[-0.98, -0.64], [-0.2, 0.2], [0.64, 0.98]];
            const thick = frontKind === 'passes' ? 14 : 9;
            ctx.strokeStyle = 'rgba(24, 18, 13, 0.88)'; ctx.lineWidth = thick; ctx.lineCap = 'round';
            segs.forEach(([t0, t1]) => {
              ctx.beginPath();
              ctx.moveTo(fmx + fnx * span * t0, fmy + fny * span * t0);
              ctx.lineTo(fmx + fnx * span * t1, fmy + fny * span * t1);
              ctx.stroke();
            });
            ctx.strokeStyle = 'rgba(218, 178, 108, 0.55)'; ctx.lineWidth = 1.5;
            segs.forEach(([t0, t1]) => {
              ctx.beginPath();
              ctx.moveTo(fmx + fnx * span * t0, fmy + fny * span * t0);
              ctx.lineTo(fmx + fnx * span * t1, fmy + fny * span * t1);
              ctx.stroke();
            });
            gaps.forEach((t) => clashPoints.push([fmx + fnx * span * t, fmy + fny * span * t]));
          }
          ctx.restore();
        }
      }

      // Impassable rock crags (ONLY drawn when explicitly requested!)
      const rockCount = hasRock ? ({ none: 0, some: 6, lots: 12 }[cfg.rock] ?? 0) : 0;
      ctx.save();
      for (let k = 0; k < rockCount; k++) {
        const rx = padX + 42 + rDetail() * (innerW - 84), ry = padY + 34 + rDetail() * (innerH - 68);
        if (bases.some((b) => Math.hypot(b.x - rx, b.y - ry) < 34)) continue;
        blob(rx, ry, 10 + rDetail() * 11, 7 + rDetail() * 8, 0.28, 7);
        ctx.fillStyle = 'rgba(20, 15, 12, 0.78)'; ctx.fill();
        ctx.strokeStyle = 'rgba(208, 174, 114, 0.45)'; ctx.lineWidth = 1.1; ctx.stroke();
      }
      ctx.restore();

      // Clustered Woodland Groves (ONLY drawn when Forest cover is explicitly moved off Auto!)
      const groveCount = hasForest ? Math.round((cfg.forest / 100) * 14) : 0;
      ctx.save();
      ctx.fillStyle = atmo === 'snow' ? 'rgba(92, 134, 118, 0.62)' : atmo === 'shadow' ? 'rgba(54, 42, 32, 0.65)' : 'rgba(34, 78, 34, 0.68)';
      ctx.strokeStyle = 'rgba(14, 28, 14, 0.55)';
      ctx.lineWidth = 0.8;
      for (let g = 0; g < groveCount; g++) {
        const gx0 = padX + 34 + rDetail() * (innerW - 68), gy0 = padY + 28 + rDetail() * (innerH - 56);
        const treesInGrove = 4 + Math.floor(rDetail() * 5);
        for (let t = 0; t < treesInGrove; t++) {
          const tx0 = gx0 + (rDetail() - 0.5) * 32, ty0 = gy0 + (rDetail() - 0.5) * 24;
          if (bases.some((b) => Math.hypot(b.x - tx0, b.y - ty0) < 22)) continue;
          const tr = 2.6 + rDetail() * 2.4;
          ctx.beginPath(); ctx.arc(tx0, ty0, tr, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
        }
      }
      ctx.restore();

      // Medieval Settlements & Ruins tiny cartographic glyphs (ONLY drawn when explicitly adjusted from default 100%!)
      const setCount = hasSettlements ? Math.round(((cfg.settlements ?? 0) / 100) * 3) : 0;
      const ruinCount = hasRuins ? Math.round(((cfg.ruins ?? 0) / 100) * 3) : 0;
      ctx.save();
      for (let s = 0; s < setCount; s++) {
        const sx0 = padX + 52 + rDetail() * (innerW - 104), sy0 = padY + 42 + rDetail() * (innerH - 84);
        ctx.fillStyle = '#c88c52'; ctx.strokeStyle = '#24160b'; ctx.lineWidth = 1;
        ctx.fillRect(sx0 - 4, sy0 - 2, 8, 5); ctx.strokeRect(sx0 - 4, sy0 - 2, 8, 5);
        ctx.beginPath(); ctx.moveTo(sx0 - 5, sy0 - 2); ctx.lineTo(sx0, sy0 - 6); ctx.lineTo(sx0 + 5, sy0 - 2); ctx.closePath(); ctx.fill(); ctx.stroke();
      }
      for (let ru = 0; ru < ruinCount; ru++) {
        const rx0 = padX + 52 + rDetail() * (innerW - 104), ry0 = padY + 42 + rDetail() * (innerH - 84);
        ctx.strokeStyle = 'rgba(222, 206, 174, 0.78)'; ctx.lineWidth = 1.4;
        ctx.strokeRect(rx0 - 3.5, ry0 - 3.5, 7, 7);
      }
      ctx.restore();
    }

    // ==================== 5. UNEVEN MOUNTAIN POCKET + UNDERDOG HELP ====================
    if (uneven) {
      const smalls = bases.filter((b) => b.smallSide);
      if (smalls.length) {
        const px0 = smalls.reduce((a, b) => a + b.x, 0) / smalls.length;
        const py0 = smalls.reduce((a, b) => a + b.y, 0) / smalls.length;
        const pr = smalls.length > 1 ? 66 : 42;
        const toCenter = Math.atan2(cy - py0, cx - px0);
        ctx.save();
        // Lobed jagged mountain wall with pass gaps facing the map center!
        ctx.strokeStyle = '#1b140d'; ctx.lineWidth = 9;
        ctx.beginPath(); ctx.arc(px0, py0, pr, toCenter + 0.42, toCenter + Math.PI * 2 - 0.42); ctx.stroke();
        ctx.strokeStyle = '#ebb952'; ctx.lineWidth = 2; ctx.setLineDash([7, 4]);
        ctx.beginPath(); ctx.arc(px0, py0, pr, toCenter + 0.42, toCenter + Math.PI * 2 - 0.42); ctx.stroke();
        ctx.setLineDash([]);
        // Pass clash zone & Ruined Tower guard marker if underdog === 'lots'
        const passX = px0 + Math.cos(toCenter) * pr, passY = py0 + Math.sin(toCenter) * pr;
        clashPoints.push([passX, passY]);
        if (cfg.underdog === 'lots') {
          ctx.fillStyle = '#fae09e'; ctx.strokeStyle = '#1b1208'; ctx.lineWidth = 1.3;
          ctx.fillRect(passX - 4, passY - 4, 8, 8); ctx.strokeRect(passX - 4, passY - 4, 8, 8);
        }
        ctx.restore();
      }
    }

    // ==================== 6. ROADS, MIRROR AXES & PREDICTED CLASH GLOW ====================
    if (hasRoads && cfg.roads !== 'none') {
      ctx.save();
      ctx.strokeStyle = cfg.roads === 'trails' ? 'rgba(232, 202, 138, 0.34)' : 'rgba(240, 210, 144, 0.56)';
      ctx.lineWidth = cfg.roads === 'trails' ? 1.3 : 2.1;
      if (cfg.roads === 'trails') ctx.setLineDash([4, 4]);
      const hubX = cx + offCenterX * 42, hubY = cy + offCenterY * 36;
      bases.forEach((b) => {
        ctx.beginPath();
        ctx.moveTo(b.x, b.y);
        const mx = (b.x + hubX) / 2 + (rDetail() - 0.5) * 20;
        const my = (b.y + hubY) / 2 + (rDetail() - 0.5) * 18;
        ctx.quadraticCurveTo(mx, my, hubX, hubY);
        ctx.stroke();
      });
      ctx.restore();
    }

    if (mirror) {
      ctx.save();
      ctx.strokeStyle = 'rgba(250, 224, 158, 0.28)';
      ctx.setLineDash([4, 6]); ctx.lineWidth = 1.1;
      ctx.beginPath(); ctx.moveTo(cx, padY); ctx.lineTo(cx, H - padY); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(padX, cy); ctx.lineTo(W - padX, cy); ctx.stroke();
      ctx.restore();
    }

    // Predicted clash-zone ember glow ONLY on concrete chokepoints (chasm bridges or uneven pocket pass)
    ctx.save();
    clashPoints.slice(0, 3).forEach(([hx, hy]) => {
      const gr = ctx.createRadialGradient(hx, hy, 2, hx, hy, 28);
      gr.addColorStop(0, 'rgba(255, 136, 36, 0.58)');
      gr.addColorStop(0.5, 'rgba(218, 72, 18, 0.24)');
      gr.addColorStop(1, 'transparent');
      ctx.fillStyle = gr;
      ctx.beginPath(); ctx.arc(hx, hy, 28, 0, Math.PI * 2); ctx.fill();
      ctx.strokeStyle = 'rgba(255, 226, 156, 0.55)'; ctx.lineWidth = 1;
      ctx.beginPath(); ctx.arc(hx, hy, 8, 0, Math.PI * 2); ctx.stroke();
    });
    ctx.restore();

    // ==================== 7. LAIRS, LAIR NESTS, SITES & FORTRESSES ====================
    // ONLY draw lairs & capturable sites when explicitly requested (never invent fake placements for Auto!)
    const reqLairs = cfg.lairCount || 0;
    const nestsReq = hasNests ? Math.min(3, parseInt(cfg.nests, 10) || 0) : 0;
    const nLairs = hasLairs ? Math.min(14, reqLairs) : nestsReq;
    for (let k = 0; k < nLairs; k++) {
      const a = (k / nLairs) * Math.PI * 2 + startAngle + 0.32;
      const rr = 0.24 + ((cfg.symLairs ?? 60) >= 85 ? 0.12 : rDetail() * 0.26);
      const lx = clamp(cx + Math.cos(a) * halfW * rr, padX + 18, W - padX - 18);
      const ly = clamp(cy + Math.sin(a) * halfH * rr, padY + 16, H - padY - 16);
      const pack = k < nestsReq ? 3 : 1;
      for (let p = 0; p < pack; p++) {
        const px0 = lx + (p === 0 ? 0 : (p === 1 ? 8 : -7));
        const py0 = ly + (p === 0 ? 0 : 6);
        ctx.fillStyle = '#dc3c32'; ctx.strokeStyle = '#1b0706'; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(px0, py0 - 5); ctx.lineTo(px0 + 4.5, py0 + 4); ctx.lineTo(px0 - 4.5, py0 + 4); ctx.closePath();
        ctx.fill(); ctx.stroke();
      }
    }

    const reqSites = cfg.siteCount || 0;
    const nSites = hasSites ? Math.min(10, reqSites) : 0;
    for (let k = 0; k < nSites; k++) {
      const a = (k / nSites) * Math.PI * 2 + startAngle + Math.PI / nSites;
      const rr = 0.3 + ((cfg.symSites ?? 60) >= 85 ? 0.08 : rDetail() * 0.22);
      const sx0 = clamp(cx + Math.cos(a) * halfW * rr, padX + 18, W - padX - 18);
      const sy0 = clamp(cy + Math.sin(a) * halfH * rr, padY + 16, H - padY - 16);
      ctx.fillStyle = '#fff5dc'; ctx.strokeStyle = '#1e3c8a'; ctx.lineWidth = 1.6;
      ctx.beginPath(); ctx.arc(sx0, sy0, 3.8, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    }

    // Draw Fortress beacons (solid when Base Layout / Mirror / Uneven is explicit; subtle schematic outline when Auto!)
    const solidBases = hasBaseLayout || mirror || uneven;
    bases.forEach((b) => {
      const col = TEAM_COLORS[b.team % TEAM_COLORS.length];
      ctx.save();
      if (!solidBases) ctx.globalAlpha = 0.72;
      ctx.shadowColor = 'rgba(0,0,0,.8)'; ctx.shadowBlur = solidBases ? 7 : 3;
      ctx.beginPath(); ctx.arc(b.x, b.y, solidBases ? 10.5 : 9, 0, Math.PI * 2);
      ctx.fillStyle = col; ctx.fill();
      ctx.lineWidth = solidBases ? 2 : 1.5;
      ctx.strokeStyle = solidBases ? '#fff6dc' : 'rgba(255, 246, 220, 0.72)';
      if (!solidBases) ctx.setLineDash([3, 2]);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.shadowBlur = 0;
      ctx.fillStyle = '#140c06'; ctx.font = '700 10px Segoe UI, sans-serif';
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(String(b.player), b.x, b.y + 0.5);
      ctx.restore();
    });

    // Subtle schematic disclaimer chip at top-left (zero overlap with bottom-left world pill or top-right compass!)
    if (!hasBaseLayout || !hasLandform || !hasWater) {
      ctx.save();
      ctx.fillStyle = 'rgba(10, 8, 6, 0.72)';
      ctx.fillRect(padX + 8, padY + 8, 172, 16);
      ctx.fillStyle = 'rgba(222, 204, 170, 0.78)';
      ctx.font = '500 8.5px Segoe UI, sans-serif';
      ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
      ctx.fillText('Schematic · Auto settings vary on Forge', padX + 13, padY + 16);
      ctx.restore();
    }

    // ==================== 8. ATMOSPHERE, SCORCHED VIGNETTE & COMPASS/SCALE ====================
    ctx.save();
    if (atmo === 'rain' && !underground) {
      ctx.strokeStyle = 'rgba(165, 214, 242, 0.34)'; ctx.lineWidth = 1;
      for (let i = 0; i < 40; i++) {
        const x = rDetail() * W, y = rDetail() * H;
        ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x - 5, y + 13); ctx.stroke();
      }
    } else if (atmo === 'snow' && !underground) {
      ctx.fillStyle = 'rgba(240, 248, 255, 0.62)';
      for (let i = 0; i < 46; i++) {
        ctx.beginPath(); ctx.arc(rDetail() * W, rDetail() * H, 1.2 + rDetail() * 1.4, 0, Math.PI * 2); ctx.fill();
      }
    } else if (atmo === 'haze' && !underground) {
      ctx.fillStyle = 'rgba(220, 204, 174, 0.14)';
      ctx.fillRect(padX, padY, innerW, innerH);
    } else if (atmo === 'shadow' && !underground) {
      const ember = ctx.createRadialGradient(W * 0.84, H * 0.22, 6, W * 0.84, H * 0.22, 150);
      ember.addColorStop(0, 'rgba(246, 98, 28, 0.38)');
      ember.addColorStop(1, 'transparent');
      ctx.fillStyle = ember; ctx.fillRect(0, 0, W, H);
    }
    ctx.restore();

    // Scorched dark parchment edge vignette matching icon.png
    const vig = ctx.createRadialGradient(cx, cy, Math.min(W, H) * 0.35, cx, cy, W * 0.64);
    vig.addColorStop(0, 'transparent');
    vig.addColorStop(1, 'rgba(8, 5, 3, 0.62)');
    ctx.fillStyle = vig;
    ctx.fillRect(padX, padY, innerW, innerH);
    ctx.restore(); // end map frame clip

    // Engraved iron map border
    ctx.strokeStyle = 'rgba(201, 143, 46, 0.52)';
    ctx.lineWidth = 1.5;
    ctx.strokeRect(padX + 0.5, padY + 0.5, innerW - 1, innerH - 1);

    // Compass rose in top-right corner
    const rxC = W - padX - 18, ryC = padY + 18;
    ctx.save();
    ctx.translate(rxC, ryC);
    ctx.strokeStyle = 'rgba(246, 214, 146, 0.72)'; ctx.lineWidth = 1.1;
    ctx.beginPath(); ctx.arc(0, 0, 10, 0, Math.PI * 2); ctx.stroke();
    ctx.fillStyle = '#f2bf5a';
    ctx.beginPath(); ctx.moveTo(0, -9); ctx.lineTo(3, 0); ctx.lineTo(0, -2); ctx.lineTo(-3, 0); ctx.closePath(); ctx.fill();
    ctx.fillStyle = 'rgba(246, 214, 146, 0.85)'; ctx.font = '700 8px Georgia, serif'; ctx.textAlign = 'center';
    ctx.fillText('N', 0, -11.5);
    ctx.restore();

    // Scale bar in bottom-right corner
    const sbW = 54, sbX = W - padX - sbW - 10, sbY = H - padY - 12;
    ctx.save();
    ctx.fillStyle = 'rgba(10, 8, 6, 0.76)';
    ctx.fillRect(sbX - 5, sbY - 11, sbW + 10, 17);
    ctx.strokeStyle = '#ebb952'; ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.moveTo(sbX, sbY - 2); ctx.lineTo(sbX, sbY + 2);
    ctx.lineTo(sbX + sbW, sbY + 2); ctx.lineTo(sbX + sbW, sbY - 2);
    ctx.stroke();
    ctx.fillStyle = '#fbe4a6'; ctx.font = '600 8.5px Segoe UI, sans-serif'; ctx.textAlign = 'center';
    ctx.fillText(`~${cells}×${cells}c`, sbX + sbW / 2, sbY - 2.5);
    ctx.restore();

    return { formation, frontKind, cells, seed: explicitSeed };
  }

  global.ForgeBlueprint = { drawBlueprint, TEAM_COLORS };
}(window));
