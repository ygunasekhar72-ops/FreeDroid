---
name: 3d-world-builder
description: Build rich, self-contained, 60fps mobile-first Three.js 3D worlds and interactive explorations with custom shaders, procedural audio, touch joysticks, photo mode, and offline single-file HTML export.
---
# 3D World Builder (FreeDroid Mobile WebGL)

Use this playbook when building interactive 3D worlds, architectural walks, landscapes, or exploratory simulations designed to run smoothly on Android browsers and preview via FreeDroid's 1-tap **Open in browser**.

## Core Architecture
1. **Single-File Offline Delivery:** Bundle HTML, CSS, JS, procedural textures (canvas/data-URI), and synthesized Web Audio so the output opens offline with zero broken CDN links.
2. **Mobile-First Controls:**
   - Bottom-left virtual touch joystick (`pointerdown`/`pointermove`/`pointerup` with `touch-action: none`) for movement.
   - Drag anywhere on the viewport to look around (yaw/pitch clamped to ±80°), plus desktop WASD + mouse fallback.
   - Dedicated action buttons (sprint, jump/interact, photo mode, fast-travel map, pause/settings).
3. **Visual Polish & Lighting:**
   - Hemisphere + directional sun light with warm golden-hour defaults, subtle exponential fog matching the horizon gradient, and ACESFilmic tone mapping (`renderer.toneMappingExposure`).
   - Use `THREE.InstancedMesh` for repeated props (trees, foliage, grass tufts, lampposts, railings) to keep draw calls under 80 on mobile GPUs.
   - Cap `renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))` for crisp visuals without thermal throttling.
4. **World Interactivity & Atmosphere:**
   - Add named fast-travel landmarks/stops, contextual proximity prompts, 24-hour time-of-day slider, wind-driven vertex animation for foliage/water, and synthesized ambient audio (filtered noise wind/water + procedural chimes/birds via `AudioContext` unlocked on first gesture).
5. **Verification:** Always validate JS syntax (`node --check` or browser console check), confirm zero uncaught runtime errors, and verify touch hit targets are at least `44x44px`.
