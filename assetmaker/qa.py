"""Independent checks against the actual GLB bytes, not generator success messages."""
import json
import math
from pathlib import Path
import struct

def sub(a,b): return tuple(x-y for x,y in zip(a,b))
def dot(a,b): return sum(x*y for x,y in zip(a,b))
def cross(a,b): return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])

def ray_hit(origin,direction,triangle,max_distance):
    e1,e2 = sub(triangle[1],triangle[0]),sub(triangle[2],triangle[0])
    p = cross(direction,e2)
    det = dot(e1,p)
    if abs(det)<1e-10:return False
    s = sub(origin,triangle[0])
    u = dot(s,p)/det
    if u<0 or u>1:return False
    q = cross(s,e1)
    v = dot(direction,q)/det
    if v<0 or u+v>1:return False
    distance = dot(e2,q)/det
    return 1e-7<distance<max_distance

def read_glb(path):
    raw = Path(path).read_bytes()
    if len(raw)<20 or raw[:4]!=b"glTF":raise ValueError("无效 GLB 文件头")
    _,version,length=struct.unpack_from("<4sII",raw)
    if version!=2 or length!=len(raw):raise ValueError("GLB 长度或版本无效")
    offset=12; document=None; binary=b""
    while offset<len(raw):
        n,kind=struct.unpack_from("<II",raw,offset);offset+=8
        chunk=raw[offset:offset+n];offset+=n
        if kind==0x4E4F534A:document=json.loads(chunk.decode("utf-8"))
        elif kind==0x004E4942:binary=chunk
    if document is None:raise ValueError("GLB 缺少 JSON")
    def accessor(index):
        a=document["accessors"][index]
        if a.get("sparse"):raise ValueError("不支持稀疏访问器")
        v=document["bufferViews"][a["bufferView"]]
        if v.get("buffer",0)!=0:raise ValueError("不支持外部缓冲")
        fmt,size={5120:("b",1),5121:("B",1),5122:("h",2),5123:("H",2),5125:("I",4),5126:("f",4)}[a["componentType"]]
        components={"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4,"MAT4":16}[a["type"]]
        stride=v.get("byteStride",size*components)
        start=v.get("byteOffset",0)+a.get("byteOffset",0)
        return [struct.unpack_from("<"+fmt*components,binary,start+i*stride) for i in range(a["count"])]
    # Column-major glTF TRS, including rotations, scale, and parent transforms.
    def multiply(a,b):
        return [sum(a[k*4+r]*b[c*4+k] for k in range(4)) for c in range(4) for r in range(4)]
    identity=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]
    def matrix(n):
        if "matrix" in n:return n["matrix"]
        x,y,z,w=n.get("rotation",[0,0,0,1]);sx,sy,sz=n.get("scale",[1,1,1])
        tx,ty,tz=n.get("translation",[0,0,0])
        return [(1-2*y*y-2*z*z)*sx,(2*x*y+2*z*w)*sx,(2*x*z-2*y*w)*sx,0,
                (2*x*y-2*z*w)*sy,(1-2*x*x-2*z*z)*sy,(2*y*z+2*x*w)*sy,0,
                (2*x*z+2*y*w)*sz,(2*y*z-2*x*w)*sz,(1-2*x*x-2*y*y)*sz,0,tx,ty,tz,1]
    positions=[];triangles=[];sockets={};uv_ok=True;normals_ok=True;material_ids=set()
    wind_samples=[];wind_complete=True
    def visit(index,parent):
        nonlocal uv_ok,normals_ok,wind_complete
        n=document["nodes"][index];m=multiply(parent,matrix(n))
        if n.get("name","").startswith("SOCKET_"):sockets[n["name"][7:]]=[m[12],m[13],m[14]]
        if "mesh" in n:
            for primitive in document["meshes"][n["mesh"]]["primitives"]:
                if primitive.get("mode",4)!=4:raise ValueError("网格不是三角形")
                attrs=primitive["attributes"]
                local=accessor(attrs["POSITION"])
                points=[tuple(sum(m[k*4+r]*p[k] for k in range(3))+m[12+r] for r in range(3)) for p in local]
                positions.extend(points)
                if "TEXCOORD_1" in attrs:
                    values=accessor(attrs["TEXCOORD_1"])
                    wind_samples.extend((point,value) for point,value in zip(points,values))
                else:wind_complete=False
                indices=[v[0] for v in accessor(primitive["indices"])] if "indices" in primitive else list(range(len(points)))
                if len(indices)%3:raise ValueError("索引数量不是三的倍数")
                triangles.extend(tuple(points[indices[i+j]] for j in range(3)) for i in range(0,len(indices),3))
                uv_ok &= "TEXCOORD_0" in attrs
                if "TEXCOORD_0" in attrs:uv_ok &= all(math.isfinite(v) for p in accessor(attrs["TEXCOORD_0"]) for v in p)
                normals_ok &= "NORMAL" in attrs
                if "NORMAL" in attrs:normals_ok &= all(all(math.isfinite(v) for v in nrm) and .9<sum(v*v for v in nrm)<1.1 for nrm in accessor(attrs["NORMAL"]))
                if "material" in primitive:material_ids.add(primitive["material"])
        for child in n.get("children",[]):visit(child,m)
    for index in document["scenes"][document.get("scene",0)]["nodes"]:visit(index,identity)
    if not positions:raise ValueError("GLB 中没有网格")
    return dict(positions=positions,triangles=triangles,sockets=sockets,uv_ok=uv_ok,normals_ok=normals_ok,materials=len(material_ids),
                embedded_textures=all(not i.get("uri") or i["uri"].startswith("data:") for i in document.get("images",[])),
                texture_count=len(document.get("images",[])),wind_samples=wind_samples,wind_complete=wind_complete,
                alpha_materials=[m for m in document.get("materials",[]) if m.get("alphaMode")=="MASK"])

def validate_glb(path,spec,manifest):
    if spec.get("category")=="vegetation":
        return validate_vegetation(path,spec,manifest)
    if spec.get("category")=="prop":
        return validate_prop(path,spec,manifest)
    mesh=read_glb(path);p=mesh["positions"];triangles=mesh["triangles"]
    checks=[]
    def check(key,label,passed,detail):
        checks.append(dict(id=key,label=label,passed=bool(passed),detail=detail))
    finite=all(math.isfinite(x) for point in p for x in point)
    check("finite","有限坐标",finite,f"{len(p)} 个实际顶点")
    mins=[min(v[i] for v in p) for i in range(3)];maxs=[max(v[i] for v in p) for i in range(3)]
    size=[maxs[i]-mins[i] for i in range(3)]
    w,h,t=spec["width"],spec["height"],spec["thickness"]
    expected=[1.4,h,w] if spec["kind"]=="stairs" else [w,t,w] if spec["kind"]=="floor" else [w,h,w] if spec["kind"]=="corner" else [w,h,t]
    axes=[0,1,2] if spec["kind"] in ("floor","corner","stairs") else [0,1]
    dimension_ok=all(abs(size[i]-expected[i])<.001 for i in axes)
    base_expected=-t if spec["kind"]=="floor" else 0
    dimension_ok &= abs(mins[1]-base_expected)<.001
    check("dimensions","米制尺寸与原点",dimension_ok,"实际尺寸 "+ " × ".join(f"{v:.3f}" for v in size)+" m")
    check("triangles","三角形预算",len(triangles)<=spec["triangle_budget"],f'{len(triangles)} / {spec["triangle_budget"]}')
    degenerate=sum(dot(cross(sub(b,a),sub(c,a)),cross(sub(b,a),sub(c,a)))<1e-16 for a,b,c in triangles)
    check("degenerate","退化三角形",degenerate==0,f"{degenerate} 个")
    check("uv","UV 完整性",mesh["uv_ok"],"读取每个 GLB 网格的 UV")
    check("normals","法线完整性",mesh["normals_ok"],"法线为有限单位向量")
    expected_sockets=manifest["sockets"]
    socket_ok=len(mesh["sockets"])==len(expected_sockets) and all(
        s["name"] in mesh["sockets"] and max(abs(a-b) for a,b in zip(mesh["sockets"][s["name"]],s["position"]))<.001 for s in expected_sockets)
    # Also require the standard endpoints independently of the manifest.
    if spec["kind"] in ("wall","window","door"):
        socket_ok &= all(name in mesh["sockets"] and max(abs(a-b) for a,b in zip(mesh["sockets"][name],target))<.001 for name,target in [("A",[-w/2,0,0]),("B",[w/2,0,0])])
    check("sockets","连接点位置",socket_ok,f'{len(mesh["sockets"])} 个实际 GLB 连接点')
    if spec["kind"] in ("window","door"):
        y=1.0 if spec["kind"]=="door" else 1.4
        blocked=any(ray_hit((x,y,1),(0,0,-1),tri,2) for x in [-spec["opening"]*.3,0,spec["opening"]*.3] for tri in triangles)
        check("opening","实际网格开口",not blocked,"三条射线穿过开口，不得命中视觉网格")
    colliders=manifest["colliders"]
    collision_ok=bool(colliders) and all(all(math.isfinite(v) and v>0 for v in c["size"]) for c in colliders)
    if spec["kind"]=="door":
        collision_ok &= not any(all(abs(v-center)<=length/2 for v,center,length in zip((0,1,0),c["center"],c["size"])) for c in colliders)
    check("collisions","碰撞体结构",collision_ok,f"{len(colliders)} 个盒形碰撞体")
    return dict(passed=all(c["passed"] for c in checks),checks=checks,
                stats=dict(vertices=len(p),triangles=len(triangles),materials=mesh["materials"],bounds=dict(min=mins,max=maxs,size=size)))

def validate_prop(path,spec,manifest):
    mesh=read_glb(path);points=mesh["positions"];triangles=mesh["triangles"];checks=[]
    def check(key,label,passed,detail):checks.append(dict(id=key,label=label,passed=bool(passed),detail=detail))
    mins=[min(p[i] for p in points) for i in range(3)];maxs=[max(p[i] for p in points) for i in range(3)]
    size=[maxs[i]-mins[i] for i in range(3)]
    tolerance=max(.001,spec["target_height"]*.002)
    check("finite","有效网格",bool(triangles) and all(math.isfinite(v) for p in points for v in p),f"{len(points)} 顶点 / {len(triangles)} 三角形")
    check("dimensions","目标高度与地面原点",abs(size[1]-spec["target_height"])<tolerance and abs(mins[1])<tolerance,
          "实际尺寸 "+" × ".join(f"{s:.3f}" for s in size)+" m")
    check("triangles","三角形预算",len(triangles)<=spec["triangle_budget"],f'{len(triangles)} / {spec["triangle_budget"]}')
    bad=sum(dot(cross(sub(b,a),sub(c,a)),cross(sub(b,a),sub(c,a)))<1e-18 for a,b,c in triangles)
    check("degenerate","退化三角形",bad==0,f"{bad} 个")
    check("uv","UV 完整性",mesh["uv_ok"],"检查实际 GLB 的所有网格")
    check("normals","法线完整性",mesh["normals_ok"],"有限单位向量")
    check("materials","材质与内嵌贴图",mesh["materials"]>0 and mesh["embedded_textures"],f'{mesh["materials"]} 材质 / {mesh["texture_count"]} 贴图')
    collision_ok=bool(manifest["colliders"]) if spec["collision"]!="none" else not manifest["colliders"]
    for collider in manifest["colliders"]:
        if collider.get("type")=="convex":collision_ok &= len(collider.get("vertices",[]))>=4 and all(math.isfinite(v) for p in collider["vertices"] for v in p)
        else:collision_ok &= all(math.isfinite(v) and v>0 for v in collider["size"])
    check("collisions","碰撞策略",collision_ok,f'{spec["collision"]} / {len(manifest["colliders"])} 个碰撞体')
    previous=len(triangles);lod_stats=[]
    for lod in manifest.get("lods",[]):
        model=read_glb(Path(path).parent/lod["file"])
        count=len(model["triangles"]);lod_stats.append({"level":lod["level"],"triangles":count})
        check("lod"+str(lod["level"]),"LOD "+str(lod["level"]),count>0 and count<=previous and model["uv_ok"] and model["normals_ok"],f"{count} 三角形，UV/法线完整")
        previous=count
    return dict(passed=all(c["passed"] for c in checks),checks=checks,
        stats=dict(vertices=len(points),triangles=len(triangles),materials=mesh["materials"],textures=mesh["texture_count"],
                   bounds=dict(min=mins,max=maxs,size=size),lods=lod_stats))

def validate_vegetation(path,spec,manifest):
    checks=[];primary=None;variant_stats=[]
    def check(key,label,passed,detail):checks.append(dict(id=key,label=label,passed=bool(passed),detail=detail))
    signatures=[]
    for variant in manifest["variants"]:
        folder=Path(path).parent/variant["base_path"]
        previous=10**9;levels=[]
        for lod in variant["lods"]:
            mesh=read_glb(folder/lod["file"])
            if primary is None:primary=mesh
            points=mesh["positions"];triangles=mesh["triangles"]
            finite=all(math.isfinite(x) for p in points for x in p)
            valid_wind=mesh["wind_complete"] and len(mesh["wind_samples"])==len(points) and all(
                all(math.isfinite(x) and -.001<=x<=1.001 for x in value) for _,value in mesh["wind_samples"])
            root=[value[0] for p,value in mesh["wind_samples"] if p[1]<=spec["height"]*.026]
            anchored=bool(root) and max(root)<.002
            moving=any(value[0]>.5 for _,value in mesh["wind_samples"])
            top=max(p[1] for p in points)
            silhouette=.72*spec["height"]<=top<=1.10*spec["height"]
            count=len(triangles)
            masks=bool(mesh["alpha_materials"]) and all(m.get("doubleSided") for m in mesh["alpha_materials"])
            passed=finite and count>0 and count<=previous and mesh["uv_ok"] and mesh["normals_ok"] and valid_wind and anchored and moving and masks and silhouette
            if lod["level"]==0:passed &= count<=spec["triangle_budget"]
            check(f"v{variant['index']}_lod{lod['level']}",f"变体 {variant['index']+1} / LOD{lod['level']}",passed,
                  f"{count} 三角形 · 根部固定 · UV2 风动 · 双面裁切")
            previous=count;levels.append({"level":lod["level"],"triangles":count})
        signatures.append(variant["signature"])
        variant_stats.append({"index":variant["index"],"seed":variant["seed"],"lods":levels})
    check("variants","随机变体独立性",len(set(signatures))==len(signatures),f"{len(signatures)} 个不同几何签名")
    points=primary["positions"];mins=[min(p[i] for p in points) for i in range(3)];maxs=[max(p[i] for p in points) for i in range(3)]
    size=[maxs[i]-mins[i] for i in range(3)]
    check("height","植株高度与落地",abs(size[1]-spec["height"])<=spec["height"]*.09 and abs(mins[1])<.01,
          "实际尺寸 "+" × ".join(f"{v:.3f}" for v in size)+" m")
    expected=spec["kind"]=="tree" and spec["collision"]=="trunk"
    check("collision","树干碰撞策略",bool(manifest["colliders"])==expected,"树干胶囊碰撞" if expected else "不生成碰撞")
    return {"passed":all(c["passed"] for c in checks),"checks":checks,"stats":{
        "vertices":len(points),"triangles":len(primary["triangles"]),"materials":primary["materials"],
        "bounds":{"min":mins,"max":maxs,"size":size},"variants":variant_stats,"lods":variant_stats[0]["lods"]}}
