// The 3D view & Interactive 3D Map Builder of a forged/edited map (the "3D" tab & 3D Builder mode):
// the map's ground with the game's own terrain textures, optional tactical overlays & 3D grid,
// its water, light and fog, roads, all 7 bridge styles, buildings, trees, rocks, and full
// interactive 3D Builder tools (ground raycasting, 60fps local brush deformation preview,
// terrain-conformed rings/corridors/polylines/pockets, authentic .W3D ghost placement,
// hot in-place reload preserving camera, and exact camera export for OpenBFME game-engine snapshots).
//
// Coordinates: the game's world is X east, Y north, Z up (10 units per
// cell, origin at the playable area's south-west corner). three.js is Y up,
// so the world (x, y, z) is drawn at (x, z, -y): north is -Z.

import * as THREE from './vendor/three/three.module.js';
import { buildModelGroup, disposeGroup, fetchModel } from './asset_preview3d.js';

// The game lights in gamma space with no colour management: keep colours
// as they are, as the game does.
THREE.ColorManagement.enabled = false;

const TEX = 256;                       // the game's terrain textures are 256 x 256

const TERRAIN_VERT = `
  out vec3 vWorld;      // game world x, y and height
  out vec3 vNormal;
  out float vDist;
  void main() {
    vec4 wp = modelMatrix * vec4(position, 1.0);
    vWorld = vec3(wp.x, -wp.z, wp.y);
    vNormal = normalize(mat3(modelMatrix) * normal);
    vec4 mv = viewMatrix * wp;
    vDist = length(mv.xyz);
    gl_Position = projectionMatrix * mv;
  }`;

// Each pixel blends the textures of the four cells around it by distance
// (bilinear weights), as the game's blend tiles soften a texture's edge
// over about a cell. Steep faces also take a side-on sample so cliffs don't
// show long stretched streaks. Optionally drapes tactical overlays (Clash Heatmap,
// Buildable, Walkable, Elevation, Water) and a subtle 3D Builder grid/contour guide.
const TERRAIN_FRAG = `
  precision highp float;
  precision highp sampler2DArray;
  uniform sampler2D classes;           // the texture index of each cell (R channel, nearest)
  uniform sampler2DArray textures;
  uniform sampler2D overlayTex;        // optional 2D tactical overlay draped on playable map
  uniform float overlayAmt;            // 0.0 off .. 0.65 draped
  uniform float gridAmt;               // 0.0 off .. 1.0 3D Builder tactical grid + contours
  uniform vec2 grid;                   // cells (columns, rows) of the whole grid
  uniform float border;                // cells of border around the playable area
  uniform vec2 playable;               // world size of the playable area
  uniform float repeatLen;             // world units per texture repeat
  uniform vec3 sunDir;                 // towards the sun, three.js space
  uniform vec3 ambient, diffuse;
  uniform vec3 fogColor;
  uniform float fogNear, fogFar;
  in vec3 vWorld;
  in vec3 vNormal;
  in float vDist;
  layout(location = 0) out vec4 fragColor;
  float layerAt(vec2 cell) {
    vec2 c = clamp(cell, vec2(0.0), grid - 1.0);
    return floor(texelFetch(classes, ivec2(c), 0).r * 255.0 + 0.5);
  }
  vec3 tex(float layer, vec2 uv) { return texture(textures, vec3(uv, layer)).rgb; }
  void main() {
    vec2 p0 = vWorld.xy;
    vec2 wander = vec2(sin(p0.y * 0.031 + sin(p0.x * 0.013) * 2.0) + sin(p0.x * 0.083 + p0.y * 0.05) * 0.5,
                       cos(p0.x * 0.029 + sin(p0.y * 0.017) * 2.0) + cos(p0.y * 0.077 - p0.x * 0.045) * 0.5) * 0.42;
    vec2 g = p0 / 10.0 + border - 0.5 + wander;
    vec2 c0 = floor(g);
    vec2 f = g - c0;
    vec2 uv = vWorld.xy / repeatLen;
    vec3 n = normalize(vNormal);
    float steep = smoothstep(0.55, 0.85, 1.0 - n.y);
    vec2 side = vec2(vWorld.x + vWorld.y, vWorld.z) / repeatLen;
    vec3 t00 = tex(layerAt(c0), uv), t10 = tex(layerAt(c0 + vec2(1, 0)), uv);
    vec3 t01 = tex(layerAt(c0 + vec2(0, 1)), uv), t11 = tex(layerAt(c0 + vec2(1, 1)), uv);
    vec3 base = mix(mix(t00, t10, f.x), mix(t01, t11, f.x), f.y);
    if (steep > 0.0) {
      vec3 s = mix(mix(tex(layerAt(c0), side), tex(layerAt(c0 + vec2(1, 0)), side), f.x),
                   mix(tex(layerAt(c0 + vec2(0, 1)), side), tex(layerAt(c0 + vec2(1, 1)), side), f.x), f.y);
      base = mix(base, s, steep);
    }
    float lit = max(dot(n, sunDir), 0.0);
    vec3 rgb = base * (ambient + diffuse * lit) * 1.25;
    vec2 p = vWorld.xy;
    float out_ = max(max(-p.x, p.x - playable.x), max(-p.y, p.y - playable.y));
    // Optional tactical overlay draped over playable area
    if (overlayAmt > 0.001 && out_ <= 0.0) {
      vec2 ouv = vec2(p.x / max(1.0, playable.x), p.y / max(1.0, playable.y));
      vec4 ov = texture(overlayTex, ouv);
      rgb = mix(rgb, ov.rgb * (0.65 + 0.45 * lit), overlayAmt * ov.a);
    }
    // Optional 3D Builder tactical grid, elevation contours & playable border line
    if (gridAmt > 0.001) {
      vec2 minor = abs(fract(p / 100.0 + 0.5) - 0.5) * 100.0;
      vec2 major = abs(fract(p / 500.0 + 0.5) - 0.5) * 500.0;
      float gMin = 1.0 - smoothstep(1.2, 3.0, min(minor.x, minor.y));
      float gMaj = 1.0 - smoothstep(2.0, 5.2, min(major.x, major.y));
      float contour = 1.0 - smoothstep(0.6, 1.8, abs(fract(vWorld.z / 24.0 + 0.5) - 0.5) * 24.0);
      float edgeLine = 1.0 - smoothstep(2.5, 9.0, abs(out_));
      rgb = mix(rgb, vec3(0.92, 0.78, 0.46), gridAmt * (gMin * 0.14 + gMaj * 0.34));
      rgb = mix(rgb, vec3(0.75, 0.88, 0.96), gridAmt * contour * 0.16);
      rgb = mix(rgb, vec3(0.98, 0.76, 0.30), gridAmt * edgeLine * 0.72);
    }
    rgb *= mix(1.0, 0.45, smoothstep(0.0, 60.0, out_));
    float fog = smoothstep(fogNear, fogFar, vDist);
    fragColor = vec4(mix(rgb, fogColor, fog), 1.0);
  }`;

const WATER_VERT = `
  in float depth;
  out float vDepth;
  out vec3 vWorld;
  out float vDist;
  void main() {
    vDepth = depth;
    vec4 wp = modelMatrix * vec4(position, 1.0);
    vWorld = wp.xyz;
    vec4 mv = viewMatrix * wp;
    vDist = length(mv.xyz);
    gl_Position = projectionMatrix * mv;
  }`;

const WATER_FRAG = `
  precision highp float;
  uniform float time;
  uniform vec3 sunDir, diffuse, ambient;
  uniform vec3 fogColor;
  uniform float fogNear, fogFar;
  in float vDepth;
  in vec3 vWorld;
  in float vDist;
  layout(location = 0) out vec4 fragColor;
  void main() {
    if (vDepth <= 0.0) discard;
    float d = clamp(vDepth / 28.0, 0.0, 1.0);
    vec3 shallow = vec3(0.24, 0.42, 0.44), deep = vec3(0.05, 0.13, 0.2);
    vec3 rgb = mix(shallow, deep, d) * (ambient * 1.4 + diffuse * 0.9);
    vec2 w = vWorld.xz * 0.02;
    vec3 n = normalize(vec3(sin(w.x * 3.1 + time * 0.9) * 0.08 + sin(w.y * 2.3 - time * 0.7) * 0.06, 1.0,
                            cos(w.y * 2.9 + time * 0.8) * 0.08 + cos(w.x * 1.7 - time * 0.6) * 0.06));
    vec3 view = normalize(cameraPosition - vWorld);
    vec3 h = normalize(sunDir + view);
    rgb += diffuse * pow(max(dot(n, h), 0.0), 90.0) * 0.8;
    float alpha = mix(0.45, 0.88, d) * smoothstep(0.0, 2.5, vDepth);
    float fog = smoothstep(fogNear, fogFar, vDist);
    fragColor = vec4(mix(rgb, fogColor, fog), alpha);
  }`;

function toThree([x, y, z]) { return new THREE.Vector3(x, z, -y); }

// Bilinear height on the downsampled mesh heights at world x, y.
function heightSampler(scene, heights) {
  const { step, columns, rows } = scene.mesh;
  const cellsPer = step;
  return (x, y) => {
    const gx = Math.min(Math.max((x / 10 + scene.border) / cellsPer, 0), columns - 1.001);
    const gy = Math.min(Math.max((y / 10 + scene.border) / cellsPer, 0), rows - 1.001);
    const ix = Math.floor(gx), iy = Math.floor(gy), fx = gx - ix, fy = gy - iy;
    const h = (r, c) => heights[r * columns + c];
    return (1 - fy) * ((1 - fx) * h(iy, ix) + fx * h(iy, ix + 1)) + fy * ((1 - fx) * h(iy + 1, ix) + fx * h(iy + 1, ix + 1));
  };
}

async function loadTextures(names, url) {
  const data = new Uint8Array(TEX * TEX * 4 * Math.max(names.length, 1));
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = TEX;
  const ctx = canvas.getContext('2d', { willReadFrequently: true });
  await Promise.all(names.map(async (name, i) => {
    try {
      const img = new Image();
      img.src = url(name);
      await img.decode();
      return { i, img };
    } catch (e) { return { i, img: null }; }
  })).then((loaded) => loaded.forEach(({ i, img }) => {
    if (img) {
      ctx.drawImage(img, 0, 0, TEX, TEX);
      data.set(ctx.getImageData(0, 0, TEX, TEX).data, i * TEX * TEX * 4);
    } else {
      data.fill(120, i * TEX * TEX * 4, (i + 1) * TEX * TEX * 4);
    }
  }));
  const tex = new THREE.DataArrayTexture(data, TEX, TEX, Math.max(names.length, 1));
  tex.format = THREE.RGBAFormat;
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.minFilter = THREE.LinearMipmapLinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.generateMipmaps = true;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

function groundGeometry(scene, heights) {
  const { step, columns, rows } = scene.mesh;
  const pos = new Float32Array(columns * rows * 3);
  for (let r = 0, k = 0; r < rows; r++) {
    for (let c = 0; c < columns; c++, k += 3) {
      const x = (c * step - scene.border) * 10, y = (r * step - scene.border) * 10;
      pos[k] = x; pos[k + 1] = heights[r * columns + c]; pos[k + 2] = -y;
    }
  }
  const index = new Uint32Array((columns - 1) * (rows - 1) * 6);
  for (let r = 0, k = 0; r < rows - 1; r++) {
    for (let c = 0; c < columns - 1; c++, k += 6) {
      const a = r * columns + c, b = a + 1, d = a + columns, e = d + 1;
      index[k] = a; index[k + 1] = b; index[k + 2] = d;
      index[k + 3] = b; index[k + 4] = e; index[k + 5] = d;
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setIndex(new THREE.BufferAttribute(index, 1));
  geo.computeVertexNormals();
  return geo;
}

function waterGeometry(scene, heights, level) {
  const { step, columns, rows } = scene.mesh;
  const pos = new Float32Array(columns * rows * 3);
  const depth = new Float32Array(columns * rows);
  for (let r = 0, k = 0, j = 0; r < rows; r++) {
    for (let c = 0; c < columns; c++, k += 3, j++) {
      pos[k] = (c * step - scene.border) * 10; pos[k + 1] = level; pos[k + 2] = -(r * step - scene.border) * 10;
      depth[j] = level - heights[j];
    }
  }
  const index = [];
  for (let r = 0; r < rows - 1; r++) {
    for (let c = 0; c < columns - 1; c++) {
      const a = r * columns + c, b = a + 1, d = a + columns, e = d + 1;
      if (depth[a] > -3 || depth[b] > -3 || depth[d] > -3 || depth[e] > -3) index.push(a, b, d, b, e, d);
    }
  }
  if (!index.length) return null;
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('depth', new THREE.BufferAttribute(depth, 1));
  geo.setIndex(index);
  return geo;
}

// A water area of its own (a falls' tarn, the editor's lake or pond): the cells inside its outline at its level.
function poolGeometry(scene, heights, level, points) {
  const { step, columns, rows } = scene.mesh;
  const toC = (x) => x / 10 / step + scene.border / step;          // world x/y -> mesh column/row
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const [x, y] of points) { x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
  const c0 = Math.max(0, Math.floor(toC(x0)) - 1), c1 = Math.min(columns - 1, Math.ceil(toC(x1)) + 1);
  const r0 = Math.max(0, Math.floor(toC(y0)) - 1), r1 = Math.min(rows - 1, Math.ceil(toC(y1)) + 1);
  if (c1 <= c0 || r1 <= r0) return null;
  const inside = (x, y) => {
    let on = false;
    for (let i = 0, j = points.length - 1; i < points.length; j = i++) {
      const [xi, yi] = points[i], [xj, yj] = points[j];
      if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) on = !on;
    }
    return on;
  };
  const cols = c1 - c0 + 1;
  const pos = new Float32Array(cols * (r1 - r0 + 1) * 3);
  const depth = new Float32Array(cols * (r1 - r0 + 1));
  for (let r = r0, k = 0, j = 0; r <= r1; r++) {
    for (let c = c0; c <= c1; c++, k += 3, j++) {
      pos[k] = (c * step - scene.border) * 10; pos[k + 1] = level; pos[k + 2] = -(r * step - scene.border) * 10;
      depth[j] = level - heights[r * columns + c];
    }
  }
  const index = [];
  for (let r = r0; r < r1; r++) {
    for (let c = c0; c < c1; c++) {
      const wx = ((c + 0.5) * step - scene.border) * 10, wy = ((r + 0.5) * step - scene.border) * 10;
      if (!inside(wx, wy)) continue;
      const a = (r - r0) * cols + (c - c0), b = a + 1, d = a + cols, e = d + 1;
      if (depth[a] > -3 || depth[b] > -3 || depth[d] > -3 || depth[e] > -3) index.push(a, b, d, b, e, d);
    }
  }
  if (!index.length) return null;
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  geo.setAttribute('depth', new THREE.BufferAttribute(depth, 1));
  geo.setIndex(index);
  return geo;
}

function instanced(geometry, material, items, heightAt, lift = 0) {
  if (!items.length) return null;
  const mesh = new THREE.InstancedMesh(geometry, material, items.length);
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(), p = new THREE.Vector3();
  const up = new THREE.Vector3(0, 1, 0), col = new THREE.Color();
  items.forEach(([x, y, sxz, sy, angle, color, sinkFrac = 0], i) => {
    p.set(x, heightAt(x, y) + lift + sy * sinkFrac, -y);
    q.setFromAxisAngle(up, angle || 0);
    s.set(sxz, sy, sxz);
    mesh.setMatrixAt(i, m.compose(p, q, s));
    if (color !== undefined) mesh.setColorAt(i, col.set(color));
  });
  mesh.instanceMatrix.needsUpdate = true;
  if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
  return mesh;
}

function jitter(x, y, k = 0) {
  const v = Math.sin(x * 12.9898 + y * 78.233 + k * 37.719) * 43758.5453;
  return v - Math.floor(v);
}

function shade(hex, f) {
  const c = new THREE.Color(hex);
  return c.multiplyScalar(f).getHex();
}

function buildObjects(root, scene, heightAt, lambert) {
  const meshes = [];
  const add = (mesh) => { if (mesh) { root.add(mesh); meshes.push(mesh); } };
  const based = (geo) => { geo.computeBoundingBox(); geo.translate(0, -geo.boundingBox.min.y, 0); return geo; };
  const cone = based(new THREE.ConeGeometry(1, 1, 7));
  const ball = based(new THREE.IcosahedronGeometry(1, 1));
  const trunk = based(new THREE.CylinderGeometry(0.5, 0.7, 1, 5));
  const lump = based(new THREE.IcosahedronGeometry(1, 0));
  const rock = based(new THREE.DodecahedronGeometry(1, 0));
  const box = based(new THREE.BoxGeometry(1, 1, 1));
  const roof = based(new THREE.ConeGeometry(0.75, 1, 4).rotateY(Math.PI / 4));
  const tent = based(new THREE.ConeGeometry(1, 1, 5));

  // Trees
  const crowns = { 0: [], 1: [], 3: [] }, trunks = [];
  for (const [x, y, r, shape] of (scene.trees || [])) {
    const j = jitter(x, y), size = Math.max(r, 20) * (0.6 + 0.2 * j);
    const green = [0x2f5a2a, 0x3b6b30, 0x2b4f2c, 0x456f34][Math.floor(j * 4)];
    if (shape === 0) {
      crowns[0].push([x, y, size * 0.55, size * 2.4, j * 6.28, shade(0x284b2a, 0.85 + 0.3 * j), 0.12]);
      trunks.push([x, y, size * 0.09, size * 0.5, 0, 0x4a3a2a]);
    } else if (shape === 1) {
      crowns[1].push([x, y, size * 0.75, size * 1.25, j * 6.28, shade(green, 0.9 + 0.25 * j), 0.55]);
      trunks.push([x, y, size * 0.1, size * 1.0, 0, 0x4d3b28]);
    } else if (shape === 3) {
      crowns[3].push([x, y, size * 0.5, size * 0.8, j * 6.28, shade(0x6f8a3c, 0.9 + 0.2 * j), 2.6]);
      trunks.push([x, y, size * 0.08, size * 2.4, 0, 0x8a7a62]);
    } else {
      trunks.push([x, y, size * 0.1, size * 1.6, 0, 0x3d342b]);
    }
  }
  add(instanced(cone, lambert(), crowns[0], heightAt));
  add(instanced(ball, lambert(), crowns[1], heightAt));
  add(instanced(ball, lambert(), crowns[3], heightAt));
  add(instanced(trunk, lambert(), trunks, heightAt));
  add(instanced(lump, lambert(), (scene.shrubs || []).map(([x, y, r]) => {
    const j = jitter(x, y, 1);
    return [x, y, r * 0.9, r * 0.7, j * 6.28, shade(0x4a6a32, 0.75 + 0.4 * j)];
  }), heightAt, -2));
  add(instanced(rock, lambert(), (scene.rocks || []).map(([x, y, r, a]) => {
    const j = jitter(x, y, 2);
    return [x, y, r * 0.8, r * (0.45 + 0.3 * j), a + j, shade(0x8a8680, 0.75 + 0.35 * j)];
  }), heightAt, -3));

  // Buildings
  const walls = [], roofs = [], tents = [], stone = [];
  for (const [x, y, a, r, k] of (scene.buildings || [])) {
    const s = Math.min(r, 90);
    if (k === 0) {
      walls.push([x, y, s * 1.1, s * 0.7, a, 0xb9a988]);
      roofs.push([x, y, s * 1.15, s * 0.6, a, 0x7a4a2c, 1.15]);
    } else if (k === 1) {
      tents.push([x, y, s * 0.8, s * 0.9, a, 0x9a8466]);
    } else {
      stone.push([x, y, s * (k === 2 ? 1.2 : 0.6), s * (k === 2 ? 0.45 : 1.4), a, k === 2 ? 0x9b958a : 0xb8b2a4]);
    }
  }
  add(instanced(box, lambert(), walls, heightAt, -2));
  add(instanced(roof, lambert(), roofs.map((r) => { const v = [...r]; v[6] = 0; return v; }), heightAt, 0));
  if (roofs.length) {
    const mesh = meshes[meshes.length - 1];
    const m = new THREE.Matrix4(), p = new THREE.Vector3(), q = new THREE.Quaternion(), s = new THREE.Vector3();
    roofs.forEach((r, i) => {
      mesh.getMatrixAt(i, m); m.decompose(p, q, s); p.y += walls[i][3] - 2; mesh.setMatrixAt(i, m.compose(p, q, s));
    });
    mesh.instanceMatrix.needsUpdate = true;
  }
  add(instanced(tent, lambert(), tents, heightAt, -1));
  add(instanced(box, lambert(), stone, heightAt, -2));

  // Roads conformed gently over terrain so drawn roads show cleanly in 3D!
  const roads = scene.roads || [];
  if (roads.length) {
    const roadMats = [
      new THREE.MeshLambertMaterial({ color: 0xb2a58c, side: THREE.DoubleSide }),
      new THREE.MeshLambertMaterial({ color: 0x8e7957, side: THREE.DoubleSide }),
      new THREE.MeshLambertMaterial({ color: 0x4b4442, side: THREE.DoubleSide }),
    ];
    const buckets = [[], [], []];
    for (const [x0, y0, x1, y1, rk] of roads) {
      const len = Math.hypot(x1 - x0, y1 - y0);
      if (len < 4) continue;
      const bIdx = Math.max(0, Math.min(2, rk || 0));
      const hw = bIdx === 1 ? 15 : 22;
      const steps = Math.max(1, Math.min(8, Math.ceil(len / 45)));
      const nx = -(y1 - y0) / len * hw, ny = (x1 - x0) / len * hw;
      const arr = buckets[bIdx];
      for (let i = 0; i < steps; i++) {
        const t0 = i / steps, t1 = (i + 1) / steps;
        const ax = x0 + (x1 - x0) * t0, ay = y0 + (y1 - y0) * t0;
        const bx = x0 + (x1 - x0) * t1, by = y0 + (y1 - y0) * t1;
        const p00 = [ax - nx, heightAt(ax - nx, ay - ny) + 2.4, -(ay - ny)];
        const p01 = [ax + nx, heightAt(ax + nx, ay + ny) + 2.4, -(ay + ny)];
        const p10 = [bx - nx, heightAt(bx - nx, by - ny) + 2.4, -(by - ny)];
        const p11 = [bx + nx, heightAt(bx + nx, by + ny) + 2.4, -(by + ny)];
        arr.push(...p00, ...p01, ...p10, ...p01, ...p11, ...p10);
      }
    }
    buckets.forEach((verts, bi) => {
      if (!verts.length) return;
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3));
      geo.computeVertexNormals();
      roadMats[bi].fog = true;
      const mesh = new THREE.Mesh(geo, roadMats[bi]);
      mesh.renderOrder = 1;
      add(mesh);
    });
  }

  // Bridges (all 7 verified BFME2 walk-on-top bridge styles)
  const bridges = scene.bridges || [];
  if (bridges.length) {
    const BRIDGE_PALETTES = [
      { deck: lambert(0xa69d8e), wall: lambert(0x787166), pier: lambert(0x5e584f), arch: 0, railH: 19 },
      { deck: lambert(0xb59c77), wall: lambert(0x7c6244), pier: lambert(0x63503b), arch: 8, railH: 15 },
      { deck: lambert(0xd2cfc4), wall: lambert(0xb0aba0), pier: lambert(0x8e8980), arch: 5, railH: 17 },
      { deck: lambert(0xc5c0b4), wall: lambert(0x9a9488), pier: lambert(0x7a756b), arch: 22, railH: 18 },
      { deck: lambert(0xc9be9e), wall: lambert(0xa79976), pier: lambert(0x857859), arch: 7, railH: 13 },
      { deck: lambert(0x8d6741), wall: lambert(0x634529), pier: lambert(0x4b331d), arch: 4, railH: 10 },
      { deck: lambert(0x524c50), wall: lambert(0x3a3438), pier: lambert(0x282327), arch: 14, railH: 16 },
    ];
    const bridgeGroup = new THREE.Group();
    for (const [bx, by, deckZ, angle, len, wid, kind] of bridges) {
      const pal = BRIDGE_PALETTES[kind] || BRIDGE_PALETTES[0];
      const deckMat = pal.deck, wallMat = pal.wall, pierMat = pal.pier;
      const g = new THREE.Group();
      g.position.set(bx, deckZ, -by);
      g.rotation.y = angle;

      const roadW = wid * 0.84;
      const railW = Math.max(8, wid * 0.11);
      const railH = pal.railH;
      const deckT = kind === 5 ? 9 : 12;
      const groundHere = heightAt(bx, by);
      const pierDrop = Math.max(26, Math.min(260, deckZ - groundHere + 22));

      if (pal.arch > 0) {
        const archLift = pal.arch;
        const centerLen = len * 0.44;
        const rampLen = len * 0.32;
        const centerDeck = new THREE.Mesh(new THREE.BoxGeometry(roadW, deckT, centerLen), deckMat);
        centerDeck.position.set(0, archLift - deckT * 0.4, 0);
        g.add(centerDeck);
        const tilt = Math.atan2(archLift + 1, rampLen);
        for (const s of [-1, 1]) {
          const ramp = new THREE.Mesh(new THREE.BoxGeometry(roadW, deckT, rampLen), deckMat);
          ramp.position.set(0, archLift * 0.5 - deckT * 0.42, s * (centerLen * 0.46 + rampLen * 0.46));
          ramp.rotation.x = s * tilt;
          g.add(ramp);
        }
      } else {
        const mainLen = len * 0.86;
        const deck = new THREE.Mesh(new THREE.BoxGeometry(roadW, deckT, mainLen), deckMat);
        deck.position.set(0, 2 - deckT * 0.5, 0);
        g.add(deck);
        const apronLen = len * 0.14;
        for (const s of [-1, 1]) {
          const apron = new THREE.Mesh(new THREE.BoxGeometry(roadW * 1.04, deckT * 0.85, apronLen), deckMat);
          apron.position.set(0, -1.5, s * (mainLen * 0.5 + apronLen * 0.25));
          apron.rotation.x = s * 0.14;
          g.add(apron);
        }
      }

      const railX = roadW * 0.5 + railW * 0.35;
      const railLen = len * 0.88;
      const railBaseY = pal.arch > 0 ? Math.min(12, pal.arch * 0.45 + 1) : 1;
      for (const sx of [-1, 1]) {
        const wall = new THREE.Mesh(new THREE.BoxGeometry(railW, railH, railLen), wallMat);
        wall.position.set(sx * railX, railBaseY + railH * 0.5 - 3, 0);
        g.add(wall);
        const postS = railW * 1.35;
        const postH = railH + (kind === 5 ? 4 : 8);
        for (const sz of [-0.43, 0, 0.43]) {
          if ((kind === 1 || kind === 4 || kind === 5) && sz === 0) continue;
          const post = new THREE.Mesh(new THREE.BoxGeometry(postS, postH, postS), pierMat);
          post.position.set(sx * railX, railBaseY + postH * 0.5 - 3, sz * len);
          g.add(post);
        }
      }

      const pierW = wid * 0.88;
      const pierThick = Math.max(16, len * 0.08);
      for (const sz of [-0.25, 0.25]) {
        const pier = new THREE.Mesh(new THREE.BoxGeometry(pierW, pierDrop, pierThick), pierMat);
        pier.position.set(0, -4 - pierDrop * 0.5, sz * len);
        g.add(pier);
      }

      bridgeGroup.add(g);
    }
    root.add(bridgeGroup);
    meshes.push(bridgeGroup);
  }
  return meshes;
}

function buildMarkers(root, scene, heightAt, lambert) {
  const labels = [];
  const group = new THREE.Group();
  root.add(group);
  const flat = (color, opacity) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity, depthWrite: false });
  for (const s of (scene.starts || [])) {
    const h = heightAt(s.x, s.y);
    const color = new THREE.Color(s.color);
    const keep = new THREE.Mesh(new THREE.BoxGeometry(150, 70, 150), lambert(0x9c958a));
    keep.position.set(s.x, h + 35, -s.y);
    group.add(keep);
    for (const [dx, dy] of [[-80, -80], [80, -80], [-80, 80], [80, 80]]) {
      const tower = new THREE.Mesh(new THREE.CylinderGeometry(24, 28, 120, 8), lambert(0xa8a195));
      tower.position.set(s.x + dx, heightAt(s.x + dx, s.y + dy) + 60, -(s.y + dy));
      group.add(tower);
      const cap = new THREE.Mesh(new THREE.ConeGeometry(30, 40, 8), lambert(color.getHex()));
      cap.position.set(s.x + dx, heightAt(s.x + dx, s.y + dy) + 140, -(s.y + dy));
      group.add(cap);
    }
    const ring = new THREE.Mesh(new THREE.RingGeometry(230, 250, 48), flat(color.getHex(), 0.55));
    ring.rotation.x = -Math.PI / 2;
    ring.position.set(s.x, h + 3, -s.y);
    group.add(ring);
    labels.push({ x: s.x, y: s.y, z: h + 190, text: `Player ${s.n}`, color: s.color, base: s.n });
  }
  const pad = new THREE.PlaneGeometry(46, 46).rotateX(-Math.PI / 2);
  const farms = instanced(pad, flat(0xe8c230, 0.55), (scene.farms || []).map(([x, y]) => [x, y, 1, 1, 0]), heightAt, 2);
  if (farms) group.add(farms);
  const gem = new THREE.OctahedronGeometry(22, 0);
  for (const l of (scene.lairs || [])) {
    const h = heightAt(l.x, l.y);
    const m = new THREE.Mesh(gem, lambert(0xd03a2e));
    m.position.set(l.x, h + 70, -l.y);
    group.add(m);
    labels.push({ x: l.x, y: l.y, z: h + 70, text: l.name.replace(/([a-z])([A-Z])/g, '$1 $2'), color: '#e0604c' });
  }
  for (const s of (scene.sites || [])) {
    const h = heightAt(s.x, s.y);
    const isTower = String(s.name || '').toLowerCase().includes('tower');
    const m = new THREE.Mesh(new THREE.CylinderGeometry(isTower ? 22 : 18, isTower ? 26 : 18, isTower ? 96 : 60, 10), lambert(isTower ? 0xb5aea2 : 0xf2f0e8));
    m.position.set(s.x, h + (isTower ? 48 : 30), -s.y);
    group.add(m);
    const top = new THREE.Mesh(new THREE.ConeGeometry(isTower ? 28 : 24, 30, 10), lambert(isTower ? 0xc9963b : 0x3d6fc4));
    top.position.set(s.x, h + (isTower ? 111 : 75), -s.y);
    group.add(top);
    labels.push({ x: s.x, y: s.y, z: h + (isTower ? 115 : 80), text: s.name.replace(/([a-z])([A-Z])/g, '$1 $2'), color: isTower ? '#f5c249' : '#9fc3ff' });
  }
  return { group, labels };
}

function disposeChildren(group) {
  while (group.children.length) {
    const child = group.children[0];
    group.remove(child);
    child.traverse((o) => {
      o.geometry?.dispose?.();
      if (o.material) {
        if (Array.isArray(o.material)) o.material.forEach((m) => m.dispose?.());
        else o.material.dispose?.();
      }
    });
  }
}

// RTS camera with seamless 3D Builder tool-interaction routing:
// - Normal 3D tab: left-drag pans, right-drag orbits/tilts, wheel zooms.
// - 3D Builder Mode: left-click/drag runs active editor tool; Space+left-drag or middle-drag pans;
//   right-drag orbits/tilts (quick right-click <6px fires tool right-click); wheel zooms (Shift+wheel resizes brush).
class RtsCamera {
  constructor(camera, dom, bounds, heightAt, onChange) {
    Object.assign(this, { camera, dom, bounds, heightAt, onChange });
    this.keys = new Set();
    this.editorMode = false;
    this.cameraOnly = false;
    this.spaceHeld = false;
    this.toolCallbacks = null;
    this.reset();
    this.bind();
  }

  reset() {
    const [w, h] = this.bounds;
    this.target = new THREE.Vector2(w / 2, h / 2);
    this.heading = 0;
    this.pitch = 0.95;
    this.distance = Math.max(w, h) * 1.05;
    this.apply();
  }

  focus(x, y, distance = 1500) {
    this.target.set(x, y);
    this.distance = distance;
    this.pitch = 0.82;
    this.apply();
  }

  setPreset(name) {
    const [w, h] = this.bounds;
    const span = Math.max(w, h);
    if (name === 'whole') { this.reset(); return; }
    if (name === 'rts') { this.pitch = 0.84; this.distance = Math.min(this.distance, 1450); this.apply(); return; }
    if (name === 'eye') { this.pitch = 0.30; this.distance = Math.min(this.distance, 780); this.apply(); return; }
    if (name === 'tactical') { this.pitch = 1.18; this.distance = span * 0.72; this.apply(); return; }
    if (name === 'top') { this.heading = 0; this.pitch = 1.46; this.distance = Math.max(this.distance, span * 0.78); this.apply(); return; }
  }

  apply() {
    const [w, h] = this.bounds;
    this.target.x = Math.min(Math.max(this.target.x, -200), w + 200);
    this.target.y = Math.min(Math.max(this.target.y, -200), h + 200);
    this.distance = Math.min(Math.max(this.distance, 220), Math.max(w, h) * 1.85);
    this.pitch = Math.min(Math.max(this.pitch, 0.20), 1.47);
    const ground = this.heightAt(this.target.x, this.target.y);
    const horiz = Math.cos(this.pitch) * this.distance;
    const ex = this.target.x - Math.sin(this.heading) * horiz;
    const ey = this.target.y - Math.cos(this.heading) * horiz;
    let ez = ground + Math.sin(this.pitch) * this.distance;
    ez = Math.max(ez, this.heightAt(ex, ey) + 32);
    this.lastEye = [ex, ey, ez];
    this.lastTarget = [this.target.x, this.target.y, ground];
    this.camera.position.copy(toThree([ex, ey, ez]));
    this.camera.lookAt(toThree([this.target.x, this.target.y, ground]));
    this.camera.near = Math.max(5, this.distance / 220);
    this.camera.far = this.distance * 6 + 22000;
    this.camera.updateProjectionMatrix();
    this.onChange();
  }

  pan(dx, dy) {
    const s = Math.sin(this.heading), c = Math.cos(this.heading);
    this.target.x += dx * c + dy * s;
    this.target.y += -dx * s + dy * c;
    this.apply();
  }

  bind() {
    const dom = this.dom;
    let drag = null;
    let toolDown = false;
    dom.addEventListener('contextmenu', (e) => e.preventDefault());
    let testDown = null;            // Test mode: the button held down, its events going to the engine's game
    dom.addEventListener('pointerdown', (e) => {
      dom.focus();
      if (this.testInput && (e.button === 0 || e.button === 2)) {
        testDown = e.button;
        dom.setPointerCapture(e.pointerId);
        this.testInput({ kind: 'button', button: e.button === 0 ? 1 : 2, pressed: true, shift: e.shiftKey }, e);
        return;
      }
      const useCamera = !this.editorMode || this.cameraOnly || e.button === 2 || e.button === 1 || this.spaceHeld || e.altKey;
      if (!useCamera && e.button === 0 && this.toolCallbacks?.onPointerDown) {
        toolDown = true;
        dom.setPointerCapture(e.pointerId);
        this.toolCallbacks.onPointerDown(e);
        return;
      }
      drag = {
        x: e.clientX, y: e.clientY, startX: e.clientX, startY: e.clientY, moved: 0,
        button: e.button,
        turn: e.button === 2 || (this.testInput && e.button === 1) || (e.shiftKey && !this.editorMode) || (e.altKey && e.button === 0),
      };
      dom.setPointerCapture(e.pointerId);
    });
    dom.addEventListener('pointermove', (e) => {
      if (testDown !== null) {
        if (testDown === 0) this.testInput?.({ kind: 'motion' }, e);
        return;
      }
      if (toolDown) {
        this.toolCallbacks?.onPointerMove?.(e);
        return;
      }
      if (!drag) {
        if (this.editorMode) this.toolCallbacks?.onPointerMove?.(e);
        return;
      }
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      drag.moved += Math.hypot(dx, dy);
      drag.x = e.clientX; drag.y = e.clientY;
      if (drag.turn) {
        this.heading += dx * 0.006;
        this.pitch += dy * 0.004;
        this.apply();
      } else {
        const k = this.distance / Math.max(1, dom.clientHeight) * 1.1;
        this.pan(-dx * k, dy * k);
      }
    });
    const end = (e) => {
      if (testDown !== null) {
        const b = testDown;
        testDown = null;
        this.testInput?.({ kind: 'button', button: b === 0 ? 1 : 2, pressed: false, shift: e.shiftKey }, e);
        return;
      }
      if (toolDown) {
        toolDown = false;
        this.toolCallbacks?.onPointerUp?.(e);
        return;
      }
      if (drag && drag.button === 2 && drag.moved < 6 && this.editorMode) {
        this.toolCallbacks?.onRightClick?.(e);
      }
      drag = null;
    };
    dom.addEventListener('pointerup', end);
    dom.addEventListener('pointercancel', () => { toolDown = false; drag = null; testDown = null; });
    dom.addEventListener('pointerleave', () => { if (this.editorMode && !toolDown) this.toolCallbacks?.onPointerLeave?.(); });
    dom.addEventListener('wheel', (e) => {
      e.preventDefault();
      if (this.editorMode && e.shiftKey && this.toolCallbacks?.onShiftWheel) {
        this.toolCallbacks.onShiftWheel(e);
        return;
      }
      this.distance *= Math.exp(e.deltaY * 0.0012);
      this.apply();
    }, { passive: false });
    dom.addEventListener('keydown', (e) => {
      if (this.testInput && (e.key === 'Escape' || e.key.toLowerCase() === 'x') && !e.ctrlKey && !e.metaKey) {
        this.testInput({ kind: 'key', key: e.key === 'Escape' ? 'Escape' : 'X', pressed: true }, null);
        e.preventDefault(); e.stopPropagation();
        return;
      }
      if (e.key === 'Escape') return;
      if (this.editorMode) {
        if (e.code === 'Space') { this.spaceHeld = true; dom.classList.add('pan-cursor'); e.preventDefault(); return; }
        // Let editor hotkeys (Ctrl+Z/Y, Q/E rotate, [/] brush resize, Delete, Enter, Backspace) reach StudioEditor!
        const kLow = e.key.toLowerCase();
        const mod = e.ctrlKey || e.metaKey;
        if (mod || e.key === '[' || e.key === ']' || e.key === 'Delete' || e.key === 'Enter' || e.key === 'Backspace') return;
        if ((kLow === 'q' || kLow === 'e') && !e.shiftKey && this.toolCallbacks?.wantsQE?.()) return;
        if (kLow === 't') { this.setPreset('top'); e.preventDefault(); e.stopPropagation(); return; }
      }
      e.stopPropagation();
      if (e.key === 'Home') { this.reset(); e.preventDefault(); return; }
      if (/^[1-8]$/.test(e.key) && this.onBase) { this.onBase(Number(e.key)); return; }
      this.keys.add(e.key.toLowerCase());
      if (e.key.startsWith('Arrow')) e.preventDefault();
    });
    dom.addEventListener('keyup', (e) => {
      if (e.code === 'Space') { this.spaceHeld = false; dom.classList.remove('pan-cursor'); }
      e.stopPropagation();
      this.keys.delete(e.key.toLowerCase());
    });
    dom.addEventListener('blur', () => {
      this.keys.clear();
      this.spaceHeld = false;
      dom.classList.remove('pan-cursor');
    });
  }

  tick(dt) {
    if (!this.keys.size) return;
    const k = this.keys, speed = this.distance * 0.9 * dt;
    let dx = 0, dy = 0;
    if (k.has('a') || k.has('arrowleft')) dx -= speed;
    if (k.has('d') || k.has('arrowright')) dx += speed;
    if (k.has('w') || k.has('arrowup')) dy += speed;
    if (k.has('s') || k.has('arrowdown')) dy -= speed;
    if (k.has('q')) this.heading -= 1.6 * dt;
    if (k.has('e')) this.heading += 1.6 * dt;
    if (k.has('+') || k.has('=')) this.distance *= Math.exp(-1.6 * dt);
    if (k.has('-') || k.has('_')) this.distance *= Math.exp(1.6 * dt);
    if (dx || dy) this.pan(dx, dy); else this.apply();
  }
}

// Helper: make a flat 1x1 transparent dummy texture for unused overlay uniform
function makeEmptyTexture() {
  const t = new THREE.DataTexture(new Uint8Array([0, 0, 0, 0]), 1, 1, THREE.RGBAFormat);
  t.needsUpdate = true;
  return t;
}

// Open the 3D view & 3D Builder engine in `container`.
export async function open(container, sceneUrl, dataUrl, textureUrl, { onProgress } = {}) {
  const probe = document.createElement('canvas');
  if (!probe.getContext('webgl2')) throw new Error('This PC\'s browser engine has no WebGL 2, so the 3D view can\'t be drawn here. The plan above shows the map from above.');
  onProgress?.('Reading the map...');
  const [initScene, initBuffer] = await Promise.all([
    fetch(sceneUrl).then((r) => { if (!r.ok) throw new Error(`The map's 3D scene couldn't be made (${r.status}).`); return r.json(); }),
    fetch(dataUrl).then((r) => { if (!r.ok) throw new Error(`The map's 3D scene couldn't be read (${r.status}).`); return r.arrayBuffer(); }),
  ]);

  let scene = initScene;
  let heights = new Float32Array(initBuffer, scene.mesh.offset, scene.mesh.columns * scene.mesh.rows);
  let baseHeights = new Float32Array(heights); // snapshot for optimistic 60fps local brush preview
  let classes = new Uint8Array(initBuffer, scene.classes.offset, scene.classes.columns * scene.classes.rows);
  let heightAt = heightSampler(scene, heights);
  let loadedTexNames = [...(scene.textures || [])];

  onProgress?.('Loading the game\'s terrain textures...');
  let textures = await loadTextures(loadedTexNames, textureUrl);
  const emptyOverlay = makeEmptyTexture();
  let overlayTexture = null;

  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance', preserveDrawingBuffer: false });
  renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  const canvas = renderer.domElement;
  canvas.tabIndex = 0;
  canvas.className = 'view3d-canvas';
  container.appendChild(canvas);

  const world = new THREE.Scene();
  const fogColor = new THREE.Color(...scene.fog.color);
  world.background = fogColor.clone().lerp(new THREE.Color(0.55, 0.65, 0.78), scene.fog.name === 'underground' ? 0 : 0.35);
  const camera = new THREE.PerspectiveCamera(42, 1, 10, 50000);

  const sunWorld = scene.sun.terrain.direction;
  const toSun = toThree(sunWorld).multiplyScalar(-1).normalize();
  let classTex = new THREE.DataTexture(classes, scene.classes.columns, scene.classes.rows, THREE.RedFormat, THREE.UnsignedByteType);
  classTex.minFilter = classTex.magFilter = THREE.NearestFilter;
  classTex.unpackAlignment = 1;
  classTex.needsUpdate = true;
  const fogUniforms = { fogColor: { value: fogColor }, fogNear: { value: scene.fog.near }, fogFar: { value: scene.fog.far } };
  const terrainMat = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3,
    vertexShader: TERRAIN_VERT,
    fragmentShader: TERRAIN_FRAG,
    uniforms: {
      classes: { value: classTex }, textures: { value: textures },
      overlayTex: { value: emptyOverlay }, overlayAmt: { value: 0.0 },
      gridAmt: { value: 0.0 },
      grid: { value: new THREE.Vector2(scene.classes.columns, scene.classes.rows) },
      border: { value: scene.border }, playable: { value: new THREE.Vector2(...scene.playable) },
      repeatLen: { value: scene.texture_repeat }, sunDir: { value: toSun },
      ambient: { value: new THREE.Color(...scene.sun.terrain.ambient) },
      diffuse: { value: new THREE.Color(...scene.sun.terrain.diffuse) }, ...fogUniforms,
    },
  });
  const ground = new THREE.Mesh(groundGeometry(scene, heights), terrainMat);
  world.add(ground);

  let water = null;
  const waterUniforms = {
    time: { value: 0 }, sunDir: { value: toSun.clone() },
    diffuse: { value: new THREE.Color(...scene.sun.terrain.diffuse) },
    ambient: { value: new THREE.Color(...scene.sun.terrain.ambient) }, ...fogUniforms,
  };
  const waterMat = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3, vertexShader: WATER_VERT, fragmentShader: WATER_FRAG,
    uniforms: waterUniforms, transparent: true, depthWrite: false,
  });
  let pools = [];
  function rebuildWater() {
    if (water) { world.remove(water); water.geometry.dispose(); water = null; }
    for (const p of pools) { world.remove(p); p.geometry.dispose(); }
    pools = [];
    if (scene.water !== null && scene.water !== undefined) {
      const geo = waterGeometry(scene, heights, scene.water);
      if (geo) {
        water = new THREE.Mesh(geo, waterMat);
        water.renderOrder = 2;
        world.add(water);
      }
    }
    for (const pool of scene.pools || []) {
      const geo = poolGeometry(scene, heights, pool.level, pool.points);
      if (!geo) continue;
      const mesh = new THREE.Mesh(geo, waterMat);
      mesh.renderOrder = 2;
      world.add(mesh);
      pools.push(mesh);
    }
  }
  rebuildWater();

  // Object lighting
  const objSun = new THREE.DirectionalLight(new THREE.Color(...scene.sun.objects.diffuse), Math.PI * 1.3);
  objSun.position.copy(toThree(scene.sun.objects.direction).multiplyScalar(-1));
  world.add(objSun);
  const objAmb = new THREE.AmbientLight(new THREE.Color(...scene.sun.objects.ambient), Math.PI * 1.4);
  world.add(objAmb);
  const materials = [];
  const lambert = (color = 0xffffff) => {
    const m = new THREE.MeshLambertMaterial({ color });
    m.fog = true;
    materials.push(m);
    return m;
  };
  world.fog = new THREE.Fog(fogColor, scene.fog.near, scene.fog.far);

  const objectsRoot = new THREE.Group();
  world.add(objectsRoot);
  buildObjects(objectsRoot, scene, heightAt, lambert);

  let markers = buildMarkers(world, scene, heightAt, lambert);

  // Dedicated 3D Builder overlay group (cursors, corridors, polylines, bridge ghosts, W3D ghosts, selection rings)
  const editorGroup = new THREE.Group();
  editorGroup.renderOrder = 6;
  world.add(editorGroup);

  const w3dGhostGroup = new THREE.Group();
  w3dGhostGroup.renderOrder = 7;
  world.add(w3dGhostGroup);
  let w3dGhostKey = '';
  let w3dGhostReq = 0;

  // ---------------------------------------------------------------- the live engine picture
  // With the game engine installed, the engine draws the map (its frames streamed by the app, engine_view.live_*)
  // and this view draws only the tools over it: the land and objects go into the depth buffer unseen, so the brush,
  // ghosts and handles still hide behind hills, then the tool groups are drawn on top. Each frame comes back with the
  // number of the camera it was drawn from, and the tools are drawn with that same camera, so they sit on the picture
  // exactly even while the camera moves (the picture is about 75 ms behind the mouse).
  // While the engine reads the map again after an edit, this view's own drawing shows instead (live.showing false).
  const liveCanvas = document.createElement('canvas');
  liveCanvas.className = 'view3d-live hidden';
  container.appendChild(liveCanvas);                 // after the 3D canvas; CSS keeps it underneath
  const liveCtx = liveCanvas.getContext('2d');
  const depthOnly = new THREE.MeshBasicMaterial({ colorWrite: false });
  const overlayCam = camera.clone();
  const live = {
    on: false, showing: false, cams: new Map(), n: 0, sentKey: '', sending: false, again: false,
    frameCam: null, decoding: false, waiting: null, lastFrame: 0, received: 0, minFrame: 0, blocked: false,
    controller: null, onState: null,
  };
  function liveState(state, detail = '') { live.onState?.(state, detail); }
  function liveSize() {
    const w = Math.max(320, Math.min(2560, Math.round(container.clientWidth || 1280)));
    const h = Math.max(200, Math.min(1600, Math.round(container.clientHeight || 800)));
    return [w, h];
  }
  function liveShow(on) {
    if (live.showing === on) return;
    live.showing = on;
    liveCanvas.classList.toggle('hidden', !on);
    renderer.setClearColor(0x000000, on ? 0 : 1);
    dirty = true;
    liveState(on ? 'live' : (live.on ? 'catching-up' : 'off'));
  }
  // The camera as the engine takes it: eye and target in map coordinates, the field of view across.
  function liveCamera() {
    const dir = new THREE.Vector3();
    camera.getWorldDirection(dir);
    const p = camera.position;
    const t = p.clone().addScaledVector(dir, Math.max(100, rts.distance || 1000));
    const hfov = 2 * Math.atan(Math.tan((camera.fov * Math.PI) / 360) * camera.aspect) * 180 / Math.PI;
    return { eye: [p.x, -p.z, p.y], target: [t.x, -t.z, t.y], fov: hfov, near: camera.near, far: camera.far };
  }
  function liveSendCamera() {
    if (!live.on) return;
    const c = liveCamera();
    const [w, h] = liveSize();
    const key = JSON.stringify([c, w, h]);
    if (key === live.sentKey) return;
    if (live.sending) { live.again = true; return; }
    live.sentKey = key;
    live.n += 1;
    live.cams.set(live.n, { pos: camera.position.clone(), quat: camera.quaternion.clone(), fov: camera.fov,
                            aspect: camera.aspect, near: camera.near, far: camera.far });
    if (live.cams.size > 240) live.cams.delete(live.cams.keys().next().value);
    live.sending = true;
    fetch('/api/editor/live/camera', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ n: live.n, ...c, width: w, height: h }),
    }).then((r) => r.json()).then((j) => { if (!j.live && live.on && !live.blocked) { liveShow(false); liveState('lost'); } })
      .catch(() => {})
      .finally(() => { live.sending = false; if (live.again) { live.again = false; liveSendCamera(); } });
  }
  async function liveRead() {
    while (live.on) {
      const controller = live.controller = new AbortController();
      try {
        const res = await fetch('/api/editor/live/frames', { cache: 'no-store', signal: controller.signal });
        if (!res.ok || !res.body) throw new Error(String(res.status));
        const reader = res.body.getReader();
        let buf = new Uint8Array(0);
        for (;;) {
          const { value, done } = await reader.read();
          if (done || !live.on) break;
          const joined = new Uint8Array(buf.length + value.length);
          joined.set(buf); joined.set(value, buf.length);
          buf = joined;
          for (;;) {
            if (buf.length < 4) break;
            const hl = new DataView(buf.buffer, buf.byteOffset, 4).getUint32(0);
            if (buf.length < 4 + hl) break;
            const header = JSON.parse(new TextDecoder().decode(buf.subarray(4, 4 + hl)));
            const end = 4 + hl + header.bytes;
            if (buf.length < end) break;
            liveFrame(header, buf.slice(4 + hl, end));
            buf = buf.slice(end);
          }
        }
      } catch (_) {
        if (!live.on) return;
        await new Promise((r) => setTimeout(r, 500));
      }
    }
  }
  function liveFrame(header, jpeg) {
    live.received = Math.max(live.received, header.n);
    if (live.blocked || header.n <= live.minFrame) return;     // drawn before the map was read again
    live.waiting = { header, jpeg };
    if (live.decoding) return;
    const next = () => {
      const job = live.waiting;
      live.waiting = null;
      if (!job || !live.on) { live.decoding = false; return; }
      live.decoding = true;
      createImageBitmap(new Blob([job.jpeg], { type: 'image/jpeg' })).then((bitmap) => {
        if (live.blocked || job.header.n <= live.minFrame || !live.on) { bitmap.close(); return; }   // an edit since
        if (liveCanvas.width !== bitmap.width || liveCanvas.height !== bitmap.height) {
          liveCanvas.width = bitmap.width; liveCanvas.height = bitmap.height;
        }
        liveCtx.drawImage(bitmap, 0, 0);
        bitmap.close();
        live.lastFrame = job.header.n;
        live.frameCam = live.cams.get(job.header.camera) || live.frameCam;
        liveShow(true);
        dirty = true;
      }).catch(() => {}).finally(next);
    };
    next();
  }
  // The tools over the engine's picture, with the camera its frame was drawn from.
  function liveRender() {
    const c = live.frameCam;
    if (c) {
      overlayCam.position.copy(c.pos); overlayCam.quaternion.copy(c.quat);
      overlayCam.fov = c.fov; overlayCam.aspect = c.aspect; overlayCam.near = c.near; overlayCam.far = c.far;
      overlayCam.updateProjectionMatrix(); overlayCam.updateMatrixWorld();
    }
    const cam = c ? overlayCam : camera;
    const background = world.background;
    world.background = null;
    renderer.autoClear = false;
    renderer.clear();
    const tools = [editorGroup, w3dGhostGroup];
    const toolsShown = tools.map((g) => g.visible);
    tools.forEach((g) => { g.visible = false; });
    world.overrideMaterial = depthOnly;
    renderer.render(world, cam);
    world.overrideMaterial = null;
    const others = world.children.filter((o) => !tools.includes(o));
    const othersShown = others.map((o) => o.visible);
    others.forEach((o) => { if (!o.isLight) o.visible = false; });
    tools.forEach((g, i) => { g.visible = toolsShown[i]; });
    renderer.render(world, cam);
    others.forEach((o, i) => { o.visible = othersShown[i]; });
    renderer.autoClear = true;
    world.background = background;
  }
  // Open the live picture on this map (projectId): the engine started or the map read again (an edit). Resolves
  // {live, reason, ...} from the app; the picture shows from its first frame.
  async function liveOpen(projectId, onState) {
    if (onState) live.onState = onState;
    const [w, h] = liveSize();
    const wasOn = live.on;
    live.on = true;
    live.blocked = true;                              // the old map's frames, until the engine has read the new one
    if (live.showing) liveShow(false);
    liveState(wasOn ? 'catching-up' : 'starting');
    live.sentKey = '';
    liveSendCamera();
    let res;
    try {
      res = await fetch(`/api/projects/${projectId}/editor/live/open`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ width: w, height: h }),
      }).then((r) => r.json());
    } catch (e) { res = { live: false, reason: String(e) }; }
    live.minFrame = live.received + 6;                // frames still on their way were drawn before it
    live.blocked = false;
    if (!res.live) { liveClose(); liveState('failed', res.reason || ''); return res; }
    live.sentKey = '';
    liveSendCamera();
    if (!wasOn) liveRead();
    return res;
  }
  // Test mode (the map run as a game in the engine): the page's mouse and keys go to the engine in the live
  // picture's pixels; motion only while the left button is down (a selection box), at most every 40 ms.
  const test = { on: false, motion: null, timer: 0 };
  function testPost(events) {
    fetch('/api/editor/live/input', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ events }) }).catch(() => {});
  }
  function testAt(e) {
    const r = canvas.getBoundingClientRect();
    const [w, h] = liveCanvas.width && liveCanvas.height ? [liveCanvas.width, liveCanvas.height] : liveSize();
    return { x: Math.round(((e.clientX - r.left) * w) / Math.max(1, r.width)),
             y: Math.round(((e.clientY - r.top) * h) / Math.max(1, r.height)) };
  }
  function testInput(ev, e) {
    if (!test.on) return;
    const at = e ? testAt(e) : {};
    if (ev.kind === 'motion') {
      test.motion = { ...ev, ...at };
      if (!test.timer) {
        test.timer = setTimeout(() => { test.timer = 0; if (test.motion) testPost([test.motion]); test.motion = null; }, 40);
      }
      return;
    }
    const events = [];
    if (test.motion) { events.push(test.motion); test.motion = null; }
    events.push({ ...ev, ...at });
    if (ev.kind === 'key') events.push({ ...ev, pressed: false });
    testPost(events);
  }
  function liveTest(on) {
    test.on = !!on;
    if (rts) rts.testInput = test.on ? testInput : null;
    canvas.classList.toggle('test-cursor', test.on);
  }
  // While the engine starts again (Test mode on a map packed anew): its frames and its "not live" answers wait.
  function liveHold(on) {
    if (on) { live.blocked = true; return; }
    live.minFrame = live.received + 6;
    live.blocked = false;
    live.sentKey = '';
    liveSendCamera();
  }
  function liveClose() {
    liveTest(false);
    const wasOn = live.on;
    live.on = false;
    live.controller?.abort();
    liveShow(false);
    liveCanvas.classList.add('hidden');
    if (wasOn) fetch('/api/editor/live/stop', { method: 'POST' }).catch(() => {});
    liveState('off');
  }

  // Hover labels for bases, lairs and sites
  const tip = document.createElement('div');
  tip.className = 'view3d-tip hidden';
  container.appendChild(tip);
  const help = document.createElement('div');
  help.className = 'view3d-help';
  help.textContent = 'Drag to move - right-drag to turn - wheel to zoom - WASD/arrows, Q/E - 1-8 jump to a base - Home resets';
  container.appendChild(help);

  let dirty = true;
  const fogFor = (distance) => {
    const near = Math.max(scene.fog.near, distance * 0.9);
    const far = near + (scene.fog.far - scene.fog.near) * (1 + distance / 4000);
    fogUniforms.fogNear.value = world.fog.near = near;
    fogUniforms.fogFar.value = world.fog.far = far;
  };
  let rts = null;
  rts = new RtsCamera(camera, canvas, scene.playable, heightAt, () => { dirty = true; if (rts) fogFor(rts.distance); });
  fogFor(rts.distance);
  rts.onBase = (n) => {
    const s = (scene.starts || []).find((b) => b.n === n);
    if (s) rts.focus(s.x, s.y);
  };

  // Hover tooltip in normal viewing mode (in 3D Builder mode, StudioEditor drives live coordinate & object HUD)
  const projV = new THREE.Vector3();
  canvas.addEventListener('pointermove', (e) => {
    if (rts.editorMode) { tip.classList.add('hidden'); return; }
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    let best = null, bestD = 18 * 18;
    for (const l of markers.labels) {
      projV.copy(toThree([l.x, l.y, l.z])).project(camera);
      if (projV.z > 1) continue;
      const sx = (projV.x + 1) / 2 * rect.width, sy = (1 - projV.y) / 2 * rect.height;
      const d = (sx - mx) ** 2 + (sy - my) ** 2;
      if (d < bestD) { bestD = d; best = { l, sx, sy }; }
    }
    tip.classList.toggle('hidden', !best);
    if (best) {
      tip.textContent = best.l.text;
      tip.style.borderColor = best.l.color;
      tip.style.left = `${best.sx}px`;
      tip.style.top = `${best.sy}px`;
    }
  });
  canvas.addEventListener('pointerleave', () => tip.classList.add('hidden'));

  // The sun on the ground, the water and the objects (a reloaded scene's, or the editor's lighting preview).
  function applySun(sun) {
    const nextSun = toThree(sun.terrain.direction).multiplyScalar(-1).normalize();
    terrainMat.uniforms.sunDir.value.copy(nextSun);
    terrainMat.uniforms.ambient.value.set(...sun.terrain.ambient);
    terrainMat.uniforms.diffuse.value.set(...sun.terrain.diffuse);
    waterUniforms.sunDir.value.copy(nextSun);
    waterUniforms.ambient.value.set(...sun.terrain.ambient);
    waterUniforms.diffuse.value.set(...sun.terrain.diffuse);
    objSun.color.set(...sun.objects.diffuse);
    objSun.position.copy(toThree(sun.objects.direction).multiplyScalar(-1));
    objAmb.color.set(...sun.objects.ambient);
    dirty = true;
  }

  // Raycaster for 3D Builder terrain & water picking
  const raycaster = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  const mathPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  const hitPt = new THREE.Vector3();

  function pickGround(clientX, clientY) {
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    ndc.x = ((clientX - rect.left) / rect.width) * 2 - 1;
    ndc.y = -((clientY - rect.top) / rect.height) * 2 + 1;
    raycaster.setFromCamera(ndc, camera);

    const hits = raycaster.intersectObject(ground, false);
    let wx, wy, wz;
    if (hits.length) {
      const p = hits[0].point;
      wx = p.x; wy = -p.z; wz = p.y;
    } else {
      const planeY = (scene.water !== null && scene.water !== undefined) ? scene.water : 45;
      mathPlane.constant = -planeY;
      if (!raycaster.ray.intersectPlane(mathPlane, hitPt)) return null;
      wx = hitPt.x; wy = -hitPt.z; wz = heightAt(wx, wy);
    }
    const ex = Math.max(1, scene.playable[0]);
    const ey = Math.max(1, scene.playable[1]);
    const u = wx / ex;
    const v = 1.0 - wy / ey;
    // Estimate local slope degrees from heightAt finite differences
    const dzx = (heightAt(wx + 12, wy) - heightAt(wx - 12, wy)) / 24.0;
    const dzy = (heightAt(wx, wy + 12) - heightAt(wx, wy - 12)) / 24.0;
    const slopeDeg = Math.atan(Math.hypot(dzx, dzy)) * 180 / Math.PI;
    const underWater = (scene.water !== null && scene.water !== undefined) && wz < scene.water - 0.5;
    return {
      x: wx, y: wy, z: wz, u, v,
      clampedU: Math.max(0, Math.min(1, u)),
      clampedV: Math.max(0, Math.min(1, v)),
      slopeDeg,
      underWater,
      waterDepth: underWater ? (scene.water - wz) : 0,
      inPlay: u >= 0 && u <= 1 && v >= 0 && v <= 1,
    };
  }

  function pickEditableObject(clientX, clientY, objs) {
    if (!objs || !objs.length) return null;
    const rect = canvas.getBoundingClientRect();
    const mx = clientX - rect.left, my = clientY - rect.top;
    const prio = { base: 0, site: 1, lair: 2, bridge: 3, scene: 4, asset: 5, farm: 6 };
    let best = null, bestD = 28;
    const ex = scene.playable[0], ey = scene.playable[1];
    const segDist = (px, py, ax, ay, bx, by) => {
      const vx = bx - ax, vy = by - ay, l2 = vx * vx + vy * vy || 1e-9;
      const t = Math.max(0, Math.min(1, ((px - ax) * vx + (py - ay) * vy) / l2));
      return Math.hypot(px - (ax + vx * t), py - (ay + vy * t));
    };
    for (const o of objs) {
      const h = heightAt(o.x, o.y);
      const lift = o.kind === 'base' ? 55 : (o.kind === 'lair' || o.kind === 'site' ? 45 : 18);
      projV.copy(toThree([o.x, o.y, h + lift])).project(camera);
      if (projV.z > 1) continue;
      const sx = (projV.x + 1) * 0.5 * rect.width;
      const sy = (1 - projV.y) * 0.5 * rect.height;
      let d = Math.hypot(sx - mx, sy - my);
      if (o.kind === 'bridge' && o.a_uv && o.b_uv) {
        const ax = o.a_uv[0] * ex, ay = (1 - o.a_uv[1]) * ey;
        const bx = o.b_uv[0] * ex, by = (1 - o.b_uv[1]) * ey;
        const vA = toThree([ax, ay, heightAt(ax, ay) + 18]).project(camera);
        const vB = toThree([bx, by, heightAt(bx, by) + 18]).project(camera);
        if (vA.z <= 1 && vB.z <= 1) {
          d = Math.min(d, segDist(mx, my, (vA.x + 1) * 0.5 * rect.width, (1 - vA.y) * 0.5 * rect.height,
            (vB.x + 1) * 0.5 * rect.width, (1 - vB.y) * 0.5 * rect.height));
        }
      }
      const hitLim = o.kind === 'base' ? 38 : (o.kind === 'bridge' ? 30 : 24);
      if (d < hitLim && (d < bestD || (best && (prio[o.kind] ?? 9) < (prio[best.kind] ?? 9) && d < bestD * 1.4))) {
        best = o; bestD = d;
      }
    }
    return best;
  }

  // Terrain-conformed 3D line/ring/ribbon builders for crisp 3D Builder overlays
  function addTerrainLine(pointsXY, color, lift = 5.5, opacity = 0.95, dashed = false) {
    if (!pointsXY || pointsXY.length < 2) return;
    const pts = [];
    for (const [wx, wy] of pointsXY) {
      pts.push(new THREE.Vector3(wx, heightAt(wx, wy) + lift, -wy));
    }
    const geo = new THREE.BufferGeometry().setFromPoints(pts);
    const mat = dashed
      ? new THREE.LineDashedMaterial({ color, transparent: true, opacity, dashSize: 24, gapSize: 14, depthTest: false })
      : new THREE.LineBasicMaterial({ color, transparent: true, opacity, depthTest: false });
    const line = new THREE.Line(geo, mat);
    if (dashed) line.computeLineDistances();
    line.renderOrder = 8;
    editorGroup.add(line);
  }

  function addTerrainRing(cx, cy, radius, color, lift = 5.5, opacity = 0.92, dashed = false, segs = 56) {
    const pts = [];
    for (let i = 0; i <= segs; i++) {
      const a = (i / segs) * Math.PI * 2;
      pts.push([cx + Math.cos(a) * radius, cy + Math.sin(a) * radius]);
    }
    addTerrainLine(pts, color, lift, opacity, dashed);
  }

  function addTerrainArc(cx, cy, radius, a0, a1, color, lift = 6.0, opacity = 0.95, segs = 40) {
    const pts = [];
    for (let i = 0; i <= segs; i++) {
      const a = a0 + (a1 - a0) * (i / segs);
      pts.push([cx + Math.cos(a) * radius, cy + Math.sin(a) * radius]);
    }
    addTerrainLine(pts, color, lift, opacity, false);
  }

  function addTerrainRibbon(ptsXY, halfWidth, color, opacity = 0.28, lift = 4.5) {
    if (!ptsXY || ptsXY.length < 2) return;
    // Densify segments for smooth terrain hugging
    const dense = [ptsXY[0]];
    for (let i = 1; i < ptsXY.length; i++) {
      const [x0, y0] = ptsXY[i - 1], [x1, y1] = ptsXY[i];
      const steps = Math.max(1, Math.min(18, Math.ceil(Math.hypot(x1 - x0, y1 - y0) / 32)));
      for (let k = 1; k <= steps; k++) {
        const f = k / steps;
        dense.push([x0 + (x1 - x0) * f, y0 + (y1 - y0) * f]);
      }
    }
    const verts = [];
    const indices = [];
    for (let i = 0; i < dense.length; i++) {
      const prev = dense[Math.max(0, i - 1)];
      const next = dense[Math.min(dense.length - 1, i + 1)];
      const dx = next[0] - prev[0], dy = next[1] - prev[1];
      const len = Math.hypot(dx, dy) || 1;
      const nx = -dy / len, ny = dx / len;
      const [px, py] = dense[i];
      const lx = px - nx * halfWidth, ly = py - ny * halfWidth;
      const rx = px + nx * halfWidth, ry = py + ny * halfWidth;
      verts.push(lx, heightAt(lx, ly) + lift, -ly);
      verts.push(rx, heightAt(rx, ry) + lift, -ry);
      if (i > 0) {
        const b = (i - 1) * 2;
        indices.push(b, b + 1, b + 2, b + 1, b + 3, b + 2);
      }
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3));
    geo.setIndex(indices);
    const mat = new THREE.MeshBasicMaterial({ color, transparent: true, opacity, side: THREE.DoubleSide, depthWrite: false });
    const mesh = new THREE.Mesh(geo, mat);
    mesh.renderOrder = 6;
    editorGroup.add(mesh);
  }

  function addBeacon(wx, wy, color, size = 14, poleH = 42) {
    const h = heightAt(wx, wy);
    const mat = new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.92, depthTest: false });
    const sph = new THREE.Mesh(new THREE.SphereGeometry(size, 12, 10), mat);
    sph.position.set(wx, h + poleH, -wy);
    sph.renderOrder = 9;
    editorGroup.add(sph);
    const poleGeo = new THREE.BufferGeometry().setFromPoints([
      new THREE.Vector3(wx, h + 2, -wy),
      new THREE.Vector3(wx, h + poleH, -wy),
    ]);
    const pole = new THREE.Line(poleGeo, new THREE.LineBasicMaterial({ color, transparent: true, opacity: 0.7, depthTest: false }));
    pole.renderOrder = 8;
    editorGroup.add(pole);
  }

  // Update authentic .W3D ghost placement preview hovering right on the 3D terrain!
  async function syncW3DGhost(ghostSpec) {
    if (!ghostSpec || !ghostSpec.template) {
      if (w3dGhostGroup.children.length) {
        disposeChildren(w3dGhostGroup);
        w3dGhostKey = '';
        dirty = true;
      }
      return;
    }
    const key = `${ghostSpec.template}|${ghostSpec.valid ? 1 : 0}|${(ghostSpec.instances || []).length}`;
    if (key !== w3dGhostKey) {
      w3dGhostKey = key;
      const myReq = ++w3dGhostReq;
      const payload = await fetchModel(ghostSpec.template);
      if (myReq !== w3dGhostReq) return;
      disposeChildren(w3dGhostGroup);
      if (payload && payload.ok) {
        const tintCol = ghostSpec.valid ? new THREE.Color(0x74f584) : new THREE.Color(0xff5b54);
        for (const inst of (ghostSpec.instances || [])) {
          const g = buildModelGroup(payload, inst.scale || 1.0);
          g.traverse((o) => {
            if (o.isMesh && o.material) {
              o.material.transparent = true;
              o.material.opacity = inst.primary ? 0.68 : 0.36;
              o.material.color.lerp(tintCol, ghostSpec.valid ? 0.42 : 0.68);
              o.material.emissive = tintCol.clone().multiplyScalar(ghostSpec.valid ? 0.25 : 0.35);
              o.material.depthWrite = false;
            }
          });
          w3dGhostGroup.add(g);
        }
      }
    }
    // Position & rotate all ghost instances smoothly at 60fps
    const insts = ghostSpec.instances || [];
    for (let i = 0; i < Math.min(insts.length, w3dGhostGroup.children.length); i++) {
      const it = insts[i];
      const child = w3dGhostGroup.children[i];
      const zH = it.z !== undefined ? it.z : heightAt(it.x, it.y);
      child.position.set(it.x, zH + 1.5, -it.y);
      child.rotation.y = it.angle || 0;
    }
    dirty = true;
  }

  function setEditorVisuals(spec) {
    disposeChildren(editorGroup);
    if (!spec) {
      syncW3DGhost(null);
      dirty = true;
      return;
    }
    for (const r of (spec.rings || [])) {
      addTerrainRing(r.x, r.y, r.r, r.color ?? 0xffd666, r.lift ?? 5.5, r.opacity ?? 0.9, !!r.dashed);
    }
    for (const a of (spec.arcs || [])) {
      addTerrainArc(a.x, a.y, a.r, a.a0, a.a1, a.color ?? 0xffd666, a.lift ?? 6.0, a.opacity ?? 0.92);
    }
    for (const l of (spec.lines || [])) {
      addTerrainLine(l.pts, l.color ?? 0xffd666, l.lift ?? 6.0, l.opacity ?? 0.92, !!l.dashed);
    }
    for (const rb of (spec.ribbons || [])) {
      addTerrainRibbon(rb.pts, rb.halfWidth || 50, rb.color ?? 0x74f584, rb.opacity ?? 0.28, rb.lift ?? 4.5);
    }
    for (const b of (spec.beacons || [])) {
      addBeacon(b.x, b.y, b.color ?? 0xffe078, b.size ?? 14, b.poleH ?? 42);
    }
    // Bridge ghost deck boxes + headland approach indicators
    for (const br of (spec.bridges || [])) {
      const dx = br.bx - br.ax, dy = br.by - br.ay;
      const len = Math.hypot(dx, dy);
      if (len < 6) continue;
      const mx = (br.ax + br.bx) * 0.5, my = (br.ay + br.by) * 0.5;
      const bankH = Math.max(
        (scene.water !== null && scene.water !== undefined) ? scene.water + 10 : -999,
        (heightAt(br.ax, br.ay) + heightAt(br.bx, br.by)) * 0.5,
      );
      const col = br.valid ? 0xffe078 : 0xff5a52;
      const deckMat = new THREE.MeshBasicMaterial({ color: col, transparent: true, opacity: br.primary ? 0.52 : 0.28, depthWrite: false });
      const deck = new THREE.Mesh(new THREE.BoxGeometry(br.width || 150, 14, len), deckMat);
      deck.position.set(mx, bankH + 6, -my);
      deck.rotation.y = Math.atan2(-dx / len, dy / len);
      deck.renderOrder = 7;
      editorGroup.add(deck);
      const edgeGeo = new THREE.EdgesGeometry(deck.geometry);
      const edges = new THREE.LineSegments(edgeGeo, new THREE.LineBasicMaterial({ color: col, transparent: true, opacity: 0.95 }));
      edges.position.copy(deck.position);
      edges.rotation.copy(deck.rotation);
      editorGroup.add(edges);
      if (br.headlandA) addTerrainRibbon([br.headlandA, [br.ax, br.ay]], (br.width || 150) * 0.48, 0xe8b962, 0.35, 5.5);
      if (br.headlandB) addTerrainRibbon([[br.bx, br.by], br.headlandB], (br.width || 150) * 0.48, 0xe8b962, 0.35, 5.5);
    }
    syncW3DGhost(spec.w3dGhost || null);
    dirty = true;
  }

  // Real-time 60fps optimistic local vertex deformation while dragging a 3D sculpt brush!
  let flattenTargetZ = null;
  function previewBrushStroke(wx, wy, radius, mode, strength = 0.7, falloff = 'soft', isStart = false) {
    const { step, columns, rows } = scene.mesh;
    const posAttr = ground.geometry.attributes.position;
    if (!posAttr) return;
    if (isStart) flattenTargetZ = heightAt(wx, wy);
    const rMax = Math.max(30, radius);
    const gx0 = Math.max(0, Math.floor(((wx - rMax) / 10 + scene.border) / step));
    const gx1 = Math.min(columns - 1, Math.ceil(((wx + rMax) / 10 + scene.border) / step));
    const gy0 = Math.max(0, Math.floor(((wy - rMax) / 10 + scene.border) / step));
    const gy1 = Math.min(rows - 1, Math.ceil(((wy + rMax) / 10 + scene.border) / step));

    const rate = 6.5 * Math.max(0.2, strength);
    const snapCopy = (mode === 'smooth') ? new Float32Array(heights) : null;
    for (let r = gy0; r <= gy1; r++) {
      const vy = (r * step - scene.border) * 10;
      for (let c = gx0; c <= gx1; c++) {
        const vx = (c * step - scene.border) * 10;
        const d = Math.hypot(vx - wx, vy - wy);
        if (d >= rMax) continue;
        const t = 1.0 - d / rMax;
        const w = falloff === 'flat' ? Math.min(1.0, t * 2.5) : (falloff === 'sharp' ? t * t * t : t * t * (3 - 2 * t));
        const idx = r * columns + c;
        let nh = heights[idx];
        if (mode === 'raise') nh += rate * w;
        else if (mode === 'lower') nh -= rate * w;
        else if (mode === 'mound') nh += rate * 1.45 * w * w;
        else if (mode === 'carve_water') {
          const target = (scene.water !== null && scene.water !== undefined) ? scene.water - 18 : Math.max(4, nh - 25);
          nh = nh + (target - nh) * Math.min(0.6, 0.35 * w * strength);
        } else if (mode === 'flatten' && flattenTargetZ !== null) {
          nh = nh + (flattenTargetZ - nh) * Math.min(0.65, 0.45 * w * strength);
        } else if (mode === 'smooth' && snapCopy && r > 0 && r < rows - 1 && c > 0 && c < columns - 1) {
          const avg = 0.25 * (snapCopy[idx - 1] + snapCopy[idx + 1] + snapCopy[idx - columns] + snapCopy[idx + columns]);
          nh = nh + (avg - nh) * Math.min(0.75, 0.55 * w * strength);
        }
        nh = Math.max(1.0, Math.min(980.0, nh));
        heights[idx] = nh;
        posAttr.setY(idx, nh);
      }
    }
    posAttr.needsUpdate = true;
    ground.geometry.computeVertexNormals();
    dirty = true;
  }

  function resetBrushPreview() {
    const posAttr = ground.geometry.attributes.position;
    if (!posAttr || baseHeights.length !== heights.length) return;
    heights.set(baseHeights);
    for (let i = 0; i < heights.length; i++) posAttr.setY(i, heights[i]);
    posAttr.needsUpdate = true;
    ground.geometry.computeVertexNormals();
    dirty = true;
  }

  // Hot in-place scene reload after any edit — preserves exact camera position, heading, pitch & distance!
  async function reload(newSceneUrl, newDataUrl) {
    const [nextScene, nextBuffer] = await Promise.all([
      fetch(newSceneUrl, { cache: 'no-store' }).then((r) => { if (!r.ok) throw new Error(`3D refresh failed (${r.status})`); return r.json(); }),
      fetch(newDataUrl, { cache: 'no-store' }).then((r) => { if (!r.ok) throw new Error(`3D mesh refresh failed (${r.status})`); return r.arrayBuffer(); }),
    ]);
    scene = nextScene;
    handle.scene = scene;
    heights = new Float32Array(nextBuffer, scene.mesh.offset, scene.mesh.columns * scene.mesh.rows);
    baseHeights = new Float32Array(heights);
    classes = new Uint8Array(nextBuffer, scene.classes.offset, scene.classes.columns * scene.classes.rows);
    heightAt = heightSampler(scene, heights);
    rts.heightAt = heightAt;
    rts.bounds = scene.playable;

    // Update terrain geometry cleanly
    const nextGroundGeo = groundGeometry(scene, heights);
    ground.geometry.dispose();
    ground.geometry = nextGroundGeo;

    // Update class map texture
    classTex.dispose();
    classTex = new THREE.DataTexture(classes, scene.classes.columns, scene.classes.rows, THREE.RedFormat, THREE.UnsignedByteType);
    classTex.minFilter = classTex.magFilter = THREE.NearestFilter;
    classTex.unpackAlignment = 1;
    classTex.needsUpdate = true;
    terrainMat.uniforms.classes.value = classTex;
    terrainMat.uniforms.grid.value.set(scene.classes.columns, scene.classes.rows);
    terrainMat.uniforms.border.value = scene.border;
    terrainMat.uniforms.playable.value.set(...scene.playable);

    // Reload terrain textures ONLY if palette names changed (e.g., Biome Paint or Global Biome Reskin!)
    const nextNames = [...(scene.textures || [])];
    if (nextNames.length !== loadedTexNames.length || nextNames.some((n, i) => n !== loadedTexNames[i])) {
      const nextTex = await loadTextures(nextNames, textureUrl);
      textures.dispose();
      textures = nextTex;
      loadedTexNames = nextNames;
      terrainMat.uniforms.textures.value = textures;
    }

    // Update sun, sky, fog & atmosphere lighting live!
    const nextFogCol = new THREE.Color(...scene.fog.color);
    fogColor.copy(nextFogCol);
    world.background = nextFogCol.clone().lerp(new THREE.Color(0.55, 0.65, 0.78), scene.fog.name === 'underground' ? 0 : 0.35);
    world.fog.color.copy(nextFogCol);
    fogUniforms.fogColor.value.copy(nextFogCol);
    applySun(scene.sun);

    // Rebuild water, objects, roads, bridges, and markers
    rebuildWater();
    disposeChildren(objectsRoot);
    buildObjects(objectsRoot, scene, heightAt, lambert);
    world.remove(markers.group);
    disposeChildren(markers.group);
    markers = buildMarkers(world, scene, heightAt, lambert);

    rts.apply();
    fogFor(rts.distance);
    dirty = true;
  }

  function setOverlay(urlOrNull, strength = 0.56) {
    if (!urlOrNull) {
      terrainMat.uniforms.overlayTex.value = emptyOverlay;
      terrainMat.uniforms.overlayAmt.value = 0.0;
      if (overlayTexture) { overlayTexture.dispose(); overlayTexture = null; }
      dirty = true;
      return;
    }
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => {
      const tex = new THREE.Texture(img);
      tex.flipY = true;
      tex.minFilter = THREE.LinearFilter;
      tex.magFilter = THREE.LinearFilter;
      tex.needsUpdate = true;
      if (overlayTexture) overlayTexture.dispose();
      overlayTexture = tex;
      terrainMat.uniforms.overlayTex.value = tex;
      terrainMat.uniforms.overlayAmt.value = strength;
      dirty = true;
    };
    img.src = urlOrNull;
  }

  function setGrid(on) {
    terrainMat.uniforms.gridAmt.value = on ? 1.0 : 0.0;
    dirty = true;
  }

  function getCamera() {
    const rect = canvas.getBoundingClientRect();
    const aspect = camera.aspect || (rect.width / Math.max(1, rect.height)) || 1.6;
    const hfovDeg = 2 * Math.atan(Math.tan((camera.fov * Math.PI) / 360) * aspect) * 180 / Math.PI;
    const headingDeg = (((rts.heading * 180) / Math.PI) % 360 + 360) % 360;
    const elevDeg = (rts.pitch * 180) / Math.PI;
    return {
      target: rts.lastTarget ? [...rts.lastTarget] : [rts.target.x, rts.target.y, heightAt(rts.target.x, rts.target.y)],
      eye: rts.lastEye ? [...rts.lastEye] : null,
      distance: Math.round(rts.distance * 10) / 10,
      elevation: Math.round(elevDeg * 100) / 100,
      heading: Math.round(headingDeg * 100) / 100,
      fov: Math.round(hfovDeg * 100) / 100,
      aspect,
    };
  }

  function captureDataUrl() {
    const prevEd = editorGroup.visible;
    const prevGhost = w3dGhostGroup.visible;
    editorGroup.visible = false;
    w3dGhostGroup.visible = false;
    renderer.render(world, camera);
    let url = '';
    try { url = canvas.toDataURL('image/jpeg', 0.9); } catch (_) {}
    editorGroup.visible = prevEd;
    w3dGhostGroup.visible = prevGhost;
    renderer.render(world, camera);
    return url;
  }

  const resize = () => {
    const w = container.clientWidth, h = container.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    dirty = true;
  };
  const observer = new ResizeObserver(resize);
  observer.observe(container);
  resize();

  let running = false, last = 0, frame = 0;
  const loop = (t) => {
    if (!running) return;
    frame = requestAnimationFrame(loop);
    const dt = Math.min((t - last) / 1000 || 0, 0.1);
    last = t;
    rts.tick(dt);
    if (live.on) liveSendCamera();
    if (live.showing) { if (dirty) { liveRender(); dirty = false; } return; }
    if (water || pools.length) { waterUniforms.time.value = t / 1000; dirty = true; }
    if (dirty) { renderer.render(world, camera); dirty = false; }
  };

  const handle = {
    scene,
    canvas,
    show() { if (!running) { running = true; last = performance.now(); resize(); frame = requestAnimationFrame(loop); } },
    hide() { running = false; cancelAnimationFrame(frame); },
    reset() { rts.reset(); },
    focusBase(n) { rts.onBase(n); },
    setPreset(name) { rts.setPreset(name); },
    getCamera,
    setCameraView({ target, distance, elevation, heading }) {
      if (target && target.length >= 2) rts.target.set(target[0], target[1]);
      if (distance) rts.distance = distance;
      if (elevation !== undefined) rts.pitch = (elevation * Math.PI) / 180;
      if (heading !== undefined) rts.heading = (heading * Math.PI) / 180;
      rts.apply();
    },
    view(x, y, distance, headingDeg, pitchDeg) {
      rts.target.set(x, y); rts.distance = distance;
      rts.heading = headingDeg * Math.PI / 180; rts.pitch = pitchDeg * Math.PI / 180; rts.apply();
      renderer.render(world, camera);
    },
    setEditorMode(on, callbacks = null) {
      rts.editorMode = !!on;
      rts.toolCallbacks = callbacks;
      if (!on) {
        rts.cameraOnly = false;
        setEditorVisuals(null);
        help.textContent = 'Drag to move - right-drag to turn - wheel to zoom - WASD/arrows, Q/E - 1-8 jump to a base - Home resets';
      } else {
        help.textContent = 'Left-click/drag: active tool · Right-drag: orbit · Middle/Space+drag or WASD: pan · Wheel: zoom · Shift+Wheel or [/]: size · Q/E: rotate · T: top-down';
      }
      dirty = true;
    },
    setCameraOnly(on) {
      rts.cameraOnly = !!on;
      canvas.classList.toggle('pan-cursor', !!on);
    },
    isCameraOnly() { return rts.cameraOnly; },
    pickGround,
    pickEditableObject,
    previewSun(sun) { applySun(sun || scene.sun); },
    heightAt(x, y) { return heightAt(x, y); },
    setEditorVisuals,
    previewBrushStroke,
    resetBrushPreview,
    reload,
    setOverlay,
    setGrid,
    captureDataUrl,
    liveOpen,
    liveClose,
    liveTest,
    liveHold,
    isTesting() { return test.on; },
    testKey(key) { testInput({ kind: 'key', key, pressed: true }, null); },
    isLive() { return live.on; },
    dispose() {
      liveClose();
      handle.hide();
      observer.disconnect();
      disposeChildren(editorGroup);
      disposeChildren(w3dGhostGroup);
      world.traverse((o) => { o.geometry?.dispose?.(); });
      materials.forEach((m) => m.dispose());
      waterMat.dispose();
      terrainMat.dispose(); textures.dispose(); classTex.dispose(); emptyOverlay.dispose();
      if (overlayTexture) overlayTexture.dispose();
      renderer.dispose();
      container.replaceChildren();
    },
  };
  handle.show();
  return handle;
}
