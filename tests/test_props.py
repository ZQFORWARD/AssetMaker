import io
import json
import os
from pathlib import Path
import struct
import zipfile
import pytest
from PIL import Image
from fastapi.testclient import TestClient
from pydantic import ValidationError
from assetmaker.api import create_app
from assetmaker.config import ROOT,tool_paths
from assetmaker.inputs import save_input
from assetmaker.pipeline import Pipeline
from assetmaker.providers import provider_info
from assetmaker.spec import PropSpec
from assetmaker.store import Store

def cube_glb():
    """Independent source fixture: translated textured cube with metallic PBR."""
    corners=[[-1,0,-.5],[1,0,-.5],[1,3,-.5],[-1,3,-.5],[-1,0,.5],[1,0,.5],[1,3,.5],[-1,3,.5]]
    faces=[([4,5,6,7],[0,0,1]),([1,0,3,2],[0,0,-1]),([5,1,2,6],[1,0,0]),
           ([0,4,7,3],[-1,0,0]),([3,7,6,2],[0,1,0]),([0,1,5,4],[0,-1,0])]
    positions=[];normals=[];uv=[];indices=[]
    for ids,n in faces:
        start=len(positions);positions.extend(corners[i] for i in ids);normals.extend([n]*4)
        uv.extend([[0,0],[1,0],[1,1],[0,1]]);indices.extend([start,start+1,start+2,start,start+2,start+3])
    binary=bytearray();views=[]
    def append(blob):
        while len(binary)%4:binary.append(0)
        i=len(views);views.append({"buffer":0,"byteOffset":len(binary),"byteLength":len(blob)})
        binary.extend(blob);return i
    pv=append(struct.pack("<"+"f"*72,*[v for p in positions for v in p]))
    nv=append(struct.pack("<"+"f"*72,*[v for p in normals for v in p]))
    uvv=append(struct.pack("<"+"f"*48,*[v for p in uv for v in p]))
    iv=append(struct.pack("<"+"H"*len(indices),*indices))
    image=Image.new("RGB",(16,16),(35,95,170));stream=io.BytesIO();image.save(stream,format="PNG")
    image_view=append(stream.getvalue())
    document={"asset":{"version":"2.0"},"scene":0,"scenes":[{"nodes":[0]}],"nodes":[{"mesh":0,"translation":[5,4,-3]}],
      "meshes":[{"primitives":[{"attributes":{"POSITION":0,"NORMAL":1,"TEXCOORD_0":2},"indices":3,"material":0}]}],
      "accessors":[{"bufferView":pv,"componentType":5126,"count":24,"type":"VEC3","min":[-1,0,-.5],"max":[1,3,.5]},
                   {"bufferView":nv,"componentType":5126,"count":24,"type":"VEC3"},
                   {"bufferView":uvv,"componentType":5126,"count":24,"type":"VEC2"},
                   {"bufferView":iv,"componentType":5123,"count":36,"type":"SCALAR"}],
      "bufferViews":views,"buffers":[{"byteLength":len(binary)}],
      "images":[{"bufferView":image_view,"mimeType":"image/png"}],"textures":[{"source":0}],
      "materials":[{"name":"PaintedSteel","pbrMetallicRoughness":{"baseColorTexture":{"index":0},"metallicFactor":.7,"roughnessFactor":.3}}]}
    encoded=json.dumps(document,separators=(",",":")).encode();encoded+=b" "*(-len(encoded)%4)
    binary.extend(b"\0"*(-len(binary)%4))
    return struct.pack("<4sII",b"glTF",2,28+len(encoded)+len(binary))+struct.pack("<II",len(encoded),0x4E4F534A)+encoded+struct.pack("<II",len(binary),0x004E4942)+binary

def test_prop_contract():
    valid=PropSpec(input_id="a"*32,target_height=.1)
    assert valid.target_height==.1
    for params in ({"target_height":0},{"input_id":"../x"},{"provider":"cloud"},{"target_height":float("inf")}):
        with pytest.raises(ValidationError):PropSpec(**({"input_id":"a"*32}|params))

def test_uploads_validation_and_type_mismatch(tmp_path):
    with TestClient(create_app(tmp_path),base_url="http://localhost") as client:
        stream=io.BytesIO();Image.new("RGB",(128,128),(220,100,40)).save(stream,format="JPEG")
        response=client.post("/api/inputs",files={"file":("reference.jpg",stream.getvalue(),"image/jpeg")})
        assert response.status_code==201
        item=response.json();assert item["kind"]=="image" and item["width"]==128
        assert client.get(item["url"]).headers["content-type"].startswith("image/png")
        assert client.post("/api/inputs",files={"file":("broken.glb",b"not glb")}).status_code==422
        assert client.post("/api/inputs",files={"file":("run.py",b"print('bad')")}).status_code==422
        spec=PropSpec(input_id=item["id"],source="mesh").model_dump()
        assert client.post("/api/jobs",json={"spec":spec}).status_code==422
        assert client.get("/api/inputs/"+"f"*32).status_code==404
        mesh=client.post("/api/inputs",files={"file":("object.glb",cube_glb(),"model/gltf-binary")})
        assert mesh.status_code==201 and mesh.json()["kind"]=="mesh"

@pytest.fixture(scope="module")
def prop_pipeline(tmp_path_factory):
    if not all(p and Path(p).is_file() for p in tool_paths().values()):pytest.skip("Blender and Godot required")
    pipeline=Pipeline(Store(tmp_path_factory.mktemp("prop-integration")))
    yield pipeline
    pipeline.close()

@pytest.mark.integration
@pytest.mark.parametrize("collision",["convex","none"])
def test_real_prop_material_lod_and_godot(prop_pipeline,collision):
    p=prop_pipeline
    item=save_input(p.store.data,cube_glb(),"translated_pbr.glb")
    spec=PropSpec(source="mesh",input_id=item["id"],asset_id="pbr_"+collision,target_height=1.25,
                  triangle_budget=1000,collision=collision).model_dump()
    job,_=p.submit(spec,True);p.futures[job["id"]].result(timeout=120)
    result=p.store.get(job["id"]);folder=p.folder(job["id"])
    assert result["status"]=="succeeded",(result["error"],(folder/"pipeline.log").read_text(encoding="utf-8",errors="replace")[-4000:])
    assert result["qa"]["passed"] and result["godot_qa"]["passed"]
    assert result["review_status"]=="pending"
    assert abs(result["qa"]["stats"]["bounds"]["size"][1]-1.25)<.002
    manifest=json.loads((folder/"generated/manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["lods"])==3
    material="\n".join(f.read_text(encoding="utf-8") for f in (folder/"godot/generated"/spec["asset_id"]/"materials").glob("*.tres"))
    assert "metallic = 0.7" in material and "roughness = 0.3" in material
    with zipfile.ZipFile(folder/"godot_project.zip") as z:
        assert any(n.endswith("lod2.glb") for n in z.namelist())
        assert not any("reference.png" in n or n.startswith("raw/") for n in z.namelist())

@pytest.mark.model
@pytest.mark.integration
def test_real_local_image_generation_and_reprocess_cache(prop_pipeline):
    if os.environ.get("ASSETMAKER_TEST_LOCAL_MODEL")!="1" or not provider_info()["ready"]:
        pytest.skip("Enable ASSETMAKER_TEST_LOCAL_MODEL=1 with the installed local provider")
    p=prop_pipeline;image=ROOT/"data/providers/TripoSR/examples/chair.png"
    item=save_input(p.store.data,image.read_bytes(),"chair.png")
    spec=PropSpec(input_id=item["id"],asset_id="local_image_test",resolution=128,triangle_budget=4000,texture_size=512).model_dump()
    job,_=p.submit(spec,True);p.futures[job["id"]].result(timeout=300)
    result=p.store.get(job["id"]);folder=p.folder(job["id"])
    assert result["status"]=="succeeded",(result["error"],(folder/"pipeline.log").read_text(encoding="utf-8",errors="replace")[-4000:])
    assert result["qa"]["passed"] and result["godot_qa"]["passed"]
    manifest=json.loads((folder/"generated/manifest.json").read_text(encoding="utf-8"))
    assert manifest["provenance"]["provider"]=="triposr"
    assert manifest["provenance"]["peak_vram_mb"]>0
    assert manifest["processing"]["vertex_color_bakes"]>0
    second_spec=spec|{"target_height":1.6,"triangle_budget":3000}
    other,_=p.submit(second_spec,True);p.futures[other["id"]].result(timeout=180)
    reprocessed=p.store.get(other["id"])
    assert reprocessed["status"]=="succeeded",reprocessed["error"]
    assert next(s for s in reprocessed["stages"] if s["id"]=="generate")["cached"]
    assert abs(reprocessed["qa"]["stats"]["bounds"]["size"][1]-1.6)<.004
