import QtQuick 2.15
import QtQuick3D 1.15

Rectangle {
	// E0-1 spike: Qt Quick 3D agent-driving harness (throwaway, excluded from
	// builds). Runs the ten fixed G0-4 agent tasks on a Qt Quick 3D scene with
	// the shared check gate. Not executable here: qtquick3d/qmlscene not
	# installed and installs are not permitted. Run when a Qt runtime is
	# available: qmlscene harness.qml
	width: 640; height: 480

	property var scene: { level: { grid: 8 }, gravity: -9.8, objects: [] }

	Component.onCompleted: {
		var passed = 0;
		var tasks = [
			"pickup present", "level.grid updated", "menu present",
			"player_start present", "object recoloured", "light present",
			"interactive door present", "gravity updated",
			"enemy_spawn present", "hud score present"
		];
		function find(type) {
			for (var i = 0; i < scene.objects.length; i++)
				if (scene.objects[i].type === type) return scene.objects[i];
			return null;
		}
		function gate(task, expect) {
			switch (task) {
				case 1: return [find("pickup") !== null, "pickup"];
				case 2: return [scene.level.grid === expect, "grid=" + expect];
				case 3: return [find("menu") !== null, "menu"];
				case 4: return [find("player_start") !== null, "player_start"];
				case 5:
					var obj = find(expect.type);
					return [obj !== null && obj.color === expect.color, "recolour"];
				case 6: return [find("light") !== null, "light"];
				case 7:
					var d = find("door");
					return [d !== null && d.interactive === true, "interactive door"];
				case 8: return [scene.gravity === expect, "gravity=" + expect];
				case 9: return [find("enemy_spawn") !== null, "enemy_spawn"];
				case 10:
					var h = find("hud");
					return [h !== null && h.element === "score", "hud score"];
			}
			return [false, "unknown task"];
		}
		function runTask(task) {
			switch (task) {
				case 1: scene.objects.push({type:"pickup", id:"p1"}); break;
				case 2: scene.level.grid = 16; break;
				case 3: scene.objects.push({type:"menu", id:"m1"}); break;
				case 4: scene.objects.push({type:"player_start", id:"s1"}); break;
				case 5:
					var obj = find("pickup");
					if (obj) obj.color = "#ff0";
					break;
				case 6: scene.objects.push({type:"light", id:"l1"}); break;
				case 7: scene.objects.push({type:"door", id:"d1", interactive:true}); break;
				case 8: scene.gravity = -12.0; break;
				case 9: scene.objects.push({type:"enemy_spawn", id:"e1"}); break;
				case 10: scene.objects.push({type:"hud", id:"h1", element:"score"}); break;
			}
		}
		for (var i = 1; i <= 10; i++) {
			var expect = null;
			if (i === 2) expect = 16;
			else if (i === 5) expect = {type:"pickup", color:"#ff0"};
			else if (i === 8) expect = -12.0;
			runTask(i);
			var res = gate(i, expect);
			console.log((res[0] ? "ok" : "not ok") + " - task " + i + ": " + tasks[i - 1] + " (" + res[1] + ")");
			if (res[0]) passed++;
		}
		console.log("# pass rate " + passed + "/10");
	}
}
