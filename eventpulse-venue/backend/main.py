import asyncio
import os
import uuid
from pathlib import Path

import aiofiles
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

# ── Load environment ─────────────────────────────────────────
load_dotenv()

# ── Paths ────────────────────────────────────────────────────
BASE_DIR        = Path(__file__).parent.parent
SAMPLE_SCENES   = BASE_DIR / "sample_scenes"
FALLBACK_PLY    = SAMPLE_SCENES / "concession_fallback.ply"
DIST_DIR        = BASE_DIR / "dist"

# ── Modal setup ──────────────────────────────────────────────
_modal_configured = False
lyra_fn = None

try:
    import modal
    lyra_fn = modal.Function.from_name("eventpulse-lyra", "run_lyra")
    _modal_configured = True
except Exception:
    pass

# ── In-memory job store ───────────────────────────────────────
# { job_id: { status, progress, demo_mode, ply_path, error } }
jobs: dict[str, dict] = {}

# ── App ──────────────────────────────────────────────────────
app = FastAPI(title="EventPulse Venue Intelligence API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Static: sample scenes ─────────────────────────────────────
if SAMPLE_SCENES.exists():
    app.mount("/sample_scenes", StaticFiles(directory=str(SAMPLE_SCENES)), name="sample_scenes")

# ── Background processing task ────────────────────────────────

async def _simulate_progress(job_id: str) -> None:
    """Tick progress from 16 → 84 while Lyra is running (~4 min total)."""
    for i in range(16, 85):
        await asyncio.sleep(4)
        if job_id not in jobs:
            break
        if jobs[job_id]["status"] != "processing":
            break
        jobs[job_id]["progress"] = i


async def _process_job(job_id: str, image_bytes: bytes, filename: str) -> None:
    jobs[job_id]["status"]   = "processing"
    jobs[job_id]["progress"] = 15

    try:
        if lyra_fn is None:
            raise RuntimeError("Modal not configured")

        # Kick off simulated progress ticks while we wait for Modal
        asyncio.create_task(_simulate_progress(job_id))

        # Call Modal in a thread so we don't block the event loop
        result = await asyncio.to_thread(lyra_fn.remote, image_bytes, filename)
        ply_bytes = result["ply_bytes"]

        # Persist PLY next to sample scenes for serving
        out_path = SAMPLE_SCENES / f"{job_id}.ply"
        async with aiofiles.open(out_path, "wb") as f:
            await f.write(ply_bytes)

        jobs[job_id].update({
            "status":      "complete",
            "progress":    100,
            "demo_mode":   False,
            "ply_path":    str(out_path),
            "point_count": result.get("point_count"),
            "elapsed":     result.get("elapsed"),
        })

    except Exception as exc:
        # Graceful fallback: serve the demo PLY
        jobs[job_id].update({
            "status":    "complete",
            "progress":  100,
            "demo_mode": True,
            "ply_path":  str(FALLBACK_PLY),
            "error":     str(exc),
        })


# ── API routes ────────────────────────────────────────────────

@app.get("/api/health")
async def health():
    return {"status": "ok", "modal_configured": _modal_configured}


@app.post("/api/process-venue")
async def process_venue(file: UploadFile = File(...)):
    image_bytes = await file.read()
    job_id      = str(uuid.uuid4())

    jobs[job_id] = {
        "status":    "queued",
        "progress":  5,
        "demo_mode": False,
        "ply_path":  None,
        "error":     None,
    }

    asyncio.create_task(_process_job(job_id, image_bytes, file.filename or "upload"))
    return {"job_id": job_id}


@app.get("/api/job/{job_id}")
async def get_job(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    # Never expose filesystem path
    return {
        "status":      job["status"],
        "progress":    job["progress"],
        "demo_mode":   job["demo_mode"],
        "error":       job["error"],
        "point_count": job.get("point_count"),
        "elapsed":     job.get("elapsed"),
    }


@app.get("/api/scene/{job_id}/scene.ply")
async def serve_ply(job_id: str):
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    if job["status"] != "complete":
        raise HTTPException(status_code=202, detail="Scene not ready yet")

    ply_path = job.get("ply_path") or str(FALLBACK_PLY)
    path = Path(ply_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="PLY file not found")

    async with aiofiles.open(path, "rb") as f:
        data = await f.read()

    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"Content-Length": str(len(data))},
    )


# ── Frontend static build (must be LAST) ──────────────────────
if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(DIST_DIR), html=True), name="frontend")
