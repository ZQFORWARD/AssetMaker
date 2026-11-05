import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import zipfile
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from assetmaker.api import create_app
from assetmaker.config import ROOT,tool_paths
from assetmaker.inputs import save_input
from assetmaker.pipeline import Pipeline
from assetmaker.qa import validate_glb
from assetmaker.spec import VegetationSpec,parse_spec
from assetmaker.store import Store

def test_vegetation_spec_and_reference_api(tmp_path):
    assert parse_spec({"category":"vegetation","kind":"grass","height":.4,"collision":"none"}).kind=="grass"
    for kwargs in ({"height":0},{"seed":-1},{"variant_count":6},{"leaf_color":"green"},{"wind_strength":float("nan")}):
        with pytest.raises(ValidationError):VegetationSpec(**kwargs)
    with TestClient(create_app(tmp_path),base_url="http://localhost") as client:
        ref=client.post("/api/vegetation/example?kind=tree")
        assert ref.status_code==201
        input_id=ref.json()["id"]
        result=client.post("/api/vegetation/reference",json={"input_id":input_id,"kind":"tree"})
        assert result.status_code==200,result.text
        data=result.json()
        assert data["suggestions"]["leaf_color"].startswith("#")
        assert .2<=data["suggestions"]["crown_ratio"]<=1.8
        assert client.get(data["preview_url"]).status_code==200
        assert client.get("/api/vegetation/reference/"+input_id+"/../preview").status_code==404

def test_seed_reproducibility(tmp_path):
    spec=VegetationSpec(variant_count=2)
    source=tmp_path/"spec.json";source.write_text(spec.model_dump_json(),encoding="utf-8")
    output=tmp_path/"recipe.json"
    def generate():
        subprocess.run(["node",str(ROOT/"workers/generate_vegetation.mjs"),str(source),str(output)],check=True,capture_output=True,timeout=30)
        return json.loads(output.read_text(encoding="utf-8"))["variants"]
    first=generate();second=generate()
    assert [v["signature"] for v in first]==[v["signature"] for v in second]
    assert first[0]["signature"]!=first[1]["signature"]
    source.write_text(spec.model_copy(update={"seed":2048}).model_dump_json(),encoding="utf-8")
    assert generate()[0]["signature"]!=first[0]["signature"]

@pytest.fixture(scope="module")
def vegetation_pipeline(tmp_path_factory):
    if not all(p and Path(p).is_file() for p in tool_paths().values()):pytest.skip("Blender and Godot required")
    pipeline=Pipeline(Store(tmp_path_factory.mktemp("vegetation-integration")))
    yield pipeline
    pipeline.close()

@pytest.mark.integration
@pytest.mark.parametrize("kind,height,leaf",[
    ("tree",5,.18),("shrub",1.2,.12),("grass",.45,.05),("flowers",.65,.11)])
def test_actual_vegetation_lod_wind_and_godot(vegetation_pipeline,kind,height,leaf):
    pipeline=vegetation_pipeline
    spec=VegetationSpec(asset_id="verify_"+kind,kind=kind,height=height,leaf_size=leaf,
                        variant_count=2,collision="trunk" if kind=="tree" else "none").model_dump()
    job,_=pipeline.submit(spec,True);pipeline.futures[job["id"]].result(timeout=180)
    result=pipeline.store.get(job["id"]);folder=pipeline.folder(job["id"])
    assert result["status"]=="succeeded",(result["error"],(folder/"pipeline.log").read_text(encoding="utf-8",errors="replace")[-5000:])
    assert all(stage["status"]=="succeeded" for stage in result["stages"])
    assert result["qa"]["passed"] and result["godot_qa"]["passed"] and result["wind_qa"]["passed"]
    assert result["wind_qa"]["changed_ratio"]>.0002
    assert (folder/"godot/wind_frame0.png").read_bytes()!=(folder/"godot/wind_frame1.png").read_bytes()
    manifest=json.loads((folder/"generated/manifest.json").read_text(encoding="utf-8"))
    assert len(manifest["variants"])==2 and len(manifest["variants"][0]["lods"])==3
    assert (manifest["colliders"][0]["type"]=="capsule") if kind=="tree" else not manifest["colliders"]
    with zipfile.ZipFile(folder/"godot_project.zip") as archive:
        assert "vegetation_wind.gdshader" in archive.namelist()
        assert "LICENSE-EZ-Tree.txt" in archive.namelist()
        assert len([name for name in archive.namelist() if name.startswith("variants/") and name.endswith(".tscn")])==2
    if kind=="tree":
        # Strip the actual exported wind channel: this must fail independent QA.
        path=folder/"generated/variants/v00/model.glb"
        raw=path.read_bytes();length,chunk_type=struct.unpack_from("<II",raw,12)
        document=json.loads(raw[20:20+length])
        for mesh in document["meshes"]:
            for primitive in mesh["primitives"]:primitive["attributes"].pop("TEXCOORD_1",None)
        encoded=json.dumps(document,separators=(",",":")).encode();encoded+=b" "*(-len(encoded)%4)
        rest=raw[20+length:]
        path.write_bytes(struct.pack("<4sII",b"glTF",2,20+len(encoded)+len(rest))+struct.pack("<II",len(encoded),chunk_type)+encoded+rest)
        bad=validate_glb(folder/"generated/model.glb",spec,manifest)
        assert not bad["passed"]
