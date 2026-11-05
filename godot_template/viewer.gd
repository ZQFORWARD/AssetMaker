extends Node3D

var camera = Camera3D.new()
var yaw = -0.65
var pitch = 0.45
var distance = 7.0
var target = Vector3(0, 1, 0)
var dragging = false
var wind_enabled = true
var vegetation_nodes = []

func _ready():
	var packed = load("res://asset.tscn")
	if packed == null:
		push_error("请先完成 AssetMaker 构建")
		return
	var config = JSON.parse_string(FileAccess.get_file_as_string("res://assetmaker.json"))
	if config.get("category","") == "vegetation":
		var list = config.get("variant_scenes",["res://asset.tscn"])
		var spacing = float(config["vegetation"]["height"])*float(config["vegetation"]["crown_ratio"])*1.35
		for index in range(list.size()):
			var instance = load(str(list[index])).instantiate()
			instance.position.x = (index-(list.size()-1)/2.0)*spacing
			add_child(instance)
			vegetation_nodes.append(instance)
	else:
		add_child(packed.instantiate())
	var bounds = config["qa"]["stats"]["bounds"]
	var size = Vector3(bounds["size"][0], bounds["size"][1], bounds["size"][2])
	target = Vector3(0, size.y*0.45, 0)
	distance = max(size.length()*1.4, 4)
	if not vegetation_nodes.is_empty():
		distance = max(distance, float(config["vegetation"]["height"])*config["variant_scenes"].size()*1.1)
	var light = DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-50,-35,0)
	light.light_energy = 1.4
	light.shadow_enabled = true
	add_child(light)
	var env = WorldEnvironment.new()
	env.environment = Environment.new()
	env.environment.background_mode = Environment.BG_COLOR
	env.environment.background_color = Color(0.12,0.16,0.18)
	env.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	env.environment.ambient_light_color = Color(0.8,0.86,0.88)
	env.environment.ambient_light_energy = 0.6
	add_child(env)
	add_child(camera)
	camera.current = true
	update_camera()
	var layer = CanvasLayer.new()
	add_child(layer)
	var label = Label.new()
	label.text = "AssetMaker · " + str(config["asset_id"]) + "\n拖动旋转 · 滚轮缩放 · Esc 退出"
	if not vegetation_nodes.is_empty():
		label.text += "\n随机变体展示 · W 切换风动"
	label.position = Vector2(24,20)
	layer.add_child(label)

func update_camera():
	camera.position = target + Vector3(sin(yaw)*cos(pitch), sin(pitch), cos(yaw)*cos(pitch))*distance
	camera.look_at(target)

func _unhandled_input(event):
	if event is InputEventMouseButton:
		if event.button_index == MOUSE_BUTTON_LEFT:
			dragging = event.pressed
		elif event.pressed and event.button_index == MOUSE_BUTTON_WHEEL_UP:
			distance = max(1.0, distance*0.9)
		elif event.pressed and event.button_index == MOUSE_BUTTON_WHEEL_DOWN:
			distance *= 1.1
		update_camera()
	elif event is InputEventMouseMotion and dragging:
		yaw -= event.relative.x*0.008
		pitch = clamp(pitch+event.relative.y*0.006, -0.1, 1.3)
		update_camera()
	elif event is InputEventKey and event.pressed and event.keycode == KEY_ESCAPE:
		get_tree().quit()
	elif event is InputEventKey and event.pressed and event.keycode == KEY_W:
		wind_enabled = not wind_enabled
		for node in vegetation_nodes:
			toggle_wind(node)

func toggle_wind(node):
	if node is MeshInstance3D and node.mesh != null:
		for index in range(node.mesh.get_surface_count()):
			var mat = node.get_surface_override_material(index)
			if mat is ShaderMaterial:
				if not mat.has_meta("original_strength"):
					mat.set_meta("original_strength",mat.get_shader_parameter("wind_strength"))
				mat.set_shader_parameter("wind_strength",mat.get_meta("original_strength") if wind_enabled else 0.0)
	for child in node.get_children():
		toggle_wind(child)
