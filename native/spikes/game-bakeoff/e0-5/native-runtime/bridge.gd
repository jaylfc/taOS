extends Node

# E0-5 spike bridge: a tiny local WebSocket server that exposes the
# live scene as a shape list and applies property edits from a QML
# panel. One client at a time. Protocol: see ../shared/protocol.md.

const PORT := 9876
const SCENE_PATH := "res://main.tscn"

var _tcp := TCPServer.new()
var _peer: WebSocketPeer = WebSocketPeer.new()
var _connected := false
var _scene: Node3D
var _selected_id := ""

func _ready() -> void:
	_scene = get_tree().current_scene
	var err := _tcp.listen(PORT, "127.0.0.1")
	if err != OK:
		push_error("bridge listen failed: %s" % err)
	else:
		print("BRIDGE listening ws://127.0.0.1:%d" % PORT)

func _process(_delta: float) -> void:
	_poll_accept()
	_poll_peer()

func _poll_accept() -> void:
	if _connected:
		return
	if not _tcp.is_connection_available():
		return
	var conn := _tcp.take_connection()
	_peer = WebSocketPeer.new()
	_peer.accept_stream(conn)
	_connected = true
	print("BRIDGE client connected")

func _poll_peer() -> void:
	if not _connected:
		return
	_peer.poll()
	var state := _peer.get_ready_state()
	if state == WebSocketPeer.STATE_OPEN:
		while _peer.get_available_packet_count() > 0:
			var pkt := _peer.get_packet().get_string_from_utf8()
			_handle(pkt)
	elif state == WebSocketPeer.STATE_CLOSED:
		print("BRIDGE client disconnected")
		_connected = false
		_peer = WebSocketPeer.new()

func _handle(text: String) -> void:
	var msg = JSON.parse_string(text)
	if typeof(msg) != TYPE_DICTIONARY:
		_send({"op": "error", "message": "invalid json"})
		return
	var op: String = msg.get("op", "")
	match op:
		"list":
			_send_scene()
		"select":
			_selected_id = str(msg.get("id", ""))
			_send({"op": "selected", "id": _selected_id})
			_send_scene()
		"set":
			_apply_set(msg)
		_:
			_send({"op": "error", "message": "unknown op: %s" % op})

func _apply_set(msg: Dictionary) -> void:
	var id := str(msg.get("id", ""))
	var prop := str(msg.get("prop", ""))
	var value = msg.get("value", null)
	var node := _find_shape(id)
	if node == null:
		_send({"op": "error", "message": "unknown id: %s" % id})
		return
	if not _set_prop(node, prop, value):
		_send({"op": "error", "message": "unknown prop: %s" % prop})
		return
	_send_scene()

func _find_shape(id: String) -> Node3D:
	for child in _scene.get_children():
		if child is Node3D and child.name == id:
			return child
	return null

func _shape_nodes() -> Array:
	var out := []
	for child in _scene.get_children():
		if child is Node3D and child.name != "Camera3D" and child.name != "Sun":
			out.append(child)
	return out

func _send_scene() -> void:
	var shapes := []
	for node in _shape_nodes():
		shapes.append(_describe(node))
	_send({"op": "scene", "shapes": shapes, "selected": _selected_id})

func _describe(node: Node3D) -> Dictionary:
	return {
		"id": str(node.name),
		"name": str(node.get_meta("display_name", node.name)),
		"type": str(node.get_meta("shape_type", "box")),
		"position": _vec(node.position),
		"rotation": _vec(node.rotation_degrees),
		"scale": _vec(node.scale),
		"color": _node_color(node)
	}

func _vec(v: Vector3) -> Dictionary:
	return {"x": v.x, "y": v.y, "z": v.z}

func _node_color(node: Node3D) -> String:
	var mesh := node as MeshInstance3D
	if mesh == null:
		return "#888888"
	var mat := mesh.get_active_material(0)
	if mat is StandardMaterial3D:
		return "#" + (mat as StandardMaterial3D).albedo_color.to_html(false)
	return "#888888"

func _set_prop(node: Node3D, prop: String, value) -> bool:
	match prop:
		"name":
			node.set_meta("display_name", str(value))
		"position.x":
			node.position.x = float(value)
		"position.y":
			node.position.y = float(value)
		"position.z":
			node.position.z = float(value)
		"rotation.x":
			node.rotation_degrees.x = float(value)
		"rotation.y":
			node.rotation_degrees.y = float(value)
		"rotation.z":
			node.rotation_degrees.z = float(value)
		"scale.x":
			node.scale.x = float(value)
		"scale.y":
			node.scale.y = float(value)
		"scale.z":
			node.scale.z = float(value)
		"color":
			_set_color(node, str(value))
		_:
			return false
	return true

func _set_color(node: Node3D, hex: String) -> void:
	var mesh := node as MeshInstance3D
	if mesh == null:
		return
	var mat := StandardMaterial3D.new()
	mat.albedo_color = Color.html(hex)
	mesh.set_surface_override_material(0, mat)

func _send(obj: Dictionary) -> void:
	if not _connected:
		return
	_peer.send_text(JSON.stringify(obj))
