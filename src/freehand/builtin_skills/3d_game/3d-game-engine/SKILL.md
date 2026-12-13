---
name: 3d-game-engine
description: Architect playable 3D browser and mobile games with fixed-timestep physics, collision detection, character/vehicle controllers, HUD state machines, procedural SFX, and 60fps object pooling.
---
# 3D Game Engine & Playable Mobile Games

Use this playbook when building playable 3D action, racing, platformer, puzzle, or arcade games in HTML5/WebGL for Android and desktop.

## Production Game Loop
1. **Fixed-Timestep Simulation:** Accumulate `dt = Math.min(rawDt, 0.05)` and step physics at a fixed `1/60`s interval so movement, gravity, and jumps behave identically on 60Hz and 120Hz phones.
2. **Collision & Movement:**
   - Implement clean sphere-vs-AABB and capsule/cylinder ground-height resolvers with slide response (separate X/Z axis resolution so players glide along walls instead of sticking).
   - Add coyote time (~100ms) and jump buffering (~100ms) for responsive platforming.
3. **Zero-GC Frame Discipline:**
   - Pre-allocate scratch `THREE.Vector3`, `THREE.Quaternion`, and `THREE.Box3` objects outside `requestAnimationFrame`.
   - Pool projectiles, particles, and collectibles instead of creating/disposing meshes mid-gameplay.
4. **Game State Machine & UX:**
   - Clean states: `title` → `playing` → `paused` → `gameover`/`victory`, with instant 1-tap restart (`reset()`).
   - Responsive HUD: score/timer/health, crisp hit feedback (camera shake, flash, Web Audio SFX), and dual touch + keyboard controls.
5. **Custom 3D Assets:** Generate reusable `.glb` or `.obj` props with `python3 -m freehand.tools.mesh3d` when bespoke sculpted models are needed beyond primitives.
