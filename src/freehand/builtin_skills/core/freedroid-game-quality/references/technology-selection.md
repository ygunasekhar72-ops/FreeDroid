# Technology selection — choose by evidence, not popularity

## Selection procedure
Preserve the existing stack if viable. Otherwise select by output (browser, native Android, or existing desktop project), game type, target GPU, expected visual quality, input, memory/storage/network budget, licensing and ability to actually build and test on Android. The development runtime (Alpine/PRoot, host Android, or remote service if authorized) and final renderer (browser/WebView/native) are different environments. A Node build can succeed while browser GPU initialization fails. A browser engine is not a Linux native game engine.

Before committing: check architecture and libc; check available node/npm or other toolchain versions; consult dependency engine requirements; test a representative import, local server and production build; initialize renderer on intended target; inspect required extensions/features/limits, render PBR assets and shadows, load actual decoders and a minimal collision world. Pin mutually compatible versions and lockfiles. Avoid speculative mass installs, unnecessary native addons, and duplicate render/physics libraries. If a package needs unsupported native binaries, prefer a verified pure JS/WASM alternative or choose an already supported format. Never bypass approvals to make a smoke test pass.

## Recommended combinations (candidates, not preinstalled dependencies)
| Scenario | First candidate | Alternatives and trigger |
|---|---|---|
| Realistic architectural walkthrough / exploration | TypeScript + Vite + Three.js + glTF + PBR/IBL + baked indirect light + optional Rapier | Babylon.js if integrated scene tools, probes, animation and physics simplify project; PlayCanvas Engine if its scene/component workflow fits |
| Dynamic realistic browser world | Three.js WebGPURenderer + TSL, compressed glTF, Rapier WASM if needed, instancing and streaming | Babylon.js WebGPU engine or PlayCanvas; choose only after required features and device behavior verified. Explicitly test WebGL2 fallback |
| Broad mobile compatibility | Three.js WebGLRenderer, standard material, HDR environment, baked lightmaps, selective shadows, compressed assets | Babylon.js WebGL2; use simpler shader paths where needed, not a separate inferior game |
| 2D game | Phaser + TypeScript + texture atlases + Web Audio | Canvas 2D for small games; PixiJS when primarily rendering custom 2D, add existing gameplay/physics library as needed |
| Native Android game | Existing supported Godot/Unity/Unreal project if its complete build toolchain actually works | Godot Android editor is a distinct app with documented limitations, not an assumed part of FreeDroid; never require desktop-only Unreal/Unity editor workflows for a phone-only task without approval |
| Static 360 experience | Cubemap/equirectangular panorama + interactive navigation | True 3D if free movement, parallax or collision requested; don't misrepresent a panorama as freely navigable 3D |
| Existing React web game | Preserve framework; use existing R3F if already suitable | Plain TS/engine integration for new high-frequency simulation; don't use reactive UI updates per object per frame |

Three.js WebGPURenderer has WebGL2 fallback, but WebGPU-specific compute and individual TSL effects may not run on that backend. A WebGLRenderer GLSL shader is not automatically portable to TSL/WGSL. Keep backend-specific effects behind capability checks and test the complete visual pipeline separately. WebGPU requires a suitable secure context; inspect actual browser origin and adapter, not only `navigator.gpu`. Never force insecure flags. If WebGPU fails, use a deliberate supported WebGL2 profile with equivalent art direction, not a black screen. See sources.

## Component catalogue
| Need | Candidate tools / techniques | Selection constraint |
|---|---|---|
| Bundling | Vite + TypeScript; existing project tooling | Validate Node version, production base path and asset URLs; no build framework for simple single-file request unless needed |
| Rendering | Three.js / Babylon.js / PlayCanvas Engine | One renderer per scene; choose engine docs matching version |
| GPU shader | TSL for supported Three WebGPU pipeline; WGSL for WebGPU; GLSL ES for WebGL2 | Match renderer and feature support; prefer existing built-in materials first |
| Physically based shading | Standard metallic-roughness PBR, prefiltered IBL, normal map, AO | Only add clearcoat, sheen, transmission or subsurface approximations for relevant materials |
| Static indirect light | Authored/baked lightmaps, probes, HDRI | Bake externally only if assets/toolchain available and authorized; don't claim a bake exists if not |
| Shadows | Directional cascades or fitted shadow frustum; cached static shadows | Only when implemented in selected engine; protect contact and temporal stability |
| Reflections | Environment probe; local box projection; planar reflection; SSR | Probe for cheap broad reflection, planar for hero flat water/mirror, SSR when budget supports it; no SSR claims of offscreen content |
| Anti-aliasing | MSAA for compatible forward path, FXAA/SMAA as available, TAA when motion vectors and history supported | Check actual edges, foliage shimmer, ghosting and GPU cost |
| Physics | Rapier JS/WASM, existing engine physics (e.g., Babylon physics integration when supported) | Confirm WASM loading, package/plugin licensing and platform support; don't run two authoritative physics systems |
| Character motion | Renderer animation mixer / engine animation graph, IK, capsule controller | Rig/clip match, collision-based movement; avoid root-motion conflicts |
| Pathfinding | Grid A* for simple planar maps; recast-navigation-js for complex walkable meshes | Test WASM and navmesh generation budgets; don't use full navmesh if grid works |
| Assets | glTF/GLB with standard PBR; Khronos validator; glTF Transform; meshoptimizer | Verify native CLI availability before relying on it; avoid lossy conversions without visual comparison |
| Textures | KTX2/Basis Universal when encoder/decoder supported; ordinary WebP/PNG/JPEG with budget as fallback | ETC1S for appropriate color maps, UASTC for sensitive normal/material maps after comparison; compressed transfer != GPU compression |
| Audio | Web Audio API; existing engine audio; Howler when project benefits | Spatial audio through appropriate listener/panner; gesture and lifecycle handling |
| Workers | Web Workers / WASM for CPU tasks; OffscreenCanvas only when verified | Transfer buffers deliberately, prevent copy storms; threads/SAB require correct isolation and support |
| Persistence | IndexedDB for web saves; small preferences in localStorage | Version schemas, handle quota/private mode and recovery; never store credentials |
| Testing | Existing browser preview, screenshots, console, automated tests; Playwright only if browser executable runs | Emulated touch/viewport is not real Android GPU validation |

## Algorithm choices
Small static scenes: hand-authored scene graph, simple colliders, spatially placed props and high-quality baked lighting; no ECS or procedural generation requirement. Large worlds: chunk streaming, seeded generation, spatial index, LOD with hysteresis, pooled objects, progressive loading. Dense vegetation: instanced meshes by species/material/LOD, alpha-tested foliage, wind shader; impostors at distance only if acceptable. Crowds: batched state updates, navmesh or grid, local avoidance and animation LOD; no per-NPC LLM. Water: flow maps for rivers, Gerstner for surface swell, FFT only for justified open ocean, shallow-water simulation only if real fluid interactions are required and validated. Atmosphere: procedural sky or precomputed scattering when supported; volumetric effects optional. Use existing algorithms rather than implementing an entire renderer from scratch.

Record in the project: chosen stack, rejected alternatives with reasons, verified versions, smoke tests, supported/unsupported features, fallback and build commands. Reevaluate after material changes or when an API is missing. Do not select technology based on invented benchmark results.
