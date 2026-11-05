extends SceneTree

func _initialize():
	call_deferred("verify")

func mesh_nodes(node,result):
	if node is MeshInstance3D and node.mesh != null:
		result.append(node)
	for child in node.get_children():
		mesh_nodes(child,result)

func fail(message):
	var file = FileAccess.open("res://wind_report.json",FileAccess.WRITE)
	file.store_string(JSON.stringify({"passed":false,"checks":[{"id":"render","label":"Godot 风动渲染","passed":false,"detail":message}]},"  "))
	file.close()
	call_deferred("quit",1)

func verify():
	var config = JSON.parse_string(FileAccess.get_file_as_string("res://assetmaker.json"))
	var viewport = SubViewport.new()
	viewport.size = Vector2i(512,512)
	viewport.own_world_3d = true
	viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(viewport)
	var packed = load("res://asset.tscn")
	if not packed is PackedScene:
		fail("无法加载已保存的植被场景")
		return
	var plant = packed.instantiate()
	viewport.add_child(plant)
	var environment = WorldEnvironment.new()
	environment.environment = Environment.new()
	environment.environment.background_mode = Environment.BG_COLOR
	environment.environment.background_color = Color(0.08,0.10,0.12)
	environment.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.environment.ambient_light_color = Color(0.8,0.9,0.85)
	environment.environment.ambient_light_energy = 0.65
	viewport.add_child(environment)
	var sun = DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-45,-35,0)
	sun.light_energy = 1.8
	viewport.add_child(sun)
	var camera = Camera3D.new()
	camera.fov = 35
	viewport.add_child(camera)
	camera.current = true
	await process_frame
	var nodes = []
	mesh_nodes(plant,nodes)
	var first = true
	var bounds = AABB()
	var materials = []
	for node in nodes:
		if node.get_parent().name == "LOD1" or node.get_parent().name == "LOD2":
			continue
		for i in range(8):
			var point = node.global_transform * node.get_aabb().get_endpoint(i)
			if first:
				bounds = AABB(point,Vector3.ZERO)
				first = false
			else:
				bounds = bounds.expand(point)
	for node in nodes:
		for i in range(node.mesh.get_surface_count()):
			var mat = node.get_surface_override_material(i)
			if mat is ShaderMaterial and not materials.has(mat):
				materials.append(mat)
	if first or materials.is_empty():
		fail("没有可渲染的网格或风动材质")
		return
	var distance = max(bounds.size.length()*1.05,0.4)
	var center = bounds.get_center()
	camera.position = center+Vector3(distance*0.75,distance*0.45,distance)
	camera.look_at(center)
	for mat in materials:
		mat.set_shader_parameter("wind_strength",1.0)
		mat.set_shader_parameter("wind_speed",1.3)
		mat.set_shader_parameter("wind_time",0.0)
	for i in range(4):
		await process_frame
		await RenderingServer.frame_post_draw
	var image0 = viewport.get_texture().get_image()
	image0.save_png("res://wind_frame0.png")
	for mat in materials:
		mat.set_shader_parameter("wind_time",1.7)
	for i in range(3):
		await process_frame
		await RenderingServer.frame_post_draw
	var image1 = viewport.get_texture().get_image()
	image1.save_png("res://wind_frame1.png")
	var a = image0.get_data()
	var b = image1.get_data()
	var changed = 0
	var total = min(a.size(),b.size())
	for i in range(total):
		if abs(int(a[i])-int(b[i]))>8:
			changed += 1
	var ratio = float(changed)/max(1,total)
	var passed = ratio>0.0002
	var file = FileAccess.open("res://wind_report.json",FileAccess.WRITE)
	file.store_string(JSON.stringify({"passed":passed,"renderer":RenderingServer.get_video_adapter_name(),
		"changed_ratio":ratio,"checks":[{"id":"wind_render","label":"Godot 实际风动渲染","passed":passed,
		"detail":"固定时间 0 / 1.7 s，像素变化比例 "+str(snapped(ratio,0.00001))+"；以标准风强验收，交付参数保持原值"}]},"  "))
	file.close()
	print("ASSETMAKER_WIND_RENDER ",ratio)
	plant.free()
	viewport.queue_free()
	call_deferred("quit",0 if passed else 1)
