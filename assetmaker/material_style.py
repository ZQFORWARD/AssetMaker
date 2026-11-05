"""Offline material conversion for the self-contained GLBs produced by Blender."""
from functools import lru_cache
import io
import json
from pathlib import Path
import shutil
import struct

from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps


STYLE_LABELS = {"clean": "半写实 · 干净材质", "realistic": "写实", "anime": "日系 · 手绘"}
JSON_CHUNK, BIN_CHUNK = 0x4E4F534A, 0x004E4942


class Glb:
    def __init__(self, path):
        with path.open("rb") as stream:
            magic, version, length = struct.unpack("<4sII", stream.read(12))
            size, kind = struct.unpack("<II", stream.read(8))
            if magic != b"glTF" or version != 2 or length != path.stat().st_size or kind != JSON_CHUNK:
                raise ValueError(f"不是有效的 GLB 2.0：{path.name}")
            self.doc = json.loads(stream.read(size))
            size, kind = struct.unpack("<II", stream.read(8))
            self.data = bytearray(stream.read(size))
            if kind != BIN_CHUNK or len(self.data) != size or stream.tell() != length:
                raise ValueError(f"GLB 的二进制缓冲区不完整：{path.name}")

    def texture(self, info):
        texture = self.doc["textures"][info["index"]]
        image = self.doc["images"][texture["source"]]
        view = self.doc["bufferViews"][image["bufferView"]]
        offset = view.get("byteOffset", 0)
        return bytes(self.data[offset:offset + view["byteLength"]])

    def add_texture(self, info, png, name):
        views, images, textures = (self.doc[k] for k in ("bufferViews", "images", "textures"))
        self.data.extend(b"\0" * (-len(self.data) % 4))
        views.append({"buffer": 0, "byteOffset": len(self.data), "byteLength": len(png)})
        self.data.extend(png)
        name += "_" + str(len(images))
        images.append({"name": name, "bufferView": len(views)-1, "mimeType": "image/png"})
        sampler = textures[info["index"]].get("sampler")
        texture = {"source": len(images)-1, "name": name}
        if sampler is not None:
            texture["sampler"] = sampler
        textures.append(texture)
        return {**info, "index": len(textures)-1}

    def save(self, path):
        self.doc["buffers"][0]["byteLength"] = len(self.data)
        self.data.extend(b"\0" * (-len(self.data) % 4))
        encoded = json.dumps(self.doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        encoded += b" " * (-len(encoded) % 4)
        with path.open("wb") as stream:
            stream.write(struct.pack("<4sIIII", b"glTF", 2, 28+len(encoded)+len(self.data), len(encoded), JSON_CHUNK))
            stream.write(encoded)
            stream.write(struct.pack("<II", len(self.data), BIN_CHUNK))
            stream.write(self.data)


def clamp(value):
    return max(0, min(1, value))


def linear(v):
    return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4


def srgb(v):
    return v * 12.92 if v <= .0031308 else 1.055 * v ** (1/2.4) - .055


def channel_lut(fn):
    return [round(255 * clamp(fn(i/255))) for i in range(256)]


def color_grade(rgb, preset, strength, opaque=True):
    # Filtering is limited to opaque textures to avoid halos in alpha cutouts.
    if preset == "clean":
        softened = Image.blend(rgb, rgb.filter(ImageFilter.GaussianBlur(1.6)), .60) if opaque else rgb
        target = ImageEnhance.Color(softened).enhance(.82).point(channel_lut(lambda v: .044 + .925*v**.90) * 3)
    elif preset == "realistic":
        detailed = rgb.filter(ImageFilter.UnsharpMask(radius=1.35, percent=155, threshold=2)) if opaque else rgb
        target = ImageEnhance.Color(detailed).enhance(.91).point(channel_lut(lambda v: .008 + .984*v**1.13) * 3)
    else:
        softened = Image.blend(rgb, rgb.filter(ImageFilter.GaussianBlur(2.2)), .74) if opaque else rgb
        palette = ImageEnhance.Color(softened).enhance(1.34).point(channel_lut(lambda v: .025 + .955*v**.83) * 3)
        target = Image.blend(palette, ImageOps.posterize(palette, 4), .38)
    return Image.blend(rgb, target, strength)


def image_from(blob, mode="RGBA"):
    with Image.open(io.BytesIO(blob)) as image:
        if image.width * image.height > 32_000_000:
            raise ValueError("材质贴图超过 3200 万像素，请先缩小贴图")
        return image.convert(mode)


def png(image):
    stream = io.BytesIO()
    image.save(stream, format="PNG", compress_level=4)
    return stream.getvalue()


def albedo_maps(blob, factors, preset, strength, allow_detail):
    source = image_from(blob)
    r, g, b, alpha = source.split()
    rgb = Image.merge("RGB", tuple(channel.point(channel_lut(lambda v: srgb(linear(v)*factor)))
                                   for channel, factor in zip((r,g,b), factors)))
    opaque = alpha.getextrema() == (255,255)
    converted = color_grade(rgb, preset, strength, opaque)
    if not opaque:
        converted.putalpha(alpha)
    normal = None
    if allow_detail and opaque:
        # Small luminance gradients supply texture relief when no authored normal exists.
        # A separate linear map keeps base color and cutout coverage intact.
        height = ImageOps.grayscale(rgb)
        height.thumbnail((1024,1024), Image.Resampling.LANCZOS)
        height = height.filter(ImageFilter.GaussianBlur(.65))
        dx = ImageChops.subtract(ImageChops.offset(height,-1,0), ImageChops.offset(height,1,0), 1.6, 128)
        dy = ImageChops.subtract(ImageChops.offset(height,0,1), ImageChops.offset(height,0,-1), 1.6, 128)
        if dx.getextrema() != (128,128) or dy.getextrema() != (128,128):
            normal = png(Image.merge("RGB", (dx,dy,Image.new("L", height.size, 255))))
    return png(converted), normal


def roughness_map(blob, original, target, strength):
    r,g,b = image_from(blob, "RGB").split()
    g = g.point(channel_lut(lambda v: original*v*(1-strength) + target*strength))
    return png(Image.merge("RGB", (r,g,b)))


def apply_glb(path, settings, cached_albedo, cached_roughness):
    glb = Glb(path)
    doc = glb.doc
    preset, strength = settings["preset"], settings["strength"]
    used = {p["material"] for mesh in doc["meshes"] for p in mesh["primitives"] if "material" in p}
    textures_added = {}

    def attach(info, data, role):
        # Reuse a baked image if several materials in this GLB use the same map.
        key = (info["index"], data, role)
        if key not in textures_added:
            textures_added[key] = glb.add_texture(info, data, "AssetMaker_" + role)["index"]
        return {**info, "index": textures_added[key]}

    for index in sorted(used):
        material = doc["materials"][index]
        pbr = material.setdefault("pbrMetallicRoughness", {})
        factor = pbr.get("baseColorFactor", [1,1,1,1])
        color = pbr.get("baseColorTexture")
        mode = material.get("alphaMode", "OPAQUE")
        normal = material.get("normalTexture")
        extensions = material.get("extensions", {})
        glass = "KHR_materials_transmission" in extensions
        mix = strength * .35 if glass else strength
        if color:
            baked, detail = cached_albedo(glb.texture(color), tuple(factor[:3]), preset, mix,
                preset == "realistic" and not normal and mode == "OPAQUE" and not glass)
            pbr["baseColorTexture"] = attach(color, baked, preset+"_base_color")
            pbr["baseColorFactor"] = [1,1,1,factor[3]]
            if detail:
                material["normalTexture"] = {**attach(color, detail, "surface_detail_normal"), "scale": .65*strength}
        else:
            pixel = Image.new("RGB",(1,1),tuple(round(255*srgb(v)) for v in factor[:3]))
            rgb = color_grade(pixel, preset, mix).getpixel((0,0))
            pbr["baseColorFactor"] = [linear(v/255) for v in rgb]+[factor[3]]

        # Preserve metalness and other packed channels. Only the roughness response changes.
        roughness = pbr.get("roughnessFactor", 1)
        metallic = pbr.get("metallicFactor", 1)
        rough_target = (.64 - .18*metallic) if preset=="clean" else (.46 - .10*metallic)
        if not glass:
            orm = pbr.get("metallicRoughnessTexture")
            if preset != "realistic" and orm:
                baked = cached_roughness(glb.texture(orm), roughness, rough_target, mix)
                pbr["metallicRoughnessTexture"] = attach(orm,baked,preset+"_roughness")
                pbr["roughnessFactor"] = 1
            elif preset != "realistic":
                pbr["roughnessFactor"] = roughness*(1-mix) + rough_target*mix
            else:
                pbr["roughnessFactor"] = roughness*(1-.13*mix)
            if normal:
                normal["scale"] = normal.get("scale",1) * (1 + {"clean":-.64,"realistic":.24,"anime":-.8}[preset]*mix)
        extensions.pop("KHR_materials_unlit", None)
        if "extensions" in material and not extensions:
            del material["extensions"]

    if not any("KHR_materials_unlit" in m.get("extensions",{}) for m in doc.get("materials",[])):
        for key in ("extensionsUsed","extensionsRequired"):
            if key in doc:
                doc[key] = [e for e in doc[key] if e != "KHR_materials_unlit"]
                if not doc[key]:
                    del doc[key]
    if not used:
        raise ValueError(f"{path.name} 没有可转换的表面材质")
    glb.save(path)
    return {"materials": len(used), "albedo_maps": sum(key[2].endswith("_base_color") for key in textures_added),
            "detail_normals": sum(key[2]=="surface_detail_normal" for key in textures_added)}


def verify_conversion(before, after):
    base, styled = Glb(before), Glb(after)
    a,b = base.doc,styled.doc
    if any(a.get(k)!=b.get(k) for k in ("accessors","meshes","nodes","scene","scenes","skins","animations")) or \
        a["bufferViews"]!=b["bufferViews"][:len(a["bufferViews"])] or not styled.data.startswith(base.data):
        raise ValueError(f"{after.name} 的几何、UV 或场景结构在风格转换中发生变化")
    for old,new in zip(a["materials"],b["materials"],strict=True):
        for key in ("alphaMode","alphaCutoff","doubleSided"):
            if old.get(key)!=new.get(key):
                raise ValueError(f"{after.name} 的透明或双面设置发生变化")
        old_pbr,new_pbr = (m.get("pbrMetallicRoughness",{}) for m in (old,new))
        if old_pbr.get("baseColorFactor",[1]*4)[3]!=new_pbr.get("baseColorFactor",[1]*4)[3]:
            raise ValueError(f"{after.name} 的透明系数发生变化")
        old_tex,new_tex = (p.get("baseColorTexture") for p in (old_pbr,new_pbr))
        if old_tex and new_tex and old_tex!=new_tex:
            original_alpha = image_from(base.texture(old_tex)).getchannel("A")
            new_alpha = image_from(styled.texture(new_tex)).getchannel("A")
            if original_alpha.size!=new_alpha.size or ImageChops.difference(original_alpha,new_alpha).getbbox():
                raise ValueError(f"{after.name} 的贴图透明通道发生变化")
    if a["materials"]==b["materials"]:
        raise ValueError(f"{after.name} 未写入风格材质")


def convert_asset(generated: Path, baseline: Path, spec, check_cancel):
    settings = spec["style"]
    summary = {**settings, "label": STYLE_LABELS[settings["preset"]],
               "lighting": "toon" if settings["preset"]=="anime" else "pbr"}
    baked_albedo = lru_cache(maxsize=12)(albedo_maps)
    baked_roughness = lru_cache(maxsize=12)(roughness_map)
    files = []
    for path in sorted(generated.rglob("*.glb")):
        check_cancel()
        relative = path.relative_to(generated)
        before = baseline / relative
        before.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path,before)
        stats = apply_glb(path, settings, baked_albedo, baked_roughness)
        verify_conversion(before,path)
        files.append({"file": relative.as_posix(), **stats})
    if not files:
        raise ValueError("找不到可转换的 GLB")
    for path in generated.rglob("manifest.json"):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["style"] = summary
        manifest["spec"]["style"] = settings
        path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    return {**summary,"files":files}
