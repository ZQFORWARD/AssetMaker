from contextlib import asynccontextmanager
import mimetypes
from pathlib import Path
import re
import subprocess
from urllib.parse import urlparse
from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import DATA,ROOT,tool_info,tool_paths
from .pipeline import Pipeline
from .spec import BuildRequest
from .store import Store

def create_app(data_dir=None):
    store=Store(Path(data_dir or DATA))
    pipeline=Pipeline(store)
    tools={}
    @asynccontextmanager
    async def lifespan(app):
        tools.update(tool_info())
        pipeline.recover()
        yield
        pipeline.close()
    app=FastAPI(title="AssetMaker",version="0.1.0",lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=["127.0.0.1","localhost"])
    app.state.store=store
    app.state.pipeline=pipeline
    @app.middleware("http")
    async def local_origin(request:Request,call_next):
        origin=request.headers.get("origin")
        if request.method not in ("GET","HEAD","OPTIONS") and origin:
            parsed=urlparse(origin)
            if parsed.netloc != request.headers.get("host") and parsed.netloc not in ("127.0.0.1:5173","localhost:5173"):
                return JSONResponse({"detail":"仅允许本地工作台提交操作"},status_code=403)
        return await call_next(request)
    def job_or_404(job_id):
        job=store.get(job_id) if re.fullmatch(r"[a-f0-9]{32}",job_id) else None
        if job is None:raise HTTPException(404,"任务不存在")
        return job
    @app.get("/api/health")
    def health():
        return {"status":"ok","version":"0.1.0","tools":tools,"data_directory":str(store.data),"workers":1}
    @app.post("/api/tools/refresh")
    def refresh_tools():
        tools.clear();tools.update(tool_info())
        return {"tools":tools}
    @app.get("/api/jobs")
    def jobs(limit:int=Query(80,ge=1,le=200)):
        return {"jobs":store.list(limit)}
    @app.post("/api/jobs",status_code=202)
    def create_job(body:BuildRequest):
        if not all(tools.get(n,{}).get("available") for n in ("blender","godot")):
            raise HTTPException(503,"请先配置可用的 Blender 与 Godot 可执行文件")
        job,cached=pipeline.submit(body.spec.model_dump(),body.force)
        return {"job":job,"reused":cached}
    @app.get("/api/jobs/{job_id}")
    def get_job(job_id:str):
        return job_or_404(job_id)
    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id:str):
        job_or_404(job_id)
        return pipeline.cancel(job_id)
    @app.post("/api/jobs/{job_id}/retry",status_code=202)
    def retry_job(job_id:str):
        job=job_or_404(job_id)
        if job["status"] in ("queued","running"):raise HTTPException(409,"任务仍在执行")
        new_job,_=pipeline.submit(job["spec"],True)
        return {"job":new_job,"reused":False}
    @app.get("/api/jobs/{job_id}/log")
    def job_log(job_id:str):
        job_or_404(job_id)
        path=pipeline.folder(job_id)/"pipeline.log"
        if not path.exists():return {"text":""}
        with path.open("rb") as file:
            file.seek(max(0,path.stat().st_size-64000))
            content=file.read().decode("utf-8",errors="replace")
        return {"text":content}
    @app.post("/api/jobs/{job_id}/open-godot")
    def open_godot(job_id:str,mode:str=Query("editor",pattern="^(editor|preview)$")):
        job=job_or_404(job_id)
        if job["status"]!="succeeded":raise HTTPException(409,"仅可打开验收通过的项目")
        project=pipeline.folder(job_id)/"godot"
        args=[tool_paths()["godot"],"--path",str(project)]
        if mode=="editor":args.extend(["--editor","res://asset.tscn"])
        log=pipeline.folder(job_id)/"godot_launch.log"
        with log.open("ab") as out:
            process=subprocess.Popen(args,stdout=out,stderr=subprocess.STDOUT,
                                     creationflags=getattr(subprocess,"CREATE_NEW_PROCESS_GROUP",0))
        return {"opened":True,"pid":process.pid,"project":str(project)}
    @app.get("/artifacts/{job_id}/{file_path:path}")
    def artifact(job_id:str,file_path:str):
        job=job_or_404(job_id)
        folder=pipeline.folder(job_id).resolve()
        target=(folder/file_path).resolve()
        if not target.is_relative_to(folder) or any(p.startswith(".") for p in Path(file_path).parts):
            raise HTTPException(404,"文件不存在")
        if not target.is_file() or target.suffix.lower() not in (".glb",".blend",".json",".zip",".png",".tres",".tscn",".gd",".godot"):
            raise HTTPException(404,"文件不存在")
        media="model/gltf-binary" if target.suffix==".glb" else mimetypes.guess_type(target.name)[0]
        filename=job["spec"]["asset_id"]+target.suffix if target.suffix in (".blend",".zip") else None
        return FileResponse(target,media_type=media,filename=filename)
    dist=ROOT/"dist"
    if (dist/"assets").exists():app.mount("/assets",StaticFiles(directory=dist/"assets"),name="frontend-assets")
    @app.get("/")
    def index():
        if not (dist/"index.html").is_file():return PlainTextResponse("请先运行 npm run build，然后重启 AssetMaker。",status_code=503)
        return FileResponse(dist/"index.html")
    return app
