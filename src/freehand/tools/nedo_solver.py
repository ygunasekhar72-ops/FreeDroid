"""On-device XPBD Deformable Cloth & Soft-Body Physics Solver for FreeDroid (Phase 6).

Standard-library only (zero PyTorch/CUDA/GPU dependencies) so Android phone-only
users can run real multi-frame deformable cloth, flag, cape, and soft-body
simulations completely offline, exporting Three.js animation JSON and binary
glTF 2.0 (.glb) / OBJ meshes via `freehand.tools.mesh3d`.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any, Sequence

from freehand.tools import mesh3d


def simulate_cloth(
    *,
    preset: str = "cloth",
    nx: int = 10,
    ny: int = 10,
    frames: int = 16,
    substeps: int = 4,
    dt: float = 1.0 / 30.0,
    gravity: float = -9.81,
    wind: tuple[float, float, float] = (2.4, 0.2, 1.1),
    stiffness: float = 0.85,
) -> dict[str, Any]:
    """Run an XPBD distance-constraint cloth simulation on CPU and return frames + topology."""
    nx = max(3, min(int(nx), 32))
    ny = max(3, min(int(ny), 32))
    frames = max(2, min(int(frames), 120))
    substeps = max(1, min(int(substeps), 10))
    stiffness = max(0.05, min(float(stiffness), 1.0))

    width, height = 1.6, 1.6
    dx = width / nx
    dy = height / ny
    stride = nx + 1

    # Initial grid positions & inverse masses
    pos: list[list[float]] = []
    vel: list[list[float]] = []
    inv_mass: list[float] = []

    p_kind = preset.strip().lower()
    for iy in range(ny + 1):
        for ix in range(nx + 1):
            x = (ix / nx - 0.5) * width
            y = (1.0 - iy / ny) * height
            z = 0.0
            pos.append([x, y, z])
            vel.append([0.0, 0.0, 0.0])
            # Pinning rules by preset
            if p_kind == "flag":
                pinned = ix == 0
            elif p_kind == "cape":
                pinned = iy == 0 and (ix in (0, nx, nx // 2))
            else:  # cloth / drape: pin top corners
                pinned = iy == 0 and (ix == 0 or ix == nx)
            inv_mass.append(0.0 if pinned else 1.0)

    # Structural + shear distance constraints
    constraints: list[tuple[int, int, float]] = []
    diag = math.hypot(dx, dy)
    for iy in range(ny + 1):
        for ix in range(nx + 1):
            i = iy * stride + ix
            if ix < nx:
                constraints.append((i, i + 1, dx))
            if iy < ny:
                constraints.append((i, i + stride, dy))
            if ix < nx and iy < ny:
                constraints.append((i, i + stride + 1, diag))
                constraints.append((i + 1, i + stride, diag))

    # Triangle indices
    indices: list[int] = []
    for iy in range(ny):
        for ix in range(nx):
            a = iy * stride + ix
            b = a + stride
            indices.extend([a, b, a + 1, b, b + 1, a + 1])

    recorded_frames: list[list[list[float]]] = []
    sub_dt = dt / substeps
    wx, wy, wz = wind

    for f in range(frames):
        recorded_frames.append([[round(v[0], 5), round(v[1], 5), round(v[2], 5)] for v in pos])
        gust = 1.0 + 0.35 * math.sin(f * 0.45)
        for _ in range(substeps):
            prev = [p[:] for p in pos]
            # Predict positions with gravity + wind + gentle damping
            for i in range(len(pos)):
                if inv_mass[i] == 0.0:
                    continue
                vel[i][0] = vel[i][0] * 0.992 + (wx * gust) * sub_dt
                vel[i][1] = vel[i][1] * 0.992 + (gravity + wy) * sub_dt
                vel[i][2] = vel[i][2] * 0.992 + (wz * gust) * sub_dt
                pos[i][0] += vel[i][0] * sub_dt
                pos[i][1] += vel[i][1] * sub_dt
                pos[i][2] += vel[i][2] * sub_dt
                # Floor collision at y = 0
                if pos[i][1] < 0.0:
                    pos[i][1] = 0.0
                    vel[i][1] = max(0.0, vel[i][1])

            # Solve XPBD distance constraints (3 Gauss-Seidel iterations)
            for _it in range(3):
                for a, b, rest in constraints:
                    wa, wb = inv_mass[a], inv_mass[b]
                    wsum = wa + wb
                    if wsum == 0.0:
                        continue
                    rx = pos[b][0] - pos[a][0]
                    ry = pos[b][1] - pos[a][1]
                    rz = pos[b][2] - pos[a][2]
                    dist = math.sqrt(rx * rx + ry * ry + rz * rz)
                    if dist < 1e-8:
                        continue
                    corr = ((dist - rest) / dist) * stiffness / wsum
                    if wa > 0.0:
                        pos[a][0] += rx * corr * wa
                        pos[a][1] += ry * corr * wa
                        pos[a][2] += rz * corr * wa
                    if wb > 0.0:
                        pos[b][0] -= rx * corr * wb
                        pos[b][1] -= ry * corr * wb
                        pos[b][2] -= rz * corr * wb

            # Update velocities from corrected positions
            inv_dt = 1.0 / sub_dt
            for i in range(len(pos)):
                if inv_mass[i] == 0.0:
                    continue
                vel[i][0] = (pos[i][0] - prev[i][0]) * inv_dt
                vel[i][1] = (pos[i][1] - prev[i][1]) * inv_dt
                vel[i][2] = (pos[i][2] - prev[i][2]) * inv_dt

    # Compute total displacement metric to confirm non-trivial physical motion
    first, last = recorded_frames[0], recorded_frames[-1]
    max_disp = max(
        math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)
        for a, b in zip(first, last)
    )

    return {
        "engine": "freedroid-xpbd-cpu",
        "preset": p_kind,
        "nx": nx,
        "ny": ny,
        "vertices_per_frame": len(pos),
        "triangles": len(indices) // 3,
        "frames_count": len(recorded_frames),
        "max_displacement": round(max_disp, 5),
        "indices": indices,
        "frames": recorded_frames,
    }


def export_simulation(
    sim: dict[str, Any],
    output_dir: Path | str,
    *,
    color: str = "#6366f1",
) -> dict[str, Any]:
    """Write Three.js animation JSON + final-frame binary glTF 2.0 (.glb) into output_dir."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    anim_path = out / "simulation.json"
    anim_path.write_text(json.dumps(sim), encoding="utf-8")

    final_verts = [tuple(v) for v in sim["frames"][-1]]
    final_mesh = mesh3d.Mesh(
        name=f"nedo_{sim['preset']}_final",
        positions=final_verts,
        indices=sim["indices"],
        color=mesh3d.parse_hex_color(color),
        metallic=0.05,
        roughness=0.75,
    )
    glb_path = out / "final_frame.glb"
    glb_info = mesh3d.export_glb([final_mesh], glb_path)
    return {
        "engine": sim["engine"],
        "preset": sim["preset"],
        "frames_count": sim["frames_count"],
        "vertices_per_frame": sim["vertices_per_frame"],
        "triangles": sim["triangles"],
        "max_displacement": sim["max_displacement"],
        "simulation_json": str(anim_path),
        "final_glb": str(glb_path),
        "glb_bytes": glb_info["bytes"],
    }


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FreeDroid on-device XPBD deformable physics solver")
    ap.add_argument("--preset", default="cloth", help="cloth|flag|cape")
    ap.add_argument("--nx", type=int, default=10)
    ap.add_argument("--ny", type=int, default=10)
    ap.add_argument("--frames", type=int, default=16)
    ap.add_argument("--color", default="#6366f1")
    ap.add_argument("--output", required=True, help="Output directory for simulation.json and final_frame.glb")
    args = ap.parse_args(argv)

    sim = simulate_cloth(preset=args.preset, nx=args.nx, ny=args.ny, frames=args.frames)
    result = export_simulation(sim, args.output, color=args.color)
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
