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
    def visit(index,parent):
        nonlocal uv_ok,normals_ok
        n=document["nodes"][index];m=multiply(parent,matrix(n))
        if n.get("name","").startswith("SOCKET_"):sockets[n["name"][7:]]=[m[12],m[13],m[14]]
        if "mesh" in n:
            for primitive in document["meshes"][n["mesh"]]["primitives"]:
                if primitive.get("mode",4)!=4:raise ValueError("网格不是三角形")
                attrs=primitive["attributes"]
                local=accessor(attrs["POSITION"])
                points=[tuple(sum(m[k*4+r]*p[k] for k in range(3))+m[12+r] for r in range(3)) for p in local]
                positions.extend(points)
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
    return dict(positions=positions,triangles=triangles,sockets=sockets,uv_ok=uv_ok,normals_ok=normals_ok,materials=len(material_ids))

def validate_glb(path,spec,manifest):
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
