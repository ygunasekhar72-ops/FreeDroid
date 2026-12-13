"""Pure-Python Procedural 3D Modeling & Binary glTF 2.0 (.glb) / OBJ Exporter.

Standard-library only (zero native C++/Blender dependencies) so AI agents on
Android can generate real PBR 3D models, terrain meshes, lathed props, and
multi-part scenes directly on-device in milliseconds.
"""
from __future__ import annotations

import argparse
import json
import math
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

Vec3 = tuple[float, float, float]


@dataclass
class Mesh:
    name: str
    positions: list[Vec3]
    indices: list[int]
    normals: list[Vec3] = field(default_factory=list)
    color: tuple[float, float, float, float] = (0.78, 0.78, 0.82, 1.0)
    metallic: float = 0.1
    roughness: float = 0.65

    def __post_init__(self) -> None:
        if not self.normals or len(self.normals) != len(self.positions):
            self.normals = compute_vertex_normals(self.positions, self.indices)

    def bounds(self) -> tuple[Vec3, Vec3]:
        xs = [p[0] for p in self.positions]
        ys = [p[1] for p in self.positions]
        zs = [p[2] for p in self.positions]
        return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def parse_hex_color(hex_str: str | None) -> tuple[float, float, float, float]:
    if not hex_str:
        return (0.78, 0.78, 0.82, 1.0)
    s = hex_str.strip().lstrip("#")
    if len(s) == 6:
        r, g, b = int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0
        return (r, g, b, 1.0)
    if len(s) == 8:
        r, g, b, a = (int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4, 6))
        return (r, g, b, a)
    raise ValueError(f"Invalid hex color: {hex_str!r}")


def _sub(a: Vec3, b: Vec3) -> Vec3:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _cross(a: Vec3, b: Vec3) -> Vec3:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(v: Vec3) -> Vec3:
    ln = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / ln, v[1] / ln, v[2] / ln) if ln > 1e-12 else (0.0, 1.0, 0.0)


def compute_vertex_normals(positions: Sequence[Vec3], indices: Sequence[int]) -> list[Vec3]:
    acc = [[0.0, 0.0, 0.0] for _ in positions]
    for i in range(0, len(indices) - 2, 3):
        i0, i1, i2 = indices[i], indices[i + 1], indices[i + 2]
        n = _cross(_sub(positions[i1], positions[i0]), _sub(positions[i2], positions[i0]))
        for idx in (i0, i1, i2):
            acc[idx][0] += n[0]
            acc[idx][1] += n[1]
            acc[idx][2] += n[2]
    return [_norm((v[0], v[1], v[2])) for v in acc]


def transform_mesh(
    mesh: Mesh,
    position: Vec3 = (0.0, 0.0, 0.0),
    rotation_deg: Vec3 = (0.0, 0.0, 0.0),
    scale: Vec3 = (1.0, 1.0, 1.0),
) -> Mesh:
    rx, ry, rz = (math.radians(a) for a in rotation_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)

    def xform(p: Vec3) -> Vec3:
        x, y, z = p[0] * scale[0], p[1] * scale[1], p[2] * scale[2]
        # Rx
        y, z = y * cx - z * sx, y * sx + z * cx
        # Ry
        x, z = x * cy + z * sy, -x * sy + z * cy
        # Rz
        x, y = x * cz - y * sz, x * sz + y * cz
        return (x + position[0], y + position[1], z + position[2])

    new_pos = [xform(p) for p in mesh.positions]
    return Mesh(
        name=mesh.name,
        positions=new_pos,
        indices=list(mesh.indices),
        color=mesh.color,
        metallic=mesh.metallic,
        roughness=mesh.roughness,
    )


def make_box(name: str = "box", sx: float = 1.0, sy: float = 1.0, sz: float = 1.0, **kw: Any) -> Mesh:
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    faces = [
        ((-hx, -hy, hz), (hx, -hy, hz), (hx, hy, hz), (-hx, hy, hz), (0.0, 0.0, 1.0)),
        ((hx, -hy, -hz), (-hx, -hy, -hz), (-hx, hy, -hz), (hx, hy, -hz), (0.0, 0.0, -1.0)),
        ((-hx, hy, hz), (hx, hy, hz), (hx, hy, -hz), (-hx, hy, -hz), (0.0, 1.0, 0.0)),
        ((-hx, -hy, -hz), (hx, -hy, -hz), (hx, -hy, hz), (-hx, -hy, hz), (0.0, -1.0, 0.0)),
        ((hx, -hy, hz), (hx, -hy, -hz), (hx, hy, -hz), (hx, hy, hz), (1.0, 0.0, 0.0)),
        ((-hx, -hy, -hz), (-hx, -hy, hz), (-hx, hy, hz), (-hx, hy, -hz), (-1.0, 0.0, 0.0)),
    ]
    pos: list[Vec3] = []
    nrm: list[Vec3] = []
    idx: list[int] = []
    for v0, v1, v2, v3, n in faces:
        base = len(pos)
        pos.extend([v0, v1, v2, v3])
        nrm.extend([n, n, n, n])
        idx.extend([base, base + 1, base + 2, base, base + 2, base + 3])
    return Mesh(name=name, positions=pos, indices=idx, normals=nrm, **kw)


def make_sphere(name: str = "sphere", radius: float = 0.5, segments: int = 24, **kw: Any) -> Mesh:
    segs = max(6, min(int(segments), 128))
    rings = max(4, segs // 2)
    pos: list[Vec3] = []
    nrm: list[Vec3] = []
    idx: list[int] = []
    for r in range(rings + 1):
        phi = math.pi * r / rings
        sp, cp = math.sin(phi), math.cos(phi)
        for s in range(segs + 1):
            theta = 2.0 * math.pi * s / segs
            nx, ny, nz = sp * math.cos(theta), cp, sp * math.sin(theta)
            pos.append((nx * radius, ny * radius, nz * radius))
            nrm.append((nx, ny, nz))
    stride = segs + 1
    for r in range(rings):
        for s in range(segs):
            a = r * stride + s
            b = a + stride
            idx.extend([a, b, a + 1, b, b + 1, a + 1])
    return Mesh(name=name, positions=pos, indices=idx, normals=nrm, **kw)


def make_lathe(
    profile: Sequence[tuple[float, float]],
    name: str = "lathe",
    segments: int = 24,
    **kw: Any,
) -> Mesh:
    if len(profile) < 2:
        raise ValueError("Lathe profile requires at least 2 (radius, y) points.")
    segs = max(6, min(int(segments), 128))
    pos: list[Vec3] = []
    idx: list[int] = []
    for r_val, y_val in profile:
        r_clamped = max(0.0, float(r_val))
        for s in range(segs + 1):
            ang = 2.0 * math.pi * s / segs
            pos.append((r_clamped * math.cos(ang), float(y_val), r_clamped * math.sin(ang)))
    stride = segs + 1
    for ring in range(len(profile) - 1):
        for s in range(segs):
            a = ring * stride + s
            b = a + stride
            idx.extend([a, a + 1, b, b, a + 1, b + 1])
    return Mesh(name=name, positions=pos, indices=idx, **kw)


def make_cylinder(name: str = "cylinder", radius: float = 0.5, height: float = 1.0, segments: int = 24, **kw: Any) -> Mesh:
    hy = height * 0.5
    profile = [(0.0, -hy), (radius, -hy), (radius, hy), (0.0, hy)]
    return make_lathe(profile, name=name, segments=segments, **kw)


def make_cone(name: str = "cone", radius: float = 0.5, height: float = 1.0, segments: int = 24, **kw: Any) -> Mesh:
    hy = height * 0.5
    profile = [(0.0, -hy), (radius, -hy), (0.001, hy)]
    return make_lathe(profile, name=name, segments=segments, **kw)


def make_torus(
    name: str = "torus",
    major_radius: float = 0.5,
    minor_radius: float = 0.16,
    segments: int = 28,
    **kw: Any,
) -> Mesh:
    u_seg = max(8, min(int(segments), 128))
    v_seg = max(6, u_seg // 2)
    pos: list[Vec3] = []
    idx: list[int] = []
    for i in range(u_seg + 1):
        u = 2.0 * math.pi * i / u_seg
        cu, su = math.cos(u), math.sin(u)
        for j in range(v_seg + 1):
            v = 2.0 * math.pi * j / v_seg
            cv, sv = math.cos(v), math.sin(v)
            r = major_radius + minor_radius * cv
            pos.append((r * cu, minor_radius * sv, r * su))
    stride = v_seg + 1
    for i in range(u_seg):
        for j in range(v_seg):
            a = i * stride + j
            b = a + stride
            idx.extend([a, b, a + 1, b, b + 1, a + 1])
    return Mesh(name=name, positions=pos, indices=idx, **kw)


def make_terrain(name: str = "terrain", segments: int = 24, seed: int = 7, **kw: Any) -> Mesh:
    n = max(4, min(int(segments), 96))
    pos: list[Vec3] = []
    idx: list[int] = []
    for iz in range(n + 1):
        fz = (iz / n) - 0.5
        for ix in range(n + 1):
            fx = (ix / n) - 0.5
            h = (
                0.35 * math.sin((fx * 5.2) + seed * 0.7) * math.cos((fz * 4.7) - seed * 0.4)
                + 0.18 * math.sin((fx * 11.3 - fz * 9.1) + seed)
                + 0.07 * math.cos(fx * 21.0 + fz * 17.0)
            )
            pos.append((fx, h, fz))
    stride = n + 1
    for iz in range(n):
        for ix in range(n):
            a = iz * stride + ix
            b = a + stride
            idx.extend([a, b, a + 1, b, b + 1, a + 1])
    return Mesh(name=name, positions=pos, indices=idx, **kw)


def build_shape(
    shape: str,
    *,
    name: str | None = None,
    segments: int = 24,
    profile: Sequence[tuple[float, float]] | None = None,
    color: str | None = None,
    metallic: float = 0.1,
    roughness: float = 0.65,
    position: Vec3 = (0.0, 0.0, 0.0),
    rotation: Vec3 = (0.0, 0.0, 0.0),
    scale: Vec3 = (1.0, 1.0, 1.0),
) -> Mesh:
    sh = shape.strip().lower()
    mat = {"color": parse_hex_color(color), "metallic": float(metallic), "roughness": float(roughness)}
    nm = name or sh
    if sh == "box":
        m = make_box(name=nm, **mat)
    elif sh == "sphere":
        m = make_sphere(name=nm, segments=segments, **mat)
    elif sh == "cylinder":
        m = make_cylinder(name=nm, segments=segments, **mat)
    elif sh == "cone":
        m = make_cone(name=nm, segments=segments, **mat)
    elif sh == "torus":
        m = make_torus(name=nm, segments=segments, **mat)
    elif sh == "lathe":
        m = make_lathe(profile or [(0.2, 0.0), (0.5, 0.4), (0.3, 1.0)], name=nm, segments=segments, **mat)
    elif sh == "terrain":
        m = make_terrain(name=nm, segments=segments, **mat)
    else:
        raise ValueError(f"Unsupported shape: {shape!r}")
    if position != (0.0, 0.0, 0.0) or rotation != (0.0, 0.0, 0.0) or scale != (1.0, 1.0, 1.0):
        m = transform_mesh(m, position=position, rotation_deg=rotation, scale=scale)
    return m


def export_glb(meshes: Sequence[Mesh], output_path: Path | str) -> dict[str, Any]:
    """Export one or more meshes as a valid binary glTF 2.0 (.glb) file."""
    if not meshes:
        raise ValueError("At least one mesh is required to export GLB.")

    bin_buf = bytearray()
    buffer_views: list[dict[str, Any]] = []
    accessors: list[dict[str, Any]] = []
    materials: list[dict[str, Any]] = []
    gltf_meshes: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []

    def append_bytes(raw: bytes, target: int) -> int:
        while len(bin_buf) % 4 != 0:
            bin_buf.append(0)
        offset = len(bin_buf)
        bin_buf.extend(raw)
        bv_idx = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(raw), "target": target})
        return bv_idx

    total_verts = 0
    total_tris = 0

    for i, m in enumerate(meshes):
        total_verts += len(m.positions)
        total_tris += len(m.indices) // 3
        p_min, p_max = m.bounds()

        pos_bytes = b"".join(struct.pack("<3f", *p) for p in m.positions)
        nrm_bytes = b"".join(struct.pack("<3f", *n) for n in m.normals)
        idx_bytes = b"".join(struct.pack("<I", idx_val) for idx_val in m.indices)

        bv_pos = append_bytes(pos_bytes, 34962)
        bv_nrm = append_bytes(nrm_bytes, 34962)
        bv_idx = append_bytes(idx_bytes, 34963)

        acc_pos = len(accessors)
        accessors.append({
            "bufferView": bv_pos, "componentType": 5126, "count": len(m.positions),
            "type": "VEC3", "min": list(p_min), "max": list(p_max),
        })
        acc_nrm = len(accessors)
        accessors.append({
            "bufferView": bv_nrm, "componentType": 5126, "count": len(m.normals), "type": "VEC3",
        })
        acc_idx = len(accessors)
        accessors.append({
            "bufferView": bv_idx, "componentType": 5125, "count": len(m.indices), "type": "SCALAR",
        })

        mat_idx = len(materials)
        materials.append({
            "name": f"{m.name}_mat",
            "pbrMetallicRoughness": {
                "baseColorFactor": list(m.color),
                "metallicFactor": m.metallic,
                "roughnessFactor": m.roughness,
            },
        })

        gltf_meshes.append({
            "name": m.name,
            "primitives": [{
                "attributes": {"POSITION": acc_pos, "NORMAL": acc_nrm},
                "indices": acc_idx,
                "material": mat_idx,
            }],
        })
        nodes.append({"name": m.name, "mesh": i})

    while len(bin_buf) % 4 != 0:
        bin_buf.append(0)

    gltf_doc = {
        "asset": {"version": "2.0", "generator": "FreeDroid mesh3d"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": gltf_meshes,
        "materials": materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_buf)}],
    }

    json_bytes = json.dumps(gltf_doc, separators=(",", ":")).encode("utf-8")
    while len(json_bytes) % 4 != 0:
        json_bytes += b" "

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_buf)
    header = struct.pack("<4sII", b"glTF", 2, total_len)
    json_chunk = struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
    bin_chunk = struct.pack("<II", len(bin_buf), 0x004E4942) + bytes(bin_buf)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(header + json_chunk + bin_chunk)
    return {"path": str(out), "format": "glb", "meshes": len(meshes), "vertices": total_verts, "triangles": total_tris, "bytes": total_len}


def export_obj(meshes: Sequence[Mesh], output_path: Path | str) -> dict[str, Any]:
    """Export one or more meshes as Wavefront .obj with vertex normals."""
    if not meshes:
        raise ValueError("At least one mesh is required to export OBJ.")
    lines = ["# Generated by FreeDroid mesh3d"]
    v_offset = 1
    total_verts = 0
    total_tris = 0
    for m in meshes:
        lines.append(f"o {m.name}")
        for x, y, z in m.positions:
            lines.append(f"v {x:.6f} {y:.6f} {z:.6f}")
        for nx, ny, nz in m.normals:
            lines.append(f"vn {nx:.6f} {ny:.6f} {nz:.6f}")
        for i in range(0, len(m.indices) - 2, 3):
            a, b, c = m.indices[i] + v_offset, m.indices[i + 1] + v_offset, m.indices[i + 2] + v_offset
            lines.append(f"f {a}//{a} {b}//{b} {c}//{c}")
        v_offset += len(m.positions)
        total_verts += len(m.positions)
        total_tris += len(m.indices) // 3
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    payload = "\n".join(lines) + "\n"
    out.write_text(payload, encoding="utf-8")
    return {"path": str(out), "format": "obj", "meshes": len(meshes), "vertices": total_verts, "triangles": total_tris, "bytes": len(payload.encode("utf-8"))}


def _parse_vec3(raw: str | None, default: Vec3) -> Vec3:
    if not raw:
        return default
    vals = [float(x.strip()) for x in raw.split(",")]
    if len(vals) != 3:
        raise ValueError(f"Expected 3 comma-separated floats, got {raw!r}")
    return (vals[0], vals[1], vals[2])


def _parse_profile(raw: str | None) -> list[tuple[float, float]] | None:
    if not raw:
        return None
    pts: list[tuple[float, float]] = []
    for pair in raw.split(";"):
        pair = pair.strip()
        if not pair:
            continue
        r_s, y_s = pair.split(",")
        pts.append((float(r_s.strip()), float(y_s.strip())))
    return pts


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="FreeDroid procedural 3D modeling & GLB/OBJ exporter")
    ap.add_argument("--shape", default="box", help="box|sphere|cylinder|cone|torus|lathe|terrain")
    ap.add_argument("--scene", help="Path to multi-part scene JSON spec")
    ap.add_argument("--output", required=True, help="Output .glb or .obj file path")
    ap.add_argument("--segments", type=int, default=24)
    ap.add_argument("--profile", help="Lathe profile 'r0,y0;r1,y1;...'")
    ap.add_argument("--color", default="#c7c7d1")
    ap.add_argument("--metallic", type=float, default=0.1)
    ap.add_argument("--roughness", type=float, default=0.65)
    ap.add_argument("--position", help="x,y,z")
    ap.add_argument("--rotation", help="rx,ry,rz in degrees")
    ap.add_argument("--scale", help="sx,sy,sz")
    args = ap.parse_args(argv)

    meshes: list[Mesh] = []
    if args.scene:
        spec = json.loads(Path(args.scene).read_text(encoding="utf-8"))
        for part in spec.get("parts", []):
            meshes.append(build_shape(
                part.get("shape", "box"),
                name=part.get("name"),
                segments=int(part.get("segments", 24)),
                profile=[tuple(pt) for pt in part["profile"]] if part.get("profile") else None,
                color=part.get("color"),
                metallic=float(part.get("metallic", 0.1)),
                roughness=float(part.get("roughness", 0.65)),
                position=tuple(part.get("position", (0.0, 0.0, 0.0))),
                rotation=tuple(part.get("rotation", (0.0, 0.0, 0.0))),
                scale=tuple(part.get("scale", (1.0, 1.0, 1.0))),
            ))
    else:
        meshes.append(build_shape(
            args.shape,
            segments=args.segments,
            profile=_parse_profile(args.profile),
            color=args.color,
            metallic=args.metallic,
            roughness=args.roughness,
            position=_parse_vec3(args.position, (0.0, 0.0, 0.0)),
            rotation=_parse_vec3(args.rotation, (0.0, 0.0, 0.0)),
            scale=_parse_vec3(args.scale, (1.0, 1.0, 1.0)),
        ))

    out = Path(args.output)
    info = export_obj(meshes, out) if out.suffix.lower() == ".obj" else export_glb(meshes, out)
    print(json.dumps(info))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
