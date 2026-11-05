import hashlib
import io
import json
from pathlib import Path
import struct
import uuid
from PIL import Image, ImageOps

MAX_UPLOAD=100*1024*1024
Image.MAX_IMAGE_PIXELS=32_000_000

def glb_document(raw):
    if len(raw)<20 or raw[:4]!=b"glTF":raise ValueError("请上传有效的 GLB 文件")
    _,version,length=struct.unpack_from("<4sII",raw)
    n,kind=struct.unpack_from("<II",raw,12)
    if version!=2 or length!=len(raw) or kind!=0x4E4F534A or n>8*1024*1024:
        raise ValueError("GLB 文件头或 JSON 大小不合法")
    document=json.loads(raw[20:20+n])
    if not isinstance(document,dict):raise ValueError("GLB 描述必须为对象")
    if document.get("skins") or document.get("animations"):
        raise ValueError("当前通用物件流程支持静态 GLB，请先导出静态模型")
    for entry in document.get("buffers",[])+document.get("images",[]):
        uri=entry.get("uri")
        if uri and not uri.startswith("data:"):raise ValueError("请使用内嵌贴图和缓冲数据的 GLB")
    if sum(a.get("count",0) for a in document.get("accessors",[]) if a.get("type")=="VEC3")>6_000_000:
        raise ValueError("模型过大，请先降低输入模型面数")
    return document

def save_input(data:Path,raw:bytes,filename:str):
    if len(raw)>MAX_UPLOAD:raise ValueError("上传文件不能超过 100 MB")
    extension=Path(filename.replace("\\","/")).suffix.lower()
    input_id=uuid.uuid4().hex
    folder=data/"inputs"/input_id
    info={"id":input_id,"name":filename.replace("\\","/").split("/")[-1][:120],
          "original_sha256":hashlib.sha256(raw).hexdigest()}
    if extension==".glb":
        document=glb_document(raw)
        if not document.get("meshes"):raise ValueError("GLB 不包含网格")
        info.update(kind="mesh",file="model.glb")
        content=raw
    elif extension in (".png",".jpg",".jpeg",".webp"):
        if len(raw)>32*1024*1024:raise ValueError("图片不能超过 32 MB")
        try:
            source=Image.open(io.BytesIO(raw))
        except Image.DecompressionBombError as exc:
            raise ValueError("图片像素数量过大") from exc
        with source:
            if source.width*source.height>Image.MAX_IMAGE_PIXELS:raise ValueError("图片像素数量过大")
            image=ImageOps.exif_transpose(source).convert("RGBA")
            image.thumbnail((2048,2048),Image.Resampling.LANCZOS)
            if min(image.size)<64:raise ValueError("图片宽高至少为 64 像素")
            buffer=io.BytesIO();image.save(buffer,format="PNG")
            content=buffer.getvalue();info.update(kind="image",file="image.png",width=image.width,height=image.height)
    else:raise ValueError("支持 PNG、JPEG、WebP 图片和静态 GLB 模型")
    info["sha256"]=hashlib.sha256(content).hexdigest()
    folder.mkdir(parents=True)
    (folder/info["file"]).write_bytes(content)
    info["url"]=f"/api/inputs/{input_id}/file"
    (folder/"meta.json").write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding="utf-8")
    return info

def resolve_input(data:Path,input_id:str):
    if len(input_id)!=32 or any(c not in "0123456789abcdef" for c in input_id):raise ValueError("输入文件标识无效")
    folder=data/"inputs"/input_id
    if not (folder/"meta.json").is_file():raise ValueError("输入文件不存在，请重新上传")
    info=json.loads((folder/"meta.json").read_text(encoding="utf-8"))
    path=folder/("image.png" if info["kind"]=="image" else "model.glb")
    if not path.is_file():raise ValueError("输入文件缺失")
    return info,path
