import os
import random
from pathlib import Path


def _clamp_u8(x: float) -> int:
    return max(0, min(255, int(round(x))))


def _write_ply_xyzrgb(path: Path, points_xyz, colors_rgb_u8) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = len(points_xyz)
    header = "\n".join(
        [
            "ply",
            "format ascii 1.0",
            f"element vertex {n}",
            "property float x",
            "property float y",
            "property float z",
            "property uchar red",
            "property uchar green",
            "property uchar blue",
            "end_header",
        ]
    )
    with path.open("w", encoding="utf-8") as f:
        f.write(header + "\n")
        for (x, y, z), (r, g, b) in zip(points_xyz, colors_rgb_u8):
            f.write(f"{x:.5f} {y:.5f} {z:.5f} {r:d} {g:d} {b:d}\n")


def generate_fallback_golf_course(seed: int = 42):
    rng = random.Random(seed)

    points = []
    colors = []

    # ~50k points total
    n_terrain = 30000
    n_trees = 8000
    n_sand = 4000
    n_water = 5000
    n_club = 3000

    # --- Flat terrain plane with slight elevation variation (green) ---
    for _ in range(n_terrain):
        x = rng.uniform(-50.0, 50.0)
        y = rng.uniform(-50.0, 50.0)
        z = rng.uniform(0.0, 0.5)
        points.append((x, y, z))
        colors.append((34, 139, 34))

    # --- Tree clusters at edges (dark green) ---
    for _cluster in range(8):
        cx = rng.uniform(-50.0, 50.0)
        cy = (45.0 if rng.random() > 0.5 else -45.0) + rng.uniform(-5.0, 5.0)
        per = n_trees // 8
        for _ in range(per):
            # Box-muller for approximate normal distribution
            u1, u2 = max(1e-9, rng.random()), rng.random()
            r = (-(2.0 * __import__("math").log(u1))) ** 0.5
            theta = 2.0 * __import__("math").pi * u2
            nx = r * __import__("math").cos(theta)
            ny = r * __import__("math").sin(theta)
            x = cx + nx * 3.0
            y = cy + ny * 3.0
            z = rng.uniform(0.0, 5.0)
            points.append((x, y, z))
            colors.append((0, 100, 0))

    # --- Sand traps (tan) ---
    sand_centers = [(-15.0, 10.0), (20.0, -20.0), (5.0, 30.0)]
    per = n_sand // len(sand_centers)
    for cx, cy in sand_centers:
        for _ in range(per):
            u1, u2 = max(1e-9, rng.random()), rng.random()
            r = (-(2.0 * __import__("math").log(u1))) ** 0.5
            theta = 2.0 * __import__("math").pi * u2
            nx = r * __import__("math").cos(theta)
            ny = r * __import__("math").sin(theta)
            x = cx + nx * 4.0
            y = cy + ny * 4.0
            z = rng.uniform(0.0, 0.2)
            points.append((x, y, z))
            colors.append((210, 180, 140))

    # --- Water hazard (blue) ---
    for _ in range(n_water):
        x = rng.uniform(-10.0, 10.0)
        y = rng.uniform(-5.0, 5.0)
        z = rng.uniform(-0.3, 0.0)
        points.append((x, y, z))
        colors.append((30, 144, 255))

    # --- Clubhouse footprint (gray) ---
    for _ in range(n_club):
        x = rng.uniform(35.0, 48.0)
        y = rng.uniform(35.0, 48.0)
        z = rng.uniform(0.0, 3.0)
        points.append((x, y, z))
        colors.append((169, 169, 169))

    # Ensure u8
    colors_u8 = [(_clamp_u8(r), _clamp_u8(g), _clamp_u8(b)) for (r, g, b) in colors]
    return points, colors_u8


def main() -> None:
    out_path = Path(__file__).parent.parent / "sample_scenes" / "concession_fallback.ply"
    out_path = out_path.resolve()

    points, colors = generate_fallback_golf_course(seed=42)
    _write_ply_xyzrgb(out_path, points, colors)
    print(f"Generated fallback PLY: {len(points)} points -> {out_path}")


if __name__ == "__main__":
    main()
