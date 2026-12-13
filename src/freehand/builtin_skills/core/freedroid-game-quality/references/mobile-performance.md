# Mobile performance without unnecessary fidelity loss

## Capability and evidence
Distinguish phone building the game from device rendering it. Record actual device, OS, browser/WebView version, renderer/backend, viewport, render scale, device pixel ratio, build and preset. Query supported features/limits, texture formats, render-target support, shader precision, max dimensions and relevant browser capabilities. Verify a smoke scene, actual asset load and shader compilation. Don't infer GPU support from spec sheets alone. Do not require root or bypass Android security. Do not assume system thermal APIs are accessible from a web app; use frame-time trend and available measurements, with proper limitations.

Define sustained frame rate target and visual floor. Frame budget = 1000/FPS ms: 30 FPS ~33.33 ms; 60 FPS ~16.67 ms; 90 FPS ~11.11 ms; 120 FPS ~8.33 ms. These are whole-frame timing targets, not separately available CPU+GPU budgets. CPU/GPU can overlap; measure bottleneck. `requestAnimationFrame` delta indicates cadence, not direct GPU time. Use available GPU timestamp or disjoint timer query only when supported and valid. Use representative camera routes and gameplay for cold launch, warm runs and sustained tests (e.g. 5–10 minutes if feasible), record duration, sample count, median, p95/p99 frame times, stalls, graphics settings, memory observations and thermal change if measurable. Never confuse FPS average with smoothness. No fixed universal triangle/draw-call/texture budgets; derive from measured scene and device.

## Optimization order
1. Fix accidental waste: duplicate loops/renderers, repeated allocations, excessive UI rerenders, synchronous fetch/decode, leaks, oversized targets, repeated material creation, inactive objects. Profile JS/CPU, GPU and streaming separately if available.
2. Reduce CPU submissions: group by material and compatible meshes, instance repeated geometry, cull off-screen chunks, use static batches where appropriate, pool temporary objects and stagger simulation/nav work. Don't batch distant content into one always-visible object. Move suitable work to workers only if cost of copies and platform support justify it.
3. Reduce asset load and GPU memory: choose projected texture detail, mipmaps, KTX2 compressed format when supported, mesh compression and LOD, lazy-load chunks, bound caches, dispose textures/geometries/render targets and avoid double copies. GPU memory estimates aren't measured telemetry. For RGBA8 uncompressed base level W*H*4 bytes, full mip chain ~4/3, cubemap multiplies by six, MSAA and render targets add more. Actual allocation depends on formats and driver.
4. Reduce GPU shading: minimize overdraw (especially foliage/transparency and particles), limit visible shadow casters, fit shadow distance, use appropriate light counts and shader complexity, reduce costly full-resolution passes, cache environment captures. Preserve material response, contact, correct silhouettes and natural motion.
5. If still constrained, adapt render resolution gradually with hysteresis, effect sample count, far-distance LOD and optional effects. Change one lever at a time, compare fixed screenshots and movement. Never silently remove required gameplay, replace hero assets, reduce world size or alter physics fidelity in a way that changes behavior. A lower preset can use different approximations that preserve the visual design, not fake functionality.

## Preset contract
| Setting | Low / compatibility | Balanced | High | Ultra / Max (only if proven or explicitly unverified) |
|---|---|---|---|---|
| Core materials and authored assets | Preserved with appropriate LOD | Preserved | Preserved | Preserved |
| Lighting | IBL/baked + selected shadows | Better near shadows | Higher shadow detail/probes | Optional expensive supported dynamic techniques |
| Render scale | Measured adaptive | Measured | Higher when sustainable | Device-limited, user-controlled |
| Effects | Essential visual cues | Selected AA/effects | Refined AA/reflections | Optional validated advanced effects |
| World simulation | Same required state; distant LOD | Same | Same | Same required mechanics; richer optional detail |

Do not label a preset as Ultra purely because sliders are maxed. Ultra should have a documented visual advantage; if it fails performance target, retain as explicitly experimental/photo preset only if safe and requested, not default gameplay. Preserve a stable validated preset. Provide transparent user controls and recover automatically from context loss/device loss; pause/reload gracefully and restore resources or offer supported fallback. Do not push devices into unsafe heat; stop heavy tests when device signals overheating or becomes unstable.

## Regression
Compare identical build route, camera, seed, settings and device; record before/after p95 frame time and screenshots. Test long travel, scene unload/reload, resize, pause/resume, network interruption, memory growth and repeated level transitions. Use warm-up and report if tests are short. Mobile emulation validates UI layout only; actual hardware is required for GPU/thermal claims.
