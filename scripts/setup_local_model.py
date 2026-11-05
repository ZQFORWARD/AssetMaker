"""Install the isolated local provider; no cloud inference or image uploads."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request
import zipfile

ROOT=Path(__file__).resolve().parents[1]
MODEL_REVISION="5b521936b01fbe1890f6f9baed0254ab6351c04a"
CODE_REVISION="107cefdc244c39106fa830359024f6a2f1c78871"
MODEL=ROOT/"data/models/triposr"
RUNTIME=ROOT/"data/runtimes/triposr"
SOURCE=ROOT/"data/providers/TripoSR"

def say(message):
    print(message,flush=True)

def download(url,target,expected_sha=None):
    target=Path(target);target.parent.mkdir(parents=True,exist_ok=True)
    if target.is_file() and (expected_sha is None or hashlib.sha256(target.read_bytes()).hexdigest()==expected_sha):
        say("Already available: "+target.name);return
    temp=target.with_suffix(target.suffix+".partial")
    say("Downloading "+target.name)
    request=urllib.request.Request(url,headers={"User-Agent":"AssetMaker/0.2"})
    with urllib.request.urlopen(request,timeout=60) as response,temp.open("wb") as output:
        total=int(response.headers.get("Content-Length",0));done=0;last=time.monotonic()
        while block:=response.read(4*1024*1024):
            output.write(block);done+=len(block)
            if time.monotonic()-last>5:
                say(f"{target.name}: {done//1048576} MiB"+(f" / {total//1048576} MiB" if total else ""));last=time.monotonic()
    if expected_sha and hashlib.sha256(temp.read_bytes()).hexdigest()!=expected_sha:
        raise RuntimeError("Checksum mismatch: "+target.name)
    temp.replace(target)

def download_models():
    with urllib.request.urlopen("https://huggingface.co/api/models/stabilityai/TripoSR/revision/"+MODEL_REVISION+"?blobs=true",timeout=30) as response:
        metadata=json.load(response)
    for filename in ("config.yaml","model.ckpt"):
        entry=next(s for s in metadata["siblings"] if s["rfilename"]==filename)
        sha=entry.get("lfs",{}).get("sha256")
        download(f"https://huggingface.co/stabilityai/TripoSR/resolve/{MODEL_REVISION}/{filename}",MODEL/filename,sha)
    with urllib.request.urlopen("https://huggingface.co/api/models/facebook/dino-vitb16",timeout=30) as response:
        dino_revision=json.load(response)["sha"]
    download(f"https://huggingface.co/facebook/dino-vitb16/resolve/{dino_revision}/config.json",MODEL/"dino_config.json")
    provenance={"provider":"triposr","model_repository":"stabilityai/TripoSR","model_revision":MODEL_REVISION,
                "code_revision":CODE_REVISION,"dino_revision":dino_revision,
                "model_sha256":hashlib.sha256((MODEL/"model.ckpt").read_bytes()).hexdigest(),"license":"MIT"}
    (MODEL/"provenance.json").write_text(json.dumps(provenance,indent=2),encoding="utf-8")
    say("Pinned model files are ready.")

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--download-only",action="store_true")
    args=parser.parse_args()
    if not args.download_only:
        uv=shutil.which("uv") or next((str(p) for p in [Path(sys.executable).with_name("uv.exe"),Path.home()/".local/bin/uv.exe"] if p.is_file()),"")
        if not Path(uv).is_file():raise RuntimeError("uv is required; install uv or configure the provider runtime manually.")
        python=RUNTIME/("Scripts/python.exe" if os.name=="nt" else "bin/python")
        if not python.is_file():
            subprocess.run([uv,"venv","--python","3.11",str(RUNTIME)],check=True)
        subprocess.run([uv,"pip","install","--python",str(python),"torch==2.6.0",
                        "--index-url","https://download.pytorch.org/whl/cu124","--cache-dir",str(ROOT/".pip-cache/uv")],check=True)
        subprocess.run([uv,"pip","install","--python",str(python),"-r",str(ROOT/"requirements-model.txt"),
                        "--cache-dir",str(ROOT/".pip-cache/uv")],check=True)
        if not (SOURCE/"tsr/system.py").is_file():
            archive=ROOT/"data/providers/triposr-source.zip"
            download(f"https://github.com/VAST-AI-Research/TripoSR/archive/{CODE_REVISION}.zip",archive)
            with zipfile.ZipFile(archive) as z:
                destination=ROOT/"data/providers"
                if any(not (destination/n.filename).resolve().is_relative_to(destination.resolve()) for n in z.infolist()):
                    raise RuntimeError("Invalid upstream archive paths")
                z.extractall(destination)
            (destination/("TripoSR-"+CODE_REVISION)).rename(SOURCE)
    download_models()
    if not args.download_only:
        subprocess.run([str(python),str(ROOT/"workers/triposr_worker.py"),"--prepare-background-model"],check=True)
        subprocess.run([str(python),str(ROOT/"workers/triposr_worker.py"),"--doctor"],check=True)

if __name__=="__main__":
    if hasattr(sys.stdout,"reconfigure"):sys.stdout.reconfigure(encoding="utf-8")
    main()
