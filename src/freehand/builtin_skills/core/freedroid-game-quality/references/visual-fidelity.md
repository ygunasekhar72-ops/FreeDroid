# Photorealistic rendering — implementation decision guide

## Establish the photographic baseline
Use measured/credible proportions in meters, realistic camera height and field of view, coherent perspective, silhouettes and grounded contact. Build from reference scenes in similar weather and time. Match major composition, colors and light direction before adding detail. Choose a small group of high-quality hero assets, not thousands of low-quality meshes. Inspect normal orientation, scale, silhouette, contact and material seams in daylight and shadow. Make bevels or edge normals catch light where real construction requires them; normal maps do not repair silhouettes.

## Material pipeline
Use renderer-supported metallic-roughness PBR. Base color and emissive color images normally require sRGB decoding; roughness, metallic, occlusion, height and normals are data, not color. Work in linear light and apply tone mapping/output encoding exactly once. Verify the engine's version-specific conventions and custom shader output path. Wrong color space often looks like gray albedo, washed-out contrast or overly dark textures. Use tangent-space normal maps compatible with mesh tangents and UV convention; avoid inverted green channel without checking the format. No baked directional shadows in base color for surfaces that need dynamic lighting.

| Surface | Primary approach | Common defect to avoid |
|---|---|---|
| Stone, soil, concrete | Nonmetal PBR, scale-correct roughness/normal/AO, larger macro variation | Identical tiling or plastic gloss |
| Painted wood | Dielectric base, grain aligned to geometry, restrained wear at exposed edges | Metallic wood, grain crossing seams |
| Bare metal | Metallic response, suitable roughness and environment reflection | Flat gray due to missing IBL |
| Painted metal | Dielectric paint with exposed metallic worn regions | Making whole object metallic |
| Leaves | Alpha mask, two-sided response where justified, thin transmission approximation | Solid triangles, glowing unlit foliage |
| Glass | Engine transmission/refraction when appropriate, thickness/IOR, correct sorting | Transparent opaque-looking mesh or depth sorting artifacts |
| Skin/organic surfaces | Licensed high-quality textured rig, roughness, plausible subsurface approximation where supported | Waxy or plastic highlights, unnatural expressions |
| Fabric | Texture and micro-normal, optional sheen, coherent folds | Glossy plastic cloth |
| Wet ground | Local roughness/material variation, reflections only where wetness warrants | Uniform mirror floor |

Use physically plausible reflectance and avoid extreme universal constants. Schlick Fresnel approximation is F = F0 + (1-F0)(1-cos(theta))^5; for an air-to-dielectric interface F0=((n-1)/(n+1))^2. Water n≈1.33 gives F0≈0.02. Use engine's established BRDF rather than duplicating it in every material. GGX microfacet shading and energy-aware PBR are strong defaults. Add parallax/displacement only for surfaces and distances where it materially improves perceived depth, with geometry where silhouette matters. Do not confuse ambient occlusion with global illumination.

## Lighting and exposure
- Use one plausible dominant light (sun or interior fixture group), environment illumination consistent with sky, and physically motivated fill or bounce. Align HDR environment orientation to sun/shadows. Verify camera exposure and renderer light units instead of stacking lights until bright.
- Static architectural worlds: high-quality lightmaps/probes if actual baked assets or supported baking are available. If not, combine IBL, local lights, probe approximation, contact shadows and authored occlusion carefully. Avoid double darkening from baked AO + strong SSAO. Dynamic worlds: prefiltered IBL, selected moving lights, limited cascades/contact, optional supported indirect approximation. Emissive surfaces do not automatically illuminate neighbors.
- Shadows: fit coverage to gameplay, stabilize cascades, prioritize near detail, tune normal/depth bias with test surfaces. Repair acne, detached shadows, cascade seams and flicker. Do not use a huge shadow camera for the entire world. Cache static shadow maps where supported and update moving lights/geometry deliberately.
- Reflections: IBL for distant diffuse/specular response, local probes for interiors, planar for critical flat mirror/water, SSR only with known offscreen/disocclusion limitations. Keep probe capture cost bounded. Do not claim true ray tracing or dynamic GI unless implemented and verified.
- Use one tone mapping method supported by the renderer (e.g. AgX or ACES-style when available); tune exposure with reference objects under real lighting. Keep highlights readable, blacks not crushed, skin and foliage not oversaturated. Match lens flare/bloom to genuine bright lights; avoid using effects to conceal artifacts.

## Temporal/image quality
Evaluate thin geometry, leaf alpha edges, moving highlights, distant tiles and silhouette aliasing. Use mipmaps and appropriate anisotropic filtering, MSAA if supported by actual forward path, FXAA/SMAA as appropriate, temporal antialiasing only with reliable motion/history rejection. Validate TAA ghosting, shimmering, disocclusion and camera cuts. Motion blur and depth of field are optional cinematic choices, not defaults that obscure player control. Render UI crisp independently of internal resolution where practical. Avoid aggressive sharpening.

## Acceptance evidence
Use a reproducible set of actual renders: neutral material test, hero close-up, exterior wide view, shadow contact, interior transition and moving camera. Compare against reference photography at comparable lighting; reject obvious primitive geometry, ungrounded objects, clipped highlights, wrong normals, repetitive tiling, flicker and fake reflections. Preserve baseline images when optimizing. Never call an image photorealistic based solely on chosen shader or AI-generated concept art.
