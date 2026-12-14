// Animated multi-agent architecture: an orchestrator, six agents, you, and a shared workspace.
// Agent-to-agent handoffs dip through the workspace, because agents only hand over work as files.
import * as THREE from "three";

const box = document.getElementById("diagram");
const stepsEl = document.getElementById("steps");
const playBtn = document.getElementById("play");
const tip = document.getElementById("tip");
const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;

const C = { tile: 0x3cc8c1, saffron: 0xf2b23a, ivory: 0xf2efe6, node: 0x1d355f, line: 0x2b3e69, paper: 0xf3f0ea, deep: 0x0a1226 };
const WS_Y = -1.55;

function webgl() {
  try { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); } catch { return false; }
}

const STEPS = [
  { e: [["orch", "S"]], on: ["orch", "S"] },
  { e: [["S", "C"]], on: ["S"] },
  { e: [["C", "S"]], on: ["C"] },
  { e: [["C", "you"]], on: ["you"], you: true },
  { e: [["you", "CD"], ["you", "PD"]], on: ["CD", "PD"] },
  { e: [["CD", "VP"], ["PD", "VP"]], on: ["VP"] },
  { e: [["VP", "QR"]], on: ["QR"] },
  { e: [["QR", "you"]], on: ["you"], you: true },
  { e: [["you", "VP"], ["VP", "out", 0.55]], on: ["VP", "out"] },
];
[...stepsEl.children].forEach((li, i) => STEPS[i].you && li.classList.add("you"));

let step = 0, playing = !reduce, t0 = performance.now();
function setStep(i, user) {
  step = (i + STEPS.length) % STEPS.length;
  t0 = performance.now();
  [...stepsEl.children].forEach((li, j) => li.classList.toggle("on", j === step));
  if (user && playing) togglePlay();
  if (scene) launch();
}
stepsEl.querySelectorAll("button").forEach((b, i) => b.addEventListener("click", () => setStep(i, true)));
function togglePlay() {
  playing = !playing;
  playBtn.textContent = playing ? "Pause" : "Play";
  playBtn.setAttribute("aria-pressed", String(playing));
  t0 = performance.now();
}
playBtn.addEventListener("click", togglePlay);
if (reduce) { playBtn.textContent = "Play"; playBtn.setAttribute("aria-pressed", "false"); }

let scene = null;
let launch = () => {};
if (!webgl()) {
  document.querySelector(".how").classList.add("nogl");
  setStep(0);
} else {
  build();
}

function build() {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  box.appendChild(renderer.domElement);
  scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(38, 1, 0.1, 100);
  const world = new THREE.Group();
  scene.add(world);

  scene.add(new THREE.HemisphereLight(0xbfe9ff, C.deep, 1.1));
  const sun = new THREE.DirectionalLight(0xffffff, 1.6);
  sun.position.set(4, 8, 6);
  scene.add(sun);

  const glowTex = (() => {
    const c = document.createElement("canvas"); c.width = c.height = 64;
    const g = c.getContext("2d"), r = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    r.addColorStop(0, "rgba(255,255,255,1)"); r.addColorStop(0.25, "rgba(255,255,255,.75)"); r.addColorStop(1, "rgba(255,255,255,0)");
    g.fillStyle = r; g.fillRect(0, 0, 64, 64);
    return new THREE.CanvasTexture(c);
  })();

  // ---- nodes
  const R = 3.7;
  const ring = [
    ["S", "Content strategist", "Reads the whole transcript and composes each reel from several moments."],
    ["C", "Content critic", "Challenges every scenario in a fresh context. Never sees the strategist's scores."],
    ["CD", "Creative director", "Designs the visuals: style, timed beats, motion, typography, sound."],
    ["VP", "Video producer", "Fetches assets and runs the deterministic render engine."],
    ["QR", "Quality reviewer", "Inspects the rendered video and routes each issue to its owner."],
    ["PD", "Publishing designer", "Writes the title and caption and designs the cover."],
  ];
  const nodes = {};
  const pickables = [];
  const labelsBox = document.createElement("div");
  labelsBox.setAttribute("aria-hidden", "true");
  box.appendChild(labelsBox);

  function label(text, cls) {
    const d = document.createElement("div");
    d.className = "label" + (cls ? " " + cls : "");
    d.textContent = text;
    labelsBox.appendChild(d);
    return d;
  }
  function addNode(id, name, info, mesh, pos, labelOffset = 0.75) {
    mesh.position.copy(pos);
    world.add(mesh);
    const n = { id, name, info, mesh, pos: pos.clone(), el: label(name), off: labelOffset, glow: 0 };
    mesh.userData.node = n;
    nodes[id] = n;
    pickables.push(mesh);
    return n;
  }
  const agentGeo = new THREE.IcosahedronGeometry(0.42, 0);
  ring.forEach(([id, name, info], i) => {
    const a = -Math.PI / 2 - Math.PI / 6 + i * (Math.PI / 3) + Math.PI;  // start front-left, go round
    const pos = new THREE.Vector3(Math.cos(a) * R, 0, Math.sin(a) * R);
    const m = new THREE.Mesh(agentGeo, new THREE.MeshStandardMaterial({ color: C.node, roughness: 0.35, metalness: 0.25, flatShading: true, emissive: C.tile, emissiveIntensity: 0 }));
    addNode(id, name, info, m, pos);
  });

  const orchGeo = new THREE.IcosahedronGeometry(0.62, 1);
  const orch = new THREE.Mesh(orchGeo, new THREE.MeshStandardMaterial({ color: 0x24447a, roughness: 0.3, metalness: 0.3, flatShading: true, emissive: C.tile, emissiveIntensity: 0 }));
  const orchWire = new THREE.LineSegments(new THREE.EdgesGeometry(new THREE.IcosahedronGeometry(0.8, 1)), new THREE.LineBasicMaterial({ color: C.tile, transparent: true, opacity: 0.35 }));
  orch.add(orchWire);
  addNode("orch", "Orchestrator", "One skill, the same in Claude Code and Codex. Asks rf next what to do and delegates.", orch, new THREE.Vector3(0, 0.35, 0), 1.05);

  const you = new THREE.Group();
  const youCore = new THREE.Mesh(new THREE.SphereGeometry(0.32, 32, 16), new THREE.MeshStandardMaterial({ color: C.saffron, roughness: 0.4, emissive: C.saffron, emissiveIntensity: 0.15 }));
  const youHalo = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex, color: C.saffron, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.45 }));
  youHalo.scale.setScalar(1.7);
  you.add(youCore, youHalo);
  addNode("you", "You", "You choose the scenarios and approve each preview. Nothing is published for you.", you, new THREE.Vector3(0, 2.75, -1.4), 0.85).core = youCore;

  const out = new THREE.Group();
  for (let i = 0; i < 3; i++) {
    const slab = new THREE.Mesh(new THREE.BoxGeometry(0.38, 0.68, 0.03), new THREE.MeshStandardMaterial({ color: C.paper, roughness: 0.6, emissive: C.paper, emissiveIntensity: 0.05 }));
    slab.position.set((i - 1) * 0.26, 0, -i * 0.12);
    slab.rotation.y = (i - 1) * -0.18;
    out.add(slab);
  }
  addNode("out", "Up to 10 finished reels", "reel.mp4, cover.png, title, caption and subtitles for each approved reel.", out, new THREE.Vector3(0, 0.2, R + 1.9), 0.9);

  // ---- shared workspace: concentric rings and a twelve-point star, like a tile medallion
  const ws = new THREE.Group();
  ws.position.y = WS_Y;
  world.add(ws);
  const lineMat = new THREE.LineBasicMaterial({ color: C.line, transparent: true, opacity: 0.9 });
  const circle = (r, segs = 128) => {
    const g = new THREE.BufferGeometry().setFromPoints([...Array(segs + 1)].map((_, i) => new THREE.Vector3(Math.cos((i / segs) * Math.PI * 2) * r, 0, Math.sin((i / segs) * Math.PI * 2) * r)));
    return new THREE.Line(g, lineMat);
  };
  [1.4, 3.1, 4.7].forEach((r) => ws.add(circle(r)));
  const star = [];
  for (let i = 0; i <= 24; i++) {
    const r = i % 2 ? 2.15 : 3.1, a = (i / 24) * Math.PI * 2;
    star.push(new THREE.Vector3(Math.cos(a) * r, 0, Math.sin(a) * r));
  }
  ws.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(star), new THREE.LineBasicMaterial({ color: C.tile, transparent: true, opacity: 0.28 })));
  const disc = new THREE.Mesh(new THREE.CircleGeometry(4.7, 96), new THREE.MeshBasicMaterial({ color: 0x0f1d3a, transparent: true, opacity: 0.55 }));
  disc.rotation.x = -Math.PI / 2;
  disc.position.y = -0.01;
  ws.add(disc);
  const wsLabel = label("Shared workspace: versioned artifacts, state, approvals", "small");

  // drops from each agent to the workspace, faint spokes from the orchestrator
  const dash = new THREE.LineDashedMaterial({ color: C.line, dashSize: 0.12, gapSize: 0.1 });
  const spoke = new THREE.LineBasicMaterial({ color: C.tile, transparent: true, opacity: 0.12 });
  ring.forEach(([id]) => {
    const p = nodes[id].pos;
    const d = new THREE.Line(new THREE.BufferGeometry().setFromPoints([p.clone().setY(-0.42), p.clone().setY(WS_Y)]), dash);
    d.computeLineDistances();
    world.add(d);
    world.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints([nodes.orch.pos, p]), spoke));
  });

  // ---- handoff particles
  function curve(a, b) {
    const A = nodes[a].pos, B = nodes[b].pos;
    const agents = (id) => ring.some((r) => r[0] === id);
    if (agents(a) && agents(b)) {      // through the workspace
      return new THREE.CubicBezierCurve3(A, new THREE.Vector3(A.x * 0.82, WS_Y - 0.2, A.z * 0.82), new THREE.Vector3(B.x * 0.82, WS_Y - 0.2, B.z * 0.82), B);
    }
    const mid = A.clone().add(B).multiplyScalar(0.5);
    mid.y += a === "you" || b === "you" ? 1.1 : 0.9;
    return new THREE.QuadraticBezierCurve3(A, mid, B);
  }
  let flights = [];
  launch = function () {
    flights.forEach((f) => { world.remove(f.group); f.path.geometry.dispose(); });
    flights = STEPS[step].e.map(([a, b, delay = 0]) => {
      const crv = curve(a, b);
      const col = a === "you" || b === "you" ? C.saffron : C.tile;
      const group = new THREE.Group();
      const sprites = [...Array(7)].map((_, i) => {
        const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTex, color: col, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: i ? 0.55 - i * 0.07 : 1 }));
        s.scale.setScalar(i ? 0.32 - i * 0.03 : 0.55);
        group.add(s);
        return s;
      });
      const path = new THREE.Line(new THREE.BufferGeometry().setFromPoints(crv.getPoints(64)), new THREE.LineBasicMaterial({ color: col, transparent: true, opacity: 0 }));
      group.add(path);
      world.add(group);
      return { crv, sprites, path, group, delay };
    });
  };

  // ---- layout, interaction
  let W = 1, H = 1, shiftX = 0;
  function resize() {
    W = box.clientWidth; H = box.clientHeight;
    renderer.setSize(W, H, false);
    camera.aspect = W / H;
    const wide = W > 900;
    shiftX = wide ? 1.9 : 0;
    if (wide) camera.position.set(0, 13.6 * 0.44, 13.6);
    else if (camera.aspect >= 1) camera.position.set(0, 7.5, 14.5);
    else camera.position.set(0, 19.5 + (1 - camera.aspect) * 6, 10.5);   // phones: look down so the ring spreads out
    camera.lookAt(0, 0.45, 0);
    camera.updateProjectionMatrix();
    world.position.x = shiftX;
    // phones look down on the ring: keep You clear of the agents, and the reels label under its slabs
    const yp = W > 600 ? [0, 2.75, -1.4] : [-1.7, 2.75, 0.9];
    nodes.you.pos.set(...yp); nodes.you.mesh.position.set(...yp);
    nodes.out.off = W > 600 ? 0.9 : -0.75;
    if (flights.length) launch();
  }
  new ResizeObserver(resize).observe(box);
  resize();

  let drag = null, yaw = 0;
  box.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, yaw }; box.setPointerCapture(e.pointerId); });
  box.addEventListener("pointerup", () => (drag = null));
  box.addEventListener("pointercancel", () => (drag = null));
  const ray = new THREE.Raycaster(), ptr = new THREE.Vector2();
  let hover = null;
  box.addEventListener("pointermove", (e) => {
    const r = box.getBoundingClientRect();
    if (drag) yaw = drag.yaw + (e.clientX - drag.x) * 0.006;
    ptr.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ptr, camera);
    const hit = ray.intersectObjects(pickables, true)[0];
    let o = hit && hit.object;
    while (o && !o.userData.node) o = o.parent;
    hover = o ? o.userData.node : null;
    if (hover) {
      tip.innerHTML = `<b>${hover.name}</b>${hover.info}`;
      tip.style.left = Math.min(e.clientX - r.left + 16, r.width - 250) + "px";
      tip.style.top = e.clientY - r.top + 16 + "px";
    }
    tip.classList.toggle("show", !!hover);
  });
  box.addEventListener("pointerleave", () => { hover = null; tip.classList.remove("show"); });

  let visible = true;
  new IntersectionObserver(([en]) => { visible = en.isIntersecting; if (visible) requestAnimationFrame(frame); }, { threshold: 0.05 }).observe(box);

  // ---- loop
  const STEP_MS = 3000, FLY_MS = 1500;
  const v = new THREE.Vector3();
  let last = performance.now();
  function place(el, p, dy) {
    v.copy(p); v.y -= dy; world.localToWorld(v); v.project(camera);
    el.style.transform = `translate(-50%, 0) translate(${(v.x * 0.5 + 0.5) * W}px, ${(-v.y * 0.5 + 0.5) * H}px)`;
  }
  function frame(now) {
    if (!visible) return;
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    if (playing && now - t0 > STEP_MS) setStep(step + 1);
    const el = now - t0;
    world.rotation.y = yaw + (reduce ? 0 : Math.sin(now / 9000) * 0.28);
    orch.rotation.y += reduce ? 0 : dt * 0.25;
    orchWire.rotation.x -= reduce ? 0 : dt * 0.12;
    youHalo.material.opacity = 0.3 + nodes.you.glow * 0.4 + (reduce ? 0 : Math.sin(now / 600) * 0.06);

    const on = STEPS[step].on;
    for (const id in nodes) {
      const n = nodes[id], act = on.includes(id);
      n.glow += ((act ? 1 : 0) - n.glow) * Math.min(1, dt * 6);
      const s = 1 + n.glow * 0.18 + (act && !reduce ? Math.sin(now / 220) * 0.03 : 0);
      n.mesh.scale.setScalar(s);
      const mat = n.mesh.material || (n.core && n.core.material);
      if (mat && mat.emissiveIntensity !== undefined && id !== "out") mat.emissiveIntensity = (id === "you" ? 0.15 : 0) + n.glow * 0.75;
      n.el.classList.toggle("on", act);
      n.el.classList.toggle("you", id === "you");
      n.el.classList.toggle("dim", !act && on.length > 0 && id !== "orch");
      place(n.el, n.pos, -n.off);
    }
    place(wsLabel, new THREE.Vector3(0, WS_Y, 4.75), 0);

    for (const f of flights) {
      const p = Math.max(0, Math.min(1, (reduce ? FLY_MS : el - f.delay * FLY_MS) / FLY_MS));
      const e = p < 0.5 ? 2 * p * p : 1 - Math.pow(-2 * p + 2, 2) / 2;
      f.sprites.forEach((s, i) => {
        const q = Math.max(0, e - i * 0.035);
        f.crv.getPoint(q, s.position);
        s.visible = p > 0 && (i === 0 || (p < 1 && q > 0));
      });
      f.path.material.opacity = 0.35 * Math.sin(Math.PI * Math.min(1, p * 1.15)) + (p >= 1 ? 0.12 : 0);
    }
    renderer.render(scene, camera);
    requestAnimationFrame(frame);
  }
  setStep(0);
  requestAnimationFrame(frame);
}
