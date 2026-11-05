"""Local-only TripoSR adapter. Geometry inference uses CUDA; isosurface uses scikit-image."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import types

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from assetmaker.providers import local_paths
PATHS=local_paths()
os.environ["U2NET_HOME"]=str(ROOT/"data/models/rembg")
os.environ["HF_HUB_OFFLINE"]="1"
os.environ["TRANSFORMERS_OFFLINE"]="1"
os.environ["HF_HUB_DISABLE_TELEMETRY"]="1"
os.environ["DO_NOT_TRACK"]="1"
os.environ["HF_HOME"]=str(ROOT/"data/cache/huggingface")

def say(message):
    print(message,flush=True)

def doctor():
    import torch
    ready=torch.cuda.is_available() and all(p.is_file() for p in [
        PATHS["model"]/"model.ckpt",PATHS["model"]/"config.yaml",PATHS["model"]/"dino_config.json",
        PATHS["source"]/"tsr/system.py",ROOT/"data/models/rembg/u2netp.onnx"])
    status={"ready":ready,"device":torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU",
            "torch":torch.__version__,"cuda":torch.version.cuda,"background_ready":(ROOT/"data/models/rembg/u2netp.onnx").is_file()}
    file=ROOT/"data/models/triposr/runtime_status.json";file.parent.mkdir(parents=True,exist_ok=True)
    file.write_text(json.dumps(status,indent=2),encoding="utf-8")
    say(json.dumps(status))
    return 0 if ready else 1

def prepare(source,destination,mode):
    import numpy as np
    from PIL import Image
    image=Image.open(source).convert("RGBA")
    if mode=="auto" and image.getextrema()[3][0]==255:
        if not (ROOT/"data/models/rembg/u2netp.onnx").is_file():raise RuntimeError("去背模型未安装，请运行 setup-local-model.cmd")
        import rembg
        image=rembg.remove(image,session=rembg.new_session("u2netp",providers=["CPUExecutionProvider"]))
    alpha=np.array(image.getchannel("A"))
    if mode=="alpha" and alpha.min()==255:raise ValueError("图片没有透明通道，请选择自动去背或保留背景")
    if mode!="keep":
        bounds=image.getchannel("A").point(lambda v:255 if v>30 else 0).getbbox()
        if bounds is None:raise ValueError("没有检测到主体，请更换图片或保留背景")
        image=image.crop(bounds)
    edge=max(image.size)
    side=max(64,int(edge/.85))
    canvas=Image.new("RGBA",(side,side),(0,0,0,0))
    canvas.alpha_composite(image,((side-image.width)//2,(side-image.height)//2))
    canvas.thumbnail((1024,1024),Image.Resampling.LANCZOS)
    destination.mkdir(parents=True,exist_ok=True)
    canvas.save(destination/"foreground.png")
    background=Image.new("RGBA",canvas.size,(128,128,128,255))
    background.alpha_composite(canvas)
    background.convert("RGB").save(destination/"input.png")
    say("Prepared image: "+str(canvas.size))

def generate(image_path,output,resolution):
    import numpy as np
    import torch
    from PIL import Image
    from skimage.measure import marching_cubes
    if not torch.cuda.is_available():raise RuntimeError("本地模型需要可用的 CUDA GPU")
    # Keep upstream source untouched. Supply an equivalent CPU marching-cubes
    # implementation instead of compiling the optional torchmcubes extension.
    compat=types.ModuleType("torchmcubes")
    def mc(field,threshold):
        vertices,faces,_,_=marching_cubes(field.detach().cpu().numpy(),level=threshold)
        return torch.from_numpy(vertices[:,[2,1,0]].copy()),torch.from_numpy(faces.astype(np.int64).copy())
    compat.marching_cubes=mc
    sys.modules["torchmcubes"]=compat
    sys.path.insert(0,str(PATHS["source"]))
    import tsr.models.tokenizers.image as image_tokenizer
    def dino_config(repo_id,filename,**kwargs):
        if repo_id!="facebook/dino-vitb16" or filename!="config.json":raise RuntimeError("Unexpected model dependency")
        return str(PATHS["model"]/"dino_config.json")
    image_tokenizer.hf_hub_download=dino_config
    from tsr.system import TSR
    started=time.monotonic()
    torch.manual_seed(2026);torch.cuda.reset_peak_memory_stats()
    torch.set_num_threads(8)
    say("Loading pinned local TripoSR weights…")
    model=TSR.from_pretrained(str(PATHS["model"]),config_name="config.yaml",weight_name="model.ckpt")
    model.renderer.set_chunk_size(8192)
    model.eval().to("cuda")
    say("CUDA inference: "+torch.cuda.get_device_name(0))
    with torch.inference_mode():
        codes=model([Image.open(image_path).convert("RGB")],device="cuda")
        say("Extracting actual model geometry…")
        mesh=model.extract_mesh(codes,has_vertex_color=True,resolution=resolution)[0]
    if not len(mesh.faces):raise RuntimeError("模型没有生成有效网格")
    # TripoSR uses Z up; convert once to the glTF Y-up contract.
    transform=np.array([[1,0,0,0],[0,0,1,0],[0,-1,0,0],[0,0,0,1]],dtype=np.float64)
    mesh.apply_transform(transform)
    mesh.fix_normals()
    output.parent.mkdir(parents=True,exist_ok=True)
    mesh.export(str(output),file_type="glb",include_normals=True)
    provenance=json.loads((PATHS["model"]/"provenance.json").read_text(encoding="utf-8"))
    provenance.update(device=torch.cuda.get_device_name(0),resolution=resolution,triangles=len(mesh.faces),
                      elapsed_seconds=round(time.monotonic()-started,3),peak_vram_mb=round(torch.cuda.max_memory_allocated()/1048576),
                      input_sha256=hashlib.sha256(image_path.read_bytes()).hexdigest(),
                      extraction="scikit-image marching cubes (CPU); neural inference and field evaluation on CUDA")
    output.with_suffix(".provenance.json").write_text(json.dumps(provenance,ensure_ascii=False,indent=2),encoding="utf-8")
    say("Generated real GLB: "+str(len(mesh.faces))+" triangles")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--doctor",action="store_true")
    parser.add_argument("--prepare-background-model",action="store_true")
    parser.add_argument("--prepare",type=Path)
    parser.add_argument("--generate",type=Path)
    parser.add_argument("--output",type=Path)
    parser.add_argument("--background",choices=["auto","alpha","keep"],default="auto")
    parser.add_argument("--resolution",type=int,choices=[128,192,256],default=192)
    args=parser.parse_args()
    if args.doctor:return doctor()
    if args.prepare_background_model:
        os.environ.pop("HF_HUB_OFFLINE",None)
        import rembg
        rembg.new_session("u2netp",providers=["CPUExecutionProvider"])
        return 0
    if args.prepare:prepare(args.prepare,args.output,args.background)
    elif args.generate:generate(args.generate,args.output,args.resolution)
    return 0

if __name__=="__main__":
    if hasattr(sys.stdout,"reconfigure"):sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
