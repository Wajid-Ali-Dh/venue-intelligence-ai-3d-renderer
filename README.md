# EventPulse Venue Intelligence — 3D Venue Renderer

> Upload a single photo of any sports venue. Watch AI generate a fully explorable 3D world. A cinematic fly-through plays automatically in the browser.

![EventPulse](https://img.shields.io/badge/EventPulse-Venue%20Intelligence-4ade80?style=for-the-badge&labelColor=000000)
![NVIDIA Lyra](https://img.shields.io/badge/NVIDIA-Lyra%202.0-76b900?style=for-the-badge)
![Modal](https://img.shields.io/badge/Modal.com-A100%20GPU-22d3ee?style=for-the-badge)

---

## What It Does

1. **Drag & drop** a venue photo (JPEG/PNG) onto the browser
2. A **progress screen** shows while NVIDIA Lyra 2.0 generates the 3D scene on an A100 GPU (~3–4 minutes)
3. The browser **auto-plays** a cinematic sequence:
   - **Satellite Drop-In** — spiral descent from 450 ft altitude to course level (8 sec)
   - **Cinematic Flyover** — left-to-right sweep 15–20 units above terrain (12 sec)
   - **First-Person Walkthrough** — WASD + mouse look at eye height
4. **Phase nav buttons** let you jump between any mode
5. If Modal is unavailable, a **synthetic fallback scene** loads instantly with a "Demo Mode" badge

---

## Architecture

```
┌─────────────────┐     upload      ┌──────────────────┐     Modal.call()    ┌──────────────────────┐
│  Three.js       │ ─────────────▶ │  FastAPI          │ ──────────────────▶ │  Modal A100 Worker   │
│  Frontend       │                 │  Backend          │                     │  (NVIDIA Lyra 2.0)   │
│  (Vite, port    │ ◀─ job polling ─│  (uvicorn, 8000) │ ◀── .ply bytes ──── │  lyra_endpoint.py    │
│   3000)         │                 │                   │                     │  ~3–4 min inference  │
└─────────────────┘                 └──────────────────┘                     └──────────────────────┘
```

**Tech Stack:**
- **NVIDIA Lyra 2.0** — single-image → 3D point cloud (Gen3C diffusion + 3DGS reconstruction)
- **Modal.com** — serverless A100 GPU, pay-per-use, ~$2–4 per demo run
- **FastAPI** — async background job processing, `.ply` file serving
- **Three.js** — browser-side PLY rendering with custom camera choreography
- **Vite** — frontend build tool (vanilla JS, no React)

---

## Required File Structure

```
eventpulse-venue/
├── modal_app/
│   └── lyra_endpoint.py       # Modal A100 GPU worker — runs Lyra 2.0 inference
├── backend/
│   ├── main.py                # FastAPI server — job queue, progress, PLY serving
│   └── requirements.txt       # Python dependencies
├── frontend/
│   ├── index.html             # Upload UI + progress screen + polling
│   ├── viewer.js              # Three.js PLY renderer + camera choreography
│   ├── hud.js                 # HUD overlay — branding, altitude, mode labels
│   └── style.css              # Dark cinematic aesthetic
├── sample_scenes/
│   └── concession_fallback.ply  # Synthetic golf course (~50k points) for fallback
├── scripts/
│   └── generate_fallback_ply.py # Generates the fallback PLY on first run
├── package.json               # Three.js + Vite deps
├── .env.example               # Required environment variables
├── start.sh                   # One-command launch script
└── README.md                  # This file
```

---

## Setup

### Prerequisites

| Tool | Install |
|------|---------|
| Python 3.10+ | [python.org](https://python.org) |
| Node.js 18+ | [nodejs.org](https://nodejs.org) |
| Modal CLI | `pip install modal && modal token new` |
| HuggingFace account | Accept [Lyra license](https://huggingface.co/nvidia/Lyra) |

### 1. Clone & configure

```bash
git clone <repo-url>
cd eventpulse-venue
cp .env.example .env
```

Edit `.env` with your credentials:

```env
MODAL_TOKEN_ID=your_modal_token_id
MODAL_TOKEN_SECRET=your_modal_token_secret
HF_TOKEN=your_huggingface_token          # Required for Lyra weights download
BACKEND_URL=http://localhost:8000        # Or your deployed Railway URL
```

Get your Modal token: `modal token new` → copy from `~/.modal.toml`  
Get your HuggingFace token: [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens)

### 2. Install Python backend dependencies

```bash
pip install -r backend/requirements.txt
```

### 3. Launch (one command)

```bash
bash start.sh
```

This will:
- ✅ Validate environment and CLI tools
- ✅ Generate fallback scene if missing
- ✅ Install frontend npm packages if missing
- ✅ Build the Vite frontend
- ✅ Deploy the Lyra endpoint to Modal (~2–3 min first time)
- ✅ Start the FastAPI backend on port 8000

Then in a second terminal:

```bash
npm run dev   # starts Vite dev server on port 3000
```

Open **http://localhost:3000**

---

## API Reference

### `POST /api/process-venue`

Accepts a venue image upload and queues a Lyra inference job.

**Request:** `multipart/form-data`
| Field | Type | Description |
|-------|------|-------------|
| `file` | File | JPEG or PNG image of the venue |

**Response:** `200 OK`
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "queued"
}
```

---

### `GET /api/job/{job_id}`

Poll for job status and progress.

**Response:** `200 OK`
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "processing",      // queued | processing | complete | error
  "progress": 62,              // 0–100
  "demo_mode": false,          // true if fallback scene is served
  "point_count": 48293,        // populated when complete
  "elapsed": 187.4             // seconds, populated when complete
}
```

**Poll interval:** every 5 seconds while status is `queued` or `processing`.

---

### `GET /api/scene/{job_id}/scene.ply`

Download the generated PLY point cloud.

**Response:** Binary `.ply` file (`application/octet-stream`)

Only available when `status == "complete"`.

---

### `GET /api/health`

Health check.

**Response:** `200 OK` → `{"status": "ok"}`

---

## Camera Controls

### Phase 1 — Satellite Drop-In (auto)
- Spiral descent from altitude 450 → 0 over 8 seconds
- Cubic easing — fast initial drop, smooth landing
- Auto-advances to Flyover after completion

### Phase 2 — Cinematic Flyover (auto)
- Camera sweeps left-to-right, 15–20 units above terrain centroid
- 12-second duration, linear motion
- Auto-advances to Walkthrough after completion

### Phase 3 — First-Person Walkthrough
| Control | Action |
|---------|--------|
| `W` | Move forward |
| `S` | Move backward |
| `A` | Strafe left |
| `D` | Strafe right |
| `Mouse` | Look around (requires pointer lock — click the scene first) |
| `Esc` | Release pointer lock |

### Manual Phase Navigation
Click the **Drop In / Flyover / Walkthrough** buttons in the HUD to jump between phases at any time.

---

## Modal GPU Worker Details

**File:** `modal_app/lyra_endpoint.py`

| Setting | Value |
|---------|-------|
| Base image | `nvcr.io/nvidia/pytorch:23.10-py3` |
| GPU | A100 (80GB VRAM) |
| Memory | 32 GB RAM |
| Timeout | 900 seconds |
| Weights volume | `lyra-weights` at `/weights` |
| Weights size | ~15 GB (downloaded once, cached) |

**Inference Pipeline:**
1. **Step 1 — Gen3C Diffusion** (`torchrun`): Takes the input image, generates multi-view consistent video frames using the Gen3C diffusion model
2. **Step 2 — 3DGS Reconstruction** (`accelerate launch`): Converts the generated frames into a 3D Gaussian Splatting point cloud, exported as `.ply`

**Weight caching:** On first run, Lyra model weights (~15 GB) are downloaded from HuggingFace and stored in a Modal Volume (`lyra-weights`). All subsequent runs skip the download — cold start is ~30 seconds instead of ~15 minutes.

---

## Cost Estimate

| Item | Cost |
|------|------|
| A100 GPU (per demo run, ~4 min) | ~$2.00–$4.00 |
| Modal base fee | $0 (pay-per-use) |
| Weight download (first run only) | ~$0.10 egress |
| **Typical per-demo cost** | **~$2–4** |

Modal provides $30 free credit on signup — enough for 7–15 demo runs.

---

## Fallback Scene

If Modal inference fails (timeout, weight download error, GPU unavailability), the app automatically serves `sample_scenes/concession_fallback.ply` — a synthetic golf course point cloud (~50,000 points) generated by `scripts/generate_fallback_ply.py`.

A **"DEMO MODE — SAMPLE SCENE"** badge appears in the HUD to indicate the fallback is active.

To regenerate the fallback:
```bash
python3 scripts/generate_fallback_ply.py
```

---

## Visual Design

| Element | Value |
|---------|-------|
| Background | `#000000` |
| Accent (green) | `#4ade80` |
| Secondary (cyan) | `#22d3ee` |
| Display font | Bebas Neue (Google Fonts) |
| Body font | DM Sans (Google Fonts) |
| Panel style | Frosted glass (`backdrop-filter: blur`) |
| Overlay | CSS scanlines texture |
| Target resolution | 1080p (16:9) |

---

## Deployment (Production)

The backend is configured for **Railway** deployment:

```bash
railway login
railway init
railway up
```

Environment variables to set in Railway dashboard:
- `MODAL_TOKEN_ID`
- `MODAL_TOKEN_SECRET`
- `HF_TOKEN`

Update `BACKEND_URL` in your `.env` to the Railway URL, then rebuild the frontend:
```bash
npm run build
```

The `Procfile` and `railway.toml` are already configured.

---

## Troubleshooting

**`bash start.sh` exits with "No .env file"**
→ Run `cp .env.example .env` and fill in your tokens.

**Modal deploy fails with authentication error**
→ Run `modal token new` and paste your token ID + secret into `.env`.

**Lyra inference fails with `demo_mode: true`**
→ Check Modal logs: `modal logs eventpulse-lyra`. Common causes:
- HuggingFace token not accepted for Lyra weights license
- GPU OOM (rare on A100 80GB)
- Network timeout during weight download (retry — volume caches on success)

**Frontend shows blank canvas**
→ Open browser DevTools → Console. Most likely the backend isn't running on port 8000.

**`cv2` import error in Modal**
→ Already patched in `lyra_endpoint.py` via sed fix on `cv2/typing/__init__.py`.

---

## License

- **Lyra 2.0 weights:** NVIDIA Research License — [nvidia/Lyra on HuggingFace](https://huggingface.co/nvidia/Lyra)
- **Application code:** MIT

---

*Built with NVIDIA Lyra 2.0 · Modal · Three.js · FastAPI · Vite*
