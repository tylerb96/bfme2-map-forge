// Live Procedural Blueprint Visualizer for the War Table.
// Draws a stylized real-time Middle-earth cartographic preview reflecting the user's
// current Sculptor settings (landmass, landform, water, rock, forest, realm/caverns,
// atmosphere, roads, player count, team split, uneven mountain pocket, and symmetry).
(function (global) {
  const TEAM_COLORS = ['#e05a52', '#4f9be6', '#5ec26a', '#eab93b', '#b26ee0', '#4bc4c4', '#eb8f3e', '#e8e2d4'];

  function mulberry(seed) {
    let a = seed >>> 0;
    return () => {
      a |= 0; a = (a + 0x6D2B79F5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function hashSettings(cfg) {
    const str = JSON.stringify([cfg.landmass, cfg.landform, cfg.water, cfg.rock, cfg.realm, cfg.cave,
      cfg.players, cfg.layout, cfg.teams, cfg.symTerrain, cfg.symBases, cfg.forest, cfg.regionId]);
    let h = 2166136261;
    for (let i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }

  function hexToRgba(hex, a) {
    const clean = (hex || '#c99b3c').replace('#', '');
    const n = parseInt(clean.length === 3 ? clean.replace(/(.)/g, '$1$1') : clean, 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
  }

  function drawBlueprint(canvas, cfg) {
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    const W = canvas.width, H = canvas.height;
    const cx = W / 2, cy = H / 2;
    const rand = mulberry(hashSettings(cfg) || 1337);
    const underground = cfg.realm === 'underground';
    const landmass = cfg.landmass === 'auto' ? 'continent' : cfg.landmass;
    const landform = cfg.landform === 'auto' ? 'open' : cfg.landform;
    const water = cfg.water === 'auto' ? 'streams' : cfg.water;
    const atmo = cfg.atmosphere === 'auto' ? 'clear' : cfg.atmosphere;

    ctx.clearRect(0, 0, W, H);

    // 1. Background ocean / parchment / cavern slate
    const bg = ctx.createRadialGradient(cx, cy, 18, cx, cy, W * 0.72);
    if (underground) {
      bg.addColorStop(0, '#1e1916');
      bg.addColorStop(1, '#0c0a09');
    } else if (atmo === 'shadow') {
      bg.addColorStop(0, '#2a1712');
      bg.addColorStop(1, '#120b09');
    } else if (atmo === 'snow') {
      bg.addColorStop(0, '#222b33');
      bg.addColorStop(1, '#10151b');
    } else if (atmo === 'dusk') {
      bg.addColorStop(0, '#241c28');
      bg.addColorStop(1, '#100d15');
    } else {
      bg.addColorStop(0, '#18242e');
      bg.addColorStop(1, '#0d141a');
    }
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    // Subtle cartographic grid lines
    ctx.save();
    ctx.strokeStyle = 'rgba(231, 194, 104, 0.06)';
    ctx.lineWidth = 1;
    for (let x = 40; x < W; x += 48) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke(); }
    for (let y = 32; y < H; y += 48) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
    ctx.restore();

    // Land color tinted lightly by selected region (or warm cartographic olive-bronze for random)
    const baseLand = underground ? '#2a241f'
      : atmo === 'snow' ? '#5e6b73'
      : atmo === 'shadow' ? '#3d2820'
      : cfg.regionColor ? cfg.regionColor : '#4c5738';
    const landFill = underground ? '#29221d' : hexToRgba(baseLand, atmo === 'snow' ? 0.52 : 0.44);
    const landStroke = underground ? 'rgba(201,155,60,.45)' : 'rgba(231,194,104,.58)';

    // Helper: draw organic polygon
    function blob(bx, by, rx, ry, wob, pts = 24) {
      ctx.beginPath();
      for (let i = 0; i <= pts; i++) {
        const a = (i / pts) * Math.PI * 2;
        const k = 1 + wob * Math.sin(a * 3 + bx * 0.05) + (wob * 0.6) * Math.cos(a * 5 + by * 0.04);
        const x = bx + Math.cos(a) * rx * k;
        const y = by + Math.sin(a) * ry * k;
        i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y);
      }
      ctx.closePath();
    }

    // 2. Landmass silhouette (or Underground carved halls)
    ctx.save();
    if (underground) {
      // Carved stone cavern rooms connected by galleries
      ctx.fillStyle = '#151210';
      ctx.fillRect(16, 16, W - 32, H - 32);
      ctx.fillStyle = '#312922';
      ctx.strokeStyle = 'rgba(210, 168, 92, 0.42)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.roundRect(38, 28, W - 76, H - 56, 22);
      ctx.fill();
      ctx.stroke();

      // Pillar rows
      ctx.fillStyle = '#171310';
      for (let px = 86; px <= W - 86; px += 62) {
        for (let py = 62; py <= H - 62; py += 66) {
          if (Math.hypot(px - cx, py - cy) < 58) continue;
          ctx.fillRect(px - 6, py - 6, 12, 12);
          ctx.strokeStyle = 'rgba(231,194,104,.22)';
          ctx.strokeRect(px - 6, py - 6, 12, 12);
        }
      }
      // Underground centerpiece: Chasms, Underground lake, or Halls
      const cave = cfg.cave === 'auto' ? 'abyss' : cfg.cave;
      if (cave === 'lake') {
        blob(cx, cy, 88, 56, 0.09);
        ctx.fillStyle = 'rgba(34, 98, 138, 0.78)';
        ctx.fill();
        ctx.strokeStyle = '#6fb8db';
        ctx.lineWidth = 1.6;
        ctx.stroke();
      } else if (cave === 'abyss') {
        ctx.fillStyle = '#090706';
        ctx.strokeStyle = 'rgba(232, 140, 62, 0.5)';
        ctx.lineWidth = 1.8;
        ctx.beginPath();
        ctx.moveTo(cx - 120, 44);
        ctx.bezierCurveTo(cx - 28, cy - 30, cx + 22, cy + 30, cx + 112, H - 44);
        ctx.lineTo(cx + 68, H - 44);
        ctx.bezierCurveTo(cx - 6, cy + 28, cx - 50, cy - 28, cx - 155, 44);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
        // Stone bridges spanning the chasm
        ctx.fillStyle = '#5a4a38';
        ctx.strokeStyle = '#e7c268';
        ctx.lineWidth = 1.3;
        [[cx - 46, cy - 42], [cx + 2, cy + 8], [cx + 42, cy + 56]].forEach(([bx, by]) => {
          ctx.save(); ctx.translate(bx, by); ctx.rotate(-0.62);
          ctx.fillRect(-26, -8, 52, 16); ctx.strokeRect(-26, -8, 52, 16);
          ctx.restore();
        });
      }
    } else {
      ctx.fillStyle = landFill;
      ctx.strokeStyle = landStroke;
      ctx.lineWidth = 2;
      if (landmass === 'continent') {
        ctx.beginPath(); ctx.roundRect(24, 20, W - 48, H - 40, 14); ctx.fill(); ctx.stroke();
      } else if (landmass === 'island_realm') {
        blob(cx, cy, W * 0.41, H * 0.41, 0.07); ctx.fill(); ctx.stroke();
      } else if (landmass === 'inland_sea') {
        ctx.beginPath(); ctx.roundRect(24, 20, W - 48, H - 40, 14); ctx.fill(); ctx.stroke();
        blob(cx, cy, W * 0.21, H * 0.24, 0.08);
        ctx.fillStyle = '#14334b'; ctx.fill();
        ctx.strokeStyle = '#6db8db'; ctx.lineWidth = 1.8; ctx.stroke();
      } else if (landmass === 'islands') {
        [[cx - 115, cy - 58, 78, 54], [cx + 115, cy - 54, 78, 54],
          [cx - 108, cy + 62, 76, 52], [cx + 108, cy + 58, 76, 52]].forEach(([ix, iy, rx, ry]) => {
          blob(ix, iy, rx, ry, 0.09); ctx.fill(); ctx.stroke();
        });
      } else if (landmass === 'island_chain') {
        // Sandbars connecting islands
        ctx.save(); ctx.strokeStyle = 'rgba(214, 189, 130, 0.45)'; ctx.lineWidth = 10; ctx.setLineDash([6, 4]);
        ctx.beginPath(); ctx.moveTo(cx - 130, cy + 32); ctx.lineTo(cx, cy - 22); ctx.lineTo(cx + 130, cy + 28); ctx.stroke();
        ctx.restore();
        [[cx - 134, cy + 30, 74, 58], [cx, cy - 24, 72, 54], [cx + 134, cy + 26, 74, 58]].forEach(([ix, iy, rx, ry]) => {
          blob(ix, iy, rx, ry, 0.09); ctx.fill(); ctx.stroke();
        });
      } else if (landmass === 'coast') {
        ctx.beginPath();
        ctx.moveTo(24, 20); ctx.lineTo(W * 0.72, 20);
        ctx.bezierCurveTo(W * 0.64, H * 0.35, W * 0.80, H * 0.62, W * 0.66, H - 20);
        ctx.lineTo(24, H - 20); ctx.closePath(); ctx.fill(); ctx.stroke();
      } else if (landmass === 'isthmus') {
        ctx.beginPath();
        ctx.moveTo(24, 20); ctx.lineTo(W - 24, 20); ctx.lineTo(W - 24, H * 0.34);
        ctx.bezierCurveTo(cx + 68, H * 0.40, cx + 68, H * 0.60, W - 24, H * 0.66);
        ctx.lineTo(W - 24, H - 20); ctx.lineTo(24, H - 20); ctx.lineTo(24, H * 0.66);
        ctx.bezierCurveTo(cx - 68, H * 0.60, cx - 68, H * 0.40, 24, H * 0.34);
        ctx.closePath(); ctx.fill(); ctx.stroke();
      } else if (landmass === 'bay') {
        ctx.beginPath();
        ctx.moveTo(24, 20); ctx.lineTo(W - 24, 20); ctx.lineTo(W - 24, H - 20);
        ctx.lineTo(cx + 95, H - 20);
        ctx.bezierCurveTo(cx + 75, cy - 10, cx - 75, cy - 10, cx - 95, H - 20);
        ctx.lineTo(24, H - 20); ctx.closePath(); ctx.fill(); ctx.stroke();
      }
    }
    ctx.restore();

    // 3. Surface Landform Contours & Elevation Signature
    if (!underground) {
      ctx.save();
      ctx.strokeStyle = 'rgba(247, 226, 164, 0.25)';
      ctx.lineWidth = 1.4;
      if (landform === 'hill' || landform === 'plateau') {
        [84, 58, 34].forEach((r, idx) => {
          blob(cx, cy, r * 1.25, r * 0.86, landform === 'plateau' ? 0.03 : 0.06);
          ctx.fillStyle = `rgba(231, 194, 104, ${0.06 + idx * 0.05})`;
          ctx.fill(); ctx.stroke();
        });
      } else if (landform === 'crater') {
        blob(cx, cy, 118, 86, 0.05); ctx.strokeStyle = 'rgba(231,194,104,.5)'; ctx.lineWidth = 5; ctx.stroke();
        blob(cx, cy, 88, 62, 0.05); ctx.fillStyle = 'rgba(10, 12, 10, 0.28)'; ctx.fill();
      } else if (landform === 'basin') {
        blob(cx, cy, 106, 72, 0.07); ctx.fillStyle = 'rgba(18, 52, 74, 0.45)'; ctx.fill();
        ctx.strokeStyle = '#6cb7da'; ctx.lineWidth = 1.5; ctx.stroke();
      } else if (landform === 'ridges' || landform === 'vales') {
        ctx.strokeStyle = 'rgba(231, 194, 104, 0.44)'; ctx.lineWidth = 3;
        [[cx - 110, 42, cx + 18, H - 42], [cx + 95, 42, cx - 22, H - 42]].forEach(([x1, y1, x2, y2]) => {
          ctx.beginPath(); ctx.moveTo(x1, y1); ctx.quadraticCurveTo(cx, cy, x2, y2); ctx.stroke();
        });
      } else if (landform === 'canyon') {
        ctx.fillStyle = 'rgba(12, 10, 8, 0.46)';
        ctx.strokeStyle = 'rgba(224, 164, 72, 0.45)'; ctx.lineWidth = 1.8;
        ctx.beginPath();
        ctx.moveTo(76, 26); ctx.bezierCurveTo(cx - 40, cy, cx + 50, cy - 20, W - 76, H - 26);
        ctx.lineTo(W - 108, H - 26); ctx.bezierCurveTo(cx + 15, cy - 5, cx - 72, cy + 16, 44, 26);
        ctx.closePath(); ctx.fill(); ctx.stroke();
      } else if (landform === 'terraces') {
        [1, 2, 3].forEach((k) => {
          ctx.strokeStyle = `rgba(231,194,104,${0.16 + k * 0.08})`;
          ctx.strokeRect(46 + k * 28, 34 + k * 20, W - 92 - k * 56, H - 68 - k * 40);
        });
      } else if (landform === 'dunes') {
        ctx.strokeStyle = 'rgba(238, 206, 134, 0.35)';
        for (let y = 52; y < H - 40; y += 28) {
          ctx.beginPath();
          for (let x = 44; x < W - 44; x += 12) {
            const wy = y + Math.sin(x * 0.045) * 7;
            x === 44 ? ctx.moveTo(x, wy) : ctx.lineTo(x, wy);
          }
          ctx.stroke();
        }
      } else if (landform === 'drumlins' || landform === 'badlands' || landform === 'highground') {
        for (let k = 0; k < 7; k++) {
          const rx = 70 + rand() * (W - 140), ry = 55 + rand() * (H - 110);
          blob(rx, ry, 28, 13, 0.08, 14);
          ctx.fillStyle = 'rgba(231,194,104,.09)'; ctx.fill(); ctx.stroke();
        }
      }

      // 4. Water Character overlay
      ctx.strokeStyle = '#5eb2dc';
      ctx.fillStyle = 'rgba(42, 118, 164, 0.62)';
      if (water === 'streams' || water === 'rivers' || water === 'lakes') {
        ctx.lineWidth = water === 'streams' ? 2.4 : 6.5;
        ctx.beginPath();
        ctx.moveTo(64, 24);
        ctx.bezierCurveTo(cx - 75, cy - 10, cx + 75, cy + 16, W - 64, H - 24);
        ctx.stroke();
        if (water === 'lakes') {
          blob(cx, cy, 62, 42, 0.1); ctx.fill(); ctx.lineWidth = 1.6; ctx.stroke();
        }
      } else if (water === 'braided') {
        ctx.lineWidth = 2.2;
        [-14, 0, 14].forEach((off) => {
          ctx.beginPath(); ctx.moveTo(56 + off, 24);
          ctx.bezierCurveTo(cx - 50 + off, cy, cx + 50 - off, cy, W - 56 - off, H - 24);
          ctx.stroke();
        });
      } else if (water === 'lake') {
        blob(cx, cy, 94, 62, 0.09); ctx.fill(); ctx.lineWidth = 2; ctx.stroke();
      } else if (water === 'pools' || water === 'marsh') {
        for (let k = 0; k < (water === 'marsh' ? 9 : 5); k++) {
          blob(90 + rand() * (W - 180), 60 + rand() * (H - 120), 22 + rand() * 14, 14 + rand() * 9, 0.12, 14);
          ctx.fillStyle = water === 'marsh' ? 'rgba(66, 118, 102, 0.5)' : 'rgba(52, 128, 174, 0.56)';
          ctx.fill();
        }
      }

      // 5. Impassable Rock crags
      const rockCount = { auto: 3, none: 0, some: 5, lots: 11 }[cfg.rock] ?? 3;
      ctx.fillStyle = 'rgba(20, 17, 15, 0.72)';
      ctx.strokeStyle = 'rgba(182, 162, 124, 0.42)';
      ctx.lineWidth = 1.2;
      for (let k = 0; k < rockCount; k++) {
        const rx = 74 + rand() * (W - 148), ry = 54 + rand() * (H - 108);
        blob(rx, ry, 14 + rand() * 12, 10 + rand() * 9, 0.25, 8);
        ctx.fill(); ctx.stroke();
      }

      // 6. Forest Canopy dots
      const forestDensity = cfg.forest < 0 ? 35 : cfg.forest;
      const treeDots = Math.round((forestDensity / 100) * 65);
      ctx.fillStyle = atmo === 'snow' ? 'rgba(116, 156, 138, 0.52)' : 'rgba(78, 134, 68, 0.58)';
      for (let k = 0; k < treeDots; k++) {
        const tx = 44 + rand() * (W - 88), ty = 38 + rand() * (H - 76);
        if (Math.hypot(tx - cx, ty - cy) < 28 && (water === 'lake' || landmass === 'inland_sea')) continue;
        ctx.beginPath(); ctx.arc(tx, ty, 3.2 + rand() * 2.2, 0, Math.PI * 2); ctx.fill();
      }
      ctx.restore();
    }

    // 7. Player Fortresses, Team Fronts, Uneven Mountain Pocket, Roads & Symmetry!
    const n = Math.max(2, Math.min(8, cfg.players || 4));
    const teamSizes = (cfg.layout === 'team' && cfg.teams && cfg.teams.length > 1) ? cfg.teams : null;
    const uneven = teamSizes && new Set(teamSizes).size > 1;
    const symB = (cfg.symBases ?? 60) / 100;
    const jitter = (1 - symB) * 34;

    const bases = [];
    if (teamSizes) {
      // Group players by team around arcs
      let pIdx = 0;
      const tCount = teamSizes.length;
      teamSizes.forEach((size, tIdx) => {
        const sector = (Math.PI * 2) / tCount;
        const baseAng = -Math.PI + tIdx * sector + (tCount === 2 ? 0 : -Math.PI / 2);
        for (let k = 0; k < size; k++) {
          const frac = size === 1 ? 0 : (k / (size - 1) - 0.5);
          const ang = baseAng + frac * Math.min(1.15, sector * 0.65);
          const radX = W * 0.34, radY = H * 0.33;
          const bx = cx + Math.cos(ang) * radX + (rand() - 0.5) * jitter;
          const by = cy + Math.sin(ang) * radY + (rand() - 0.5) * jitter;
          bases.push({ x: bx, y: by, team: tIdx, player: ++pIdx, smallSide: uneven && size === Math.min(...teamSizes) });
        }
      });
    } else {
      for (let i = 0; i < n; i++) {
        const ang = (i / n) * Math.PI * 2 - Math.PI / 2;
        const bx = cx + Math.cos(ang) * (W * 0.34) + (rand() - 0.5) * jitter;
        const by = cy + Math.sin(ang) * (H * 0.33) + (rand() - 0.5) * jitter;
        bases.push({ x: bx, y: by, team: i, player: i + 1, smallSide: false });
      }
    }

    // Uneven teams fortified mountain pocket arc around smaller side!
    if (uneven) {
      const smalls = bases.filter((b) => b.smallSide);
      if (smalls.length) {
        const sx = smalls.reduce((a, b) => a + b.x, 0) / smalls.length;
        const sy = smalls.reduce((a, b) => a + b.y, 0) / smalls.length;
        ctx.save();
        ctx.beginPath();
        ctx.arc(sx, sy, smalls.length > 1 ? 74 : 44, 0, Math.PI * 2);
        ctx.fillStyle = 'rgba(231, 194, 104, 0.08)';
        ctx.fill();
        ctx.setLineDash([6, 4]);
        ctx.strokeStyle = '#f0c75a';
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.restore();
      }
    }

    // Roads / attack lines between bases
    if (cfg.roads !== 'none') {
      ctx.save();
      ctx.strokeStyle = cfg.roads === 'trails' ? 'rgba(222, 194, 134, 0.32)' : 'rgba(235, 206, 140, 0.48)';
      ctx.lineWidth = cfg.roads === 'trails' ? 1.2 : 2;
      if (cfg.roads === 'trails') ctx.setLineDash([4, 4]);
      bases.forEach((b) => {
        ctx.beginPath(); ctx.moveTo(b.x, b.y);
        ctx.quadraticCurveTo((b.x + cx) / 2, (b.y + cy) / 2, cx, cy);
        ctx.stroke();
      });
      ctx.restore();
    }

    // Subtle Symmetry Mirror Axis guide when Mirror Match (Terrain 85+)
    if ((cfg.symTerrain ?? 60) >= 85) {
      ctx.save();
      ctx.strokeStyle = 'rgba(248, 228, 168, 0.28)';
      ctx.setLineDash([4, 6]);
      ctx.lineWidth = 1.2;
      ctx.beginPath(); ctx.moveTo(cx, 18); ctx.lineTo(cx, H - 18); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(22, cy); ctx.lineTo(W - 22, cy); ctx.stroke();
      ctx.restore();
    }

    // Creep lair triangles & capturable site rings
    const nLairs = Math.min(10, Math.max(2, Math.round((cfg.maxLairs ?? 16) / 3)));
    for (let k = 0; k < nLairs; k++) {
      const a = (k / nLairs) * Math.PI * 2 + 0.35;
      const rr = 0.16 + ((cfg.symLairs ?? 60) >= 85 ? 0.08 : rand() * 0.14);
      const lx = cx + Math.cos(a) * W * rr, ly = cy + Math.sin(a) * H * rr;
      ctx.fillStyle = '#d9453c';
      ctx.beginPath(); ctx.moveTo(lx, ly - 5); ctx.lineTo(lx + 4.5, ly + 4); ctx.lineTo(lx - 4.5, ly + 4); ctx.closePath(); ctx.fill();
    }
    [0, 1, 2, 3].forEach((k) => {
      const a = (k / 4) * Math.PI * 2 + Math.PI / 4;
      const sx = cx + Math.cos(a) * W * 0.19, sy = cy + Math.sin(a) * H * 0.19;
      ctx.fillStyle = '#fff5dc'; ctx.strokeStyle = '#1b1409'; ctx.lineWidth = 1.3;
      ctx.beginPath(); ctx.arc(sx, sy, 3.6, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
    });

    // Draw Fortress beacons (colored by Team!)
    bases.forEach((b) => {
      const col = TEAM_COLORS[b.team % TEAM_COLORS.length];
      ctx.save();
      ctx.shadowColor = 'rgba(0,0,0,.7)'; ctx.shadowBlur = 8;
      ctx.beginPath(); ctx.arc(b.x, b.y, 11, 0, Math.PI * 2);
      ctx.fillStyle = col; ctx.fill();
      ctx.lineWidth = 2; ctx.strokeStyle = '#fff6dc'; ctx.stroke();
      ctx.shadowBlur = 0;
      ctx.fillStyle = '#161008'; ctx.font = '700 10px Segoe UI, sans-serif';
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(String(b.player), b.x, b.y + 0.5);
      ctx.restore();
    });

    // 8. Atmosphere particles (Rain, Snow, Shadow of Mordor red glow)
    ctx.save();
    if (atmo === 'rain' && !underground) {
      ctx.strokeStyle = 'rgba(155, 206, 238, 0.34)'; ctx.lineWidth = 1;
      for (let i = 0; i < 36; i++) {
        const x = rand() * W, y = rand() * H;
        ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x - 5, y + 12); ctx.stroke();
      }
    } else if (atmo === 'snow' && !underground) {
      ctx.fillStyle = 'rgba(235, 245, 255, 0.55)';
      for (let i = 0; i < 42; i++) {
        ctx.beginPath(); ctx.arc(rand() * W, rand() * H, 1.3 + rand() * 1.4, 0, Math.PI * 2); ctx.fill();
      }
    } else if (atmo === 'shadow' && !underground) {
      const ember = ctx.createRadialGradient(W * 0.82, H * 0.2, 6, W * 0.82, H * 0.2, 130);
      ember.addColorStop(0, 'rgba(242, 108, 42, 0.32)');
      ember.addColorStop(1, 'transparent');
      ctx.fillStyle = ember; ctx.fillRect(0, 0, W, H);
    }
    ctx.restore();
  }

  global.ForgeBlueprint = { drawBlueprint, TEAM_COLORS };
}(window));
