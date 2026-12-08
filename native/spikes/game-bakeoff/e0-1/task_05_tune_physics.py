"""Task 05: Tune physics parameters for the game.

Measure: time to complete (seconds), parameter changes recorded.
Engine-agnostic structured operation: adjust mass, friction,
and restitution values for the physics bodies in the scene.
"""
TASK_NUMBER = 5
TASK_NAME = "tune physics"
SUCCESS_MARKER = "physics_tuned"
SKIP_REASON = None

# Godot (GDScript) implementation
"""Godot GDScript: Adjust mass, friction, and restitution on PhysicsBody nodes."""
func tune_physics():
    for body in physics_bodies:
        body.mass = 1.0
        body.friction = 0.5
        body.restitution = 0.3
    physics_tuned = true
    emit_signal("physics_tuned")

# three.js (JavaScript) implementation
"""three.js JS: Adjust mass, friction, and restitution on physics bodies using CANNON.js or settings."""
function tunePhysics() {
    physicsWorld.broadphase = new THREE.NaiveBroadphase();
    for (let body of physicsBodies) {
        body.mass = 1.0;
        body.friction = 0.5;
        body.restitution = 0.3;
    }
    dispatchEvent(new Event('physics_tuned'));
}

// Qt Quick 3D (QML/C++) implementation
"""Qt Quick 3D QML: Adjust mass, friction, and restitution on PrincipledMaterial physics settings."""
Entity {
    id: physicsConfig
    component: PhysicsWorld {
        gravity: QtVector3D { x: 0; y: -9.81; z: 0 }
        mass: 1.0
        friction: 0.5
        restitution: 0.3
    }
    onPhysicsTuned: { dispatchEvent(new Event('physics_tuned')); }
}
