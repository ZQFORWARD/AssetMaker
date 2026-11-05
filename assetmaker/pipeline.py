from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import threading
import time
import zipfile

from .config import ROOT,tool_paths
from .qa import validate_glb
from .spec import parse_spec
from .inputs import resolve_input
from .providers import local_paths,provider_info
from .vegetation_reference import analyze_reference
from .material_style import convert_asset
from .store import now
from . import __version__

class Cancelled(Exception): pass

class Pipeline:
    def __init__(self,store):
        self.store=store
        self.service_lock=(store.data/".service.lock").open("a+b")
        if self.service_lock.seek(0,2)==0:
            self.service_lock.write(b"0");self.service_lock.flush()
        self.service_lock.seek(0)
        try:
            import os
            if os.name=="nt":
                import msvcrt
                msvcrt.locking(self.service_lock.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(self.service_lock.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            self.service_lock.close()
            raise RuntimeError("此数据目录已有 AssetMaker 服务运行，请使用现有界面提交任务。") from exc
        self.executor=ThreadPoolExecutor(max_workers=1,thread_name_prefix="assetmaker")
        self.lock=threading.Lock()
        self.closing=False
        self.futures={}

    def recover(self):
        for job in self.store.list(10000):
            if job["status"]=="running":
                self.store.update(job["id"],status="failed",error="服务重启中断了任务，可从界面重新构建。")
            elif job["status"]=="queued":
                if job.get("cancel_requested"):self.store.update(job["id"],status="cancelled")
                else:self.enqueue(job["id"])

    def style_source(self,spec,source_id):
        source=self.store.get(source_id)
        if not spec.get("style") or not source or source["status"]!="succeeded":
            raise ValueError("请选择已通过验收的资产作为风格转换来源")
        if parse_spec(spec).model_dump(exclude={"style"})!=parse_spec(source["spec"]).model_dump(exclude={"style"}):
            raise ValueError("尺寸、模型输入或几何参数已修改，请重新构建")
        base=self.folder(source["id"])
        generated=base/"generated"
        baseline=base/"unstyled" if source["spec"].get("style") else generated
        if not all(p.is_file() for p in (generated/"manifest.json",generated/"source.blend",baseline/"model.glb")):
            raise ValueError("找不到来源资产的原始几何，请重新构建")
        return base,generated,baseline

    def reuse_geometry(self,job_id,source_id,spec):
        base,generated,baseline=self.style_source(spec,source_id)
        folder=self.folder(job_id)
        target=folder/"generated"
        shutil.copytree(generated,target,ignore=shutil.ignore_patterns("*.glb"),dirs_exist_ok=True)
        for path in baseline.rglob("*.glb"):
            self.check_cancel(job_id)
            dest=target/path.relative_to(baseline)
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(path,dest)
        artifacts={"preview_glb":f"/artifacts/{job_id}/generated/model.glb",
                   "manifest":f"/artifacts/{job_id}/generated/manifest.json"}
        for name,file in (("reference","reference.png"),("foreground","foreground.png"),("raw_glb","model.glb")):
            if (base/"raw"/file).is_file():
                (folder/"raw").mkdir(exist_ok=True)
                shutil.copy2(base/"raw"/file,folder/"raw"/file)
                artifacts[name]=f"/artifacts/{job_id}/raw/{file}"
        self.store.update(job_id,artifacts=artifacts)
        self.log(job_id,f"Reused unstyled geometry, LODs and collision manifest from {source_id}.")

    def submit(self,spec,force=False,style_source_id=None):
        spec=parse_spec(spec).model_dump()
        if style_source_id:
            self.style_source(spec,style_source_id)
        fingerprint=hashlib.sha256((__version__+":"+json.dumps([spec,style_source_id],sort_keys=True)).encode()).hexdigest()
        with self.lock:
            if not force:
                for job in self.store.list(10000):
                    if job["fingerprint"]==fingerprint and job["status"] in ("queued","running","succeeded") and not job.get("cancel_requested"):
                        if job["status"]!="succeeded" or (self.folder(job["id"])/"godot_project.zip").is_file():
                            return job,True
            job=self.store.create(spec,fingerprint,style_source_id)
            self.enqueue(job["id"])
            return job,False

    def enqueue(self,job_id):
        self.futures[job_id]=self.executor.submit(self.run,job_id)

    def folder(self,job_id):
        return self.store.data / "jobs" / job_id

    def check_cancel(self,job_id):
        if self.closing or self.store.get(job_id)["cancel_requested"]:raise Cancelled()

    def cancel(self,job_id):
        job=self.store.get(job_id)
        if job["status"] in ("queued","running"):
            return self.store.update(job_id,cancel_requested=True)
        return job

    def log(self,job_id,message):
        folder=self.folder(job_id);folder.mkdir(parents=True,exist_ok=True)
        with (folder/"pipeline.log").open("a",encoding="utf-8") as f:f.write(f"\n[{now()}] {message}\n")

    def command(self,job_id,args,timeout):
        self.check_cancel(job_id)
        self.log(job_id,subprocess.list2cmdline([str(a) for a in args]))
        with (self.folder(job_id)/"pipeline.log").open("ab",buffering=0) as output:
            proc=subprocess.Popen([str(a) for a in args],stdout=output,stderr=subprocess.STDOUT,
                                  cwd=ROOT,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            started=time.monotonic()
            try:
                while proc.poll() is None:
                    self.check_cancel(job_id)
                    if time.monotonic()-started>timeout:raise TimeoutError(f"执行超过 {timeout} 秒")
                    time.sleep(.15)
                if proc.returncode!=0:raise RuntimeError(f"工具退出码 {proc.returncode}，详见日志")
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:proc.wait(timeout=8)
                    except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)

    def run(self,job_id):
        current="spec"
        try:
            self.check_cancel(job_id)
            self.store.update(job_id,status="running",started=now())
            self.store.stage(job_id,current,"running")
            folder=self.folder(job_id);folder.mkdir(parents=True,exist_ok=True)
            job=self.store.get(job_id)
            spec=parse_spec(job["spec"]).model_dump()
            source_id=job.get("style_source_id")
            paths=tool_paths()
            for name,path in paths.items():
                if name=="blender" and source_id:continue
                if not path or not Path(path).is_file():raise RuntimeError(f"找不到 {name}，请设置 assetmaker.local.json 或环境变量")
            (folder/"spec.json").write_text(json.dumps(spec,ensure_ascii=False,indent=2),encoding="utf-8")
            self.store.stage(job_id,current,"succeeded")

            prop=spec.get("category")=="prop"
            vegetation=spec.get("category")=="vegetation"
            if source_id:
                current="reuse";self.store.stage(job_id,current,"running",cached=True)
                self.reuse_geometry(job_id,source_id,spec)
                self.store.stage(job_id,current,"succeeded")
            elif vegetation:
                current="source";self.store.stage(job_id,current,"running")
                raw=folder/"raw";raw.mkdir(exist_ok=True)
                if spec["input_id"]:
                    info,input_file=resolve_input(self.store.data,spec["input_id"])
                    if info["kind"]!="image":raise ValueError("植被参考文件必须是图片")
                    analysis=analyze_reference(self.store.data,spec["input_id"],spec["kind"])
                    shutil.copy2(input_file,raw/"reference.png")
                    (raw/"reference_analysis.json").write_text(json.dumps(analysis,ensure_ascii=False,indent=2),encoding="utf-8")
                    self.store.update(job_id,artifacts={"reference":f"/artifacts/{job_id}/raw/reference.png"})
                self.store.stage(job_id,current,"succeeded")
                current="generate";self.store.stage(job_id,current,"running")
                node=shutil.which("node")
                if not node or not (ROOT/"node_modules/@dgreenheck/ez-tree").is_dir():
                    raise RuntimeError("请先运行 npm ci 安装本地 EZ-Tree 生成器")
                self.command(job_id,[node,ROOT/"workers/generate_vegetation.mjs",folder/"spec.json",raw/"vegetation.json"],120)
                self.store.stage(job_id,current,"succeeded")
                current="blender";self.store.stage(job_id,current,"running")
                self.command(job_id,[paths["blender"],"--background","--factory-startup","--disable-autoexec",
                    "--python-exit-code","1","--python",ROOT/"workers/blender_vegetation.py","--",
                    raw/"vegetation.json",folder/"generated"],300)
                artifacts=self.store.get(job_id)["artifacts"]
                artifacts.update(preview_glb=f"/artifacts/{job_id}/generated/model.glb",
                                 manifest=f"/artifacts/{job_id}/generated/manifest.json")
                self.store.update(job_id,artifacts=artifacts)
                self.store.stage(job_id,current,"succeeded")
            elif prop:
                current="source";self.store.stage(job_id,current,"running")
                info,input_file=resolve_input(self.store.data,spec["input_id"])
                if info["kind"]!=("image" if spec["source"]=="image" else "mesh"):
                    raise ValueError("输入文件类型与任务来源不匹配")
                raw=folder/"raw";raw.mkdir(exist_ok=True)
                model_paths=local_paths()
                if spec["source"]=="image":
                    if not provider_info()["ready"]:raise RuntimeError("本地 TripoSR 未就绪，请运行 setup-local-model.cmd")
                    shutil.copy2(input_file,raw/"reference.png")
                    self.command(job_id,[model_paths["python"],ROOT/"workers/triposr_worker.py","--prepare",input_file,
                                        "--output",raw,"--background",spec["background"]],180)
                    self.store.update(job_id,artifacts={"reference":f"/artifacts/{job_id}/raw/reference.png",
                                                       "foreground":f"/artifacts/{job_id}/raw/foreground.png"})
                self.store.stage(job_id,current,"succeeded")
                current="generate";self.store.stage(job_id,current,"running")
                raw_model=raw/"model.glb"
                if spec["source"]=="image":
                    provenance=json.loads((model_paths["model"]/"provenance.json").read_text(encoding="utf-8"))
                    key=hashlib.sha256((hashlib.sha256((raw/"input.png").read_bytes()).hexdigest()+
                        provenance["model_sha256"]+str(spec["resolution"])+":adapter-v1").encode()).hexdigest()
                    cache=self.store.data/"cache/inference"/key
                    if (cache/"model.glb").is_file() and (cache/"model.provenance.json").is_file():
                        shutil.copy2(cache/"model.glb",raw_model)
                        shutil.copy2(cache/"model.provenance.json",raw_model.with_suffix(".provenance.json"))
                        self.log(job_id,"Reused cached local neural inference; continuing post-processing.")
                        self.store.stage(job_id,current,"running",cached=True)
                    else:
                        self.command(job_id,[model_paths["python"],ROOT/"workers/triposr_worker.py","--generate",raw/"input.png",
                                            "--output",raw_model,"--resolution",spec["resolution"]],900)
                        self.check_cancel(job_id)
                        cache.mkdir(parents=True,exist_ok=True)
                        shutil.copy2(raw_model,cache/"model.glb")
                        shutil.copy2(raw_model.with_suffix(".provenance.json"),cache/"model.provenance.json")
                else:
                    shutil.copy2(input_file,raw_model)
                    raw_model.with_suffix(".provenance.json").write_text(json.dumps({"provider":"mesh_import","input_sha256":info["sha256"]}),encoding="utf-8")
                artifacts=self.store.get(job_id)["artifacts"]
                artifacts["raw_glb"]=f"/artifacts/{job_id}/raw/model.glb"
                self.store.update(job_id,artifacts=artifacts)
                self.store.stage(job_id,current,"succeeded")
                current="postprocess";self.store.stage(job_id,current,"running")
                self.command(job_id,[paths["blender"],"--background","--factory-startup","--disable-autoexec",
                                    "--python-exit-code","1","--python",ROOT/"workers/blender_process_prop.py","--",
                                    folder/"spec.json",raw_model,folder/"generated"],600)
                artifacts=self.store.get(job_id)["artifacts"]
                artifacts.update(preview_glb=f"/artifacts/{job_id}/generated/model.glb",
                                 manifest=f"/artifacts/{job_id}/generated/manifest.json")
                self.store.update(job_id,artifacts=artifacts)
                self.store.stage(job_id,current,"succeeded")
            else:
                current="blender";self.store.stage(job_id,current,"running")
                self.command(job_id,[paths["blender"],"--background","--factory-startup","--disable-autoexec",
                             "--python-exit-code","1","--python",ROOT/"workers"/"blender_generate.py",
                             "--",folder/"spec.json",folder/"generated"],300)
                self.store.stage(job_id,current,"succeeded")

            generated=folder/"generated"
            style_report=None
            if spec["style"]:
                current="style";self.store.stage(job_id,current,"running")
                style_report=convert_asset(generated,folder/"unstyled",spec,lambda:self.check_cancel(job_id))
                if source_id:style_report["source_job_id"]=source_id
                (folder/"style_report.json").write_text(json.dumps(style_report,ensure_ascii=False,indent=2),encoding="utf-8")
                self.log(job_id,f"Material style {style_report['preset']}: {len(style_report['files'])} GLBs processed; geometry and alpha verified.")
                self.store.stage(job_id,current,"succeeded")

            current="validate";self.store.stage(job_id,current,"running");self.check_cancel(job_id)
            manifest=json.loads((generated/"manifest.json").read_text(encoding="utf-8"))
            qa=validate_glb(generated/"model.glb",spec,manifest)
            if style_report:
                qa["checks"].append(dict(id="material_style",label="材质风格与原几何一致性",passed=True,
                    detail=f"{style_report['label']} · {len(style_report['files'])} 个 GLB；网格、UV、风动权重与透明通道保持一致"))
            (folder/"qa_report.json").write_text(json.dumps(qa,ensure_ascii=False,indent=2),encoding="utf-8")
            self.store.update(job_id,qa=qa)
            if not qa["passed"]:raise RuntimeError("GLB 验收失败："+"、".join(c["label"] for c in qa["checks"] if not c["passed"]))
            self.store.stage(job_id,current,"succeeded")

            current="import";self.store.stage(job_id,current,"running");self.check_cancel(job_id)
            project=folder/"godot"
            shutil.copytree(ROOT/"godot_template",project,dirs_exist_ok=True)
            destination=project/"generated"/spec["asset_id"]
            shutil.copytree(generated,destination,ignore=shutil.ignore_patterns("*.blend"),dirs_exist_ok=True)
            (project/"assetmaker.json").write_text(json.dumps({"asset_id":spec["asset_id"],"qa":qa},ensure_ascii=False,indent=2),encoding="utf-8")
            self.command(job_id,[paths["godot"],"--headless","--path",project,"--import"],180)
            self.store.stage(job_id,current,"succeeded")

            current="verify";self.store.stage(job_id,current,"running")
            try:
                self.command(job_id,[paths["godot"],"--headless","--path",project,"--script",
                                    "res://build_vegetation.gd" if vegetation else "res://build_asset.gd"],120)
            finally:
                report_path=project/"godot_report.json"
                if report_path.is_file():
                    self.store.update(job_id,godot_qa=json.loads(report_path.read_text(encoding="utf-8")))
            godot_qa=json.loads((project/"godot_report.json").read_text(encoding="utf-8"))
            self.store.update(job_id,godot_qa=godot_qa)
            if not godot_qa["passed"]:raise RuntimeError("Godot 验收未通过")
            self.store.stage(job_id,current,"succeeded")

            if vegetation:
                current="wind";self.store.stage(job_id,current,"running")
                try:
                    self.command(job_id,[paths["godot"],"--path",project,"--rendering-method","gl_compatibility",
                        "--audio-driver","Dummy","--position","-10000,-10000","--resolution","512x512",
                        "--disable-vsync","--script","res://verify_vegetation_render.gd"],90)
                finally:
                    report_path=project/"wind_report.json"
                    if report_path.is_file():
                        self.store.update(job_id,wind_qa=json.loads(report_path.read_text(encoding="utf-8")))
                wind_qa=json.loads((project/"wind_report.json").read_text(encoding="utf-8"))
                if not wind_qa["passed"]:raise RuntimeError("Godot 风动渲染验收未通过")
                self.store.stage(job_id,current,"succeeded")

            current="package";self.store.stage(job_id,current,"running");self.check_cancel(job_id)
            shutil.copy2(folder/"qa_report.json",project/"qa_report.json")
            if style_report:
                shutil.copy2(folder/"style_report.json",project/"style_report.json")
            if vegetation:
                shutil.copy2(ROOT/"node_modules/@dgreenheck/ez-tree/LICENSE",project/"LICENSE-EZ-Tree.txt")
            with zipfile.ZipFile(folder/"godot_project.zip","w",zipfile.ZIP_DEFLATED) as archive:
                for file in sorted(project.rglob("*")):
                    if file.is_file() and ".godot" not in file.relative_to(project).parts:
                        archive.write(file,file.relative_to(project).as_posix())
            artifacts={**self.store.get(job_id)["artifacts"],
                "glb":f"/artifacts/{job_id}/generated/model.glb",
                "blend":f"/artifacts/{job_id}/generated/source.blend",
                "manifest":f"/artifacts/{job_id}/generated/manifest.json",
                "qa":f"/artifacts/{job_id}/qa_report.json",
                "godot_qa":f"/artifacts/{job_id}/godot/godot_report.json",
                "godot_zip":f"/artifacts/{job_id}/godot_project.zip",
            }
            if prop:
                for lod in manifest["lods"]:
                    artifacts["lod"+str(lod["level"])]=f"/artifacts/{job_id}/generated/{lod['file']}"
            if vegetation:
                artifacts.update(wind_report=f"/artifacts/{job_id}/godot/wind_report.json",
                    wind_frame0=f"/artifacts/{job_id}/godot/wind_frame0.png",wind_frame1=f"/artifacts/{job_id}/godot/wind_frame1.png")
                for variant in manifest["variants"]:
                    for lod in variant["lods"]:
                        artifacts[f"variant_{variant['index']}_lod{lod['level']}"]=f"/artifacts/{job_id}/generated/{variant['base_path']}/{lod['file']}"
                    artifacts[f"variant_{variant['index']}_manifest"]=f"/artifacts/{job_id}/generated/{variant['base_path']}/manifest.json"
            if style_report:
                for key,uri in list(artifacts.items()):
                    if "/generated/" in uri and uri.endswith(".glb") and key!="preview_glb":
                        artifacts["before_"+key]=uri.replace("/generated/","/unstyled/",1)
                artifacts["style_report"]=f"/artifacts/{job_id}/style_report.json"
            hashes={name:hashlib.sha256((folder/uri.split(f"/{job_id}/",1)[1]).read_bytes()).hexdigest() for name,uri in artifacts.items()}
            (folder/"checksums.json").write_text(json.dumps(hashes,indent=2),encoding="utf-8")
            self.store.stage(job_id,current,"succeeded")
            self.store.update(job_id,status="succeeded",artifacts=artifacts,finished=now(),review_status="pending" if prop or vegetation or style_report else None)
            self.log(job_id,"BUILD SUCCEEDED")
        except Cancelled:
            self.store.stage(job_id,current,"cancelled")
            self.store.update(job_id,status="cancelled",finished=now())
            self.log(job_id,"BUILD CANCELLED")
        except Exception as exc:
            self.store.stage(job_id,current,"failed",error=str(exc))
            self.store.update(job_id,status="failed",error=str(exc),finished=now())
            import traceback
            self.log(job_id,traceback.format_exc())

    def close(self):
        self.closing=True
        self.executor.shutdown(wait=True,cancel_futures=True)
        self.service_lock.close()
