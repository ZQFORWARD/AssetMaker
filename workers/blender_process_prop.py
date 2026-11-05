"""Normalize static GLB, reduce geometry, preserve PBR or bake vertex colors, build LODs."""
import json
import math
from pathlib import Path
import re
import sys
import bpy
import bmesh
from mathutils import Matrix,Vector

def triangles(objects):
    return sum(sum(len(p.vertices)-2 for p in o.data.polygons) for o in objects)

def bounds(objects):
    points=[o.matrix_world@Vector(p) for o in objects for p in o.bound_box]
    return Vector(tuple(min(p[i] for p in points) for i in range(3))),Vector(tuple(max(p[i] for p in points) for i in range(3)))

def decimate(objects,budget):
    for _ in range(4):
        count=triangles(objects)
        if count<=budget:return
        ratio=max(.001,min(.98,budget/count*.97))
        for obj in objects:
            if len(obj.data.polygons)<8:continue
            bpy.context.view_layer.objects.active=obj
            modifier=obj.modifiers.new("AssetMaker_reduce","DECIMATE")
            modifier.ratio=ratio
            modifier.use_collapse_triangulate=True
            bpy.ops.object.modifier_apply(modifier=modifier.name)

def uv_unwrap(obj):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True);bpy.context.view_layer.objects.active=obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66),island_margin=.025)
    bpy.ops.object.mode_set(mode="OBJECT")

def bake_vertex_colors(obj,out,texture_size):
    colors=obj.data.color_attributes
    if not len(colors):return False
    has_texture=any(m and m.use_nodes and any(n.type=="TEX_IMAGE" and n.image for n in m.node_tree.nodes) for m in obj.data.materials)
    if has_texture:return False
    uv_unwrap(obj)
    layer=colors.active_color or colors[0]
    material=bpy.data.materials.new("Baked_"+obj.name);material.use_nodes=True
    nodes=material.node_tree.nodes;nodes.clear()
    attribute=nodes.new("ShaderNodeVertexColor");attribute.layer_name=layer.name
    emit=nodes.new("ShaderNodeEmission");output=nodes.new("ShaderNodeOutputMaterial")
    material.node_tree.links.new(attribute.outputs["Color"],emit.inputs["Color"])
    material.node_tree.links.new(emit.outputs[0],output.inputs["Surface"])
    image=bpy.data.images.new("BaseColor_"+obj.name,width=texture_size,height=texture_size,alpha=False)
    texture=nodes.new("ShaderNodeTexImage");texture.image=image;nodes.active=texture
    obj.data.materials.clear();obj.data.materials.append(material)
    for poly in obj.data.polygons:poly.material_index=0
    bpy.ops.object.select_all(action="DESELECT");obj.select_set(True);bpy.context.view_layer.objects.active=obj
    bpy.context.scene.render.engine="CYCLES"
    bpy.context.scene.cycles.device="CPU";bpy.context.scene.cycles.samples=1
    bpy.context.scene.render.bake.margin=8
    bpy.ops.object.bake(type="EMIT")
    image.filepath_raw=str(out/"textures"/(re.sub(r"[^a-zA-Z0-9_-]","_",obj.name)+"_basecolor.png"))
    image.file_format="PNG";image.save();image.pack()
    nodes.clear()
    tex=nodes.new("ShaderNodeTexImage");tex.image=image
    principled=nodes.new("ShaderNodeBsdfPrincipled");principled.inputs["Roughness"].default_value=.8
    output=nodes.new("ShaderNodeOutputMaterial")
    material.node_tree.links.new(tex.outputs["Color"],principled.inputs["Base Color"])
    material.node_tree.links.new(principled.outputs[0],output.inputs["Surface"])
    for attr in list(obj.data.color_attributes):obj.data.color_attributes.remove(attr)
    return True

def export_glb(objects,path):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:obj.hide_set(False);obj.select_set(True)
    bpy.context.view_layer.objects.active=objects[0]
    bpy.ops.export_scene.gltf(filepath=str(path),export_format="GLB",use_selection=True,
        export_yup=True,export_texcoords=True,export_normals=True,export_tangents=True,
        export_materials="EXPORT",export_cameras=False,export_lights=False,export_animations=False)

def process(spec_file,source_file,out):
    spec=json.loads(spec_file.read_text(encoding="utf-8"))
    out.mkdir(parents=True,exist_ok=True);(out/"textures").mkdir(exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(source_file))
    objects=[o for o in bpy.context.scene.objects if o.type=="MESH" and len(o.data.polygons)]
    if not objects:raise RuntimeError("输入模型没有可处理网格")
    transforms={obj.name:obj.matrix_world.copy() for obj in objects}
    for obj in objects:
        world=transforms[obj.name];obj.parent=None;obj.data=obj.data.copy()
        obj.data.transform(world);obj.matrix_world=Matrix.Identity(4)
        obj.data.transform(Matrix.Rotation(math.radians(spec["rotation_y"]),4,"Z"))
        bm=bmesh.new();bm.from_mesh(obj.data)
        bmesh.ops.dissolve_degenerate(bm,dist=1e-7,edges=list(bm.edges))
        bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces))
        bm.to_mesh(obj.data);bm.free();obj.data.update()
    bpy.context.view_layer.update()
    original_triangles=triangles(objects)
    decimate(objects,spec["triangle_budget"])
    bpy.context.view_layer.update()
    lo,hi=bounds(objects)
    if hi.z-lo.z<1e-7:raise RuntimeError("模型没有有效高度，请确认输入模型的 Y 轴朝上")
    scale=spec["target_height"]/(hi.z-lo.z)
    matrix=Matrix.Scale(scale,4)@Matrix.Translation(Vector((-(lo.x+hi.x)/2,-(lo.y+hi.y)/2,-lo.z)))
    for obj in objects:
        obj.data.transform(matrix);obj.data.update()
    baked=0
    for obj in objects:
        if bake_vertex_colors(obj,out,spec["texture_size"]):baked+=1
        elif not obj.data.uv_layers:uv_unwrap(obj)
        if not len(obj.data.materials):
            mat=bpy.data.materials.new("DefaultSurface");mat.use_nodes=True;obj.data.materials.append(mat)
    bpy.context.view_layer.update()
    lo,hi=bounds(objects)
    def engine(p):return [float(p.x),float(p.z),float(-p.y)]
    colliders=[]
    if spec["collision"]=="box":
        size=hi-lo
        colliders=[dict(type="box",name="PropBox",center=engine((lo+hi)/2),size=[max(.01,size.x),max(.01,size.z),max(.01,size.y)])]
    elif spec["collision"]=="convex":
        points=[v.co.copy() for obj in objects for v in obj.data.vertices]
        stride=max(1,len(points)//2048)
        selected=points[::stride]
        selected.extend(min(points,key=lambda p:p[i]).copy() for i in range(3))
        selected.extend(max(points,key=lambda p:p[i]).copy() for i in range(3))
        bm=bmesh.new()
        for point in selected:bm.verts.new(point)
        try:
            hull=bmesh.ops.convex_hull(bm,input=list(bm.verts))
            used={v for f in hull["geom"] if isinstance(f,bmesh.types.BMFace) for v in f.verts}
            vertices=[engine(v.co) for v in used]
            if len(vertices)<4:raise ValueError("degenerate hull")
            colliders=[dict(type="convex",name="PropHull",vertices=vertices,center=[0,0,0])]
        except (RuntimeError,ValueError):
            size=hi-lo
            colliders=[dict(type="box",name="PropBox",center=engine((lo+hi)/2),size=[max(.01,size.x),max(.01,size.z),max(.01,size.y)])]
        finally:bm.free()
    levels=[objects]
    lods=[]
    for level in range(spec["lod_count"]):
        if level:
            current=[]
            for base in objects:
                obj=base.copy();obj.data=base.data.copy();obj.name=f"LOD{level}_"+base.name
                bpy.context.collection.objects.link(obj);current.append(obj)
            decimate(current,max(12,int(spec["triangle_budget"]*([1,.45,.2][level]))))
            levels.append(current)
        else:current=objects
        file="model.glb" if level==0 else f"lod{level}.glb"
        export_glb(current,out/file)
        lods.append(dict(level=level,file=file,triangles=triangles(current),ratio=triangles(current)/max(1,triangles(objects))))
    for level in levels[1:]:
        for obj in level:obj.hide_set(True);obj.hide_render=True
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:obj.select_set(True)
    bpy.context.view_layer.objects.active=objects[0]
    bpy.ops.wm.save_as_mainfile(filepath=str(out/"source.blend"))
    provenance_file=source_file.with_suffix(".provenance.json")
    provenance=json.loads(provenance_file.read_text(encoding="utf-8")) if provenance_file.exists() else {"provider":"mesh_import"}
    manifest={"schema_version":2,"generator_version":"0.2.0","category":"prop","asset_id":spec["asset_id"],
              "units":"m","up_axis":"Y","origin":"floor_center","spec":spec,"sockets":[],"colliders":colliders,"lods":lods,
              "preserve_materials":True,"provenance":provenance,
              "processing":{"source_triangles":original_triangles,"output_triangles":triangles(objects),"vertex_color_bakes":baked,
                            "target_height":spec["target_height"],"blender_version":bpy.app.version_string}}
    (out/"manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    print("ASSETMAKER_PROP_PROCESSED "+json.dumps(manifest["processing"]),flush=True)

if __name__=="__main__":
    args=sys.argv[sys.argv.index("--")+1:]
    process(Path(args[0]),Path(args[1]),Path(args[2]))
