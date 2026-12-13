---
name: 3d-procedural-modeling
description: Generate real binary glTF 2.0 (.glb) and Wavefront (.obj) 3D models procedurally on-device using FreeDroid's zero-dependency Python mesh3d modeling engine.
---
# 3D Procedural Modeling (`freehand.tools.mesh3d`)

Use FreeDroid's built-in pure-Python 3D modeling engine to generate manifold `.glb` (binary glTF 2.0 with PBR materials and smooth normals) and `.obj` assets directly on Android—no Blender or external C++ libraries required.

## CLI Quick Reference
```bash
# Single procedural mesh to binary glTF 2.0 (.glb) or .obj
python3 -m freehand.tools.mesh3d --shape torus --output ring.glb --color "#e6a832" --metallic 0.85 --roughness 0.25
python3 -m freehand.tools.mesh3d --shape terrain --output hills.glb --segments 48 --scale 10,2.5,10 --color "#4d7c4f"
python3 -m freehand.tools.mesh3d --shape lathe --output lantern.glb --profile "0.1,0;0.45,0.2;0.5,0.9;0.25,1.2;0.05,1.35" --color "#d97706"

# Compose a multi-part 3D scene from a JSON spec
python3 -m freehand.tools.mesh3d --scene scene.json --output model.glb
```

## Supported Shapes
- `box`, `sphere`, `cylinder`, `cone`, `torus`
- `lathe` (revolve any 2D `(radius, y)` profile 360° for vases, pillars, rockets, chess pieces, lanterns, pagodas)
- `terrain` (seeded procedural heightfield with smooth vertex normals)
- `scene.json`: array of `parts`, each with `name`, `shape`, `position [x,y,z]`, `rotation [rx,ry,rz]` (degrees), `scale [sx,sy,sz]`, `color "#rrggbb"`, `metallic`, `roughness`, and optional `segments`/`profile`.

## Python API
Import `freehand.tools.mesh3d` directly in build scripts to build parametric assemblies, inspect vertex/triangle counts and bounding boxes, and export `.glb` or `.obj` straight into your web app or Three.js project.
