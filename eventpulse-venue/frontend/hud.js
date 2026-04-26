// ── HUD module ───────────────────────────────────────────────

let altValueEl = null;
let modeValueEl  = null;
let modeSubEl    = null;
let phaseLabelEl = null;
let demoBadgeEl  = null;
let backBtnEl    = null;
let phaseHideTimer = null;

export function initHUD() {
  // ── Scanlines overlay ──────────────────────────────────────
  const scanlines = el('div', { id: 'scanlines' });
  document.body.appendChild(scanlines);

  // ── Top bar ────────────────────────────────────────────────
  const topbar = el('div', { id: 'topbar' });
  topbar.appendChild(html(`
    <div class="logo">EVENT<span class="pulse">PULSE</span></div>
    <div class="venue-title">Venue Intelligence Platform</div>
    <div class="live-indicator"><span class="live-dot"></span> Live</div>
  `));
  document.body.appendChild(topbar);

  // ── Panel TL — altitude ────────────────────────────────────
  const panelTL = el('div', { id: 'panel-tl', class: 'corner-panel' });
  altValueEl = el('div', { class: 'panel-value' });
  altValueEl.textContent = '0';
  panelTL.appendChild(html(`<div class="panel-label">Altitude</div>`));
  panelTL.appendChild(altValueEl);
  panelTL.appendChild(html(`<div class="panel-unit">ft</div>`));
  document.body.appendChild(panelTL);

  // ── Panel TR — scene mode ──────────────────────────────────
  const panelTR = el('div', { id: 'panel-tr', class: 'corner-panel' });
  modeValueEl = el('div', { class: 'panel-value' });
  modeValueEl.textContent = '—';
  modeSubEl = el('div', { class: 'panel-label', style: 'margin-top:4px' });
  modeSubEl.textContent = '';
  panelTR.appendChild(html(`<div class="panel-label">Scene Mode</div>`));
  panelTR.appendChild(modeValueEl);
  panelTR.appendChild(modeSubEl);
  document.body.appendChild(panelTR);

  // ── Phase label (centred bottom) ───────────────────────────
  phaseLabelEl = el('div', { id: 'phase-label' });
  document.body.appendChild(phaseLabelEl);

  // ── Phase nav ──────────────────────────────────────────────
  const phaseNav = el('div', { id: 'phase-nav' });
  const phaseNames = ['Drop In', 'Flyover', 'Walkthrough'];
  phaseNames.forEach((name, i) => {
    const btn = el('button', { class: 'phase-btn', 'data-phase': String(i) });
    btn.textContent = name;
    phaseNav.appendChild(btn);
  });
  document.body.appendChild(phaseNav);

  // ── Crosshair ──────────────────────────────────────────────
  const crosshair = el('div', { id: 'crosshair' });
  document.body.appendChild(crosshair);

  // ── Controls hint ──────────────────────────────────────────
  const hint = el('div', { id: 'controls-hint' });
  hint.innerHTML = 'WASD — Move &nbsp;|&nbsp; Mouse — Look<br>Click canvas to capture pointer &nbsp;|&nbsp; ESC — Release';
  document.body.appendChild(hint);

  // ── Demo badge ─────────────────────────────────────────────
  demoBadgeEl = el('div', { class: 'demo-badge hidden' });
  demoBadgeEl.textContent = 'DEMO MODE — SAMPLE SCENE';
  document.body.appendChild(demoBadgeEl);

  // ── Back button ────────────────────────────────────────────
  backBtnEl = el('button', { id: 'back-btn', class: 'hidden', type: 'button' });
  backBtnEl.textContent = '↩ New Scan';
  document.body.appendChild(backBtnEl);
}

// ── Update helpers ───────────────────────────────────────────

export function updateAltitude(feet) {
  if (altValueEl) altValueEl.textContent = feet;
}

export function updateMode(label, sublabel = '') {
  if (modeValueEl) modeValueEl.textContent = label;
  if (modeSubEl)   modeSubEl.textContent   = sublabel;
}

export function showPhaseLabel(text) {
  if (!phaseLabelEl) return;
  if (phaseHideTimer) clearTimeout(phaseHideTimer);
  phaseLabelEl.textContent = text;
  phaseLabelEl.classList.add('visible');
  phaseHideTimer = setTimeout(() => phaseLabelEl.classList.remove('visible'), 2500);
}

export function setDemoMode(bool) {
  if (!demoBadgeEl) return;
  demoBadgeEl.classList.toggle('hidden', !bool);
}

export function setBackButtonVisible(bool) {
  if (!backBtnEl) return;
  backBtnEl.classList.toggle('hidden', !bool);
}

// ── Tiny DOM helpers ─────────────────────────────────────────

function el(tag, attrs = {}) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') node.className = v;
    else node.setAttribute(k, v);
  }
  return node;
}

function html(str) {
  const wrap = document.createElement('div');
  wrap.innerHTML = str.trim();
  const frag = document.createDocumentFragment();
  while (wrap.firstChild) frag.appendChild(wrap.firstChild);
  return frag;
}
