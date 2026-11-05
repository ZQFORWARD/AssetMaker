extends SceneTree

var checks = []
var manifest = {}
var config = {}
var asset_id = ""
var material_cache = {}
var material_serial = 0

func v3(values):
	return Vector3(float(values[0]), float(values[1]), float(values[2]))

func add_check(id, label, passed, detail):
	checks.append({"id": id, "label": label, "passed": passed, "detail": detail})

func save_json(path, value):
	var file = FileAccess.open(path, FileAccess.WRITE)
	if file == null:
		push_error("Cannot write " + path)
		return false
	file.store_string(JSON.stringify(value, "  "))
	file.close()
	return true

func finish():
	var passed = true
	for check in checks:
		passed = passed and check["passed"]
	save_json("res://godot_report.json", {"passed": passed, "checks": checks, "godot_version": Engine.get_version_info()["string"]})
	print("ASSETMAKER_GODOT_RESULT ", JSON.stringify({"passed": passed, "checks": checks.size()}))
	call_deferred("quit", 0 if passed else 1)

func _initialize():
	call_deferred("build")

func own_tree(node, owner_node):
	for child in node.get_children():
		child.owner = owner_node
		own_tree(child, owner_node)

func mesh_nodes(node, result):
	if node is MeshInstance3D and node.mesh != null:
		result.append(node)
	for child in node.get_children():
		mesh_nodes(child, result)

func strip_socket_nodes(node):
	for child in node.get_children():
		if child.name.begins_with("SOCKET_"):
			child.free()
		else:
			strip_socket_nodes(child)

func ray(scene, start, end):
	var query = PhysicsRayQueryParameters3D.create(start, end, 1)
	return scene.get_world_3d().direct_space_state.intersect_ray(query)

func external_material(old, directory, toon):
	var key = old.get_instance_id() if old != null else 0
	if material_cache.has(key):
		return material_cache[key]
	var material = old.duplicate() if old != null else StandardMaterial3D.new()
	if toon and material is BaseMaterial3D:
		material.diffuse_mode = BaseMaterial3D.DIFFUSE_TOON
		material.specular_mode = BaseMaterial3D.SPECULAR_DISABLED
	var path = directory + "material_" + str(material_serial) + ".tres"
	material_serial += 1
	if ResourceSaver.save(material, path) != OK:
		push_error("Failed to save material " + path)
		return material
	material = load(path)
	material_cache[key] = material
	return material

func build():
	config = JSON.parse_string(FileAccess.get_file_as_string("res://assetmaker.json"))
	if not config is Dictionary:
		add_check("config", "构建描述", false, "无法读取 assetmaker.json")
		finish()
		return
	asset_id = str(config["asset_id"])
	var base = "res://generated/" + asset_id + "/"
	manifest = JSON.parse_string(FileAccess.get_file_as_string(base + "manifest.json"))
	var is_prop = manifest.get("category", "module") == "prop"
	var style = manifest.get("style", {})
	var use_imported = is_prop or not style.is_empty()
	var toon = style.get("lighting") == "toon"
	var packed = load(base + "model.glb")
	if packed == null or not packed is PackedScene:
		add_check("import", "真实 GLB 导入", false, "Godot 无法加载模型")
		finish()
		return
	add_check("import", "真实 GLB 导入", true, base + "model.glb")
	var asset = Node3D.new()
	asset.name = asset_id
	asset.set_meta("assetmaker_asset_id", asset_id)
	if not style.is_empty():
		asset.set_meta("assetmaker_style", style["preset"])
	var visual = packed.instantiate()
	visual.name = "Visual"
	# Flatten the imported instance before taking ownership, preventing duplicate
	# GLB children when the deliverable is packed and reloaded.
	visual.scene_file_path = ""
	asset.add_child(visual)
	strip_socket_nodes(visual)
	root.add_child(asset)
	var material_dir = base + "materials/"
	DirAccess.make_dir_recursive_absolute(material_dir)
	var surface = StandardMaterial3D.new()
	surface.resource_name = "Surface_" + str(manifest["spec"].get("material", "source"))
	surface.albedo_texture = load(base + "textures/surface.png") if not use_imported else null
	surface.texture_repeat = true
	surface.roughness = 0.82
	var trim = StandardMaterial3D.new()
	trim.resource_name = "Trim"
	trim.albedo_color = Color(0.19, 0.29, 0.26, 1)
	trim.roughness = 0.65
	var materials_ok = true
	if not use_imported:
		materials_ok = surface.albedo_texture != null
		materials_ok = materials_ok and ResourceSaver.save(surface, material_dir + "surface.tres") == OK
		materials_ok = materials_ok and ResourceSaver.save(trim, material_dir + "trim.tres") == OK
		surface = load(material_dir + "surface.tres")
		trim = load(material_dir + "trim.tres")
	var meshes = []
	mesh_nodes(visual, meshes)
	var combined = ArrayMesh.new()
	for node in meshes:
		for index in range(node.mesh.get_surface_count()):
			var old = node.mesh.surface_get_material(index)
			var chosen = trim if old != null and old.resource_name.to_lower().contains("trim") else surface
			if use_imported:
				chosen = external_material(old, material_dir, toon)
			node.set_surface_override_material(index, chosen)
			var tool = SurfaceTool.new()
			tool.begin(Mesh.PRIMITIVE_TRIANGLES)
			tool.set_material(chosen)
			tool.append_from(node.mesh, index, asset.global_transform.affine_inverse() * node.global_transform)
			tool.commit(combined)
	add_check("materials", "外部材质与纹理", materials_ok, "读取风格化 GLB 材质" if not style.is_empty() else ("保留输入 PBR 材质" if is_prop else "共享 PBR .tres 材质与 PNG 纹理"))
	if is_prop:
		var distance_unit = max(8.0, float(manifest["spec"]["target_height"]) * 12.0)
		var lods = manifest.get("lods", [])
		for node in meshes:
			node.visibility_range_end = distance_unit if lods.size() > 1 else 0
		for level in range(1, lods.size()):
			var lod_scene = load(base + str(lods[level]["file"]))
			if lod_scene == null:
				add_check("lod_load", "LOD 导入", false, "无法加载 LOD " + str(level))
				continue
			var lod = lod_scene.instantiate()
			lod.name = "LOD" + str(level)
			lod.scene_file_path = ""
			asset.add_child(lod)
			var lod_meshes = []
			mesh_nodes(lod, lod_meshes)
			for node in lod_meshes:
				node.visibility_range_begin = distance_unit * (1 if level == 1 else 2.5)
				node.visibility_range_end = distance_unit * 2.5 if level == 1 and lods.size() > 2 else 0
				for index in range(node.mesh.get_surface_count()):
					node.set_surface_override_material(index, external_material(node.mesh.surface_get_material(index), material_dir, toon))
	var body = StaticBody3D.new()
	body.name = "Collision"
	asset.add_child(body)
	var shapes = []
	for item in manifest["colliders"]:
		var shape
		if item.get("type", "box") == "convex":
			shape = ConvexPolygonShape3D.new()
			var points = PackedVector3Array()
			for point in item["vertices"]:
				points.append(v3(point))
			shape.points = points
		else:
			shape = BoxShape3D.new()
			shape.size = v3(item["size"])
		var shape_node = CollisionShape3D.new()
		shape_node.name = str(item["name"])
		shape_node.shape = shape
		shape_node.position = v3(item["center"])
		body.add_child(shape_node)
		shapes.append(shape)
		shapes.append(Transform3D(Basis.IDENTITY, v3(item["center"])))
	var socket_root = Node3D.new()
	socket_root.name = "Sockets"
	asset.add_child(socket_root)
	for item in manifest["sockets"]:
		var marker = Marker3D.new()
		marker.name = str(item["name"])
		marker.position = v3(item["position"])
		marker.set_meta("socket_family", item["family"])
		marker.set_meta("socket_normal", v3(item["normal"]))
		socket_root.add_child(marker)
	own_tree(asset, asset)
	var scene = PackedScene.new()
	var packed_ok = scene.pack(asset) == OK
	if packed_ok:
		packed_ok = ResourceSaver.save(scene, "res://asset.tscn") == OK
	add_check("scene", "可复用 Godot 场景", packed_ok, "asset.tscn 包含网格、碰撞和连接点")
	var library = MeshLibrary.new()
	library.create_item(0)
	library.set_item_name(0, asset_id)
	library.set_item_mesh(0, combined)
	library.set_item_shapes(0, shapes)
	var library_ok = ResourceSaver.save(library, "res://module_library.tres") == OK
	add_check("library", "MeshLibrary 资源", library_ok, "1 个模块，" + str(manifest["colliders"].size()) + " 个碰撞体")
	asset.free()
	if not packed_ok:
		finish()
		return
	# Reload the saved deliverable, then test engine physics against that scene.
	var saved = ResourceLoader.load("res://asset.tscn", "", ResourceLoader.CACHE_MODE_IGNORE)
	if saved == null:
		add_check("reload", "场景重载", false, "保存后的场景无法加载")
		finish()
		return
	var instance = saved.instantiate()
	root.add_child(instance)
	await process_frame
	await physics_frame
	await physics_frame
	var actual_meshes = []
	mesh_nodes(instance.get_node("Visual"), actual_meshes)
	if not style.is_empty():
		var styled_meshes = []
		mesh_nodes(instance, styled_meshes)
		var style_ok = not styled_meshes.is_empty()
		for node in styled_meshes:
			for index in range(node.mesh.get_surface_count()):
				var imported = node.mesh.surface_get_material(index)
				var material = node.get_surface_override_material(index)
				if not material is BaseMaterial3D:
					style_ok = false
					continue
				style_ok = style_ok and material.resource_path.ends_with(".tres")
				if imported is BaseMaterial3D:
					style_ok = style_ok and material.albedo_color.is_equal_approx(imported.albedo_color) and is_equal_approx(material.roughness, imported.roughness)
					style_ok = style_ok and material.albedo_texture == imported.albedo_texture and material.normal_texture == imported.normal_texture
				if toon:
					style_ok = style_ok and material.diffuse_mode == BaseMaterial3D.DIFFUSE_TOON
		add_check("style_materials", "转换材质保存与重载", style_ok, str(style["label"]) + " · 所有层级使用交付材质")
	var first = true
	var bounds = AABB()
	for node in actual_meshes:
		for index in range(8):
			var point = node.global_transform * node.get_aabb().get_endpoint(index)
			if first:
				bounds = AABB(point, Vector3.ZERO)
				first = false
			else:
				bounds = bounds.expand(point)
	var expected = v3(config["qa"]["stats"]["bounds"]["size"])
	add_check("scale", "导入轴向与尺寸", not first and bounds.size.distance_to(expected) < 0.002, str(bounds.size))
	var sockets_ok = instance.has_node("Sockets") and instance.get_node("Sockets").get_child_count() == manifest["sockets"].size()
	if sockets_ok:
		for item in manifest["sockets"]:
			var marker = instance.get_node_or_null("Sockets/" + str(item["name"]))
			sockets_ok = sockets_ok and marker is Marker3D and marker.position.distance_to(v3(item["position"])) < 0.001
	add_check("sockets", "Marker3D 连接点", sockets_ok, str(manifest["sockets"].size()) + " 个连接点已重载")
	var spec = manifest["spec"]
	var w = float(spec.get("width", bounds.size.x))
	var h = float(spec.get("height", bounds.size.y))
	var kind = str(spec["kind"])
	if kind == "prop":
		var target_height = float(spec["target_height"])
		add_check("height", "目标高度与落地", abs(bounds.size.y - target_height) < max(0.002,target_height*0.003) and abs(bounds.position.y) < 0.002, str(bounds.size.y) + " m")
		var lod_ok = true
		for level in range(1, manifest.get("lods", []).size()):
			lod_ok = lod_ok and instance.has_node("LOD" + str(level))
		add_check("lods", "LOD 场景结构", lod_ok, str(manifest.get("lods", []).size()) + " 个层级")
		if spec["collision"] != "none":
			var item = manifest["colliders"][0]
			var center = v3(item["center"])
			if item.get("type", "box") == "convex":
				center = Vector3.ZERO
				for point in item["vertices"]:
					center += v3(point)
				center /= item["vertices"].size()
			var reach = max(1.0, bounds.size.length()*2)
			var hit = ray(instance,center+Vector3(reach,0,0),center-Vector3(reach,0,0))
			add_check("prop_collision", "物件碰撞射线", not hit.is_empty(), "从外部穿过碰撞体内部点")
		else:
			add_check("prop_collision", "无碰撞策略", instance.get_node("Collision").get_child_count() == 0, "未生成物理碰撞")
	elif kind == "door" or kind == "window":
		var y = 1.0 if kind == "door" else 1.4
		var clear = true
		for x in [-float(spec["opening"]) * 0.3, 0.0, float(spec["opening"]) * 0.3]:
			clear = clear and ray(instance, Vector3(x,y,1), Vector3(x,y,-1)).is_empty()
		add_check("opening", "引擎内开口净空", clear, "三条物理射线穿过门窗开口")
		var side = -(w + float(spec["opening"])) / 4.0
		add_check("solid", "墙柱碰撞", not ray(instance, Vector3(side,1,1), Vector3(side,1,-1)).is_empty(), "结构区必须阻挡射线")
	elif kind == "wall":
		add_check("solid", "墙面碰撞", not ray(instance, Vector3(0,1,1), Vector3(0,1,-1)).is_empty(), "实墙中心必须阻挡射线")
	elif kind == "floor":
		var hit = ray(instance, Vector3(0,2,0), Vector3(0,-2,0))
		add_check("floor", "楼板顶面与碰撞", not hit.is_empty() and abs(hit.get("position", Vector3(0,99,0)).y) < 0.001, "楼板顶面应为 Y=0")
	elif kind == "corner":
		var back = ray(instance, Vector3(0,1,0), Vector3(0,1,-w))
		var side = ray(instance, Vector3(0,1,0), Vector3(-w,1,0))
		add_check("corner", "转角两翼碰撞", not back.is_empty() and not side.is_empty(), "两条正交物理射线均被墙面阻挡")
	elif kind == "stairs":
		var count = ceili(h/0.18)
		var tread = w/count
		var bottom = ray(instance, Vector3(0,h+1,-w/2+tread/2), Vector3(0,-1,-w/2+tread/2))
		var top = ray(instance, Vector3(0,h+1,w/2-tread/2), Vector3(0,-1,w/2-tread/2))
		var stair_ok = not bottom.is_empty() and not top.is_empty()
		stair_ok = stair_ok and abs(bottom.get("position", Vector3(0,99,0)).y-h/count) < 0.002 and abs(top.get("position", Vector3(0,99,0)).y-h) < 0.002
		add_check("stairs", "楼梯起止高度", stair_ok, "重载后首级、顶级物理高度匹配")
	instance.free()
	finish()
