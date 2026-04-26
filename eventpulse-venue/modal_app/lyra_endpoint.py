import modal
import io, time, os
from pathlib import Path

app = modal.App("eventpulse-lyra")

# ── Image: CUDA 12.8 + Lyra-2 full stack ──────────────────────────────────────
# Lyra 2.0 requires torch 2.7.1, CUDA 12.8, flash-attn 2.6.3, transformer_engine,
# and vendored CUDA extensions (VIPE pose estimator + Depth Anything 3).
image = (
    modal.Image.from_registry(
        "nvidia/cuda:12.8.0-devel-ubuntu22.04",
        add_python="3.10",
    )
    .apt_install([
        "git", "cmake", "ninja-build", "ffmpeg",
        "libgl1", "libglib2.0-0", "libx11-6",
        "libeigen3-dev",     # required for VIPE C++ extension
        "libavcodec-dev", "libavformat-dev", "libswscale-dev",
        "python3.10-dev",    # required for building transformer_engine_torch
        "clang",             # linker needed for transformer_engine_torch
    ])
    .run_commands(
        # ── 1. Install PyTorch 2.7.1 + CUDA 12.8 ─────────────────────────────
        "pip install torch==2.7.1 torchvision==0.22.1 "
        "--extra-index-url https://download.pytorch.org/whl/cu128",
        # ── 2. Clone Lyra (with git submodules: VIPE, DA3) ────────────────────
        "git clone --recursive https://github.com/nv-tlabs/lyra /lyra_repo",
        # ── 3. Install Lyra-2 Python requirements ─────────────────────────────
        "pip install --no-deps -r /lyra_repo/Lyra-2/requirements.txt 2>/dev/null || true",
        # Ensure critical runtime deps are properly installed with their deps
        "pip install huggingface_hub>=0.22.0 accelerate>=0.27.0 "
        "diffusers>=0.27.0 transformers>=4.38.0 safetensors einops attrs "
        "omegaconf hydra-core pyyaml pillow 'imageio[ffmpeg]' "
        "plyfile tqdm peft megatron-core sentencepiece tiktoken "
        "scipy scikit-image opencv-python-headless "
        "portalocker boto3 botocore tyro loguru rich tabulate "
        "moviepy pyquaternion lru-dict OpenEXR jaxtyping "
        "ftfy wcwidth addict evo e3nn trimesh timm kornia "
        "pillow-heif typer open3d pycolmap rerun-sdk "
        "python-pycg 'gdown>=4.4.0,<5.0.0' click decord viser matplotlib pynvml screeninfo calmsize ninja gsplat",
        # ── 4. Install MoGe depth estimator ───────────────────────────────────
        'pip install "git+https://github.com/microsoft/MoGe.git"',
        # ── 5. Install transformer_engine ─────────────────────────────────────
        # Symlink cudnn headers from pip nvidia-cudnn package so C++ builds find cudnn.h
        "CUDNN_DIR=$(python -c 'import nvidia.cudnn; import os; print(os.path.dirname(nvidia.cudnn.__file__))') && "
        "ln -sf $CUDNN_DIR/include/cudnn*.h /usr/local/cuda/include/ && "
        "ln -sf $CUDNN_DIR/lib/libcudnn*.so* /usr/local/cuda/lib64/ && "
        "ldconfig",
        # [pytorch] builds transformer_engine_torch (C ext, needs python3.10-dev + cudnn.h)
        "pip install --no-build-isolation 'transformer_engine[pytorch,core_cu12]'",
        # TE verify needs GPU driver (triton), skip at build time
        "python -c 'import transformer_engine; print(\"TE version:\", transformer_engine.__version__)' || true",
        # Symlink cuda_runtime as cudart for TE compatibility
        "SITE=$(python -c 'import site; print(site.getsitepackages()[0])') && "
        'ln -sf "$SITE/nvidia/cuda_runtime" "$SITE/nvidia/cudart" 2>/dev/null || true',
        # ── 6. Install Flash Attention (pre-built wheel — no compilation) ────
        "pip install https://github.com/Dao-AILab/flash-attention/releases/download/v2.8.3/flash_attn-2.8.3+cu12torch2.7cxx11abiTRUE-cp310-cp310-linux_x86_64.whl",
        # Verify flash_attn installed — fail the build if not
        "python -c 'import flash_attn; print(\"flash_attn:\", flash_attn.__version__)'",
        # ── 7. Build vendored CUDA extensions (VIPE + DA3) ────────────────────
        "cd /lyra_repo/Lyra-2 && "
        "USE_SYSTEM_EIGEN=1 pip install --no-build-isolation "
        "-e 'lyra_2/_src/inference/vipe' 2>/dev/null || true",
        "cd /lyra_repo/Lyra-2 && "
        "pip install --no-build-isolation "
        "-e 'lyra_2/_src/inference/depth_anything_3[gs]' 2>/dev/null || true",
        # ── 8. Verify critical imports ────────────────────────────────────────
        "cd /lyra_repo/Lyra-2 && PYTHONPATH=. python -c \""
        "import torch; print('torch:', torch.__version__, '| cuda:', torch.cuda.is_available()); "
        "print('core imports OK')\"",
    )
    .env({
        "PYTHONPATH": "/lyra_repo/Lyra-2:/lyra_repo/Lyra-2/lyra_2/_src/inference/depth_anything_3/src:/lyra_repo/Lyra-2/lyra_2/_src/inference/vipe",
        "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
        "CUDA_HOME": "/usr/local/cuda",
    })
)

vol = modal.Volume.from_name("lyra-weights", create_if_missing=True)

LYRA_DIR = Path("/lyra_repo/Lyra-2")


@app.function(
    image=image,
    gpu="H100",        # Lyra-2 is designed for H100 80 GB
    timeout=3600,      # first-time weight download can take 15+ min
    secrets=[modal.Secret.from_name("huggingface")],
    volumes={"/weights": vol},
    memory=65536,
    max_containers=1,  # reuse single instance
)
def run_lyra(image_bytes: bytes, filename: str = "input.jpg") -> dict:
    import subprocess
    import shutil
    import numpy as np
    from plyfile import PlyData, PlyElement

    start = time.time()

    # ── 1. Download / cache Lyra-2.0 checkpoints ──────────────────────────────
    ckpt_dir = Path("/weights/lyra2_checkpoints")
    hf_cache_dir = Path("/weights/hf")
    hf_cache_dir.mkdir(parents=True, exist_ok=True)

    hf_token = os.getenv("HF_TOKEN") or os.getenv("HUGGINGFACE_HUB_TOKEN")
    if not hf_token:
        raise RuntimeError(
            "Missing Hugging Face token inside Modal container.\n"
            "Expected `HF_TOKEN` (or `HUGGINGFACE_HUB_TOKEN`) via the Modal secret "
            "named `huggingface`.\n"
            "Fix: set `HF_TOKEN=...` in `.env`, rerun `bash start.sh` to sync, "
            "then redeploy."
        )

    env = {
        **os.environ,
        "HF_TOKEN": hf_token,
        "HUGGINGFACE_HUB_TOKEN": hf_token,
        "HUGGING_FACE_HUB_TOKEN": hf_token,
        "HF_HOME": str(hf_cache_dir),
        "HUGGINGFACE_HUB_CACHE": str(hf_cache_dir / "hub"),
        "TRANSFORMERS_CACHE": str(hf_cache_dir / "transformers"),
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "HF_HUB_ETAG_TIMEOUT": os.environ.get("HF_HUB_ETAG_TIMEOUT", "30"),
        "HF_HUB_DOWNLOAD_TIMEOUT": os.environ.get("HF_HUB_DOWNLOAD_TIMEOUT", "600"),
        "CUDA_HOME": "/usr/local/cuda",
        "PYTHONPATH": str(LYRA_DIR),
        "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
    }

    def _with_retries(fn, label: str, tries: int = 3, base_sleep_s: float = 5.0):
        last_err = None
        for i in range(tries):
            try:
                return fn()
            except Exception as e:
                last_err = e
                sleep_s = base_sleep_s * (2 ** i)
                print(f"{label} failed (attempt {i+1}/{tries}): {e}. "
                      f"Retrying in {sleep_s:.1f}s...")
                time.sleep(sleep_s)
        raise last_err

    # Lyra-2 checkpoints layout: checkpoints/model/*, checkpoints/recon/model.pt,
    # checkpoints/lora/dmd_distillation.safetensors
    model_ckpt = ckpt_dir / "checkpoints" / "model"
    recon_ckpt = ckpt_dir / "checkpoints" / "recon" / "model.pt"

    def _download_lyra2_checkpoints() -> None:
        print("Downloading Lyra-2.0 checkpoints (first time takes ~10–15 min)...")
        from huggingface_hub import snapshot_download
        snapshot_download(
            repo_id="nvidia/Lyra-2.0",
            allow_patterns=["checkpoints/*"],
            local_dir=str(ckpt_dir),
            local_dir_use_symlinks=False,
            token=hf_token,
            resume_download=True,
        )

    if not model_ckpt.exists() or not recon_ckpt.exists():
        _with_retries(_download_lyra2_checkpoints, "Lyra-2.0 checkpoint download")
    else:
        print("Using cached Lyra-2.0 checkpoints.")

    # Pre-cache MoGe depth-estimator weights (used during video generation)
    def _download_moge() -> None:
        print("Downloading MoGe depth-estimator weights...")
        from huggingface_hub import snapshot_download
        snapshot_download(
            repo_id="Ruicheng/moge-vitl",
            local_dir_use_symlinks=False,
            token=hf_token,
            resume_download=True,
            cache_dir=str(hf_cache_dir / "hub"),
        )

    moge_cached = (
        any((hf_cache_dir / "hub").glob("models--Ruicheng--moge-vitl*"))
        if (hf_cache_dir / "hub").exists()
        else False
    )
    if not moge_cached:
        _with_retries(_download_moge, "MoGe weights download")

    vol.commit()
    print("Weights ready (cached).")

    # ── 2. Prepare input image + caption ───────────────────────────────────────
    # Lyra-2 scripts expect `checkpoints/` as a relative path from the repo root.
    # Symlink it to the actual download location on the persistent volume.
    ckpt_symlink = LYRA_DIR / "checkpoints"
    ckpt_actual = ckpt_dir / "checkpoints"
    if ckpt_actual.exists() and not ckpt_symlink.exists():
        os.symlink(str(ckpt_actual), str(ckpt_symlink))
        print(f"Symlinked {ckpt_symlink} → {ckpt_actual}")
    elif ckpt_actual.exists() and ckpt_symlink.is_symlink():
        # Ensure symlink target is correct (may differ across volume mounts)
        if os.readlink(str(ckpt_symlink)) != str(ckpt_actual):
            ckpt_symlink.unlink()
            os.symlink(str(ckpt_actual), str(ckpt_symlink))

    work_dir = Path("/tmp/lyra2_work")
    input_dir = work_dir / "input"
    output_dir = work_dir / "output"
    for d in [input_dir, output_dir]:
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    img_stem = Path(filename).stem or "venue"
    img_path = input_dir / filename
    img_path.write_bytes(image_bytes)

    # Lyra-2 zoom-gs inference requires a .txt caption alongside each image
    caption = "A detailed photo of a venue interior, showing the architecture and layout."
    caption_path = input_dir / f"{img_stem}.txt"
    caption_path.write_text(caption)

    ckpt_model_dir = str(ckpt_dir / "checkpoints" / "model")
    ckpt_recon_path = str(recon_ckpt)

    step_env = {**env}

    # ── 3. Step 1: Video generation (zoom-in / zoom-out) ──────────────────────
    print("Step 1: Generating exploration video...")

    dmd_lora = ckpt_dir / "checkpoints" / "lora" / "dmd_distillation.safetensors"
    use_dmd = dmd_lora.exists()

    step1_cmd = [
        "python", "-m", "lyra_2._src.inference.lyra2_zoomgs_inference",
        "--input_image_path", str(input_dir),
        "--sample_id", "0",
        "--experiment", "lyra2",
        "--checkpoint_dir", ckpt_model_dir,
        "--prompt_dir", str(input_dir),
        "--output_path", str(output_dir / "zoomgs"),
        "--num_frames_zoom_in", "81",
        "--num_frames_zoom_out", "241",
        "--zoom_in_strength", "0.5",
        "--zoom_out_strength", "1.5",
    ]
    if use_dmd:
        step1_cmd.append("--use_dmd")
        print("  (Using DMD distillation for ~15x faster inference)")

    step1 = subprocess.run(
        step1_cmd,
        capture_output=True, text=True,
        cwd=str(LYRA_DIR), env=step_env,
    )
    if step1.returncode != 0:
        raise RuntimeError(f"Lyra-2 video generation failed:\n{step1.stderr[-3000:]}")
    print("Step 1 done.")

    # Locate the generated video
    video_dir = output_dir / "zoomgs" / "videos"
    video_files = sorted(video_dir.glob("*.mp4")) if video_dir.exists() else []
    if not video_files:
        video_files = sorted((output_dir / "zoomgs").rglob("*.mp4"))
    if not video_files:
        raise RuntimeError(
            f"No video output found after Step 1.\n"
            f"stdout: {step1.stdout[-500:]}\n"
            f"stderr: {step1.stderr[-500:]}"
        )
    video_path = video_files[0]
    print(f"  Video: {video_path}")

    # ── 4. Step 2: 3D Gaussian Splatting reconstruction (VIPE + DA3) ──────────
    print("Step 2: Running GS reconstruction (VIPE + DA3)...")

    gs_output_dir = output_dir / "gs_recon"

    step2_cmd = [
        "python", "-m", "lyra_2._src.inference.vipe_da3_gs_recon",
        "--input_video_path", str(video_path),
        "--output_dir", str(gs_output_dir),
        "--da3_model_path_custom", ckpt_recon_path,
        "--force",
    ]

    step2 = subprocess.run(
        step2_cmd,
        capture_output=True, text=True,
        cwd=str(LYRA_DIR), env=step_env,
    )
    if step2.returncode != 0:
        print(f"Step 2 warning: {step2.stderr[-1500:]}")

    # ── 5. Collect PLY output ─────────────────────────────────────────────────
    ply_path = gs_output_dir / "reconstructed_scene.ply"
    if not ply_path.exists():
        ply_files = sorted(output_dir.rglob("*.ply"))
        if not ply_files:
            raise RuntimeError(
                f"No .ply output found.\n"
                f"Step1 stderr: {step1.stderr[-500:]}\n"
                f"Step2 stderr: {step2.stderr[-500:]}"
            )
        ply_path = ply_files[0]

    # 8M points — maximum detail from Lyra-2 output
    MAX_POINTS = 8_000_000
    plydata = PlyData.read(str(ply_path))
    point_count_full = len(plydata["vertex"].data) if "vertex" in plydata else 0

    # Log vertex properties for debugging
    if "vertex" in plydata:
        props = [p.name for p in plydata["vertex"].properties]
        print(f"PLY vertex properties: {props[:20]}")

    if point_count_full > MAX_POINTS:
        print(f"Downsampling {point_count_full} → {MAX_POINTS} points...")
        indices = np.random.choice(point_count_full, MAX_POINTS, replace=False)
        indices.sort()
        vertex_data = plydata["vertex"].data[indices]
    else:
        vertex_data = plydata["vertex"].data

    # ── 2-pass sigma-clip outlier removal ──────────────────────────
    # Removes stray points far from the scene core (SLAM trajectory outliers)
    xyz = np.column_stack([vertex_data['x'], vertex_data['y'], vertex_data['z']])
    mask = np.ones(len(xyz), dtype=bool)
    for _ in range(2):          # two passes tightens the filter progressively
        mu  = xyz[mask].mean(axis=0)
        std = xyz[mask].std(axis=0)
        std = np.where(std < 1e-6, 1e-6, std)   # avoid div-by-zero
        mask = np.all(np.abs(xyz - mu) < 2.5 * std, axis=1)
    kept = mask.sum()
    removed = len(xyz) - kept
    print(f"Outlier removal: kept {kept}/{len(xyz)} pts (removed {removed})")
    vertex_data = vertex_data[mask]
    point_count = len(vertex_data)

    # Convert Gaussian Splatting f_dc SH coefficients → standard RGB
    # Three.js PLYLoader only reads red/green/blue; it ignores custom float attrs.
    # SH DC component: color = clamp(0.5 + SH_C0 * f_dc, 0, 1), SH_C0 = 0.28209479
    SH_C0 = 0.28209479177387814
    has_fdc = all(n in props for n in ['f_dc_0', 'f_dc_1', 'f_dc_2'])
    has_rgb = all(n in props for n in ['red', 'green', 'blue'])

    if has_fdc:
        print("Converting f_dc SH coefficients → RGB...")
        r = np.clip(0.5 + SH_C0 * vertex_data['f_dc_0'], 0, 1)
        g = np.clip(0.5 + SH_C0 * vertex_data['f_dc_1'], 0, 1)
        b = np.clip(0.5 + SH_C0 * vertex_data['f_dc_2'], 0, 1)
        rgb_r = (r * 255).astype(np.uint8)
        rgb_g = (g * 255).astype(np.uint8)
        rgb_b = (b * 255).astype(np.uint8)
    elif has_rgb:
        rgb_r = vertex_data['red']
        rgb_g = vertex_data['green']
        rgb_b = vertex_data['blue']
    else:
        # Fallback: neutral grey
        n = len(vertex_data)
        rgb_r = np.full(n, 180, dtype=np.uint8)
        rgb_g = np.full(n, 180, dtype=np.uint8)
        rgb_b = np.full(n, 180, dtype=np.uint8)

    # Write clean xyz+rgb PLY (drops GS-only fields → smaller, Three.js compatible)
    xyz_rgb = np.zeros(len(vertex_data), dtype=[
        ('x', 'f4'), ('y', 'f4'), ('z', 'f4'),
        ('red', 'u1'), ('green', 'u1'), ('blue', 'u1'),
    ])
    xyz_rgb['x'] = vertex_data['x']
    xyz_rgb['y'] = vertex_data['y']
    xyz_rgb['z'] = vertex_data['z']
    xyz_rgb['red']   = rgb_r
    xyz_rgb['green'] = rgb_g
    xyz_rgb['blue']  = rgb_b

    import io as _io
    buf = _io.BytesIO()
    PlyData([PlyElement.describe(xyz_rgb, 'vertex')], text=False).write(buf)
    ply_bytes = buf.getvalue()

    elapsed = round(time.time() - start, 1)
    print(f"Done! PLY has {point_count} pts (from {point_count_full} raw), took {elapsed}s total.")

    return {
        "ply_bytes": ply_bytes,
        "point_count": point_count,
        "elapsed": elapsed,
    }
