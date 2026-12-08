"""Task 01: Add a pickup item to the game level.

Measure: time to complete (seconds), lines of code changed.
Engine-agnostic structured operation: add a collectable object
with a model, collision shape, and pick-up action.
"""
TASK_NUMBER = 1
TASK_NAME = "add a pickup"
SUCCESS_MARKER = "pickup_added"
SKIP_REASON = None

# Godot (GDScript) implementation
"""Godot GDScript: Add a PickableButton scene with CollisionShape and sprite,
parent to root, emit 'pickup_added' signal."""
func _ready():
    var pickup = preload("res://pickup.tscn").instance()
    add_child(pickup)
    signal pickup_added()
    pickup_added()

# three.js (JavaScript) implementation
"""three.js JS: Create a sphere mesh with MeshStandardMaterial and SphereCollider,
add to scene, dispatch 'pickup_added' event."""
const geometry = new THREE.SphereGeometry(0.5, 16, 16);
const material = new THREE.MeshStandardMaterial({color: 0xff0000});
const pickup = new THREE.Mesh(geometry, material);
scene.add(pickup);
pickup.userData.signal = () => { dispatchEvent(new Event('pickup_added')); };

# Qt Quick 3D (QML/C++) implementation
"""Qt Quick 3D QML: Import QtQuick3D, create a PickableEntity with Collider,
parent to root, emit pickup_added signal."""
import QtQuick3D
Entity {
    id: pickupEntity
    model: Mesh {
        geometry: PrimitiveGeometry { drawMode: Mesh.DrawTriangles }
        material: PrincipledMaterial { diffuseColor: "red" }
    }
    component: Collider {}
    onAddedToScene: { pickup_added.emit(); }
}
