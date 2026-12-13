# Quality gates, evidence and completion

Use these as an acceptance framework, not a fabricated certification. Mark each gate PASS, FAIL, BLOCKED or NOT APPLICABLE, with evidence and rationale. PASS requires relevant actual observation/measurement. BLOCKED does not mean passed. No weighted average may hide a critical failure. Separate code-level tests, browser-emulated tests, physical-device tests and human visual review.

| Gate | Minimum evidence for PASS |
|---|---|
| Requirements | Each requested feature mapped to observable acceptance test; explicit exclusions and approved changes |
| Build | Reproducible install/build/launch command, exit status and successful production build; pinned dependencies |
| Playability | Actual representative complete gameplay/exploration loop, all required controls and interactions |
| Asset fidelity | Actual near/mid/far rendered views of representative final assets; no required missing/placeholder assets, coherent scale and silhouettes |
| Material & light | Actual images under representative lighting showing coherent PBR, texture semantics, exposure, contact and no dominant artifacts |
| Temporal quality | Observed motion with stable camera, shadows, foliage/reflections and transitions; no severe flicker or ghosting |
| Physics & motion | Relevant movement/collision/contact/animation tests including multiple frame cadences; documented approximations |
| Environment | Geography, diversity, water connections, environmental coherence, streaming and persistence observed where required |
| Living systems | Representative agent decisions over time, path recovery, state continuity and actual active vs total counts if applicable |
| Touch & accessibility | Real touch tests including multitouch/cancel/resize where required; emulated layout labeled separately |
| Audio & UI | Functional feedback, readable UI, settings, pause, audio unlock/mix and appropriate lifecycle handling |
| Stability | No unresolved critical crashes, console/runtime errors, broken assets, corrupt saves; repeated transitions and recovery |
| Sustained performance | Actual identified target device/backend/preset; route, frame samples, median/p95/p99, run duration, resource/thermal evidence if available; compared with contract |
| Fallback | Each advertised backend/preset tested independently; preserved essential visuals/mechanics and explicit limitations |
| License & security | Complete third-party asset/dependency provenance, no secrets in delivered build, user approvals respected |
| Delivery | Intended playable format, verified production paths and offline behavior if promised, run instructions and known limitations |

## Anti-regression procedure
Baseline capture before each major change; compare same camera/seed/settings and input trace. Record targeted defect, root cause, proposed repair, actual before/after and affected tests. Use exact measured frame times, no invented improvement percentages. Recheck unrelated working core features. For major scope/fidelity tradeoffs, present evidence and obtain user agreement where needed. Do not silently substitute a visually inferior approach just to pass FPS; use lower settings separately or state target incompatibility. Preserve working validated artifact while experimenting. Stop bounded improvement loops when contractual gates pass, resources exhausted, or no safe improvement feasible; report outstanding work clearly.

## Evidence record template (fill with actual data)
- Project/build identifier; requested style and scope; platform; selected stack and versions.
- Device, OS, browser/backend, viewport/preset, actual test environment (emulated or physical), time/date and route/seed.
- Feature table: requirement | implementation location | test | status | evidence.
- Visual captures: file/URL, viewpoint, settings, comparison reference, observed defect or pass. Motion recording or observation separately.
- Performance: target, frame sample count/duration, median/p95/p99 ms, stalls, memory/thermal if measurable, before/after, unavailable metrics.
- Asset manifest and licensing; known approximations; unresolved failures/blocked checks.
- Run command, playable output, public preview only if authorized, reproducible delivery steps.

## Final status language
Use “validated for [specific device, settings, scenario]” only when those tests actually passed. If output is playable but visual review blocked, say so; if a requested feature absent, call it incomplete. No claims of absolute realism, guaranteed quality, all-device compatibility or AAA certification. A quality-first skill cannot guarantee the model will obey it or obtain tools/assets. Actual inspection and reproducible evidence are the only grounds for a release-ready claim.
