// Bespoke antique-gold cartography SVG glyphs for Map Forge Studio.
// Pure inline SVG primitives: zero external assets, zero binary files, zero data blobs.
(function (global) {
  const svg = (body, vb = '0 0 28 20') =>
    `<svg class="topo-ico" viewBox="${vb}" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;

  const LANDFORM = {
    auto: svg('<path d="M14 3l2.2 4.8L21 10l-4.8 2.2L14 17l-2.2-4.8L7 10l4.8-2.2z"/><circle cx="22.5" cy="4.5" r="1.2" fill="currentColor" stroke="none"/>'),
    open: svg('<path d="M2 14c4-2.5 8-2.5 12 0s8 2.5 12 0"/><path d="M2 17c5-1.5 10-1.5 15 0s6 .8 9-.5" opacity=".55"/>'),
    hill: svg('<path d="M2 16c5 0 7-10 12-10s7 10 12 10"/><path d="M8 14c2-2.2 4-3.5 6-3.5s4 1.3 6 3.5" opacity=".55"/>'),
    plateau: svg('<path d="M2 16h4l3-9h10l3 9h4"/><path d="M9 10.5h10" opacity=".5"/>'),
    crater: svg('<path d="M2 16l4-10 5 6h6l5-6 4 10"/><path d="M9 15.5c2-1 8-1 10 0" opacity=".55"/>'),
    basin: svg('<path d="M2 6l6 9h12l6-9"/><path d="M9 12.5c2 1 3-.8 5 0s3 1 5 0" stroke="#78b7d6"/>'),
    ridges: svg('<path d="M2 16l5-9 4 5 3-7 5 7 3-4 4 8"/><path d="M11 16l3-3 3 3" opacity=".5"/>'),
    vales: svg('<path d="M2 7c3 0 5 8 7 8s4-8 5-8 3 8 5 8 4-8 7-8"/>'),
    highground: svg('<path d="M2 8h6l3 7h6l3-7h6"/><path d="M11 15h6" opacity=".55"/>'),
    canyon: svg('<path d="M2 6h8l2.5 10h3L18 6h8"/><path d="M10.5 11h7" opacity=".45" stroke-dasharray="2 2"/>'),
    terraces: svg('<path d="M2 16h5v-3.5h5V9h5V5.5h9"/><path d="M7 16h19" opacity=".35"/>'),
    badlands: svg('<path d="M2 16l3-6 2 3 2-9 2 9 3-4 2 4 3-8 2 6 2-3 3 8"/>'),
    drumlins: svg('<path d="M2 15c2-4 5-4 7 0m1 0c2-4.5 5-4.5 7 0m1 0c2-3.8 5-3.8 7 0"/><path d="M6 10c2-3 4.5-3 6.5 0m3 0c2-3 4.5-3 6.5 0" opacity=".55"/>'),
    dunes: svg('<path d="M2 14c3-5 6-5 9-1s6 1 9-4c2-2 4-1 6 2"/><path d="M2 17c4-3 8-2 12 0s8-1 12-4" opacity=".55"/>'),
  };

  const LANDMASS = {
    auto: svg('<path d="M14 3l2.2 4.8L21 10l-4.8 2.2L14 17l-2.2-4.8L7 10l4.8-2.2z"/>'),
    continent: svg('<rect x="3" y="3" width="22" height="14" rx="2" fill="currentColor" fill-opacity=".18"/><path d="M7 12l4-4 3 3 4-5 3 6"/>'),
    island_realm: svg('<rect x="2" y="2" width="24" height="16" rx="2" opacity=".35"/><path d="M8 9c2-4 9-5 12-1 2 3 1 7-3 8-5 1-10-1-10-4 0-1.5.4-2.3 1-3z" fill="currentColor" fill-opacity=".22"/>'),
    inland_sea: svg('<rect x="3" y="3" width="22" height="14" rx="2" fill="currentColor" fill-opacity=".16"/><ellipse cx="14" cy="10" rx="6.5" ry="4" fill="#0d1b26" stroke="#78b7d6"/><circle cx="14" cy="10" r="1.4" fill="currentColor" stroke="none"/>'),
    islands: svg('<rect x="2" y="2" width="24" height="16" rx="2" opacity=".35"/><circle cx="9" cy="7.5" r="3" fill="currentColor" fill-opacity=".22"/><circle cx="19" cy="12.5" r="3" fill="currentColor" fill-opacity=".22"/><circle cx="19.5" cy="6.5" r="1.8" fill="currentColor" fill-opacity=".22"/><circle cx="8.5" cy="13.5" r="1.8" fill="currentColor" fill-opacity=".22"/>'),
    island_chain: svg('<circle cx="7.5" cy="12.5" r="3" fill="currentColor" fill-opacity=".22"/><circle cx="14" cy="8.5" r="2.7" fill="currentColor" fill-opacity=".22"/><circle cx="20.5" cy="11.5" r="3" fill="currentColor" fill-opacity=".22"/><path d="M10 11l1.8-1.2M16.5 9.6l1.6.9" stroke-dasharray="1.5 1.5"/>'),
    coast: svg('<path d="M3 16V4h15c-2 3-4 4-2 7s-1 5-4 5H3z" fill="currentColor" fill-opacity=".22"/><path d="M19 6c2 1 3 1 5 0M18 11c2 1 4 1 6 0M17 15c2 1 4 1 7 0" stroke="#78b7d6"/>'),
    isthmus: svg('<path d="M3 4h22v3c-6 .5-8 2-8 3s2 2.5 8 3v3H3v-3c6-.5 8-2 8-3s-2-2.5-8-3V4z" fill="currentColor" fill-opacity=".22"/>'),
    bay: svg('<path d="M3 3h22v14h-7c0-6-1-9-4-9s-4 3-4 9H3V3z" fill="currentColor" fill-opacity=".22"/><path d="M12 14c1 .8 3 .8 4 0" stroke="#78b7d6"/>'),
  };

  const WATER = {
    auto: svg('<path d="M14 3l2.2 4.8L21 10l-4.8 2.2L14 17l-2.2-4.8L7 10l4.8-2.2z"/>'),
    none: svg('<path d="M5 14l18-8" opacity=".45"/><path d="M4 15c5-2 15-2 20 0"/><path d="M9 11l2-3 2 3m4-2l2-3 2 3" opacity=".7"/>'),
    streams: svg('<path d="M3 14c4-3 7 2 11-2s7-2 11-5" stroke="#78b7d6"/><path d="M6 17c4-2 6 1 10-2" stroke="#78b7d6" opacity=".6"/>'),
    rivers: svg('<path d="M3 15c5-4 6 2 11-3s6-2 11-6" stroke="#5aa5cc" stroke-width="2.4"/><path d="M11 8l5 6" stroke="currentColor" stroke-dasharray="2 2"/>'),
    braided: svg('<path d="M2 12c5-4 8-4 12 0s7 4 12 0" stroke="#78b7d6"/><path d="M2 10c5 4 8 4 12 0s7-4 12 0" stroke="#78b7d6" opacity=".75"/>'),
    lakes: svg('<path d="M2 14c4-2 6-1 8-3" stroke="#78b7d6"/><ellipse cx="14.5" cy="10" rx="5.5" ry="3.8" fill="#5aa5cc" fill-opacity=".28" stroke="#78b7d6"/><path d="M20 9c2-.8 4-1.5 6-3" stroke="#78b7d6"/>'),
    lake: svg('<path d="M7 9c2-4 12-5 15-1 2 3 0 8-5 9-6 1-12-2-11-5 .2-1.2.5-2.1 1-3z" fill="#5aa5cc" fill-opacity=".34" stroke="#78b7d6"/>'),
    pools: svg('<circle cx="8" cy="8" r="2.6" fill="#5aa5cc" fill-opacity=".3" stroke="#78b7d6"/><circle cx="18" cy="7.5" r="2.2" fill="#5aa5cc" fill-opacity=".3" stroke="#78b7d6"/><ellipse cx="14" cy="14" rx="3.4" ry="2.2" fill="#5aa5cc" fill-opacity=".3" stroke="#78b7d6"/>'),
    marsh: svg('<path d="M3 14h22" stroke="#78b7d6" stroke-dasharray="4 3"/><path d="M6 17h16" stroke="#78b7d6" opacity=".6" stroke-dasharray="3 3"/><path d="M8 14V7m2 7V9m8 5V6m2 8V9" stroke="#8ab86d"/>'),
  };

  const ATMOSPHERE = {
    auto: svg('<path d="M14 3l2.2 4.8L21 10l-4.8 2.2L14 17l-2.2-4.8L7 10l4.8-2.2z"/>'),
    clear: svg('<circle cx="14" cy="10" r="3.6" fill="currentColor" fill-opacity=".22"/><path d="M14 3v2M14 15v2M7 10h2M19 10h2M9 5l1.4 1.4M17.6 13.6L19 15M19 5l-1.4 1.4M10.4 13.6L9 15"/>'),
    haze: svg('<path d="M4 8h20M6 12h16M3 16h18" opacity=".8"/><circle cx="18" cy="5.5" r="2" opacity=".5"/>'),
    rain: svg('<path d="M7 10.5a3.5 3.5 0 0 1 .5-6.9A4.8 4.8 0 0 1 17 4.4a3.2 3.2 0 0 1 .8 6.1H7z"/><path d="M9 13.5l-1 3M14 13.5l-1 3M19 13.5l-1 3" stroke="#78b7d6"/>'),
    snow: svg('<path d="M14 4v12M8.8 7l10.4 6M19.2 7L8.8 13" stroke="#c8e2f0"/><circle cx="14" cy="10" r="1.5" fill="#c8e2f0" stroke="none"/>'),
    dusk: svg('<path d="M16.5 4.2a6.2 6.2 0 1 0 3.8 10.2 5 5 0 1 1-3.8-10.2z" fill="currentColor" fill-opacity=".22"/><circle cx="21" cy="6" r="1" fill="currentColor" stroke="none"/>'),
    shadow: svg('<path d="M4 10c3-4 7-6 10-6s7 2 10 6c-3 4-7 6-10 6s-7-2-10-6z" stroke="#e26e3a"/><ellipse cx="14" cy="10" rx="1.6" ry="4" fill="#f29d38" stroke="#e26e3a"/>'),
  };

  function iconFor(group, value) {
    const map = { landform: LANDFORM, landmass: LANDMASS, water: WATER, atmosphere: ATMOSPHERE }[group];
    return (map && map[value]) || '';
  }

  // Live 4-axis Symmetry Diamond Radar SVG (Terrain top, Bases right, Lairs bottom, Sites left)
  function symmetryRadar(t, b, l, s) {
    const cx = 82, cy = 57, R = 36;
    const pt = (ang, val) => {
      const r = 5 + (Math.max(0, Math.min(100, val)) / 100) * (R - 5);
      return [cx + Math.cos(ang) * r, cy + Math.sin(ang) * r];
    };
    const pT = pt(-Math.PI / 2, t);
    const pB = pt(0, b);
    const pL = pt(Math.PI / 2, l);
    const pS = pt(Math.PI, s);
    const poly = [pT, pB, pL, pS].map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
    const rings = [0.35, 0.68, 1].map((k) => {
      const rr = R * k;
      return `<polygon points="${cx},${cy - rr} ${cx + rr},${cy} ${cx},${cy + rr} ${cx - rr},${cy}" fill="none" stroke="rgba(201,155,60,${k === 1 ? '.38' : '.16'})" stroke-width="1"/>`;
    }).join('');
    return `<svg class="sym-radar" viewBox="0 0 164 114" aria-hidden="true">
      ${rings}
      <line x1="${cx}" y1="${cy - R}" x2="${cx}" y2="${cy + R}" stroke="rgba(201,155,60,.2)" stroke-width="1"/>
      <line x1="${cx - R}" y1="${cy}" x2="${cx + R}" y2="${cy}" stroke="rgba(201,155,60,.2)" stroke-width="1"/>
      <polygon points="${poly}" fill="rgba(231,194,104,.24)" stroke="#e7c268" stroke-width="1.8" stroke-linejoin="round"/>
      ${[pT, pB, pL, pS].map((p) => `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="2.8" fill="#f7e2a4" stroke="#241809" stroke-width="1"/>`).join('')}
      <text x="${cx}" y="13" text-anchor="middle" fill="#cabda1" font-size="8.5" font-weight="600">TERRAIN</text>
      <text x="${cx + R + 6}" y="${cy + 3}" text-anchor="start" fill="#cabda1" font-size="8.5" font-weight="600">BASES</text>
      <text x="${cx}" y="107" text-anchor="middle" fill="#cabda1" font-size="8.5" font-weight="600">LAIRS</text>
      <text x="${cx - R - 6}" y="${cy + 3}" text-anchor="end" fill="#cabda1" font-size="8.5" font-weight="600">SITES</text>
    </svg>`;
  }

  global.ForgeIcons = { iconFor, symmetryRadar };
}(window));
