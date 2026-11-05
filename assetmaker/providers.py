import json
import os
from pathlib import Path
import subprocess
from .config import ROOT

def local_paths():
    config_file=ROOT/"assetmaker.local.json"
    cfg=json.loads(config_file.read_text(encoding="utf-8")) if config_file.exists() else {}
    return {
        "python":Path(os.environ.get("ASSETMAKER_MODEL_PYTHON") or cfg.get("model_python") or ROOT/"data/runtimes/triposr"/("Scripts/python.exe" if os.name=="nt" else "bin/python")),
        "model":Path(cfg.get("triposr_model") or ROOT/"data/models/triposr"),
        "source":Path(cfg.get("triposr_source") or ROOT/"data/providers/TripoSR"),
    }

def provider_info(probe=False):
    paths=local_paths()
    required=[paths["python"],paths["model"]/"model.ckpt",paths["model"]/"config.yaml",
              paths["model"]/"dino_config.json",paths["source"]/"tsr/system.py"]
    missing=[p.name for p in required if not p.is_file()]
    result={"id":"triposr","name":"TripoSR","local":True,"license":"MIT",
            "ready":False,"installed":not missing,"missing":missing,"runtime":str(paths["python"])}
    status_file=ROOT/"data/models/triposr/runtime_status.json"
    if not missing and status_file.is_file():
        result.update(json.loads(status_file.read_text(encoding="utf-8")))
    if probe and not missing:
        process=subprocess.run([str(paths["python"]),str(ROOT/"workers/triposr_worker.py"),"--doctor"],
                               cwd=ROOT,capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=30,
                               creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if process.returncode==0 and status_file.is_file():result.update(json.loads(status_file.read_text(encoding="utf-8")))
        else:result.update(ready=False,error=(process.stderr or process.stdout)[-1500:])
    if missing:result["ready"]=False
    return result
