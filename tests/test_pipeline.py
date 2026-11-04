import json
from pathlib import Path
import struct
import time
import zipfile
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from assetmaker.api import create_app
from assetmaker.config import tool_paths
from assetmaker.pipeline import Pipeline
from assetmaker.qa import validate_glb
from assetmaker.spec import ModuleSpec
from assetmaker.store import Store

def test_invalid_contracts():
    for change in ({"width":3.2},{"kind":"door","opening":.7},{"kind":"window","width":2,"opening":1.8},
                   {"kind":"stairs","width":3},{"width":float("nan")},{"asset_id":"../../escape"}):
        with pytest.raises(ValidationError):
            ModuleSpec(**change)

def test_api_rejects_bad_specs_and_foreign_origin(tmp_path):
    with TestClient(create_app(tmp_path),base_url="http://localhost") as client:
        response=client.post("/api/jobs",json={"spec":{"kind":"door","opening":.7}})
        assert response.status_code==422
        assert client.get("/api/jobs").json()["jobs"]==[]
        assert client.post("/api/jobs",headers={"Origin":"https://example.com"},json={"spec":{}}).status_code==403
        assert client.get("/api/jobs/not-a-job").status_code==404
        assert client.post("/api/jobs/not-a-job/retry").status_code==404
        assert client.get("/api/health",headers={"Host":"example.com"}).status_code==400

def test_store_update_preserves_cancellation(tmp_path):
    store=Store(tmp_path)
    job=store.create(ModuleSpec().model_dump(),"sample")
    store.update(job["id"],cancel_requested=True)
    store.stage(job["id"],"blender","running")
    assert store.get(job["id"])["cancel_requested"]

def test_recovery_and_queued_cancellation(tmp_path):
    store=Store(tmp_path)
    job=store.create(ModuleSpec().model_dump(),"interrupted")
    store.update(job["id"],status="running")
    queued=store.create(ModuleSpec().model_dump(),"cancelled")
    store.update(queued["id"],cancel_requested=True)
    pipeline=Pipeline(store)
    try:
        with pytest.raises(RuntimeError):Pipeline(store)
        pipeline.recover()
        assert store.get(job["id"])["status"]=="failed"
        assert store.get(queued["id"])["status"]=="cancelled"
    finally:pipeline.close()

@pytest.fixture(scope="module")
def real_pipeline(tmp_path_factory):
    paths=tool_paths()
    if not all(p and Path(p).is_file() for p in paths.values()):pytest.skip("Blender and Godot required")
    pipeline=Pipeline(Store(tmp_path_factory.mktemp("assetmaker-integration")))
    yield pipeline
    pipeline.close()

@pytest.mark.integration
@pytest.mark.parametrize("kind",["wall","window","door","corner","floor","stairs"])
def test_real_blender_godot_roundtrip(real_pipeline,kind):
    pipeline=real_pipeline
    spec=ModuleSpec(asset_id="test_"+kind,kind=kind,width=4.5 if kind=="stairs" else 4,
                    material="brick" if kind=="floor" else "concrete").model_dump()
    job,_=pipeline.submit(spec,True)
    pipeline.futures[job["id"]].result(timeout=120)
    result=pipeline.store.get(job["id"])
    folder=pipeline.folder(job["id"])
    assert result["status"]=="succeeded",(result["error"],(folder/"pipeline.log").read_text(encoding="utf-8",errors="replace")[-6000:])
    assert result["qa"]["passed"] and result["godot_qa"]["passed"]
    assert all(stage["status"]=="succeeded" for stage in result["stages"])
    assert (folder/"generated/source.blend").stat().st_size>1000
    with zipfile.ZipFile(folder/"godot_project.zip") as archive:
        names=archive.namelist()
        assert "asset.tscn" in names and "module_library.tres" in names and "project.godot" in names
        assert not any(".godot/" in name for name in names)
    cached,reused=pipeline.submit(spec,False)
    assert reused and cached["id"]==job["id"]
    if kind=="door":
        # Corrupt an actual exported socket, independently of generator code.
        raw=(folder/"generated/model.glb").read_bytes()
        length,chunk_type=struct.unpack_from("<II",raw,12)
        document=json.loads(raw[20:20+length])
        socket=next(n for n in document["nodes"] if n.get("name")=="SOCKET_A")
        socket["translation"][0]+=1
        encoded=json.dumps(document,separators=(",",":")).encode()
        encoded+=b" "*((-len(encoded))%4)
        rest=raw[20+length:]
        altered=struct.pack("<4sII",b"glTF",2,20+len(encoded)+len(rest))+struct.pack("<II",len(encoded),chunk_type)+encoded+rest
        path=folder/"wrong-socket.glb";path.write_bytes(altered)
        manifest=json.loads((folder/"generated/manifest.json").read_text(encoding="utf-8"))
        report=validate_glb(path,spec,manifest)
        assert not report["passed"]
        assert not next(c for c in report["checks"] if c["id"]=="sockets")["passed"]

@pytest.mark.integration
def test_budget_failure_blocks_godot(real_pipeline):
    pipeline=real_pipeline
    job,_=pipeline.submit(ModuleSpec(asset_id="too_dense",kind="window",triangle_budget=12).model_dump(),True)
    pipeline.futures[job["id"]].result(timeout=90)
    result=pipeline.store.get(job["id"])
    assert result["status"]=="failed"
    assert not result["qa"]["passed"]
    assert result["stages"][3]["status"]=="pending"
    assert not (pipeline.folder(job["id"])/"godot").exists()

@pytest.mark.integration
def test_cancel_running_process(real_pipeline):
    pipeline=real_pipeline
    job,_=pipeline.submit(ModuleSpec(asset_id="cancel_running",kind="wall").model_dump(),True)
    deadline=time.monotonic()+10
    while pipeline.store.get(job["id"])["status"]=="queued" and time.monotonic()<deadline:time.sleep(.03)
    pipeline.cancel(job["id"])
    pipeline.futures[job["id"]].result(timeout=20)
    assert pipeline.store.get(job["id"])["status"]=="cancelled"
