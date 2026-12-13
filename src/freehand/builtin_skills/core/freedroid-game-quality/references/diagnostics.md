# Visual and runtime diagnosis — fix the actual cause

Always reproduce on the same device/backend, scene, preset, time, camera and seed. Save screenshots, console/logs, asset identifiers, frame-time samples and build identifier. Change one main variable at a time. Debug views are temporary diagnostics, never final visual substitutions. Revert ineffective changes; keep a stable baseline.

| Symptom | Inspect first | Targeted repair and validation |
|---|---|---|
| Plastic-looking everything | Roughness/metallic channels, IBL, normals, light/exposure | Correct material classification/color spaces and IBL; compare roughness spheres and actual assets |
| Flat/cartoon scene despite PBR | Geometry silhouettes, scale, lighting contrast, contact, asset quality | Replace hero placeholders, correct scale, improve light/probe/grounding before effects |
| Gray or washed textures | Linear/sRGB input/output, double tone mapping, exposure | Verify texture semantics and render path; neutral reference comparison |
| Shadow acne or floating shadows | Bias, precision, shadow frustum, normals | Fit range, adjust bias, improve resolution near; test contact and moving view |
| Shimmering foliage / roads | Mips, anisotropy, alpha threshold, thin details, LOD | Correct sampling/LOD/AA, temporal stability test; no blur as sole fix |
| Wrong glass / water | Depth sorting, transmission, normals, environment, thickness | Use supported material/path, appropriate ordering and optics; inspect intersections |
| Tiled terrain / cloned forest | UV scale, macro variation, asset diversity, placement seed | Add material masks, true species/shape variation and authored landmarks; compare wide views |
| Hard world seams | Different border heights, normals, LOD, sampling or material | Shared coordinates and border rules, stitch/morph and matching collider; traverse boundary |
| Sliding or floating characters | Speed/stride mismatch, collider, root authority, IK | Align actual movement and clip, collision/foot placement; record transitions |
| Dead-looking wildlife | State/needs, clip/gait, local awareness | Add meaningful states and species-specific motion with bounded updates; observe individual history |
| Water disconnected / wrong flow | Geometry joins, channel slope/discharge, phases | Join mesh and pool, enforce appropriate flow direction, share wave samples; traverse joins |
| Black screen | Shader compile, backend/device lost, assets, origin, initialization order | Minimal renderer smoke test, then restore stages; supported fallback and recovery |
| Missing texture/model | URL base path, CORS/MIME, decoder, required extension, wrong case | Verify network/loader errors and actual production package; rerun from fresh cache |
| FPS drops in forest | Overdraw, shadows, instancing/cull granularity, CPU entities | Profile each; adjust batches, shadow casters, LOD and simulation schedule; compare image baseline |
| Periodic stutter | GC allocations, synchronous loads, shader compile, chunk uploads | Pool, prewarm where supported, schedule bounded work, async load; compare p95/p99 |
| Memory grows on travel | Disposal, listeners, cached asset ownership, references | Explicit resource lifecycle and bounded caches; repeat load/unload loop |
| Touch stuck after interruption | Pointer capture/cancel, focus/visibility, delta spikes | Release/reset inputs, pause/resume, cap delta; test multitouch real device |
| Incorrect FPS claim | Sampling cadence, warm-up, actual device/backend, hidden tab | Remeasure representative route; label emulated vs physical and limitations |

## Visual review route
Create deterministic capture points: spawn, hero close, material grazing angle, near contact, wide landscape/interior, far horizon, entering a different light zone, interacting, motion route and stress area. Compare with target references and previous baseline. Include at least one movement recording or equivalent observations when motion matters. If no image inspection available, request available user screenshots or record BLOCKED. Never treat a successfully written shader as visual evidence. Avoid arbitrary numeric realism scores: cite concrete visible failures or passes and their evidence.
