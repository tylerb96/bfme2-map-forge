// Interactive 3D W3D Asset & Multi-Piece Scene Diorama Previewer for Studio Map Editor.
// Renders real BFME2 .W3D models & .DDS/.TGA textures extracted read-only via /api/editor/asset3d/*
// inside a lightweight single-context Three.js turntable stage.
import * as THREE from './vendor/three/three.module.js';

THREE.ColorManagement.enabled = false;

const modelCache = new Map();
const sceneCache = new Map();
const texCache = new Map();
const texLoader = new THREE.TextureLoader();

function b64ToBytes(b64) {
  const bin = atob(b64);
  const len = bin.length;
  const bytes = new Uint8Array(len);
  for (let i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i);
  return bytes;
}

function getTexture(name) {
  if (!name) return null;
  if (texCache.has(name)) return texCache.get(name);
  const url = `/api/editor/asset3d-tex/${encodeURIComponent(name)}`;
  const tex = texLoader.load(url);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.flipY = true;
  tex.anisotropy = 4;
  texCache.set(name, tex);
  return tex;
}

function buildModelGroup(payload, extraScale = 1.0) {
  const root = new THREE.Group();
  const baseScale = (payload.scale || 1.0) * (extraScale || 1.0);
  const parts = payload.parts || [];

  for (const part of parts) {
    const posBytes = b64ToBytes(part.positions);
    const nrmBytes = b64ToBytes(part.normals);
    const uvBytes = b64ToBytes(part.uv);
    const idxBytes = b64ToBytes(part.indices);

    const srcPos = new Float32Array(posBytes.buffer, posBytes.byteOffset, posBytes.byteLength / 4);
    const srcNrm = new Float32Array(nrmBytes.buffer, nrmBytes.byteOffset, nrmBytes.byteLength / 4);
    const srcUv = new Float32Array(uvBytes.buffer, uvBytes.byteOffset, uvBytes.byteLength / 4);
    const srcIdx = new Uint32Array(idxBytes.buffer, idxBytes.byteOffset, idxBytes.byteLength / 4);

    // Convert BFME2 Z-up (x, y, z) -> Three.js Y-up (x, z, -y)
    const vcount = srcPos.length / 3;
    const pos = new Float32Array(srcPos.length);
    const nrm = new Float32Array(srcNrm.length);
    let hasNormals = false;
    for (let i = 0; i < vcount; i++) {
      const k = i * 3;
      pos[k] = srcPos[k] * baseScale;
      pos[k + 1] = srcPos[k + 2] * baseScale;
      pos[k + 2] = -srcPos[k + 1] * baseScale;

      const nx = srcNrm[k], ny = srcNrm[k + 1], nz = srcNrm[k + 2];
      if (nx * nx + ny * ny + nz * nz > 1e-5) hasNormals = true;
      nrm[k] = nx;
      nrm[k + 1] = nz;
      nrm[k + 2] = -ny;
    }

    const geom = new THREE.BufferGeometry();
    geom.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    if (hasNormals) geom.setAttribute('normal', new THREE.BufferAttribute(nrm, 3));
    if (srcUv.length === vcount * 2) {
      geom.setAttribute('uv', new THREE.BufferAttribute(srcUv, 2));
    }
    geom.setIndex(new THREE.BufferAttribute(srcIdx, 1));
    if (!hasNormals) geom.computeVertexNormals();

    const map = part.texture ? getTexture(part.texture) : null;
    const diff = part.diffuse || [1, 1, 1];
    const col = map
      ? new THREE.Color(1, 1, 1)
      : new THREE.Color(
        Math.max(0.35, diff[0]),
        Math.max(0.32, diff[1]),
        Math.max(0.28, diff[2]),
      );

    const isAlphaTest = part.mode === 'alphatest' || payload.tree;
    const isBlend = part.mode === 'blend' || part.mode === 'additive' || (part.opacity !== undefined && part.opacity < 0.96);

    const mat = new THREE.MeshStandardMaterial({
      color: col,
      map: map || null,
      roughness: payload.tree ? 0.88 : 0.72,
      metalness: 0.08,
      side: part.two_sided ? THREE.DoubleSide : THREE.FrontSide,
      alphaTest: isAlphaTest ? 0.42 : 0,
      transparent: isBlend && !isAlphaTest,
      opacity: part.opacity !== undefined ? Math.max(0.25, part.opacity) : 1.0,
    });
    if (part.mode === 'additive') {
      mat.blending = THREE.AdditiveBlending;
      mat.depthWrite = false;
    }

    const mesh = new THREE.Mesh(geom, mat);
    root.add(mesh);
  }
  return root;
}

function buildFallbackGroup(hint) {
  const g = new THREE.Group();
  const h = String(hint || '').toLowerCase();
  const mat = new THREE.MeshStandardMaterial({ color: 0xc9963b, roughness: 0.55, metalness: 0.2 });
  const stone = new THREE.MeshStandardMaterial({ color: 0x7c7468, roughness: 0.8, metalness: 0.08 });
  if (h.includes('bridge')) {
    const deck = new THREE.Mesh(new THREE.BoxGeometry(16, 2.2, 46), stone);
    deck.position.y = 5;
    const wallL = new THREE.Mesh(new THREE.BoxGeometry(1.4, 3.6, 46), mat);
    wallL.position.set(-7.3, 7, 0);
    const wallR = wallL.clone();
    wallR.position.x = 7.3;
    g.add(deck, wallL, wallR);
  } else if (h.includes('tree')) {
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(1.5, 2.2, 14, 8), new THREE.MeshStandardMaterial({ color: 0x5c3e24, roughness: 0.9 }));
    trunk.position.y = 7;
    const crown = new THREE.Mesh(new THREE.ConeGeometry(9, 18, 9), new THREE.MeshStandardMaterial({ color: 0x3b6e34, roughness: 0.85 }));
    crown.position.y = 19;
    g.add(trunk, crown);
  } else {
    const base = new THREE.Mesh(new THREE.CylinderGeometry(11, 13, 8, 8), stone);
    base.position.y = 4;
    const roof = new THREE.Mesh(new THREE.ConeGeometry(12, 9, 8), mat);
    roof.position.y = 12.5;
    g.add(base, roof);
  }
  return g;
}

function disposeGroup(group) {
  if (!group) return;
  group.traverse((obj) => {
    if (obj.geometry) obj.geometry.dispose();
    if (obj.material) {
      if (Array.isArray(obj.material)) obj.material.forEach((m) => m.dispose());
      else obj.material.dispose();
    }
  });
}

async function fetchModel(template) {
  const key = String(template || '').trim();
  if (!key) return { ok: false, reason: 'No template' };
  if (modelCache.has(key)) return modelCache.get(key);
  try {
    const res = await fetch(`/api/editor/asset3d/${encodeURIComponent(key)}`);
    if (!res.ok) return { ok: false, reason: `HTTP ${res.status}` };
    const data = await res.json();
    if (data && data.ok) modelCache.set(key, data);
    return data;
  } catch (err) {
    return { ok: false, reason: String(err) };
  }
}

async function fetchScene(params) {
  const qs = new URLSearchParams(params).toString();
  const useCache = !params.group_id;
  if (useCache && sceneCache.has(qs)) return sceneCache.get(qs);
  try {
    const res = await fetch(`/api/editor/scene3d-preview?${qs}`);
    if (!res.ok) return { ok: false, reason: `HTTP ${res.status}` };
    const data = await res.json();
    if (useCache && data && data.ok) sceneCache.set(qs, data);
    return data;
  } catch (err) {
    return { ok: false, reason: String(err) };
  }
}

export function mountAssetPreview({ stageEl, titleEl, metaEl, statusEl }) {
  if (!stageEl) return null;

  let renderer = null;
  let webglFailed = false;
  try {
    renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: false });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setClearColor(0x000000, 0);
    stageEl.innerHTML = '';
    stageEl.appendChild(renderer.domElement);
  } catch (_) {
    webglFailed = true;
    stageEl.innerHTML = '<div class="ed-3d-fallback">3D WebGL preview unavailable on this GPU</div>';
  }

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(36, 1.6, 0.5, 8000);

  // Bright warm forge 3-point studio lighting so textures & stone/wood details pop clearly
  const hemi = new THREE.HemisphereLight(0xfff4e0, 0x453a2e, 1.35);
  scene.add(hemi);
  const keyLight = new THREE.DirectionalLight(0xfff4dc, 1.75);
  keyLight.position.set(160, 240, 180);
  scene.add(keyLight);
  const rimLight = new THREE.DirectionalLight(0x9ac4f0, 0.85);
  rimLight.position.set(-180, 130, -160);
  scene.add(rimLight);
  const fillLight = new THREE.DirectionalLight(0xe6b26e, 0.55);
  fillLight.position.set(0, 60, -180);
  scene.add(fillLight);

  // Subtle circular hammered-stone turntable pedestal
  const pedestal = new THREE.Group();
  const discGeom = new THREE.CylinderGeometry(1, 1.06, 0.08, 40);
  const discMat = new THREE.MeshStandardMaterial({ color: 0x241d15, roughness: 0.88, metalness: 0.12 });
  const disc = new THREE.Mesh(discGeom, discMat);
  disc.position.y = -0.04;
  pedestal.add(disc);
  const ringGeom = new THREE.RingGeometry(0.96, 1.02, 48);
  const ringMat = new THREE.MeshBasicMaterial({ color: 0xc98f2e, side: THREE.DoubleSide, transparent: true, opacity: 0.45 });
  const ring = new THREE.Mesh(ringGeom, ringMat);
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 0.005;
  pedestal.add(ring);
  scene.add(pedestal);

  const pivot = new THREE.Group();
  scene.add(pivot);

  let activeContent = null;
  let reqSeq = 0;
  let lastKey = '';
  let spinning = true;
  let paused = false;
  let rafId = 0;

  // Interactive orbit state
  let yaw = 0.62;
  let pitch = 0.46;
  let dist = 120;
  let baseDist = 120;
  let targetY = 18;
  let userYawOffset = 0;
  let dragging = false;
  let lastX = 0;
  let lastY = 0;

  function resize() {
    if (!renderer) return;
    const w = Math.max(120, Math.round(stageEl.clientWidth || 280));
    const h = Math.max(100, Math.round(stageEl.clientHeight || 168));
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }

  const ro = typeof ResizeObserver !== 'undefined' ? new ResizeObserver(resize) : null;
  if (ro) ro.observe(stageEl);
  resize();

  function updateCamera() {
    const cp = Math.cos(pitch);
    const sp = Math.sin(pitch);
    const effYaw = yaw + userYawOffset;
    camera.position.set(
      Math.sin(effYaw) * cp * dist,
      targetY + sp * dist,
      Math.cos(effYaw) * cp * dist,
    );
    camera.lookAt(0, targetY, 0);
  }

  function frameObject(group) {
    const box = new THREE.Box3().setFromObject(group);
    if (box.isEmpty()) {
      baseDist = dist = 90;
      targetY = 12;
      pedestal.scale.set(28, 28, 28);
      return;
    }
    const size = new THREE.Vector3();
    const center = new THREE.Vector3();
    box.getSize(size);
    box.getCenter(center);

    // Re-center XZ at origin and rest bottom cleanly on the pedestal (y = 0)
    group.position.x -= center.x;
    group.position.z -= center.z;
    group.position.y -= box.min.y;

    const maxHoriz = Math.max(size.x, size.z, 8);
    const maxDim = Math.max(size.x, size.y, size.z, 12);
    const radius = Math.max(8, Math.hypot(size.x, size.y, size.z) * 0.5);

    targetY = size.y * 0.44;
    const fovRad = (camera.fov * Math.PI) / 180;
    baseDist = Math.max(16, (radius / Math.sin(fovRad * 0.5)) * 0.94);
    dist = baseDist;
    camera.near = Math.max(0.2, baseDist * 0.01);
    camera.far = Math.max(2000, baseDist * 18);
    camera.updateProjectionMatrix();

    const pedR = Math.max(maxHoriz * 0.66, maxDim * 0.42);
    pedestal.scale.set(pedR, Math.max(1, pedR * 0.18), pedR);
    updateCamera();
  }

  function setContent(group, title, meta, status) {
    if (activeContent) {
      pivot.remove(activeContent);
      disposeGroup(activeContent);
      activeContent = null;
    }
    if (group) {
      activeContent = group;
      pivot.add(group);
      frameObject(group);
    }
    if (titleEl && title !== undefined) titleEl.textContent = title;
    if (metaEl && meta !== undefined) metaEl.textContent = meta;
    if (statusEl && status !== undefined) statusEl.textContent = status;
    renderOnce();
  }

  function renderOnce() {
    if (!renderer || webglFailed) return;
    updateCamera();
    renderer.render(scene, camera);
  }

  function loop() {
    rafId = 0;
    if (paused || !renderer || webglFailed) return;
    if (spinning && !dragging && activeContent) {
      yaw += 0.0085;
    }
    renderOnce();
    rafId = requestAnimationFrame(loop);
  }

  function startLoop() {
    if (!rafId && !paused && renderer && !webglFailed) {
      rafId = requestAnimationFrame(loop);
    }
  }

  // Orbit drag + wheel zoom right inside the 3D preview box
  stageEl.addEventListener('pointerdown', (e) => {
    if (e.button !== 0) return;
    dragging = true;
    lastX = e.clientX;
    lastY = e.clientY;
    stageEl.setPointerCapture?.(e.pointerId);
  });
  stageEl.addEventListener('pointermove', (e) => {
    if (!dragging) return;
    const dx = e.clientX - lastX;
    const dy = e.clientY - lastY;
    lastX = e.clientX;
    lastY = e.clientY;
    yaw -= dx * 0.011;
    pitch = Math.max(0.08, Math.min(1.42, pitch + dy * 0.009));
    renderOnce();
  });
  const endDrag = () => { dragging = false; };
  stageEl.addEventListener('pointerup', endDrag);
  stageEl.addEventListener('pointercancel', endDrag);
  stageEl.addEventListener('wheel', (e) => {
    e.preventDefault();
    e.stopPropagation();
    const factor = e.deltaY > 0 ? 1.12 : 0.89;
    dist = Math.max(baseDist * 0.35, Math.min(baseDist * 2.8, dist * factor));
    renderOnce();
  }, { passive: false });

  return {
    async showTemplate(template, label = '', extraMeta = '') {
      const key = `tpl:${template}`;
      if (titleEl) titleEl.textContent = label || template;
      if (metaEl) metaEl.textContent = extraMeta || template;
      if (key === lastKey && activeContent) {
        startLoop();
        return;
      }
      lastKey = key;
      const seq = ++reqSeq;
      if (statusEl) statusEl.textContent = 'Loading 3D model…';
      if (webglFailed) return;
      const data = await fetchModel(template);
      if (seq !== reqSeq) return;
      if (!data || !data.ok) {
        setContent(buildFallbackGroup(template), label || template, extraMeta || template, 'Stylized preview');
        startLoop();
        return;
      }
      const grp = buildModelGroup(data, 1.0);
      const sz = data.bounds
        ? `${Math.round((data.bounds[1][0] - data.bounds[0][0]) * (data.scale || 1))}×${Math.round((data.bounds[1][1] - data.bounds[0][1]) * (data.scale || 1))}u`
        : '';
      const info = [data.model, sz, `${data.triangles.toLocaleString()} tris`].filter(Boolean).join(' · ');
      setContent(grp, label || template, extraMeta || info, 'Drag to orbit · Wheel to zoom');
      startLoop();
    },

    async showScene(sceneId, label = '', extraMeta = '') {
      const key = `sc:${sceneId}`;
      if (titleEl) titleEl.textContent = label || 'Curated Scene';
      if (metaEl) metaEl.textContent = extraMeta || 'Loading diorama…';
      if (key === lastKey && activeContent) {
        startLoop();
        return;
      }
      lastKey = key;
      const seq = ++reqSeq;
      if (statusEl) statusEl.textContent = 'Building 3D scene diorama…';
      if (webglFailed) return;
      const data = await fetchScene({ scene_id: sceneId });
      if (seq !== reqSeq) return;
      if (!data || !data.ok) {
        setContent(buildFallbackGroup('scene'), label || 'Curated Scene', extraMeta || '', 'Stylized preview');
        startLoop();
        return;
      }
      const root = new THREE.Group();
      for (const piece of data.pieces) {
        const mp = data.models[piece.template];
        if (!mp || !mp.ok) continue;
        const g = buildModelGroup(mp, piece.scale || 1.0);
        // BFME2 (x, y, z) -> Three.js (x, z, -y); yaw around +Z maps to +Y rotation
        g.position.set(piece.x, piece.z || 0, -piece.y);
        g.rotation.y = piece.angle || 0;
        root.add(g);
      }
      const info = `${data.shown_pieces}/${data.total_pieces} pieces · r≈${Math.round(data.radius)}u · ${(data.triangles || 0).toLocaleString()} tris`;
      setContent(root, label || data.label, extraMeta || info, 'Drag to orbit · Wheel to zoom');
      startLoop();
    },

    async showSceneGroup(projectId, groupId, label = '', extraMeta = '') {
      const key = `grp:${projectId}:${groupId}`;
      if (titleEl) titleEl.textContent = label || 'Scene Group';
      if (metaEl) metaEl.textContent = extraMeta || 'Loading diorama…';
      if (key === lastKey && activeContent) {
        startLoop();
        return;
      }
      lastKey = key;
      const seq = ++reqSeq;
      if (statusEl) statusEl.textContent = 'Loading placed scene…';
      if (webglFailed) return;
      const data = await fetchScene({ project_id: projectId, group_id: groupId });
      if (seq !== reqSeq) return;
      if (!data || !data.ok) {
        setContent(buildFallbackGroup('scene'), label || 'Scene Group', extraMeta || '', 'Stylized preview');
        startLoop();
        return;
      }
      const root = new THREE.Group();
      for (const piece of data.pieces) {
        const mp = data.models[piece.template];
        if (!mp || !mp.ok) continue;
        const g = buildModelGroup(mp, piece.scale || 1.0);
        g.position.set(piece.x, piece.z || 0, -piece.y);
        g.rotation.y = piece.angle || 0;
        root.add(g);
      }
      const info = `${data.shown_pieces}/${data.total_pieces} pieces · r≈${Math.round(data.radius)}u`;
      setContent(root, label || data.label, extraMeta || info, 'Drag to orbit · Wheel to zoom');
      startLoop();
    },

    setRotation(rad) {
      userYawOffset = -(Number(rad) || 0);
      renderOnce();
    },

    setSpin(on) {
      spinning = !!on;
      if (spinning) startLoop();
    },

    isSpinning() { return spinning; },

    pause() {
      paused = true;
      if (rafId) { cancelAnimationFrame(rafId); rafId = 0; }
    },

    resume() {
      paused = false;
      resize();
      startLoop();
    },

    resize,
  };
}
