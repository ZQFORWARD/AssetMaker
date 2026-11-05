"""Local reference estimates: palette and silhouette, never a claim of botanical reconstruction."""
import colorsys
from collections import Counter
import json
from pathlib import Path
import shutil
import subprocess
from PIL import Image
from .inputs import resolve_input
from .config import ROOT
from .providers import local_paths

def analyze_reference(data,input_id,kind):
    if kind not in ("tree","shrub","grass","flowers"):raise ValueError("植被类型无效")
    info,source=resolve_input(data,input_id)
    if info["kind"]!="image":raise ValueError("参考文件必须是图片")
    folder=data/"reference_analysis"/input_id/kind
    result_file=folder/"analysis.json"
    if result_file.is_file():return json.loads(result_file.read_text(encoding="utf-8"))
    folder.mkdir(parents=True,exist_ok=True)
    image=Image.open(source).convert("RGBA")
    method="existing_alpha"
    paths=local_paths()
    if image.getextrema()[3][0]==255 and paths["python"].is_file() and (ROOT/"data/models/rembg/u2netp.onnx").is_file():
        proc=subprocess.run([str(paths["python"]),str(ROOT/"workers/triposr_worker.py"),"--prepare",str(source),
                             "--output",str(folder),"--background","auto"],capture_output=True,timeout=90,
                             creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if proc.returncode==0 and (folder/"foreground.png").is_file():
            image=Image.open(folder/"foreground.png").convert("RGBA");method="local_u2netp"
    image.thumbnail((192,192))
    if image.getextrema()[3][0]==255:
        pixels=image.load();corners=[pixels[0,0],pixels[image.width-1,0],pixels[0,image.height-1],pixels[image.width-1,image.height-1]]
        bg=[sum(c[i] for c in corners)/4 for i in range(3)]
        for y in range(image.height):
            for x in range(image.width):
                p=pixels[x,y]
                if sum(abs(p[i]-bg[i]) for i in range(3))<65:pixels[x,y]=(p[0],p[1],p[2],0)
        method="corner_color_estimate"
    box=image.getchannel("A").getbbox()
    if box is None:raise ValueError("没有找到可分析的主体，请使用透明背景图片")
    cropped=image.crop(box)
    samples=[p for p in cropped.getdata() if p[3]>90]
    if len(samples)<10:raise ValueError("主体区域太少，请更换图片")
    def dominant(pool,fallback):
        if not pool:return fallback
        bins=Counter(tuple(c//24 for c in p[:3]) for p in pool)
        winner=bins.most_common(1)[0][0]
        group=[p for p in pool if tuple(c//24 for c in p[:3])==winner]
        return "#"+"".join(f"{int(sum(p[i] for p in group)/len(group)):02x}" for i in range(3))
    green=[];colorful=[];petals=[];brown=[]
    for p in samples:
        r,g,b=[v/255 for v in p[:3]];h,s,v=colorsys.rgb_to_hsv(r,g,b)
        if .17<h<.48 and s>.15 and v>.14:green.append(p)
        if s>.2 and v>.2:colorful.append(p)
        if (not .17<h<.48 and s>.18 and v>.4) or (s<.15 and v>.8):petals.append(p)
        if .03<h<.15 and .12<v<.65:brown.append(p)
    ratio=max(.2,min(1.8,cropped.width/cropped.height))
    def width_at(frac):
        y=min(cropped.height-1,int(cropped.height*frac))
        xs=[x for x in range(cropped.width) if cropped.getpixel((x,y))[3]>90]
        return max(xs)-min(xs)+1 if xs else 0
    shape="columnar" if ratio<.32 else "conical" if width_at(.17)<width_at(.5)*.55 else "round"
    filled=len(samples)/(cropped.width*cropped.height)
    suggestions={"leaf_color":dominant(green or colorful,"#638e42"),"bark_color":dominant(brown,"#715138"),
                 "flower_color":dominant(petals,"#da8bbc"),"crown_ratio":round(ratio,2),"shape":shape,
                 "foliage_density":round(max(.35,min(1.7,filled*1.8)),2)}
    image.save(folder/"preview.png")
    result={"input_id":input_id,"kind":kind,"method":method,"suggestions":suggestions,
            "preview_url":f"/api/vegetation/reference/{input_id}/{kind}/preview",
            "note":"本地配色与轮廓估算；高度和植物种类由用户确认。"}
    result_file.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    return result
