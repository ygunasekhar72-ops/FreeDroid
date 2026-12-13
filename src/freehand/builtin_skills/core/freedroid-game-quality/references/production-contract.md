# Game design and production contract

Define a concrete intended experience. Example for an architectural explorer: walk from entry to garden and upper floor, open permitted doors, explore at leisure, inspect meaningful objects, and return without losing state. A game is more than a fly camera. A simulation can be exploratory without arbitrary quests. Clarify only essential unknowns; choose reversible defaults for everything else and record them.

## Project brief
- Platform and delivery: browser static build, local HTML if requested, existing native Android build, or user-provided project. Device class, controls/orientation, offline/online assumptions. Do not add remote accounts, monetization, or tracking without request.
- Style: photographic references or specific visual description, biome/period, material palette, time of day, lens/camera movement, realistic vs stylized rules. Reference images inform design; do not copy protected art or imply downloaded assets are licensed.
- Scope: traversable dimensions, landmarks, core mechanics, interaction list, number/types of characters and environments, simulation fidelity. Distinguish actual unique assets from randomized instances. Preserve requirements rather than substitute endless repetition.
- Core loop: player verbs, feedback, goals/progression if needed, fail/restart conditions, meaningful interaction. Acceptance criteria for each mechanic.
- Engineering: scene lifecycle, input mapping, physics step, render loop, game state, asset registry, audio, save state where relevant, loading/error handling. Keep one authority for simulation and use consistent time/coordinate conventions. Separate UI from hot simulation state.
- Quality: reference views, target sustained frame rate and resource constraints, supported presets, specific tests. Define what can be measured and what requires human visual inspection.

## Production sequence
Build a representative vertical slice that stresses hero material, geometry, motion, lighting and gameplay. Test it on target before creating large maps. Keep stable checkpoints and deterministic seed. For larger projects partition by domains (world, rendering, simulation, player, input, UI, audio, assets, tests); modularity supports changes, but do not overengineer a tiny game. Add content in coherent areas, with unique landmarks, meaningful differences and navigable routes. Make every user-facing action real, including loading, settings and restart. Test complete loops, not isolated buttons.

For improvements: identify original requirements and a reproducible baseline; preserve unrelated behavior; compare same camera/settings; run affected and regression tests. If an optimization changes experience or removes required detail, it needs a justified explicit scope decision. Keep a small defect log with severity, evidence, root cause, fix, retest.

## Quality prioritization
Critical blockers: crashes, black screen, broken navigation/collision, missing required feature, unsafe dependency or corrupted save. Next: dominant visual or motion defects, temporal instability, unacceptable frame times. Then refinements such as extra material detail and cinematic transitions. Do not spend the whole budget adding effects to a broken game. No arbitrary quality score: use observable pass/fail criteria and concrete reference comparisons.
