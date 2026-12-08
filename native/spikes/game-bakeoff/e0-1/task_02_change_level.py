"""Task 02: Change the current game level/map.

Measure: time to complete (seconds), assets loaded.
Engine-agnostic structured operation: swap the active scene,
reload project settings, and initialize the new level's entities.
"""
TASK_NUMBER = 2
TASK_NAME = "change a level"
SUCCESS_MARKER = "level_swapped"
SKIP_REASON = None

# Godot (GDScript) implementation
"""Godot GDScript: Change current scene to level_two.tscn, reload autoload,
initialize entities."""
func _ready():
    get_tree().change_scene_to_file("res://levels/level_two.tscn")
    get_tree().reload_current_scene()
    level_swapped = true
    emit_signal("level_swapped")

# three.js (JavaScript) implementation
"""three.js JS: Remove current scene, load new GLTF level, initialize entities."""
function changeLevel() {
    scene.remove(...scene.children);
    const loader = new THREE.GLTFLoader();
    loader.load('assets/level_two.glb', (gltf) => {
        scene.add(gltf.scene);
        dispatchEvent(new Event('level_swapped'));
    });
}

# Qt Quick 3D (QML/C++) implementation
"""Qt Quick 3D QML: Switch to a new QML scene entity, reload components."""
Entity {
    id: levelSwitcher
    model: Scene {
        source: "qrc:/levels/level_two.qml"
    }
    onSourceChanged: { dispatchEvent(new Event('level_swapped')); }
}
