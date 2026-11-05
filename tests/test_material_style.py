import json
from pathlib import Path
import zipfile

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
import pytest

from assetmaker.api import create_app
from assetmaker.config import tool_paths
from assetmaker.material_style import Glb, convert_asset, image_from, png
from assetmaker.spec import ModuleSpec, PropSpec, VegetationSpec
from test_props import cube_glb


def test_material_conversion_preserves_cutouts_packed_metal_and_mesh(tmp_path):
    original = tmp_path/"input.glb"
    original.write_bytes(cube_glb())
    glb = Glb(original)
    material = glb.doc["materials"][0]
    pbr = material["pbrMetallicRoughness"]
    paint = Image.new("RGBA", (16,16), (34,125,89,0))
    ImageDraw.Draw(paint).rectangle((3,2,11,14), fill=(187,152,59,255))
    pbr["baseColorTexture"] = glb.add_texture(pbr["baseColorTexture"],png(paint),"paint")
    packed = Image.new("RGB",(16,16),(111,45,195))
    pbr["metallicRoughnessTexture"] = glb.add_texture(pbr["baseColorTexture"],png(packed),"packed")
    material.update(alphaMode="MASK",alphaCutoff=.45,doubleSided=True)
    glb.save(original)
    base = Glb(original)
    profiles = {}
    for preset in ("clean","realistic","anime"):
        generated = tmp_path/preset
        generated.mkdir()
        output = generated/"model.glb"
        output.write_bytes(original.read_bytes())
        convert_asset(generated,tmp_path/(preset+"_before"),{"style":{"preset":preset,"strength":1}},lambda:None)
        result = Glb(output)
        assert result.doc["meshes"]==base.doc["meshes"]
        assert result.doc["accessors"]==base.doc["accessors"]
        assert result.data.startswith(base.data)
        styled = result.doc["materials"][0]
        assert styled["alphaMode"]=="MASK" and styled["alphaCutoff"]==.45 and styled["doubleSided"]
        pbr = styled["pbrMetallicRoughness"]
        color = image_from(result.texture(pbr["baseColorTexture"]))
        assert color.getchannel("A").tobytes()==paint.getchannel("A").tobytes()
        mr = image_from(result.texture(pbr["metallicRoughnessTexture"]),"RGB")
        assert mr.getchannel("B").tobytes()==packed.getchannel("B").tobytes()
        assert pbr["metallicFactor"]==.7
        profiles[preset]=color.tobytes()
    assert len(set(profiles.values()))==3
    assert paint.tobytes() not in profiles.values()


@pytest.fixture
def client(tmp_path):
    if not all(path and Path(path).is_file() for path in tool_paths().values()):
        pytest.skip("Blender and Godot required")
    with TestClient(create_app(tmp_path),base_url="http://localhost") as client:
        yield client


def build(client,spec,source=None):
    response=client.post("/api/jobs",json={"spec":spec,"style_source_id":source})
    assert response.status_code==202,response.text
    job=response.json()["job"]
    app=client.app
    app.state.pipeline.futures[job["id"]].result(timeout=180)
    result=client.get("/api/jobs/"+job["id"]).json()
    log=client.get("/api/jobs/"+job["id"]+"/log").json()["text"]
    assert result["status"]=="succeeded",(result["error"],log[-4500:])
    return result,app.state.pipeline.folder(job["id"])


@pytest.mark.integration
def test_restyle_reuses_original_module_and_imports_materials(client):
    spec=ModuleSpec(kind="window",asset_id="style_window").model_dump()
    original,base=build(client,spec)
    realistic,first=build(client,spec|{"style":{"preset":"realistic","strength":1}},original["id"])
    anime,second=build(client,spec|{"style":{"preset":"anime","strength":.85}},realistic["id"])
    assert [s["id"] for s in anime["stages"]][:3]==["spec","reuse","style"]
    assert anime["review_status"]=="pending"
    assert client.get(anime["artifacts"]["before_glb"]).content==(base/"generated/model.glb").read_bytes()
    assert (first/"generated/model.glb").read_bytes()!=(second/"generated/model.glb").read_bytes()
    report=json.loads((first/"style_report.json").read_text(encoding="utf-8"))
    assert report["files"][0]["detail_normals"]>0
    assert any(c["id"]=="style_materials" and c["passed"] for c in anime["godot_qa"]["checks"])
    with zipfile.ZipFile(second/"godot_project.zip") as package:
        assert "style_report.json" in package.namelist()
        mats=[package.read(name) for name in package.namelist() if name.endswith(".tres") and "/materials/" in name]
        assert any(b"diffuse_mode = 3" in mat for mat in mats)
    changed=client.post("/api/jobs",json={"spec":anime["spec"]|{"width":5},"style_source_id":original["id"]})
    assert changed.status_code==422


@pytest.mark.integration
def test_clean_prop_styles_all_lods(client):
    uploaded=client.post("/api/inputs",files={"file":("source.glb",cube_glb(),"model/gltf-binary")})
    assert uploaded.status_code==201
    spec=PropSpec(input_id=uploaded.json()["id"],source="mesh",style={"preset":"clean"}).model_dump()
    job,_=build(client,spec)
    for level in range(1,3):
        after=client.get(job["artifacts"]["lod"+str(level)]).content
        before=client.get(job["artifacts"]["before_lod"+str(level)]).content
        assert after.startswith(b"glTF") and before.startswith(b"glTF") and after!=before
    assert any(c["id"]=="style_materials" and c["passed"] for c in job["godot_qa"]["checks"])


@pytest.mark.integration
def test_styled_vegetation_keeps_lods_and_actual_godot_wind(client):
    spec=VegetationSpec(kind="grass",asset_id="style_grass",height=.45,leaf_size=.05,
        variant_count=2,lod_count=3,collision="none",style={"preset":"anime"}).model_dump()
    job,folder=build(client,spec)
    assert job["wind_qa"]["passed"]
    assert job["qa"]["passed"] and job["godot_qa"]["passed"]
    assert all("before_variant_1_lod"+str(i) in job["artifacts"] for i in range(3))
    with zipfile.ZipFile(folder/"godot_project.zip") as package:
        assert "vegetation_anime.gdshader" in package.namelist()
        assert "vegetation_surface.gdshaderinc" in package.namelist()
