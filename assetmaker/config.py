import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("ASSETMAKER_DATA", ROOT / "data")).resolve()

def tool_paths():
    config_path = ROOT / "assetmaker.local.json"
    local = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
    defaults = {
        "blender": [r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe",
                    r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe"],
        "godot": [r"F:\godot\Godot_v4.7.1-stable_win64.exe"],
    }
    result = {}
    for name, candidates in defaults.items():
        explicit = os.environ.get("ASSETMAKER_"+name.upper()) or local.get(name)
        result[name] = explicit or shutil.which(name) or next((p for p in candidates if Path(p).is_file()), "")
    return result

def tool_info():
    result = {}
    for name,path in tool_paths().items():
        entry = {"path":path, "available":bool(path and Path(path).is_file()), "version":""}
        if entry["available"]:
            try:
                proc = subprocess.run([path,"--version"],capture_output=True,text=True,encoding="utf-8",errors="replace",
                                      timeout=12,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
                entry["version"] = (proc.stdout or proc.stderr).splitlines()[0]
                entry["available"] = proc.returncode == 0
            except (OSError,subprocess.TimeoutExpired) as exc:
                entry["available"] = False; entry["error"] = str(exc)
        result[name] = entry
    return result
