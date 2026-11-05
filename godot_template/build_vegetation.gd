extends SceneTree

var checks = []
var top = {}
var scenes = []
var material_count = 0

func v3(a):
	return Vector3(float(a[0]),float(a[1]),float(a[2]))

func check(id, label, passed, detail):
	checks.append({"id":id,"label":label,"passed":passed,"detail":detail})

func write_json(path, value):
	var file = FileAccess.open(path,FileAccess.WRITE)
	file.store_string(JSON.stringify(value,"  "))
	file.close()

func mesh_nodes(node, result):
	if node is MeshInstance3D and node.mesh != null:
		result.append(node)
	for child in node.get_children():
		mesh_nodes(child,result)

func own(node, owner_node):
	for child in node.get_children():
		child.owner = owner_node
		own(child,owner_node)

func _initialize():
	call_deferred("build")

func build():
	var config = JSON.parse_string(FileAccess.get_file_as_string("res://assetmaker.json"))
	var base = "res://generated/" + str(config["asset_id"]) + "/"
	top = JSON.parse_string(FileAccess.get_file_as_string(base+"manifest.json"))
	var style = top.get("style", {})
	var shader_path = "res://vegetation_anime.gdshader" if style.get("lighting") == "toon" else "res://vegetation_wind.gdshader"
	var shader = load(shader_path)
	check("shader","风动着色器资源",shader is Shader,"UV2 权重、时间和叶片飘动")
	DirAccess.make_dir_recursive_absolute("res://variants")
	for variant in top["variants"]:
		var prefix = base + str(variant["base_path"]) + "/"
		var manifest = JSON.parse_string(FileAccess.get_file_as_string(prefix+"manifest.json"))
		var asset = Node3D.new()
		asset.name = str(top["asset_id"])+"_v"+str(variant["index"])
		asset.set_meta("vegetation",true)
		asset.set_meta("seed",variant["seed"])
		asset.set_meta("wind",manifest["wind"])
		root.add_child(asset)
		var material_dir = prefix+"materials/"
		DirAccess.make_dir_recursive_absolute(material_dir)
		var materials = {}
		var source_ok = true
		for level in range(manifest["lods"].size()):
			var imported = load(prefix+str(manifest["lods"][level]["file"]))
			if not imported is PackedScene:
				source_ok = false
				continue
			var group = imported.instantiate()
			group.name = "Visual" if level==0 else "LOD"+str(level)
			group.scene_file_path = ""
			asset.add_child(group)
			var meshes = []
			mesh_nodes(group,meshes)
			for node in meshes:
				var distance = max(7.0,float(top["spec"]["height"])*7.0)
				node.visibility_range_begin = distance*(1 if level==1 else 2.5) if level>0 else 0
				node.visibility_range_end = distance*(1 if level==0 else 2.5) if level<manifest["lods"].size()-1 else 0
				node.extra_cull_margin = float(manifest["wind"]["max_displacement"])+0.1
				for index in range(node.mesh.get_surface_count()):
					var original = node.mesh.surface_get_material(index)
					var name = original.resource_name
					if not materials.has(name):
						var mat = ShaderMaterial.new()
						mat.shader = shader
						mat.set_shader_parameter("albedo_texture",original.albedo_texture)
						mat.set_shader_parameter("albedo_tint",original.albedo_color)
						if not style.is_empty():
							mat.set_shader_parameter("roughness",original.roughness)
							mat.set_shader_parameter("has_normal",original.normal_enabled)
							if original.normal_enabled:
								mat.set_shader_parameter("normal_texture",original.normal_texture)
								mat.set_shader_parameter("normal_scale",original.normal_scale)
						mat.set_shader_parameter("wind_strength",top["spec"]["wind_strength"])
						mat.set_shader_parameter("wind_speed",top["spec"]["wind_speed"])
						mat.set_shader_parameter("plant_height",top["spec"]["height"])
						mat.set_shader_parameter("wind_phase",manifest["wind"]["phase"])
						mat.set_shader_parameter("flutter",1.0 if name.to_lower().contains("foliage") or name.to_lower().contains("petal") else 0.0)
						var file = material_dir+"wind_"+str(material_count)+".tres"
						material_count += 1
						if ResourceSaver.save(mat,file) != OK:
							source_ok = false
						materials[name] = load(file)
					node.set_surface_override_material(index,materials[name])
		var body = StaticBody3D.new()
		body.name = "Collision"
		asset.add_child(body)
		for collider in manifest["colliders"]:
			var shape = CapsuleShape3D.new()
			shape.radius = float(collider["radius"])
			shape.height = float(collider["height"])
			var shape_node = CollisionShape3D.new()
			shape_node.name = "Trunk"
			shape_node.shape = shape
			shape_node.position = v3(collider["center"])
			body.add_child(shape_node)
		own(asset,asset)
		var packed = PackedScene.new()
		var packed_ok = packed.pack(asset)==OK
		var scene_file = "res://variants/variant_"+str(variant["index"])+".tscn"
		packed_ok = packed_ok and ResourceSaver.save(packed,scene_file)==OK
		if int(variant["index"])==0:
			packed_ok = packed_ok and ResourceSaver.save(packed,"res://asset.tscn")==OK
		scenes.append(scene_file)
		asset.free()
		var saved = ResourceLoader.load(scene_file,"",ResourceLoader.CACHE_MODE_IGNORE)
		if not saved is PackedScene:
			check("v"+str(variant["index"]),"变体场景重载",false,scene_file)
			continue
		var instance = saved.instantiate()
		root.add_child(instance)
		await process_frame
		await physics_frame
		await physics_frame
		var nodes = []
		mesh_nodes(instance,nodes)
		var materials_ok = not nodes.is_empty()
		var uv_ok = true
		var style_ok = not nodes.is_empty()
		for node in nodes:
			for index in range(node.mesh.get_surface_count()):
				var mat = node.get_surface_override_material(index)
				materials_ok = materials_ok and mat is ShaderMaterial
				if not style.is_empty():
					var imported = node.mesh.surface_get_material(index)
					style_ok = style_ok and mat is ShaderMaterial and mat.shader.resource_path == shader_path
					style_ok = style_ok and mat.get_shader_parameter("albedo_texture") != null
					style_ok = style_ok and is_equal_approx(mat.get_shader_parameter("roughness"),imported.roughness)
					if imported.normal_enabled:
						style_ok = style_ok and mat.get_shader_parameter("normal_texture") != null
				var arrays = node.mesh.surface_get_arrays(index)
				uv_ok = uv_ok and arrays[Mesh.ARRAY_TEX_UV2] != null and arrays[Mesh.ARRAY_TEX_UV2].size()==arrays[Mesh.ARRAY_VERTEX].size()
		check("v"+str(variant["index"])+"_resources","变体 "+str(int(variant["index"])+1)+" 风动资源",source_ok and packed_ok and materials_ok and uv_ok,"场景已保存重载，ShaderMaterial 与 UV2 完整")
		if not style.is_empty():
			check("v"+str(variant["index"])+"_style","变体 "+str(int(variant["index"])+1)+" 风格材质",style_ok,str(style["label"])+" · 材质与风动同时重载")
		var lod_ok = true
		for level in range(1,manifest["lods"].size()):
			lod_ok = lod_ok and instance.has_node("LOD"+str(level))
		check("v"+str(variant["index"])+"_lod","变体 "+str(int(variant["index"])+1)+" LOD",lod_ok,str(manifest["lods"].size())+" 个层级")
		var collision_ok = instance.get_node("Collision").get_child_count()==manifest["colliders"].size()
		if not manifest["colliders"].is_empty():
			var h = float(top["spec"]["height"])
			var query = PhysicsRayQueryParameters3D.create(Vector3(h,h*.15,0),Vector3(-h,h*.15,0))
			collision_ok = collision_ok and not instance.get_world_3d().direct_space_state.intersect_ray(query).is_empty()
		check("v"+str(variant["index"])+"_collision","变体 "+str(int(variant["index"])+1)+" 碰撞",collision_ok,"仅树干生成碰撞，叶冠与花草不阻挡")
		instance.free()
	var passed = true
	for item in checks:
		passed = passed and item["passed"]
	config["category"] = "vegetation"
	config["variant_scenes"] = scenes
	config["vegetation"] = top["spec"]
	write_json("res://assetmaker.json",config)
	write_json("res://godot_report.json",{"passed":passed,"checks":checks,"godot_version":Engine.get_version_info()["string"],"variant_scenes":scenes})
	print("ASSETMAKER_VEGETATION_GODOT ",passed)
	call_deferred("quit",0 if passed else 1)
