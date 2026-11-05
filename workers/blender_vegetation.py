import hashlib
import json
import math
from pathlib import Path
import struct
import sys
import bpy
import numpy as np

def mask_texture(name,color,out,kind):
    rgb=np.array([int(color[i:i+2],16)/255 for i in (1,3,5)])
    size=256
    y,x=np.mgrid[0:size,0:size].astype(np.float32)/(size-1)
    if kind=="bark":
        alpha=np.ones((size,size))
        shade=.82+.1*np.sin(x*95+np.sin(y*23))+.06*np.sin(x*181)
    else:
        wave=np.clip(np.sin(np.pi*y),0,1)
        width=(.40*wave**.65+.018) if kind=="leaf" else .48*(1-y)**.5+.008 if kind=="grass" else .46*wave**.45+.015
        edge=width-np.abs(x-.5)
        alpha=np.clip(edge*size/2,0,1)
        vein=np.exp(-((x-.5)/.017)**2)
        shade=.80+.16*y-.13*vein+.04*np.sin((x-.5)*45+y*35)
    pixels=np.empty((size,size,4),dtype=np.float32)
    pixels[:,:,:3]=np.clip(rgb[None,None,:]*shade[:,:,None],0,1)
    pixels[:,:,3]=alpha
    image=bpy.data.images.new(name,width=size,height=size,alpha=True)
    image.pixels.foreach_set(pixels.ravel())
    image.filepath_raw=str(out/(name+".png"));image.file_format="PNG";image.save();image.pack()
    return image

def material(name,image,transparent):
    mat=bpy.data.materials.new(name);mat.use_nodes=True
    mat.use_backface_culling=not transparent
    bsdf=mat.node_tree.nodes.get("Principled BSDF");bsdf.inputs["Roughness"].default_value=.85
    tex=mat.node_tree.nodes.new("ShaderNodeTexImage");tex.image=image
    mat.node_tree.links.new(tex.outputs["Color"],bsdf.inputs["Base Color"])
    if transparent:mat.node_tree.links.new(tex.outputs["Alpha"],bsdf.inputs["Alpha"])
    return mat

def geometry(data,stride=1,leaf_scale=1):
    vertices=np.array(data["positions"],dtype=float).reshape(-1,3)
    uv=np.array(data["uvs"],dtype=float).reshape(-1,2)
    faces=np.array(data["indices"],dtype=int).reshape(-1,3)
    vertex_ids=np.arange(len(vertices))
    card=data["card_size"]
    if card:
        cards=len(vertices)//card
        chosen=np.arange(0,cards,stride,dtype=int)
        ids=np.concatenate([np.arange(i*card,(i+1)*card) for i in chosen])
        mapping=np.full(len(vertices),-1,dtype=int);mapping[ids]=np.arange(len(ids))
        good=np.all(mapping[faces]>=0,axis=1)
        faces=mapping[faces[good]]
        vertices=vertices[ids].copy();uv=uv[ids].copy();vertex_ids=vertex_ids[ids]
        for i in range(0,len(vertices),card):
            block=vertices[i:i+card]
            # Scale around the leaf/blade base to retain attachment and canopy coverage.
            local_uv=uv[i:i+card,1]
            anchor=block[local_uv<=local_uv.min()+1e-6].mean(axis=0)
            delta=block-anchor
            delta[:,[0,2]]*=leaf_scale
            vertices[i:i+card]=anchor+delta
    return vertices,faces,uv,vertex_ids

def mesh_object(data,vertices,faces,uv,vertex_ids,mat,height,seed):
    coords=[(float(x),float(-z),float(y)) for x,y,z in vertices]
    mesh=bpy.data.meshes.new(data["name"]);mesh.from_pydata(coords,[],faces.tolist());mesh.update()
    obj=bpy.data.objects.new(data["name"],mesh);bpy.context.collection.objects.link(obj)
    mesh.materials.append(mat)
    tex=mesh.uv_layers.new(name="UVMap");wind=mesh.uv_layers.new(name="WindWeights")
    card=data["card_size"]
    for poly in mesh.polygons:
        poly.use_smooth=not bool(card)
        for index in poly.loop_indices:
            vertex=mesh.loops[index].vertex_index
            tex.data[index].uv=uv[vertex]
            y=vertices[vertex,1]
            weight=max(0,min(1,(y-height*.03)/(height*.97)))**2
            phase=(math.sin((int(vertex_ids[vertex])//max(card,1))*12.9898+seed*.071)*43758.5453)%1 if card else (seed%10007)/10007
            wind.data[index].uv=(weight,phase)
    mesh.uv_layers.active=tex
    return obj

def triangles(objects):
    return sum(sum(len(p.vertices)-2 for p in o.data.polygons) for o in objects)

def reduce_wood(objects,budget):
    for _ in range(4):
        count=triangles(objects)
        if count<=budget:return
        for obj in objects:
            bpy.context.view_layer.objects.active=obj
            mod=obj.modifiers.new("Wood_LOD","DECIMATE");mod.ratio=max(.01,budget/count*.95);mod.use_collapse_triangulate=True
            bpy.ops.object.modifier_apply(modifier=mod.name)

def mark_alpha(path):
    raw=path.read_bytes();length,kind=struct.unpack_from("<II",raw,12)
    document=json.loads(raw[20:20+length])
    for mat in document.get("materials",[]):
        if "foliage" in mat.get("name","").lower() or "petal" in mat.get("name","").lower():
            mat["alphaMode"]="MASK";mat["alphaCutoff"]=.45;mat["doubleSided"]=True
    text=json.dumps(document,separators=(",",":")).encode();text+=b" "*(-len(text)%4)
    rest=raw[20+length:]
    path.write_bytes(struct.pack("<4sII",b"glTF",2,20+len(text)+len(rest))+struct.pack("<II",len(text),kind)+text+rest)

def export(objects,path):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:obj.hide_set(False);obj.select_set(True)
    bpy.context.view_layer.objects.active=objects[0]
    bpy.ops.export_scene.gltf(filepath=str(path),export_format="GLB",use_selection=True,export_yup=True,
        export_texcoords=True,export_normals=True,export_materials="EXPORT",export_extras=True,
        export_cameras=False,export_lights=False,export_animations=False)
    mark_alpha(path)

def main(recipe_path,out):
    recipe=json.loads(recipe_path.read_text(encoding="utf-8"));spec=recipe["spec"]
    out.mkdir(parents=True,exist_ok=True);(out/"textures").mkdir(exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tex=out/"textures"
    mats={"bark":material("Bark",mask_texture("bark",spec["bark_color"],tex,"bark"),False),
          "stem":material("Stem",mask_texture("stem",spec["leaf_color"],tex,"bark"),False),
          "foliage":material("Foliage",mask_texture("leaf",spec["leaf_color"],tex,"grass" if spec["kind"]=="grass" else "leaf"),True),
          "petal":material("Petal",mask_texture("petal",spec["flower_color"],tex,"petal"),True)}
    variants=[];all_objects=[]
    for variant in recipe["variants"]:
        prefix=f"variants/v{variant['index']:02d}"
        folder=out/prefix;folder.mkdir(parents=True,exist_ok=True)
        lods=[];base_objects=[]
        wood_data=[m for m in variant["meshes"] if not m["card_size"]]
        leaf_data=[m for m in variant["meshes"] if m["card_size"]]
        for level in range(spec["lod_count"]):
            ratio=[1,.48,.23][level];budget=max(200,int(spec["triangle_budget"]*ratio))
            objects=[];wood=[]
            for data in wood_data:
                v,f,u,ids=geometry(data)
                obj=mesh_object(data,v,f,u,ids,mats[data["name"]],spec["height"],variant["seed"]);wood.append(obj)
            if wood:reduce_wood(wood,max(120,int(budget*.45)))
            available=max(2,budget-triangles(wood));leaf_triangles=sum(len(m["indices"])//3 for m in leaf_data)
            stride=max(1,math.ceil(leaf_triangles/available),[1,2,4][level])
            for data in leaf_data:
                v,f,u,ids=geometry(data,stride,[1,1.12,1.22][level])
                if len(f):objects.append(mesh_object(data,v,f,u,ids,mats[data["name"]],spec["height"],variant["seed"]))
            objects=wood+objects
            if triangles(objects)>budget:
                # Tight caps can still be respected without turning leaves into fused geometry.
                reduce_wood(wood,max(30,budget-(triangles(objects)-triangles(wood))))
            file="model.glb" if level==0 else f"lod{level}.glb"
            export(objects,folder/file)
            lods.append({"level":level,"file":file,"triangles":triangles(objects)})
            if level==0:base_objects=objects
            for obj in objects:obj.name=f"V{variant['index']:02d}_L{level}_"+obj.name
            all_objects.extend(objects)
        root_points=[p for data in wood_data for p in np.array(data["positions"]).reshape(-1,3) if p[1]<=spec["height"]*.035]
        root_radius=max(.001,max((math.hypot(p[0],p[2]) for p in root_points),default=spec["height"]*.02)*.85)
        colliders=[]
        if spec["kind"]=="tree" and spec["collision"]=="trunk":
            collider_height=max(root_radius*2,spec["height"]*.52)
            colliders=[{"type":"capsule","name":"Trunk","radius":root_radius,"height":collider_height,"center":[0,collider_height/2,0]}]
        wind={"channel":"TEXCOORD_1","strength":spec["wind_strength"],"speed":spec["wind_speed"],
              "height":spec["height"],"phase":variant["seed"]%10007/1000,"max_displacement":spec["height"]*spec["wind_strength"]*.085}
        manifest={"schema_version":3,"category":"vegetation","asset_id":spec["asset_id"],"spec":spec,
                  "units":"m","up_axis":"Y","origin":"root","sockets":[],"colliders":colliders,"lods":lods,
                  "wind":wind,"seed":variant["seed"],"geometry_signature":variant["signature"],"index":variant["index"]}
        (folder/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
        variants.append({"index":variant["index"],"seed":variant["seed"],"base_path":prefix,"signature":variant["signature"],"lods":lods})
    import shutil
    primary=out/variants[0]["base_path"]
    for file in primary.glob("*.glb"):shutil.copy2(file,out/file.name)
    top=json.loads((primary/"manifest.json").read_text(encoding="utf-8"))
    top.update(generator=recipe["generator"],generator_version="0.3.0",variants=variants)
    (out/"manifest.json").write_text(json.dumps(top,ensure_ascii=False,indent=2),encoding="utf-8")
    for obj in all_objects:obj.hide_set(not obj.name.startswith("V00_L0_"));obj.hide_render=not obj.name.startswith("V00_L0_")
    bpy.ops.wm.save_as_mainfile(filepath=str(out/"source.blend"))
    print("ASSETMAKER_VEGETATION "+json.dumps({"variants":len(variants),"lods":[v["lods"] for v in variants]}),flush=True)

if __name__=="__main__":
    args=sys.argv[sys.argv.index("--")+1:]
    main(Path(args[0]),Path(args[1]))
