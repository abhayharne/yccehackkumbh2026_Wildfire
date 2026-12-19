// 3D signing avatar. Plays recorded ISL landmark motion from /avatar/signs on a procedural figure.
// Body frame: origin between the shoulders, 1 unit = shoulder width, x to the viewer's right, y up, z to the viewer.
// Hand 0 is the signer's left hand (viewer's right), hand 1 the right hand.
import * as THREE from '/vendor/three.module.min.js';
import {toGloss} from './gloss.js';

const UPPER = 0.78, FORE = 0.72, PALM = 0.31;   // Hands are drawn about 20% large so finger shapes read from a distance
const SHOULDER = [new THREE.Vector3(0.5, 0, 0), new THREE.Vector3(-0.5, 0, 0)];
const REST_WRIST = [[0.56, -1.42, 0.14], [-0.56, -1.42, 0.14]];
const HEAD = {c: [0, 0.66, 0.03], r: [0.25, 0.32, 0.27]};
const FINGERS = [[0, 1, 2, 3, 4], [0, 5, 6, 7, 8], [9, 10, 11, 12], [13, 14, 15, 16], [0, 17, 18, 19, 20], [5, 9, 13, 17]];
const PALM_RING = [0, 1, 5, 9, 13, 17];
const BLEND = 0.22, LEAD = 8;
const MIN_SIGN = 2.0, HOLD = 0.3;   // Seconds. Short recordings are slowed to this length and held at the end

const COLORS = {skin: 0xb67a55, shirt: 0x1d4f4a, hair: 0x221a16, dark: 0x2a1d18, white: 0xf6f1ea, lip: 0x8d4b3e};

// ---------- sign data ----------

function restHand(k, template, scale) {
  const out = new Float32Array(66);
  out.set(REST_WRIST[k], 0);
  if (template) for (let i = 0; i < 63; i++) out[3 + i] = template[i] / scale * PALM;
  return out;
}

function palmLength(frame) {
  return Math.hypot(frame[3 + 27], frame[3 + 28], frame[3 + 29]);
}

// Dense, rest-filled frames so playback only needs linear interpolation.
function prepare(sign, scale, rest) {
  const n = sign.frames.length;
  const frames = Array.from({length: n}, () => ({hands: [null, null], elbows: null, head: [0, 0, 0]}));
  for (let k = 0; k < 2; k++) {
    const raw = sign.frames.map(f => f[k] ? Float32Array.from(f[k], v => v / scale) : null);
    const palms = raw.filter(Boolean).map(palmLength).sort((a, b) => a - b);
    const norm = palms.length ? PALM / Math.max(palms[palms.length >> 1], 1e-3) : 1;
    for (const f of raw) if (f) for (let i = 3; i < 66; i++) f[i] *= norm;
    const valid = raw.map((f, i) => f ? i : -1).filter(i => i >= 0);
    const r = rest[k];
    for (let t = 0; t < n; t++) {
      if (!valid.length) { frames[t].hands[k] = r; continue; }
      const first = valid[0], last = valid[valid.length - 1];
      if (t < first) frames[t].hands[k] = mix(r, raw[first], Math.max(0, 1 - (first - t) / LEAD));
      else if (t > last) frames[t].hands[k] = mix(r, raw[last], Math.max(0, 1 - (t - last) / LEAD));
      else if (raw[t]) frames[t].hands[k] = raw[t];
      else frames[t].hands[k] = frames[t - 1].hands[k];
    }
  }
  sign.frames.forEach((f, t) => {
    if (f[2]) frames[t].elbows = [0, 1].map(k => new THREE.Vector3(f[2][3 * k] / scale, f[2][3 * k + 1] / scale, f[2][3 * k + 2] / scale));
    if (f[3]) frames[t].head = f[3].map(v => v / scale);
  });
  return {gloss: sign.gloss, fps: sign.fps, body: sign.body, frames};
}

function mix(a, b, w) {
  const out = new Float32Array(a.length);
  for (let i = 0; i < a.length; i++) out[i] = a[i] + (b[i] - a[i]) * w;
  return out;
}

function mixPose(a, b, w) {
  return {
    hands: [mix(a.hands[0], b.hands[0], w), mix(a.hands[1], b.hands[1], w)],
    elbows: a.elbows && b.elbows ? a.elbows.map((e, k) => e.clone().lerp(b.elbows[k], w)) : (w < .5 ? a.elbows : b.elbows),
    head: a.head.map((v, i) => v + (b.head[i] - v) * w),
  };
}

// ---------- figure ----------

function material(color, rough = .62) {
  return new THREE.MeshStandardMaterial({color, roughness: rough, metalness: 0});
}

class Figure {
  constructor(scene) {
    this.root = new THREE.Group();
    this.root.rotation.y = -0.16;
    scene.add(this.root);
    const skin = material(COLORS.skin, .55), shirt = material(COLORS.shirt, .8);
    this.skin = skin;
    this.sphere = new THREE.SphereGeometry(1, 20, 14);
    this.cyl = new THREE.CylinderGeometry(1, 1, 1, 16, 1, true);

    // Torso: lathe profile (radius, height), flattened front to back.
    const profile = [[0, -1.95], [0.4, -1.95], [0.41, -1.4], [0.4, -0.95], [0.45, -0.45], [0.47, -0.15],
      [0.42, 0.04], [0.26, 0.12], [0.11, 0.15], [0, 0.15]].map(([r, y]) => new THREE.Vector2(r, y));
    const torso = new THREE.Mesh(new THREE.LatheGeometry(profile, 40), shirt);
    torso.scale.z = 0.62;
    this.root.add(torso);
    const collar = new THREE.Mesh(new THREE.TorusGeometry(0.115, 0.022, 10, 28), shirt);
    collar.rotation.x = Math.PI / 2;
    collar.position.set(0, 0.12, 0.01);
    this.root.add(collar);
    for (const s of SHOULDER) this.ball(s, 0.125, shirt);
    this.limb(new THREE.Vector3(0, 0.05, 0), new THREE.Vector3(0, 0.5, 0.02), 0.115, skin);

    // Head with simple features; the group turns for nods and shakes.
    this.head = new THREE.Group();
    this.head.position.set(...HEAD.c);
    this.root.add(this.head);
    const face = new THREE.Mesh(this.sphere, skin);
    face.scale.set(...HEAD.r);
    this.head.add(face);
    const hair = new THREE.Mesh(new THREE.SphereGeometry(1, 28, 18, 0, Math.PI * 2, 0, Math.PI * 0.52), material(COLORS.hair, .9));
    hair.scale.set(HEAD.r[0] * 1.07, HEAD.r[1] * 1.04, HEAD.r[2] * 1.08);
    hair.rotation.x = -0.38;
    hair.position.set(0, 0.015, -0.01);
    this.head.add(hair);
    const white = material(COLORS.white, .3), dark = material(COLORS.dark, .4);
    for (const side of [-1, 1]) {
      const eye = new THREE.Mesh(this.sphere, white);
      eye.scale.set(0.038, 0.026, 0.02);
      eye.position.set(side * 0.09, 0.035, 0.238);
      this.head.add(eye);
      const iris = new THREE.Mesh(this.sphere, dark);
      iris.scale.setScalar(0.017);
      iris.position.set(side * 0.09, 0.034, 0.254);
      this.head.add(iris);
      const brow = new THREE.Mesh(new THREE.BoxGeometry(0.075, 0.013, 0.02), material(COLORS.hair, .9));
      brow.position.set(side * 0.093, 0.09, 0.24);
      brow.rotation.z = side * -0.12;
      this.head.add(brow);
      const ear = new THREE.Mesh(this.sphere, skin);
      ear.scale.set(0.03, 0.065, 0.045);
      ear.position.set(side * 0.248, 0.0, -0.01);
      this.head.add(ear);
    }
    const nose = new THREE.Mesh(this.sphere, skin);
    nose.scale.set(0.034, 0.05, 0.04);
    nose.position.set(0, -0.025, 0.265);
    this.head.add(nose);
    const mouth = new THREE.Mesh(new THREE.TorusGeometry(0.05, 0.009, 8, 20, Math.PI), material(COLORS.lip, .5));
    mouth.rotation.z = Math.PI;
    mouth.position.set(0, -0.11, 0.235);
    this.head.add(mouth);

    // Arms and hands, posed every frame.
    this.arms = [0, 1].map(() => ({
      upper: this.limb(null, null, 0.088, shirt), elbow: this.ball(null, 0.08, shirt),
      fore: this.limb(null, null, 0.072, shirt), cuff: this.limb(null, null, 0.076, shirt),
    }));
    this.hands = [0, 1].map(() => this.hand());
  }

  ball(at, r, mat) {
    const m = new THREE.Mesh(this.sphere, mat);
    m.scale.setScalar(r);
    if (at) m.position.copy(at);
    this.root.add(m);
    return m;
  }

  limb(a, b, r, mat) {
    const m = new THREE.Mesh(this.cyl, mat);
    m.userData.r = r;
    this.root.add(m);
    if (a) place(m, a, b);
    return m;
  }

  hand() {
    const joints = Array.from({length: 21}, (_, i) =>
      this.ball(null, 1.2 * (i === 0 ? 0.052 : [4, 8, 12, 16, 20].includes(i) ? 0.024 : [1, 5, 9, 13, 17].includes(i) ? 0.033 : 0.028), this.skin));
    const bones = [];
    for (const chain of FINGERS) for (let i = 1; i < chain.length; i++) {
      const thumb = chain[1] === 1;
      bones.push([chain[i - 1], chain[i], this.limb(null, null, 1.2 * (chain === FINGERS[5] ? 0.034 : thumb ? 0.031 : 0.026), this.skin)]);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array(PALM_RING.length * 3 * 2), 3));
    const tris = [];
    for (let i = 1; i < PALM_RING.length - 1; i++) tris.push(0, i, i + 1);
    for (let i = 1; i < PALM_RING.length - 1; i++) tris.push(6, 6 + i + 1, 6 + i);
    geo.setIndex(tris);
    const palm = new THREE.Mesh(geo, new THREE.MeshStandardMaterial({color: COLORS.skin, roughness: .55, side: THREE.DoubleSide}));
    this.root.add(palm);
    return {joints, bones, palm, pts: Array.from({length: 21}, () => new THREE.Vector3())};
  }

  pose(p) {
    this.head.rotation.set(clamp(p.head[1] * 0.5, -.35, .45), clamp(p.head[0] * 0.6, -.6, .6), clamp(p.head[2] * 0.5, -.3, .3));
    for (let k = 0; k < 2; k++) {
      const h = p.hands[k], hand = this.hands[k], pts = hand.pts;
      const wrist = new THREE.Vector3(h[0], h[1], h[2]);
      for (let i = 0; i < 21; i++) pts[i].set(h[0] + h[3 + 3 * i], h[1] + h[4 + 3 * i], h[2] + h[5 + 3 * i]);
      // Keep the hand in front of the face and chest.
      let push = 0;
      for (const q of pts) push = Math.max(push, surface(q) - q.z);
      if (push > 0) { wrist.z += push; for (const q of pts) q.z += push; }
      const reach = solveArm(SHOULDER[k], wrist, p.elbows?.[k], k);
      if (reach.shift) for (const q of pts) q.add(reach.shift);
      const arm = this.arms[k];
      const cuffEnd = reach.wrist.clone().lerp(reach.elbow, 0.12);
      place(arm.upper, SHOULDER[k], reach.elbow);
      arm.elbow.position.copy(reach.elbow);
      place(arm.fore, reach.elbow, cuffEnd);
      place(arm.cuff, cuffEnd, cuffEnd.clone().lerp(reach.wrist, 0.6));
      hand.joints.forEach((j, i) => j.position.copy(pts[i]));
      for (const [a, b, m] of hand.bones) place(m, pts[a], pts[b]);
      // Palm: two faces offset along the palm normal give it some thickness.
      const n = new THREE.Vector3().subVectors(pts[5], pts[0]).cross(new THREE.Vector3().subVectors(pts[17], pts[0])).normalize().multiplyScalar(0.022);
      const pos = hand.palm.geometry.attributes.position;
      PALM_RING.forEach((idx, i) => {
        pos.setXYZ(i, pts[idx].x + n.x, pts[idx].y + n.y, pts[idx].z + n.z);
        pos.setXYZ(6 + i, pts[idx].x - n.x, pts[idx].y - n.y, pts[idx].z - n.z);
      });
      pos.needsUpdate = true;
      hand.palm.geometry.computeVertexNormals();
      hand.palm.geometry.computeBoundingSphere();
    }
  }
}

const Y = new THREE.Vector3(0, 1, 0);
function place(mesh, a, b) {
  const d = new THREE.Vector3().subVectors(b, a);
  const len = Math.max(d.length(), 1e-4);
  mesh.position.copy(a).addScaledVector(d, 0.5);
  mesh.quaternion.setFromUnitVectors(Y, d.divideScalar(len));
  mesh.scale.set(mesh.userData.r, len, mesh.userData.r);
}

function clamp(v, a, b) { return Math.min(b, Math.max(a, v)); }

// Front surface depth of the head and chest at (x, y); hands stay in front of it.
function surface(q) {
  const [cx, cy, cz] = HEAD.c, [rx, ry, rz] = HEAD.r;
  const u = ((q.x - cx) / (rx + .02)) ** 2 + ((q.y - cy) / (ry + .02)) ** 2;
  let z = u < 1 ? cz + (rz + .03) * Math.sqrt(1 - u) : -Infinity;
  if (q.y < 0.05 && q.y > -1.9 && Math.abs(q.x) < 0.58) z = Math.max(z, 0.3 * Math.sqrt(1 - (q.x / 0.6) ** 2) + 0.035);
  if (Math.abs(q.x) < 0.11 && q.y >= 0.05 && q.y < 0.4) z = Math.max(z, 0.13);
  return z;
}

// Two-bone IK from the shoulder to the wrist target. The elbow bends towards a pole:
// down and slightly out and forward by default (elbows stay close to the body), blended with the recorded elbow when the clip has a pose.
function solveArm(shoulder, target, recordedElbow, k) {
  const side = k === 0 ? 1 : -1;
  const v = new THREE.Vector3().subVectors(target, shoulder);
  let d = v.length();
  const max = UPPER + FORE - 1e-3;
  let shift = null;
  const dir = v.clone().divideScalar(Math.max(d, 1e-6));
  if (d > max) {
    const wrist = shoulder.clone().addScaledVector(dir, max);
    shift = wrist.clone().sub(target);
    d = max;
  }
  d = Math.max(d, 0.2);
  const wrist = shoulder.clone().addScaledVector(dir, d);
  let pole = new THREE.Vector3(side * 0.18, -1, 0.12).normalize();
  if (recordedElbow) pole.lerp(recordedElbow.clone().sub(shoulder).normalize(), 0.4).normalize();
  const perp = pole.addScaledVector(dir, -pole.dot(dir));
  if (perp.lengthSq() < 1e-6) perp.set(side, -1, 0).normalize(); else perp.normalize();
  const cos = clamp((UPPER * UPPER + d * d - FORE * FORE) / (2 * UPPER * d), -1, 1);
  const elbow = shoulder.clone().addScaledVector(dir, UPPER * cos).addScaledVector(perp, UPPER * Math.sqrt(1 - cos * cos));
  return {elbow, wrist, shift};
}

// ---------- player ----------

export async function createAvatar(canvas, {onState = () => {}} = {}) {
  const renderer = new THREE.WebGLRenderer({canvas, antialias: true, alpha: true});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(30, 4 / 3, 0.1, 50);
  camera.position.set(0, -0.1, 5.4);
  camera.lookAt(0, -0.27, 0);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x6f7f86, 1.5));
  const key = new THREE.DirectionalLight(0xffffff, 2.0);
  key.position.set(2.5, 3, 4);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0xbfe8df, 0.9);
  rim.position.set(-3, 1.5, -2);
  scene.add(rim);
  const figure = new Figure(scene);

  const res = await fetch('/avatar/signs/index.json');
  if (!res.ok) throw new Error('Sign library missing. Run python -m training.build_sign_library');
  const library = await res.json();
  const rest = [restHand(0, library.rest?.l, library.scale), restHand(1, library.rest?.r, library.scale)];
  const restPose = {hands: rest, elbows: null, head: [0, 0, 0]};
  const has = g => Object.hasOwn(library.signs, g);
  const cache = new Map();
  async function load(gloss) {
    if (!cache.has(gloss)) cache.set(gloss, fetch(`/avatar/signs/${encodeURIComponent(gloss)}.json`)
      .then(r => { if (!r.ok) throw new Error(gloss); return r.json(); })
      .then(s => prepare(s, library.scale, rest))
      .catch(e => { cache.delete(gloss); throw e; }));
    return cache.get(gloss);
  }

  let current = restPose, queue = [], segment = null, speed = 1, tokens = [], ticket = 0, last = performance.now();

  // A segment yields a pose for local time u in seconds.
  function startNext() {
    segment = queue.shift() || null;
    if (!segment) return;
    segment.t = 0;
    segment.from = current;
    if (segment.token !== undefined) onState({tokens, index: segment.token, playing: true});
  }

  function frameAt(sign, t) {
    const f = t * sign.fps, i = Math.min(Math.floor(f), sign.frames.length - 1), j = Math.min(i + 1, sign.frames.length - 1);
    return mixPose(sign.frames[i], sign.frames[j], f - i);
  }

  function tick(now) {
    const dt = Math.min((now - last) / 1000, 0.1) * speed;
    last = now;
    if (!segment && queue.length) startNext();
    if (segment) {
      segment.t += dt;
      const s = segment;
      if (s.kind === 'sign') {
        const lead = Math.min(BLEND, s.dur * 0.3);
        const body = frameAt(s.sign, Math.max(0, s.t - lead) / s.stretch);
        current = s.t < lead ? mixPose(s.from, s.sign.frames[0], smoothstep(s.t / lead)) : body;
      } else if (s.kind === 'rest') {
        current = mixPose(s.from, restPose, smoothstep(Math.min(1, s.t / s.dur)));
      }
      if (s.t >= s.dur) {
        segment = null;
        if (!queue.length) onState({tokens, index: -1, playing: false});
      }
    } else {
      const idle = Math.sin(now / 1400) * 0.03;
      current = {...current, head: [current.head[0] * 0.95 + idle * 0.05, current.head[1] * 0.95, current.head[2] * 0.95]};
    }
    figure.pose(current);
    renderer.render(scene, camera);
    requestAnimationFrame(tick);
  }

  function smoothstep(x) { return x * x * (3 - 2 * x); }

  function resize() {
    const w = canvas.clientWidth || 400, h = canvas.clientHeight || 300;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  new ResizeObserver(resize).observe(canvas);
  resize();

  // Drag to turn the avatar.
  let drag = null;
  canvas.addEventListener('pointerdown', e => { drag = e.clientX; canvas.setPointerCapture(e.pointerId); });
  canvas.addEventListener('pointermove', e => {
    if (drag === null) return;
    figure.root.rotation.y = clamp(figure.root.rotation.y + (e.clientX - drag) * 0.01, -1.1, 1.1);
    drag = e.clientX;
  });
  canvas.addEventListener('pointerup', () => { drag = null; });

  requestAnimationFrame(tick);
  figure.pose(current);

  async function play(list) {
    const mine = ++ticket;
    tokens = list;
    queue = [];
    segment = null;
    onState({tokens, index: -1, playing: true, loading: true});
    const signs = await Promise.all(list.map(t => t.gloss ? load(t.gloss).catch(() => null) : null));
    if (mine !== ticket) return;
    signs.forEach((sign, i) => {
      if (sign) {
        const real = sign.frames.length / sign.fps;
        const stretch = Math.min(2.2, Math.max(1, MIN_SIGN / real));   // Slow brief signs so each one can be read
        queue.push({kind: 'sign', sign, token: i, stretch, dur: real * stretch + Math.min(BLEND, 0.3 * real) + HOLD});
      }
      else queue.push({kind: 'rest', dur: 0.7, token: i});
    });
    queue.push({kind: 'rest', dur: 0.45});
  }

  return {
    has,
    count: Object.keys(library.signs).length,
    gloss: text => toGloss(text, has),
    say(text) { const list = toGloss(text, has); play(list); return list; },
    play,
    replay() { if (tokens.length) play(tokens); },
    setSpeed(x) { speed = x; },
  };
}
