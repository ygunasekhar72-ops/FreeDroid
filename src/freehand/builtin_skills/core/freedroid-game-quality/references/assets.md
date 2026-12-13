# Asset pipeline and sourcing

A real asset workflow is mandatory for realistic hero content. First search for permitted assets that match scale, style and requested setting; use procedural geometry for appropriate variation, terrain, construction and distant content. Do not use basic cones, cylinders and cubes as final substitutes for trees, wildlife, cars or architectural details unless that matches the art direction. Geometry alone cannot solve material and lighting problems.

## Sources (verify current item license and access)
| Source | Best use | Caveat |
|---|---|---|
| Poly Haven (polyhaven.com) | HDRIs, scanned materials, models | CC0 assets; website/API terms still apply |
| ambientCG (ambientcg.com) | PBR materials, HDRI, selected models | CC0; choose physical dimensions and matching texture set |
| Kenney (kenney.nl/assets) | Coherent stylized 2D/3D art, UI, prototypes | CC0 asset pages; not the main photorealistic hero source |
| Khronos glTF Sample Assets | Import and material test fixtures | Check individual model license; not a universal production asset library |
| OpenGameArt / Freesound | Art, textures and audio where suitable | Item-specific licenses; reject incompatible or unverified material |
| User-owned or expressly licensed assets | Characters, scans, bespoke environments, audio | Check rights and redistribution; avoid private personal data |

Do not scrape restricted sites, bypass authentication, use copyrighted imagery as textures without permission, or use copyrighted music just because downloadable. Avoid assets marked editorial-only for a commercial game. CC-BY requires attribution; NC or ND restrictions may be incompatible with intended distribution or modifications. Keep exact asset URL, author, license, attribution, source date, file hash, original and processed paths and changes. Record license for each third-party asset, including audio, fonts and animations. Never make up rights.

## Inspect, process, import
1. Check original mesh topology, bounds, world units, orientation, pivot, normals/tangents, UVs, material names, skin weights/rig hierarchy, clip list and loop poses. Validate actual appearance in neutral lighting before adding to scene.
2. Prefer standard GLB/glTF for web. Verify extensions required by asset, loader configuration, correct decoder availability and network paths. Keep original file for comparisons. Use existing glTF Transform, meshoptimizer or other verified tools to deduplicate, simplify, resize, compress and validate. Native image processors or KTX encoders may not exist under ARM64 musl; prefer available offline/precompressed assets or supported JS/WASM workflow rather than claiming success.
3. Design LODs by projected silhouette and screen coverage; preserve hero features, skin weights, UV/material boundaries. Check transitions for obvious popping. Use instancing only where material/mesh/transform design fits; group by species/variation and LOD, not one batch for entire world if culling suffers.
4. Choose texture resolution by projected detail/texel density. A 4096² RGBA8 image alone consumes roughly 64 MiB uncompressed, ~85 MiB with complete mip chain; JPEG download size is not GPU memory. Use KTX2 GPU-friendly compression where decoder and target format are supported. Test ETC1S vs UASTC or other supported formats on important normals and material edges. Keep alpha quality. Pack compatible scalar maps only with correct channel convention and UVs; never pack sRGB and linear channels indiscriminately.
5. Generate texture variations at macro/micro scales where appropriate; keep repeated features physically coherent. Use actual leaves, bark, rock surfaces and proportions; do not rely on color noise to simulate different species. Ensure material texel density consistent across buildings.
6. Validate all output dependencies on a production server, including relative URLs, content types, CORS, WASM/decoder binaries, offline package if requested. Lazy-load nonessential regions, dispose of removed resources, implement progress and recoverable failure states.

## Release criteria
Every hero asset passes import, scale, silhouette, material and motion review. Every required resource resolves in final build. License record is complete; no hotlinked unstable assets or missing credits. A fallback asset must preserve intended art quality or be disclosed as a blocker; not silently substituted with a primitive.
