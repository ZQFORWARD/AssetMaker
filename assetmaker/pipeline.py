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
from .spec import ModuleSpec
from .store import now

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

    def submit(self,spec,force=False):
        fingerprint=hashlib.sha256(("0.1.0:"+json.dumps(spec,sort_keys=True)).encode()).hexdigest()
        with self.lock:
            if not force:
                for job in self.store.list(10000):
                    if job["fingerprint"]==fingerprint and job["status"] in ("queued","running","succeeded") and not job.get("cancel_requested"):
                        if job["status"]!="succeeded" or (self.folder(job["id"])/"godot_project.zip").is_file():
                            return job,True
            job=self.store.create(spec,fingerprint)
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
            spec=ModuleSpec.model_validate(self.store.get(job_id)["spec"]).model_dump()
            paths=tool_paths()
            for name,path in paths.items():
                if not path or not Path(path).is_file():raise RuntimeError(f"找不到 {name}，请设置 assetmaker.local.json 或环境变量")
            (folder/"spec.json").write_text(json.dumps(spec,ensure_ascii=False,indent=2),encoding="utf-8")
            self.store.stage(job_id,current,"succeeded")

            current="blender";self.store.stage(job_id,current,"running")
            self.command(job_id,[paths["blender"],"--background","--factory-startup","--disable-autoexec",
                         "--python-exit-code","1","--python",ROOT/"workers"/"blender_generate.py",
                         "--",folder/"spec.json",folder/"generated"],300)
            self.store.stage(job_id,current,"succeeded")

            current="validate";self.store.stage(job_id,current,"running");self.check_cancel(job_id)
            generated=folder/"generated"
            manifest=json.loads((generated/"manifest.json").read_text(encoding="utf-8"))
            qa=validate_glb(generated/"model.glb",spec,manifest)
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
                self.command(job_id,[paths["godot"],"--headless","--path",project,"--script","res://build_asset.gd"],120)
            finally:
                report_path=project/"godot_report.json"
                if report_path.is_file():
                    self.store.update(job_id,godot_qa=json.loads(report_path.read_text(encoding="utf-8")))
            godot_qa=json.loads((project/"godot_report.json").read_text(encoding="utf-8"))
            self.store.update(job_id,godot_qa=godot_qa)
            if not godot_qa["passed"]:raise RuntimeError("Godot 验收未通过")
            self.store.stage(job_id,current,"succeeded")

            current="package";self.store.stage(job_id,current,"running");self.check_cancel(job_id)
            shutil.copy2(folder/"qa_report.json",project/"qa_report.json")
            with zipfile.ZipFile(folder/"godot_project.zip","w",zipfile.ZIP_DEFLATED) as archive:
                for file in sorted(project.rglob("*")):
                    if file.is_file() and ".godot" not in file.relative_to(project).parts:
                        archive.write(file,file.relative_to(project).as_posix())
            artifacts={
                "glb":f"/artifacts/{job_id}/generated/model.glb",
                "blend":f"/artifacts/{job_id}/generated/source.blend",
                "manifest":f"/artifacts/{job_id}/generated/manifest.json",
                "qa":f"/artifacts/{job_id}/qa_report.json",
                "godot_qa":f"/artifacts/{job_id}/godot/godot_report.json",
                "godot_zip":f"/artifacts/{job_id}/godot_project.zip",
            }
            hashes={name:hashlib.sha256((folder/uri.split(f"/{job_id}/",1)[1]).read_bytes()).hexdigest() for name,uri in artifacts.items()}
            (folder/"checksums.json").write_text(json.dumps(hashes,indent=2),encoding="utf-8")
            self.store.stage(job_id,current,"succeeded")
            self.store.update(job_id,status="succeeded",artifacts=artifacts,finished=now())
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
