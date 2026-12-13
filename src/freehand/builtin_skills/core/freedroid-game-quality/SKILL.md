---
name: freedroid-game-quality
description: Develop, improve, review, and deliver exceptionally polished playable games from FreeDroid on Android. Use for photorealistic or physically plausible 3D, high-quality 2D, game mechanics, asset selection, shaders, environments, physics, animation, world simulation, mobile controls, optimization, testing, and visual quality repairs.
compatibility: Instruction-only skill. Uses existing FreeDroid tools and project dependencies. Browser rendering, device measurement, network access and native builds depend on capabilities actually available and user approvals.
---
# FreeDroid game quality — master production standard

## Mission and boundaries
Deliver a coherent playable game, not a tech demo or a collection of effects. Photorealism means convincing photographic appearance across representative views and lighting; ultra-realism additionally requires credible motion, physical interactions, sound, scale, and world behavior. Neither is guaranteed by a package name. Treat the requested game, scope, reference style, platform and user budget as the contract. Stylized games deserve equally rigorous quality without forcing photorealism onto them.

This is guidance, not an engine, runtime, permission grant, or dependency bundle. Use existing libraries and FreeDroid capabilities. Do not modify the harness, bypass approvals, access unrelated files, leak secrets, silently add paid/cloud services, or rebuild a working engine. Keep any real-world hazardous mechanics purely fictional and abstract; no actionable real-world harmful instruction is needed to create a game.

## Mandatory tool acquisition and uncompromising quality
If the tools, libraries, packages, asset-processing utilities, shaders, renderers, or testing capabilities required to achieve photorealism and ultra-realism are missing, actively discover suitable alternatives, verify compatibility, install the required dependencies from trusted sources within the approved project environment, validate that they work, and continue development. A missing dependency is a problem to resolve, not a reason to lower the quality target.

Never compromise the agreed visual fidelity, physical plausibility, animation quality, gameplay functionality, or reliability merely because a preferred tool is unavailable. Prefer an equally capable verified alternative when the original tool cannot run. Check ARM64/Alpine compatibility, licenses, integrity, resource costs and required permissions before installation; respect FreeDroid approvals and the user's budget. Pin dependencies and run smoke tests. Do not install untrusted executables, bypass security controls, or introduce paid services without authorization. If no safe, compatible solution can achieve the agreed quality, report the exact blocker and request any necessary decision; never conceal a downgrade or claim completion without evidence.

## Required production loop
1. **Inspect:** existing project, requested features, assets, target devices, preview/browser, build tools, network permissions, storage and available evidence tools. Verify actual runtime capabilities, not just advertised Android version. Separate development device from target device. Do not assume PRoot has desktop GPU access.
2. **Contract:** record player loop, camera, visual references, scene scale, interaction and simulation requirements, expected frame pacing, deliverable format, and explicit exclusions. Identify critical risks. Use a sustainable 30 FPS starting target or 60 FPS when feasible if unspecified; user targets take precedence. Do not invent universal budgets.
3. **Choose:** read technology-selection and the relevant genre/domain guides. Select one coherent renderer and physics approach; confirm versions, supported APIs, licenses, dependencies and a real test scene. Keep working stacks unless a verified limitation warrants changing them.
4. **Prove:** create a small but production-quality vertical slice with final-quality representative assets, lighting, camera, movement, interactions, audio, and performance measurement before expanding. A graybox is a development artifact, never the final realism standard.
5. **Build:** implement complete systems incrementally, reuse tested components, keep deterministic seeds and reproducible builds. Keep asset provenance and feature/quality evidence in the project. Expand only after representative gameplay and rendering work.
6. **Inspect:** capture actual rendered images and motion in a fixed camera route; test near/mid/far views, occlusion, changing lighting, stress scenes and mobile input. Diagnose root causes, not just add post-processing. Compare changes with saved baseline.
7. **Optimize:** profile CPU/GPU/streaming and memory where tools allow. Preserve the visual identity, coherent lighting, silhouettes, texture response, collision, inputs and gameplay. Reduce redundant work before optional effects. Use fidelity tiers only with measured evidence and clear disclosure.
8. **Deliver:** run the full applicable gate matrix in quality-gates. Fix regressions before claiming completion. Mark failures and blocked verification explicitly. Provide playable build, run instructions, asset credits, test results and unresolved limits. Never manufacture scores or report untested device FPS.

## Non-negotiable quality floor
- Correct scale, believable silhouettes, grounded meshes, coherent composition, materials and light; no final placeholder geometry or missing textures in visible required areas.
- No gratuitous bloom, blur, fake shadows or repeated noise used to hide poor assets. No impossible lighting contradictions unless art direction intentionally calls for them.
- Natural, frame-rate-independent motion, stable collision and consistent environmental responses appropriate to the game. Never present visual water waves as a complete fluid solver or simple NPC state machines as scientific ecosystem simulation.
- No cloned endless world passed off as handcrafted diversity; quantify the actual content and generation strategy. No arbitrary object count treated as evidence of quality.
- Inputs, game loop, save/resume where required, UI, audio, loading and failure recovery must work. No fake buttons or features.
- Prefer licensed authored/scanned assets and correct shading over procedural primitives for hero objects. If needed assets are unavailable, propose scope changes or report the shortfall, do not pass a prototype as photorealistic.
- Preserve the highest validated preset as an option where practical. Adapt lower presets gracefully, never secretly replace required content or simulation. If quality and performance are incompatible, record evidence and obtain agreement for material scope changes; otherwise deliver only what is verified and state the shortfall.
- No unsupported claims of AAA quality, absolute realism, desktop parity, zero defects, native ray tracing, or stable high FPS. The evidence, not the adjective, determines the result.

## Progressive reference loading
Always read [technology-selection](references/technology-selection.md), [production-contract](references/production-contract.md), and [quality-gates](references/quality-gates.md) for a new game. For a targeted repair, load quality-gates and only the relevant guide(s). Read [mobile-performance](references/mobile-performance.md) for mobile delivery. Load other files only when relevant. Do not paste the whole pack into the model context every turn.

| Task | Read |
|---|---|
| Select compatible engine, packages and algorithms | [technology-selection](references/technology-selection.md) |
| Genre, game loop, architecture, design and scope | [production-contract](references/production-contract.md), [genre-recipes](references/genre-recipes.md) |
| PBR, lighting, shadow, reflection, exposure, effects | [visual-fidelity](references/visual-fidelity.md) |
| Models, textures, scanning, licenses, processing | [assets](references/assets.md) |
| Forests, terrain, cities, world streaming | [worlds](references/worlds.md) |
| Rivers, ocean, waterfalls, underwater | [water](references/water.md) |
| Sky, atmosphere, cloud, seasons, weather | [atmosphere](references/atmosphere.md) |
| Rigid bodies, controllers, vehicles, contacts | [physics](references/physics.md) |
| Character, wildlife, procedural and skeletal animation | [animation](references/animation.md) |
| NPCs, navigation, living ecosystems | [living-worlds](references/living-worlds.md) |
| Gameplay, camera, controls, UI, 2D and audio | [experience](references/experience.md) |
| CPU/GPU budgets, thermal, LOD, streaming, presets | [mobile-performance](references/mobile-performance.md) |
| Visual debugging and regression diagnosis | [diagnostics](references/diagnostics.md) |
| Builds, test evidence, export and release | [quality-gates](references/quality-gates.md) |
| Official documentation and technical research | [sources](references/sources.md) |

For libraries, consult installed version docs and upstream sources before implementing an API. These instructions are not a promise that dependencies are available on the current phone. Apply the mandatory tool acquisition policy above, use minimal smoke tests, and prefer an existing compatible fallback only if it meets the agreed quality target. If the required visual inspection is unavailable, state BLOCKED, not PASS.
