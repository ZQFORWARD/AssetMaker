from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from datetime import datetime, timezone
import uuid

STAGES = [
    ("spec","规格检查"),("blender","Blender 生成"),("validate","GLB 自动验收"),
    ("import","Godot 导入"),("verify","Godot 物理与资源验收"),("package","交付打包")
]
PROP_STAGES = [
    ("spec","规格检查"),("source","输入预处理"),("generate","原始模型"),
    ("postprocess","Blender 后处理"),("validate","GLB 自动验收"),
    ("import","Godot 导入"),("verify","Godot 资源与物理验收"),("package","交付打包")
]
VEGETATION_STAGES = [
    ("spec","规格检查"),("source","参考图与生成参数"),("generate","本地植被生成"),
    ("blender","植被网格与 LOD"),("validate","植被数据验收"),("import","Godot 导入"),
    ("verify","Godot 资源与碰撞验收"),("wind","风动渲染验收"),("package","交付打包")
]

def now():
    return datetime.now(timezone.utc).isoformat()

class Store:
    def __init__(self, data:Path):
        self.data = data
        data.mkdir(parents=True,exist_ok=True)
        self.database = data / "assetmaker.sqlite3"
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, created TEXT NOT NULL, body TEXT NOT NULL)")

    @contextmanager
    def connect(self):
        db=sqlite3.connect(self.database,timeout=20)
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback();raise
        finally:db.close()

    def list(self,limit=80):
        with self.connect() as db:
            return [json.loads(row[0]) for row in db.execute("SELECT body FROM jobs ORDER BY created DESC LIMIT ?",(limit,))]

    def get(self,job_id):
        with self.connect() as db:
            row=db.execute("SELECT body FROM jobs WHERE id=?",(job_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def create(self,spec,fingerprint,style_source_id=None):
        stages=list(VEGETATION_STAGES if spec.get("category")=="vegetation" else PROP_STAGES if spec.get("category")=="prop" else STAGES)
        validate=next(i for i,(key,_) in enumerate(stages) if key=="validate")
        if style_source_id:
            stages=stages[:1]+[("reuse","复用成品几何")]+stages[validate:]
            validate=2
        if spec.get("style"):
            stages.insert(validate,("style","本地材质风格转换"))
        job=dict(id=uuid.uuid4().hex,created=now(),updated=now(),status="queued",spec=spec,
                 fingerprint=fingerprint,stages=[dict(id=k,label=v,status="pending") for k,v in stages],
                 error=None,artifacts={},qa=None,godot_qa=None,cancel_requested=False)
        if style_source_id:
            job["style_source_id"]=style_source_id
        with self.connect() as db:
            db.execute("INSERT INTO jobs VALUES (?,?,?)",(job["id"],job["created"],json.dumps(job,ensure_ascii=False)))
        return job

    def update(self,job_id,**fields):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT body FROM jobs WHERE id=?",(job_id,)).fetchone()
            if row is None:raise KeyError(job_id)
            job=json.loads(row[0]);job.update(fields);job["updated"]=now()
            db.execute("UPDATE jobs SET body=? WHERE id=?",(json.dumps(job,ensure_ascii=False),job_id))
        return job

    def stage(self,job_id,key,status,**fields):
        job=self.get(job_id)
        stages=job["stages"]
        for stage in stages:
            if stage["id"]==key:
                stage.update(status=status,**fields)
                if status=="running":stage["started"]=now()
                elif status in ("succeeded","failed","cancelled"):stage["finished"]=now()
        return self.update(job_id,stages=stages)
