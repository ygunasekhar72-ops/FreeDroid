# Production recipes by game type

These are decision templates, not engine code. Choose matching recipe and load linked domain guides. Keep existing working stack. All features conditional on target and user contract.

## Photorealistic architectural explorer
Candidate: TypeScript/Vite + Three.js or Babylon.js + glTF authored architectural assets + IBL/baked indirect light + capsule controller if needed. First prove one room, outdoor transition and staircase. Build reference-based scale, wall thickness, door recesses, trim, real materials, coherent sun orientation and interior exposure. Implement actual door/stair/collision interactions. Use room-based visibility, static mesh optimization and local probes; test near/far windows, shadows, reflective surfaces and touch travel. Never use panorama-only imagery for a free-movement promise. Read visual-fidelity, assets, worlds, physics, experience.

## Natural open-world exploration
Candidate: compatible 3D renderer + heightfield/chunks + deterministic world generation + multiple authored/scanned species + instanced vegetation + physics only where needed. First prove one high-quality biome with terrain, paths, ground cover, water, animals and atmospheric coherence. Expand with distinct biome rules, landmarks and drainage. Use seeded spatial placement, species silhouettes, root geometry and LOD; no repetitive map wrap. Give active animals state and appropriate animation; preserve persistent decisions across chunks. Read worlds, water, atmosphere, living-worlds, animation, mobile-performance.

## Ocean / island / underwater exploration
Candidate: compatible renderer + glTF coastline/boat/fish assets + Gerstner surface or suitable existing water effect + consistent buoyancy/underwater optics. First prove shoreline, surface, underwater entry and a moving organism/boat. Couple waves, fog, wind and audio. Add FFT only if justified and supported; don't require ocean CFD. Test horizon seams, surface depth, water transitions, wave/physics coherence and sustained FPS. Read water, atmosphere, physics, animation.

## Driving / traversal game
Candidate: existing renderer and compatible physics vehicle/controller; modeled road geometry, credible scale, surface materials and environment. First prove vehicle steering, braking, suspension response and camera on a varied closed test track. Use appropriate visual motion, collisions, controlled drift only as a fictional game mechanic, responsive touch, checkpoints and recovery. Decide simulation or arcade handling based on game contract. Use streaming for long tracks; preserve road alignment and collision at chunk boundaries. Read physics, worlds, animation, experience.

## Character-led adventure
Candidate: existing renderer + licensed rigged character + physics capsule controller + animation graph + suitable navigation for NPCs. First prove movement/turning/interact with actual asset and camera. Build gameplay state and goals, then expand environments. Use real contact and transition animations, stable collisions and readable feedback. Avoid cinematic effects that harm playability. Read animation, physics, living-worlds, experience.

## 2D platformer / puzzle / strategy
Candidate: Phaser for game loop/input/2D rendering; Canvas for small projects; PixiJS if rendering-centric. First prove full player loop with representative art and touch. Use coherent sprites, layer depth, atlas, animation timing and fixed-step movement where needed; select existing 2D physics only if required. For strategy use grid/graph pathfinding, staged AI updates and clear UI. Photorealistic art is not mandatory if stylized; meet the requested style rather than force 3D. Read production-contract, experience, mobile-performance.

## Small simulation / procedural playground
Candidate: simplest existing renderer and deterministic simulation; identify observable laws and boundaries. Select a tested solver or approximation that satisfies interactions. Keep visual and simulation state coherent. Prove one representative case with measurable outcomes (e.g. buoyancy equilibrium, stable contacts, route completion). Explicitly label simplifications. Never advertise scientific accuracy without validation. Read applicable domain guides.
