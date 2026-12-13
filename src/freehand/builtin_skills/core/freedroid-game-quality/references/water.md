# Water and fluid-like environments

Choose the least expensive representation that satisfies the actual physical interactions. Do not label moving normal maps as fluid dynamics. Model connected water bodies and consistent water level, gravity and flow direction. Water should read as volume, not a transparent flat blue surface.

| Situation | Recommended technique | Upgrade / caveat |
|---|---|---|
| Pond / quiet lake | Surface mesh, coherent wind ripples, Fresnel, depth color, shoreline | Local planar reflection for hero shots if affordable |
| River / stream | Terrain-conforming surface, flow-map advection, slope-aware speed, rocks/foam | Shallow-water solver for meaningful dynamic flow if feasible |
| Waterfall | Connected curved sheet or particles, turbulent breakup, impact foam/mist, pool connection | Particle effects only where they improve perceived scale; not full CFD |
| Open ocean | Sum of Gerstner waves, distance-aware mesh, normal detail, foam | FFT spectrum when compute/texture support and profiling justify it |
| Underwater | Depth absorption/scattering, reduced contrast with distance, optional caustics | Use physically motivated attenuation; no uniform blue fog at all depths |
| Floating props / boats | Sample same surface height and normal, buoyancy points, damping | Hydrodynamics approximations according to required behavior |

## Physical consistency
Use consistent world units. For approximate steady incompressible channels, discharge Q=A v, so a narrower cross-section generally requires higher mean velocity for the same flow rate; real streams also depend on slope, storage, turbulence and losses. At tributaries compare total incoming and outgoing discharge where steady assumption holds. Connect river endpoints to waterfall top, fall trajectory to splash pool and pool to outflow. Avoid impossible uphill flow. Use physically inspired falling trajectories with gravity and breakup; avoid solid pillars or floating detached particles. For waves, use consistent phase and derivatives to calculate normals; avoid self-intersection at excessive Gerstner steepness. Deep water dispersion omega²=g k, k=2π/lambda; finite depth omega²=g k tanh(k h). Use wave scale that matches world size and camera. Derive same sampled water state for render and object interactions; do not drive separate unrelated sine functions.

Use Fresnel with water index ~1.33, plausible surface roughness, reflection/refraction and depth-dependent transmission. Beer-Lambert approximation T(lambda)=exp(-sigma(lambda)*distance); absorption coefficients are environment-specific, not universal ocean constants. Near-shore color comes from shallower optical path, bottom material and suspended sediment; deeper water loses transmitted light. Underwater camera changes light and sound smoothly, not an abrupt opaque plane. Prevent doubled depth fog and transparent sorting artifacts. Foam should accumulate where breaking waves, rocks, rapids or impact warrant it, advect and dissipate. Caustics are optional and should weaken with depth/turbidity. Use simple physically inspired buoyancy F≈rho*g*displacedVolume, with damping and stable timesteps, only when object interaction matters.

## Validation
Inspect shore and banks from near/far, upstream/downstream, waterfall joins, entry/exit, reflection motion, object immersion and FPS. Check mass-flow consistency where claimed, wave phase coherence, collisions, temporal stability and actual surface/volume behavior. If solver absent describe as visual/physical approximation. Full Navier-Stokes, volumetric fluid and FFT compute are not default mobile requirements; choose only with a measured capability and user need.
