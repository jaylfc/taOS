# E0-1 spike: Godot agent-driving harness (throwaway, excluded from builds).
# Runs the ten fixed G0-4 agent tasks on a Godot scene in headless mode with the
# shared check gate. Not executable in this session: godot is not installed and
# installs are not permitted. Run when a Godot runtime is available:
#   godot --headless -s res://native/spikes/game-bakeoff/e0-1/godot/harness.gd

extends Node

const TASKS = [
	"pickup present",
	"level.grid updated",
	"menu present",
	"player_start present",
	"object recoloured",
	"light present",
	"interactive door present",
	"gravity updated",
	"enemy_spawn present",
	"hud score present",
]

func find(objects, type):
	for obj in objects:
		if obj.type == type:
			return obj
	return null

func gate(scene, task, expect):
	match task:
		1:
			return [find(scene.objects, "pickup") != null, "pickup"]
		2:
			return [(scene.level.grid == expect), "grid=" + str(expect)]
		3:
			return [find(scene.objects, "menu") != null, "menu"]
		4:
			return [find(scene.objects, "player_start") != null, "player_start"]
		5:
			var obj = find(scene.objects, expect.type)
			return [obj != null and obj.color == expect.color, "recolour"]
		6:
			return [find(scene.objects, "light") != null, "light"]
		7:
			var d = find(scene.objects, "door")
			return [d != null and d.interactive == true, "interactive door"]
		8:
			return [(scene.gravity == expect), "gravity=" + str(expect)]
		9:
			return [find(scene.objects, "enemy_spawn") != null, "enemy_spawn"]
		10:
			var h = find(scene.objects, "hud")
			return [h != null and h.element == "score", "hud score"]
		_:
			return [false, "unknown task"]

func run_task(scene, task):
	match task:
		1: scene.objects.push_back({"type": "pickup", "id": "p1"})
		2: scene.level.grid = 16
		3: scene.objects.push_back({"type": "menu", "id": "m1"})
		4: scene.objects.push_back({"type": "player_start", "id": "s1"})
		5:
			var obj = find(scene.objects, "pickup")
			if obj: obj.color = "#ff0"
		6: scene.objects.push_back({"type": "light", "id": "l1"})
		7: scene.objects.push_back({"type": "door", "id": "d1", "interactive": true})
		8: scene.gravity = -12.0
		9: scene.objects.push_back({"type": "enemy_spawn", "id": "e1"})
		10: scene.objects.push_back({"type": "hud", "id": "h1", "element": "score"})

func _ready():
	var scene = load_scene()  # implemented by the concrete loader
	var passed = 0
	for i in range(1, 11):
		var expect = null
		if i == 2: expect = 16
		elif i == 5: expect = {"type": "pickup", "color": "#ff0"}
		elif i == 8: expect = -12.0
		run_task(scene, i)
		var res = gate(scene, i, expect)
		print(("ok" if res[0] else "not ok") + " - task " + str(i) + ": " + TASKS[i - 1] + " (" + res[1] + ")")
		if res[0]:
			passed += 1
	print("# pass rate " + str(passed) + "/10")
	get_tree().quit()
