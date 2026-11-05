# Local model sources

## Procedural vegetation

- EZ-Tree: https://github.com/dgreenheck/ez-tree
- npm package: @dgreenheck/ez-tree 1.1.0, MIT, Copyright (c) 2024 Daniel Greenheck.
- Tree and shrub skeleton/leaf geometry uses the upstream generator; grass and flower geometry is implemented in AssetMaker.
- Web and background generation share the same geometry module. The headless Node worker disables upstream texture loading and uses locally generated textures instead.
- The full upstream license is copied into vegetation Godot project packages as LICENSE-EZ-Tree.txt.
- Preset reference images under presets/vegetation-references are procedural renders from this workflow.

AssetMaker imports the upstream model as an external dependency. Downloaded code, weights and Python environments are stored under ignored data directories, and are not committed to this repository.

## TripoSR

- Official code: https://github.com/VAST-AI-Research/TripoSR
- Pinned code revision: 107cefdc244c39106fa830359024f6a2f1c78871
- Official weights: https://huggingface.co/stabilityai/TripoSR
- Pinned model revision: 5b521936b01fbe1890f6f9baed0254ab6351c04a
- License: MIT, as provided in the upstream repository and model card.
- Upstream copyright and LICENSE remain in data/providers/TripoSR.
- The installed weight SHA-256 and dependency revision are recorded in data/models/triposr/provenance.json and in generated asset manifests.

The Windows adapter keeps upstream source unchanged. It supplies scikit-image marching cubes in place of the optional torchmcubes extension. Neural inference, density queries and vertex color prediction still execute the actual TripoSR model on CUDA.

## Other runtime dependencies

- DINO configuration: https://huggingface.co/facebook/dino-vitb16 (configuration only; model weights are included in the TripoSR checkpoint).
- Background removal: https://github.com/danielgatis/rembg
- U2NetP weights: downloaded by the upstream rembg session from its official release.
- PyTorch: https://pytorch.org/
- scikit-image: https://scikit-image.org/
- Blender and Godot are invoked as installed external applications.

These dependencies retain their upstream notices and license terms. The generated Godot ZIP contains asset data and reports, not the model runtime or model weights. The reference chair image exposed by the example button comes from the TripoSR examples directory.
