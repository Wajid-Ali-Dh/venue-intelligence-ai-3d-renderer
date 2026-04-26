import * as THREE from 'three';
import { PLYLoader } from 'three-stdlib';
import { updateAltitude, updateMode, showPhaseLabel } from './hud.js';

// ── Renderer ────────────────────────────────────────────────
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.2;
renderer.setSize(window.innerWidth, window.innerHeight);

const viewerScreen = document.getElementById('viewer-screen');
viewerScreen.appendChild(renderer.domElement);

// ── Scene ───────────────────────────────────────────────────
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0a1520);
scene.fog = new THREE.FogExp2(0x0a1520, 0.0012);

// ── Camera ──────────────────────────────────────────────────
const camera = new THREE.PerspectiveCamera(60, window.innerWidth / window.innerHeight, 0.1, 2000);
camera.position.set(0, 450, 0);

// ── Resize ──────────────────────────────────────────────────
window.addEventListener('resize', () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
});

// ── Sky ─────────────────────────────────────────────────────
const skyGeo = new THREE.SphereGeometry(800, 32, 16);
const skyMat = new THREE.ShaderMaterial({
  side: THREE.BackSide,
  uniforms: {
    topColor:    { value: new THREE.Color(0x050e18) },
    bottomColor: { value: new THREE.Color(0x0f2a18) },
  },
  vertexShader: `
    varying vec3 vWorldPos;
    void main() {
      vWorldPos = (modelMatrix * vec4(position, 1.0)).xyz;
      gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
    }
  `,
  fragmentShader: `
    uniform vec3 topColor;
    uniform vec3 bottomColor;
    varying vec3 vWorldPos;
    void main() {
      float h = normalize(vWorldPos).y * 0.5 + 0.5;
      gl_FragColor = vec4(mix(bottomColor, topColor, h), 1.0);
    }
  `,
});
scene.add(new THREE.Mesh(skyGeo, skyMat));

// ── Lighting ────────────────────────────────────────────────
const dirLight = new THREE.DirectionalLight(0xfff5e0, 2.5);
dirLight.position.set(100, 180, 80);
dirLight.castShadow = true;
dirLight.shadow.mapSize.set(2048, 2048);
scene.add(dirLight);

scene.add(new THREE.AmbientLight(0x334422, 1.2));
scene.add(new THREE.HemisphereLight(0x223311, 0x112200, 0.8));

// ── Camera phase state ──────────────────────────────────────
const camState = { phase: -1, t: 0 };
const clock = new THREE.Clock();
let currentPointCloud = null;

// Pointer-lock / walkthrough state
const keys = {};
let yaw = 0, pitch = 0;
let pointerLocked = false;

renderer.domElement.addEventListener('click', () => {
  if (camState.phase === 2) {
    renderer.domElement.requestPointerLock();
  }
});

document.addEventListener('pointerlockchange', () => {
  pointerLocked = document.pointerLockElement === renderer.domElement;
});

document.addEventListener('mousemove', (e) => {
  if (!pointerLocked || camState.phase !== 2) return;
  const sens = 0.002;
  yaw   -= e.movementX * sens;
  pitch -= e.movementY * sens;
  pitch  = Math.max(-Math.PI / 3, Math.min(Math.PI / 3, pitch));
});

document.addEventListener('keydown', (e) => { keys[e.code] = true; });
document.addEventListener('keyup',   (e) => { keys[e.code] = false; });

// ── Helper: cubic ease-out ───────────────────────────────────
function easeOut3(t) { return 1 - Math.pow(1 - t, 3); }

// ── goToPhase ────────────────────────────────────────────────
let _phaseAdvanceTimer = null;

function goToPhase(n) {
  camState.phase = n;
  camState.t     = 0;

  if (_phaseAdvanceTimer) { clearTimeout(_phaseAdvanceTimer); _phaseAdvanceTimer = null; }

  const crosshair     = document.getElementById('crosshair');
  const controlsHint  = document.getElementById('controls-hint');
  const phaseBtns     = document.querySelectorAll('.phase-btn');

  phaseBtns.forEach((b, i) => b.classList.toggle('active', i === n));

  if (n === 0) {
    camera.position.set(0, 450, 0);
    updateMode('AERIAL', 'Satellite Drop-In');
    showPhaseLabel('DROP-IN');
    crosshair?.classList.remove('visible');
    if (controlsHint) controlsHint.classList.remove('visible');

  } else if (n === 1) {
    updateMode('FLYOVER', 'Cinematic Sweep');
    showPhaseLabel('FLYOVER');
    crosshair?.classList.remove('visible');
    if (controlsHint) controlsHint.classList.remove('visible');

  } else if (n === 2) {
    updateMode('GROUND', 'First-Person Walkthrough');
    showPhaseLabel('WALKTHROUGH');
    crosshair?.classList.add('visible');
    if (controlsHint) controlsHint.classList.add('visible');
    // initialise yaw from current camera direction
    const dir = new THREE.Vector3();
    camera.getWorldDirection(dir);
    yaw = Math.atan2(dir.x, dir.z);
    pitch = -0.25;   // look slightly downward so scene is visible
    camera.position.y = 15;
  }
}

// ── loadLyraScene ────────────────────────────────────────────
function loadLyraScene(jobId, onProgress, onReady) {
  const loader = new PLYLoader();
  const url = jobId === 'fallback-test'
    ? '/sample_scenes/concession_fallback.ply'
    : `/api/scene/${jobId}/scene.ply`;

  loader.load(
    url,
    (geom) => {
      let geometry = geom;

      // Backend already runs 2-pass sigma-clip — just center + scale here
      geometry.computeBoundingBox();
      const box    = geometry.boundingBox;
      const center = new THREE.Vector3();
      box.getCenter(center);
      geometry.translate(-center.x, -center.y, -center.z);

      // Scale longest axis to 200 units
      const size = new THREE.Vector3();
      box.getSize(size);
      const maxDim = Math.max(size.x, size.y, size.z);
      const scale  = 200 / Math.max(maxDim, 1);
      geometry.scale(scale, scale, scale);

      // Backend writes clean red/green/blue PLY — PLYLoader maps it to .color
      const hasColor = !!geometry.attributes.color;

      // Point size: 0.05 keeps points as crisp dots even at close range
      const material = new THREE.PointsMaterial({
        size:            0.05,
        vertexColors:    hasColor,
        color:           hasColor ? 0xffffff : 0x4ade80,
        sizeAttenuation: true,
      });

      const points = new THREE.Points(geometry, material);
      if (currentPointCloud) {
        scene.remove(currentPointCloud);
        currentPointCloud.geometry?.dispose?.();
        currentPointCloud.material?.dispose?.();
      }
      currentPointCloud = points;
      scene.add(points);

      if (onProgress) onProgress(100);
      if (onReady)    onReady(points);
    },
    (xhr) => {
      if (onProgress && xhr.total) {
        onProgress(Math.round((xhr.loaded / xhr.total) * 100));
      }
    },
    (err) => { console.error('PLY load error:', err); }
  );
}

function resetViewerScene() {
  if (currentPointCloud) {
    scene.remove(currentPointCloud);
    currentPointCloud.geometry?.dispose?.();
    currentPointCloud.material?.dispose?.();
    currentPointCloud = null;
  }

  camState.phase = -1;
  camState.t = 0;
  camera.position.set(0, 450, 0);
  camera.lookAt(0, 0, 0);

  if (_phaseAdvanceTimer) {
    clearTimeout(_phaseAdvanceTimer);
    _phaseAdvanceTimer = null;
  }

  const crosshair = document.getElementById('crosshair');
  const controlsHint = document.getElementById('controls-hint');
  crosshair?.classList.remove('visible');
  controlsHint?.classList.remove('visible');
  document.querySelectorAll('.phase-btn').forEach((b) => b.classList.remove('active'));

  if (document.pointerLockElement === renderer.domElement) {
    document.exitPointerLock();
  }
}

// ── Render loop ──────────────────────────────────────────────
function animate() {
  requestAnimationFrame(animate);

  const delta = Math.min(clock.getDelta(), 0.1);
  const PHASE_DUR = [8, 12, Infinity];

  if (camState.phase === 0) {
    // Satellite drop-in: spiral down from 450 → 80, stay above scene looking down
    const dur  = PHASE_DUR[0];
    camState.t = Math.min(camState.t + delta / dur, 1);
    const ease   = easeOut3(camState.t);
    const angle  = camState.t * Math.PI * 2;          // one full rotation
    const radius = 60 * (1 - ease * 0.7);             // spiral in tightly
    const height = 450 - ease * 370;                  // 450 → 80 (stay above)
    camera.position.lerp(new THREE.Vector3(
      Math.cos(angle) * radius,
      height,
      Math.sin(angle) * radius
    ), 0.07);
    camera.lookAt(0, 0, 0);

    if (camState.t >= 1 && !_phaseAdvanceTimer) {
      _phaseAdvanceTimer = setTimeout(() => goToPhase(1), 800);
    }

  } else if (camState.phase === 1) {
    // Flyover: sweep from one end to the other at height 60-80, looking down at ground
    const dur  = PHASE_DUR[1];
    camState.t = Math.min(camState.t + delta / dur, 1);
    const ease = camState.t < 0.5
      ? 2 * camState.t * camState.t
      : 1 - Math.pow(-2 * camState.t + 2, 2) / 2;
    const x = -90 + ease * 180;
    const y = 65 + Math.sin(ease * Math.PI) * 15;    // 65 → 80 → 65
    const z = Math.sin(ease * Math.PI * 1.2) * 40;
    camera.position.lerp(new THREE.Vector3(x, y, z), 0.05);
    // Look down at the scene center (y=0) ahead of camera
    camera.lookAt(x + 30, 0, z * 0.3);

    if (camState.t >= 1 && !_phaseAdvanceTimer) {
      _phaseAdvanceTimer = setTimeout(() => goToPhase(2), 600);
    }

  } else if (camState.phase === 2) {
    // WASD
    const speed = 12 * delta;
    const forward = new THREE.Vector3(Math.sin(yaw), 0, Math.cos(yaw));
    const right   = new THREE.Vector3(Math.cos(yaw), 0, -Math.sin(yaw));

    if (keys['KeyW'] || keys['ArrowUp'])   camera.position.addScaledVector(forward, speed);
    if (keys['KeyS'] || keys['ArrowDown']) camera.position.addScaledVector(forward, -speed);
    if (keys['KeyA'] || keys['ArrowLeft']) camera.position.addScaledVector(right, -speed);
    if (keys['KeyD'] || keys['ArrowRight'])camera.position.addScaledVector(right, speed);

    // Keep above scene
    camera.position.y = 15;
    camera.position.x = Math.max(-130, Math.min(130, camera.position.x));
    camera.position.z = Math.max(-110, Math.min(110, camera.position.z));

    // Look direction from yaw / pitch
    const lookDir = new THREE.Vector3(
      Math.sin(yaw) * Math.cos(pitch),
      Math.sin(pitch),
      Math.cos(yaw) * Math.cos(pitch)
    );
    camera.lookAt(camera.position.clone().add(lookDir));
  }

  // HUD altitude
  updateAltitude(Math.round(camera.position.y * 3.28084));

  renderer.render(scene, camera);
}

animate();

export { scene, camera, renderer, camState, goToPhase, loadLyraScene, resetViewerScene };
