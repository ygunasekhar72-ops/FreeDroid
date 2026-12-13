# Living worlds, navigation and NPC intelligence

Define meaningful agents with state, sensors and goals rather than randomly moving decoration. For ecosystem-like games distinguish authored simulation rules from scientific ecological claims. Each active organism can have an individual ID, species, location, current state, timers, needs and deterministic variation; it does not need a separate language model. Focus on visible causal behavior and stable performance.

## Behavior selection
For simple NPCs use finite state machines with explicit transitions and cooldowns. Use behavior trees when hierarchical task selection and interruption are needed; utility AI when choosing among competing needs. Example utility: score(rest) increases with fatigue, score(forage) with hunger and accessible food, score(wander) with safe opportunities; select with hysteresis so the NPC does not switch every frame. Add local awareness, recovery when stuck and bounded action duration. Decisions run at an appropriate fixed lower frequency than rendering. Include individual variation consistent with species and world context, not unconstrained randomness.

## Navigation
Grid A* is sufficient for planar maps with tiles; use navigation mesh when complex terrain and walkable architecture need continuous paths. Recast/Detour via a compatible WASM port is a candidate. Build or stream tiles off the hot render loop; ensure navmesh uses actual collision and climb/slope settings. Smooth paths with funnel or engine path support; use local avoidance where density requires it, plus spatial indexing and capped neighbor queries. Flying/swimming use appropriate 3D waypoints, obstacle clearance and volume boundaries. Avoid recalculating full routes for every agent every frame. Stagger requests, cache reusable paths, retry with backoff and handle unreachable goals. Test navigation across streamed chunks and moving obstacles.

## Simulation levels
Near/visible agents: rich animation, collision and frequent updates. Mid-range: reduced decision frequency, simpler animation, simplified collision where safe. Far: coarse state progression and population representation, preserving persistent individuals when required. Do not silently replace individual simulation with aggregate if the user explicitly requires individual state. Transition without popping/teleporting; preserve position, goals and logical time. Track simulation update budget, spatial density, pooling, scheduling and serialization. Use spatial hash/grid/BVH where appropriate to avoid O(n²) global checks. For large populations measure actual active vs total and report both.

## Environment
Link agents to valid terrain, food/shelter, time, wind, weather, water and nearby events where requested. Add believable state variation across species and age. Respect navigability and water/land boundaries. Ecosystem resource cycles and populations may use simplified rules with explicit assumptions; don't advertise scientifically accurate biology without validated models. Avoid unbounded reproduction or resource growth; use stable caps/constraints appropriate to the design.

## Acceptance
Observe representative individuals over time, including rest, transitions, obstacle recovery, destination selection, interactions and persistence after travel. Log decision frequency, active population, path failures, animation LOD transitions and frame cost. Test extreme density, interrupted paths and world reload. Report actual distinct species vs instances and modeled behaviors vs cosmetic ones.
