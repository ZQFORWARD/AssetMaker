"""Run only in background Blender: --python blender_generate.py -- spec.json outdir."""
import hashlib
import json
import math
from pathlib import Path
import random
import sys
import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from assetmaker.layout import layout

def engine_to_blender(p):
    return (p[0], -p[2], p[1])

def make_texture(style, folder):
    size = 256
    rng = random.Random(2026)
    palettes = {"concrete":(.61,.65,.62), "brick":(.64,.38,.25), "wood":(.61,.48,.29)}
    base = palettes[style]
    pixels = []
    for y in range(size):
        for x in range(size):
            noise = rng.uniform(-.025,.025)
            if style == "brick":
                row = y // 32
                mortar = y % 32 < 2 or (x + (32 if row % 2 else 0)) % 64 < 2
                rgb = (.69,.68,.61) if mortar else tuple(c + noise + (row%3-1)*.025 for c in base)
            elif style == "wood":
                seam = x % 64 < 2
                grain = .025*math.sin(x*.6 + math.sin(y*.06)*3)
                rgb = tuple(c*.55 if seam else c+noise+grain for c in base)
            else:
                rgb = tuple(c+noise for c in base)
            pixels.extend((*rgb,1))
    image = bpy.data.images.new("Surface_2m", width=size, height=size)
    image.pixels.foreach_set(pixels)
    image.filepath_raw = str(folder / "surface.png")
    image.file_format = "PNG"
    image.save()
    image.pack()
    return image

def generate(spec_path, out_path):
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    out_path.mkdir(parents=True, exist_ok=True)
    texture_dir = out_path / "textures"
    texture_dir.mkdir(exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = "METRIC"
    bpy.context.scene.unit_settings.scale_length = 1
    image = make_texture(spec["material"], texture_dir)
    surface = bpy.data.materials.new("MAT_surface")
    surface.use_nodes = True
    principled = surface.node_tree.nodes.get("Principled BSDF")
    principled.inputs["Roughness"].default_value = .82
    texture = surface.node_tree.nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.extension = "REPEAT"
    surface.node_tree.links.new(texture.outputs["Color"], principled.inputs["Base Color"])
    trim = bpy.data.materials.new("MAT_trim")
    trim.use_nodes = True
    trim.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = (.19,.29,.26,1)
    trim.node_tree.nodes.get("Principled BSDF").inputs["Roughness"].default_value = .65
    boxes, sockets = layout(spec)
    for item in boxes:
        bpy.ops.mesh.primitive_cube_add(size=1, location=engine_to_blender(item["center"]))
        obj = bpy.context.object
        obj.name = item["name"]
        dims = item["size"]
        obj.scale = (dims[0],dims[2],dims[1])
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        obj.data.materials.append(surface if item["material"] == "surface" else trim)
        uv = obj.data.uv_layers.active or obj.data.uv_layers.new(name="UVMap")
        for poly in obj.data.polygons:
            n = poly.normal
            for loop_id in poly.loop_indices:
                v = obj.matrix_world @ obj.data.vertices[obj.data.loops[loop_id].vertex_index].co
                x, y, z = v.x, v.z, -v.y
                if abs(n.z) > .5: u, vv = x, z
                elif abs(n.y) > .5: u, vv = x, y
                else: u, vv = z, y
                uv.data[loop_id].uv = (u/2,vv/2)
    for item in sockets:
        obj = bpy.data.objects.new("SOCKET_"+item["name"], None)
        bpy.context.collection.objects.link(obj)
        obj.location = engine_to_blender(item["position"])
        obj.empty_display_type = "ARROWS"
        obj.empty_display_size = .25
        obj["socket_family"] = item["family"]
        obj["normal"] = item["normal"]
    bpy.context.view_layer.update()
    bpy.ops.wm.save_as_mainfile(filepath=str(out_path / "source.blend"))
    bpy.ops.export_scene.gltf(
        filepath=str(out_path / "model.glb"), export_format="GLB",
        export_yup=True, export_texcoords=True, export_normals=True,
        export_tangents=True, export_materials="EXPORT", export_extras=True,
        export_cameras=False, export_lights=False, export_animations=False,
    )
    manifest = {
        "schema_version":1, "generator_version":"0.1.0", "asset_id":spec["asset_id"],
        "units":"m", "up_axis":"Y", "origin":"floor_center", "spec":spec,
        "sockets":sockets,
        "colliders":[{"name":b["name"],"center":b["center"],"size":b["size"]} for b in boxes if b["collision"]],
        "materials":{"surface":{"texture":"textures/surface.png","roughness":.82},
                     "trim":{"color":[.19,.29,.26,1],"roughness":.65}},
        "blender_version":bpy.app.version_string,
    }
    (out_path / "manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    print("ASSETMAKER_GENERATED " + json.dumps({"asset_id":spec["asset_id"],"boxes":len(boxes),"sockets":len(sockets)}),flush=True)

if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--")+1:]
    generate(Path(args[0]).resolve(), Path(args[1]).resolve())
