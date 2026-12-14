// The 3D view of a forged map (the "3D" tab): the map's ground with the
// game's own terrain textures, its water, light and fog, and its bases,
// lairs, sites, buildings, trees and rocks as simple shapes - drawn in the
// page with WebGL (three.js, vendored under vendor/three, MIT licence).
//
// The scene comes from the server (companion/scene3d.py, built from the
// map's own .map file); the terrain textures are the player's own game
// files, served from the app's cache (/api/terrain-textures/<name>.jpg).
// Nothing here talks to the network beyond this app's own server.
//
// Kept light so it runs smoothly on integrated graphics: one ground mesh
// (<= ~512 x 512 vertices), one water mesh, one instanced mesh per object
// shape, no shadows, no per-frame allocation, and the render loop runs only
// while the 3D tab is on screen.
//
// Coordinates: the game's world is X east, Y north, Z up (10 units per
// cell, origin at the playable area's south-west corner). three.js is Y up,
// so the world (x, y, z) is drawn at (x, z, -y): north is -Z.

import * as THREE from './vendor/three/three.module.js';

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
// show long stretched streaks.
const TERRAIN_FRAG = `
  precision highp float;
  precision highp sampler2DArray;
  uniform sampler2D classes;           // the texture index of each cell (R channel, nearest)
  uniform sampler2DArray textures;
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
    // A small wander in where the cells' edges fall, so a patch of snow or
    // rock frays like the game's blend tiles instead of showing the grid.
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
    // The border the game shows beyond the playable area: darker.
    vec2 p = vWorld.xy;
    float out_ = max(max(-p.x, p.x - playable.x), max(-p.y, p.y - playable.y));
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

// Deeper water is darker and less clear; a soft moving glint where the sun
// catches it.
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
      data.fill(120, i * TEX * TEX * 4, (i + 1) * TEX * TEX * 4);       // a missing texture: plain mid-grey-green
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
      // Only quads that touch water: a sea map keeps its triangles, a dry one has none.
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

// One instanced mesh of `geometry` per list of [x, y, scaleXZ, scaleY, angle, colour].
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

// Deterministic jitter (same map, same look): a hash of a position.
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
  // A unit geometry whose base sits at y = 0 (so scale.y is its height).
  const based = (geo) => { geo.computeBoundingBox(); geo.translate(0, -geo.boundingBox.min.y, 0); return geo; };
  const cone = based(new THREE.ConeGeometry(1, 1, 7));
  const ball = based(new THREE.IcosahedronGeometry(1, 1));
  const trunk = based(new THREE.CylinderGeometry(0.5, 0.7, 1, 5));
  const lump = based(new THREE.IcosahedronGeometry(1, 0));
  const rock = based(new THREE.DodecahedronGeometry(1, 0));
  const box = based(new THREE.BoxGeometry(1, 1, 1));
  const roof = based(new THREE.ConeGeometry(0.75, 1, 4).rotateY(Math.PI / 4));
  const tent = based(new THREE.ConeGeometry(1, 1, 5));

  // Trees: crowns by species shape, trunks for all.
  const crowns = { 0: [], 1: [], 3: [] }, trunks = [];
  for (const [x, y, r, shape] of scene.trees) {
    // The catalog's radius is the tree's footprint, wider than it looks from
    // above: about 0.7 of it matches the game's trees (checked against OpenBFME).
    const j = jitter(x, y), size = Math.max(r, 20) * (0.6 + 0.2 * j);
    const green = [0x2f5a2a, 0x3b6b30, 0x2b4f2c, 0x456f34][Math.floor(j * 4)];
    if (shape === 0) {                         // conifer: a tall cone on a short trunk
      crowns[0].push([x, y, size * 0.55, size * 2.4, j * 6.28, shade(0x284b2a, 0.85 + 0.3 * j), 0.12]);
      trunks.push([x, y, size * 0.09, size * 0.5, 0, 0x4a3a2a]);
    } else if (shape === 1) {                  // broadleaf: a round crown
      crowns[1].push([x, y, size * 0.75, size * 1.25, j * 6.28, shade(green, 0.9 + 0.25 * j), 0.55]);
      trunks.push([x, y, size * 0.1, size * 1.0, 0, 0x4d3b28]);
    } else if (shape === 3) {                  // tall: a small crown high up
      crowns[3].push([x, y, size * 0.5, size * 0.8, j * 6.28, shade(0x6f8a3c, 0.9 + 0.2 * j), 2.6]);
      trunks.push([x, y, size * 0.08, size * 2.4, 0, 0x8a7a62]);
    } else {                                   // dead or bare: the trunk alone
      trunks.push([x, y, size * 0.1, size * 1.6, 0, 0x3d342b]);
    }
  }
  add(instanced(cone, lambert(), crowns[0], heightAt));
  add(instanced(ball, lambert(), crowns[1], heightAt));
  add(instanced(ball, lambert(), crowns[3], heightAt));
  add(instanced(trunk, lambert(), trunks, heightAt));
  add(instanced(lump, lambert(), scene.shrubs.map(([x, y, r]) => {
    const j = jitter(x, y, 1);
    return [x, y, r * 0.9, r * 0.7, j * 6.28, shade(0x4a6a32, 0.75 + 0.4 * j)];
  }), heightAt, -2));
  add(instanced(rock, lambert(), scene.rocks.map(([x, y, r, a]) => {
    const j = jitter(x, y, 2);
    return [x, y, r * 0.8, r * (0.45 + 0.3 * j), a + j, shade(0x8a8680, 0.75 + 0.35 * j)];
  }), heightAt, -3));

  // Buildings by kind: houses with roofs, camps' tents, grey ruins and monuments.
  const walls = [], roofs = [], tents = [], stone = [];
  for (const [x, y, a, r, k] of scene.buildings) {
    const s = Math.min(r, 90);
    if (k === 0) {                    // house
      walls.push([x, y, s * 1.1, s * 0.7, a, 0xb9a988]);
      roofs.push([x, y, s * 1.15, s * 0.6, a, 0x7a4a2c, 1.15]);
    } else if (k === 1) {             // camp
      tents.push([x, y, s * 0.8, s * 0.9, a, 0x9a8466]);
    } else {                          // ruins, monuments
      stone.push([x, y, s * (k === 2 ? 1.2 : 0.6), s * (k === 2 ? 0.45 : 1.4), a, k === 2 ? 0x9b958a : 0xb8b2a4]);
    }
  }
  add(instanced(box, lambert(), walls, heightAt, -2));
  add(instanced(roof, lambert(), roofs.map((r) => { const v = [...r]; v[6] = 0; return v; }), heightAt, 0));
  // Roofs sit on the walls: lift each by its wall's height.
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

  // Bridges (all 7 verified BFME2 walk-on-top bridge styles):
  // Oriented to exact world angle (-sin(angle), cos(angle)) along Three.js -Z, seated at bank deckZ.
  const bridges = scene.bridges || [];
  if (bridges.length) {
    // Palettes per bridge style: 0=IronHills, 1=Shire, 2=Rivendell, 3=GondorIthilien, 4=Elven, 5=Timber, 6=MordorLava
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
        // Arched bridge (Shire, Gondor Ithilien, Rivendell, Elven, Timber, Mordor Lava)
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
        // Iron Hills stone roadway with beveled entry ramps.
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

      // Twin side parapet walls + entrance bollards + mid-span buttress posts.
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

      // Sturdy transverse support piers anchored down into the waterbed / chasm below.
      const pierW = wid * 0.88;
      const pierThick = Math.max(16, len * 0.08);
      for (const sz of (len < 300 ? [-0.26, 0.26] : [-0.24, 0.24])) {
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

// Markers: what a player looks for - bases (a fortress in the player's
// colour), lairs, capturable sites and farm sites.
function buildMarkers(root, scene, heightAt, lambert) {
  const labels = [];
  const group = new THREE.Group();
  root.add(group);
  const flat = (color, opacity) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity, depthWrite: false });
  for (const s of scene.starts) {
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
  const farms = instanced(pad, flat(0xe8c230, 0.55), scene.farms.map(([x, y]) => [x, y, 1, 1, 0]), heightAt, 2);
  if (farms) group.add(farms);
  const gem = new THREE.OctahedronGeometry(22, 0);
  for (const l of scene.lairs) {
    const h = heightAt(l.x, l.y);
    const m = new THREE.Mesh(gem, lambert(0xd03a2e));
    m.position.set(l.x, h + 70, -l.y);
    group.add(m);
    labels.push({ x: l.x, y: l.y, z: h + 70, text: l.name.replace(/([a-z])([A-Z])/g, '$1 $2'), color: '#e0604c' });
  }
  for (const s of scene.sites) {
    const h = heightAt(s.x, s.y);
    const m = new THREE.Mesh(new THREE.CylinderGeometry(18, 18, 60, 10), lambert(0xf2f0e8));
    m.position.set(s.x, h + 30, -s.y);
    group.add(m);
    const top = new THREE.Mesh(new THREE.ConeGeometry(24, 30, 10), lambert(0x3d6fc4));
    top.position.set(s.x, h + 75, -s.y);
    group.add(top);
    labels.push({ x: s.x, y: s.y, z: h + 80, text: s.name.replace(/([a-z])([A-Z])/g, '$1 $2'), color: '#9fc3ff' });
  }
  return { group, labels };
}

// An RTS camera like the game's: it looks at a point on the ground from a
// distance, turned by heading and tilted by pitch. Drag to pan, right-drag
// (or Shift+drag) to turn and tilt, wheel to zoom; WASD/arrows pan, Q/E
// turn, +/- zoom, Home resets, 1-8 jump to a base.
class RtsCamera {
  constructor(camera, dom, bounds, heightAt, onChange) {
    Object.assign(this, { camera, dom, bounds, heightAt, onChange });
    this.keys = new Set();
    this.reset();
    this.bind();
  }

  reset() {
    const [w, h] = this.bounds;
    this.target = new THREE.Vector2(w / 2, h / 2);
    this.heading = 0;                    // 0 looks north
    this.pitch = 0.95;                   // radians above the horizon (~54 degrees)
    this.distance = Math.max(w, h) * 1.05;
    this.apply();
  }

  focus(x, y, distance = 1500) {
    this.target.set(x, y);
    this.distance = distance;
    this.pitch = 0.82;
    this.apply();
  }

  apply() {
    const [w, h] = this.bounds;
    this.target.x = Math.min(Math.max(this.target.x, -200), w + 200);
    this.target.y = Math.min(Math.max(this.target.y, -200), h + 200);
    this.distance = Math.min(Math.max(this.distance, 250), Math.max(w, h) * 1.8);
    this.pitch = Math.min(Math.max(this.pitch, 0.25), 1.45);
    const ground = this.heightAt(this.target.x, this.target.y);
    const horiz = Math.cos(this.pitch) * this.distance;
    // The camera stands behind the target, facing `heading`.
    const ex = this.target.x - Math.sin(this.heading) * horiz;
    const ey = this.target.y - Math.cos(this.heading) * horiz;
    let ez = ground + Math.sin(this.pitch) * this.distance;
    ez = Math.max(ez, this.heightAt(ex, ey) + 40);          // never under a hill
    this.camera.position.copy(toThree([ex, ey, ez]));
    this.camera.lookAt(toThree([this.target.x, this.target.y, ground]));
    this.camera.near = Math.max(5, this.distance / 200);
    this.camera.far = this.distance * 6 + 20000;
    this.camera.updateProjectionMatrix();
    this.onChange();
  }

  pan(dx, dy) {                          // screen-relative, in world units
    const s = Math.sin(this.heading), c = Math.cos(this.heading);
    this.target.x += dx * c + dy * s;
    this.target.y += -dx * s + dy * c;
    this.apply();
  }

  bind() {
    const dom = this.dom;
    let drag = null;
    dom.addEventListener('contextmenu', (e) => e.preventDefault());
    dom.addEventListener('pointerdown', (e) => {
      dom.focus();
      drag = { x: e.clientX, y: e.clientY, turn: e.button === 2 || e.shiftKey || e.button === 1 };
      dom.setPointerCapture(e.pointerId);
    });
    dom.addEventListener('pointermove', (e) => {
      if (!drag) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      drag.x = e.clientX; drag.y = e.clientY;
      if (drag.turn) {
        this.heading += dx * 0.006;
        this.pitch += dy * 0.004;
        this.apply();
      } else {
        const k = this.distance / dom.clientHeight * 1.1;
        this.pan(-dx * k, dy * k);
      }
    });
    const end = () => { drag = null; };
    dom.addEventListener('pointerup', end);
    dom.addEventListener('pointercancel', end);
    dom.addEventListener('wheel', (e) => {
      e.preventDefault();
      this.distance *= Math.exp(e.deltaY * 0.0012);
      this.apply();
    }, { passive: false });
    dom.addEventListener('keydown', (e) => {
      // Keys belong to the view while it has focus (the page's own arrow
      // keys step through earlier maps otherwise). Escape still reaches the
      // page: it leaves Full window.
      if (e.key === 'Escape') return;
      e.stopPropagation();
      if (e.key === 'Home') { this.reset(); e.preventDefault(); return; }
      if (/^[1-8]$/.test(e.key) && this.onBase) { this.onBase(Number(e.key)); return; }
      this.keys.add(e.key.toLowerCase());
      if (e.key.startsWith('Arrow')) e.preventDefault();
    });
    dom.addEventListener('keyup', (e) => { e.stopPropagation(); this.keys.delete(e.key.toLowerCase()); });
    dom.addEventListener('blur', () => this.keys.clear());
  }

  tick(dt) {                             // held keys move the camera smoothly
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

// Open the view in `container`. Returns a handle: show(), hide(),
// reset(), focusBase(n), dispose(). Throws (with a plain-words message)
// if WebGL 2 isn't available.
export async function open(container, sceneUrl, dataUrl, textureUrl, { onProgress } = {}) {
  const probe = document.createElement('canvas');
  if (!probe.getContext('webgl2')) throw new Error('This PC\'s browser engine has no WebGL 2, so the 3D view can\'t be drawn here. The plan above shows the map from above.');
  onProgress?.('Reading the map...');
  const [scene, buffer] = await Promise.all([
    fetch(sceneUrl).then((r) => { if (!r.ok) throw new Error(`The map's 3D scene couldn't be made (${r.status}).`); return r.json(); }),
    fetch(dataUrl).then((r) => { if (!r.ok) throw new Error(`The map's 3D scene couldn't be read (${r.status}).`); return r.arrayBuffer(); }),
  ]);
  const heights = new Float32Array(buffer, scene.mesh.offset, scene.mesh.columns * scene.mesh.rows);
  const classes = new Uint8Array(buffer, scene.classes.offset, scene.classes.columns * scene.classes.rows);
  const heightAt = heightSampler(scene, heights);
  onProgress?.('Loading the game\'s terrain textures...');
  const textures = await loadTextures(scene.textures, textureUrl);

  const renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
  renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  const canvas = renderer.domElement;
  canvas.tabIndex = 0;
  canvas.className = 'view3d-canvas';
  container.appendChild(canvas);

  const world = new THREE.Scene();
  const fogColor = new THREE.Color(...scene.fog.color);
  world.background = fogColor.clone().lerp(new THREE.Color(0.55, 0.65, 0.78), scene.fog.name === 'underground' ? 0 : 0.35);
  const camera = new THREE.PerspectiveCamera(42, 1, 10, 50000);

  const sunWorld = scene.sun.terrain.direction;                  // the way the light travels (z down)
  const toSun = toThree(sunWorld).multiplyScalar(-1).normalize();
  const classTex = new THREE.DataTexture(classes, scene.classes.columns, scene.classes.rows, THREE.RedFormat, THREE.UnsignedByteType);
  classTex.minFilter = classTex.magFilter = THREE.NearestFilter;
  classTex.unpackAlignment = 1;                                 // rows of any width
  classTex.needsUpdate = true;
  const fogUniforms = { fogColor: { value: fogColor }, fogNear: { value: scene.fog.near }, fogFar: { value: scene.fog.far } };
  const terrainMat = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3,
    vertexShader: TERRAIN_VERT,
    fragmentShader: TERRAIN_FRAG,
    uniforms: {
      classes: { value: classTex }, textures: { value: textures },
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
    time: { value: 0 }, sunDir: { value: toSun },
    diffuse: { value: new THREE.Color(...scene.sun.terrain.diffuse) },
    ambient: { value: new THREE.Color(...scene.sun.terrain.ambient) }, ...fogUniforms,
  };
  if (scene.water !== null && scene.water !== undefined) {
    const geo = waterGeometry(scene, heights, scene.water);
    if (geo) {
      water = new THREE.Mesh(geo, new THREE.ShaderMaterial({
        glslVersion: THREE.GLSL3, vertexShader: WATER_VERT, fragmentShader: WATER_FRAG,
        uniforms: waterUniforms, transparent: true, depthWrite: false,
      }));
      water.renderOrder = 2;
      world.add(water);
    }
  }

  // Objects: lit by the map's object light (its sun and ambient).
  const objSun = new THREE.DirectionalLight(new THREE.Color(...scene.sun.objects.diffuse), Math.PI * 1.3);
  objSun.position.copy(toThree(scene.sun.objects.direction).multiplyScalar(-1));
  world.add(objSun);
  world.add(new THREE.AmbientLight(new THREE.Color(...scene.sun.objects.ambient), Math.PI * 1.4));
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
  const markers = buildMarkers(world, scene, heightAt, lambert);

  // Hover labels for bases, lairs and sites (nearest marker under the pointer).
  const tip = document.createElement('div');
  tip.className = 'view3d-tip hidden';
  container.appendChild(tip);
  const help = document.createElement('div');
  help.className = 'view3d-help';
  help.textContent = 'Drag to move - right-drag to turn - wheel to zoom - WASD/arrows, Q/E - 1-8 jump to a base - Home resets';
  container.appendChild(help);

  let dirty = true;
  // The weather's fog is set for the game's close camera: pushed out as the
  // view zooms out, so an overview keeps the mood without washing out.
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
    const s = scene.starts.find((b) => b.n === n);
    if (s) rts.focus(s.x, s.y);
  };
  const v = new THREE.Vector3();
  canvas.addEventListener('pointermove', (e) => {
    const rect = canvas.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    let best = null, bestD = 18 * 18;
    for (const l of markers.labels) {
      v.copy(toThree([l.x, l.y, l.z])).project(camera);
      if (v.z > 1) continue;
      const sx = (v.x + 1) / 2 * rect.width, sy = (1 - v.y) / 2 * rect.height;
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
    if (water) { waterUniforms.time.value = t / 1000; dirty = true; }
    if (dirty) { renderer.render(world, camera); dirty = false; }
  };
  const handle = {
    scene,
    canvas,
    show() { if (!running) { running = true; last = performance.now(); resize(); frame = requestAnimationFrame(loop); } },
    hide() { running = false; cancelAnimationFrame(frame); },
    reset() { rts.reset(); },
    focusBase(n) { rts.onBase(n); },
    view(x, y, distance, headingDeg, pitchDeg) {            // for tests and screenshots
      rts.target.set(x, y); rts.distance = distance;
      rts.heading = headingDeg * Math.PI / 180; rts.pitch = pitchDeg * Math.PI / 180; rts.apply();
      renderer.render(world, camera);
    },
    dispose() {
      handle.hide();
      observer.disconnect();
      world.traverse((o) => { o.geometry?.dispose?.(); });
      materials.forEach((m) => m.dispose());
      terrainMat.dispose(); textures.dispose(); classTex.dispose();
      renderer.dispose();
      container.replaceChildren();
    },
  };
  handle.show();
  return handle;
}
