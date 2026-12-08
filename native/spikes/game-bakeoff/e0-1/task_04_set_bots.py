"""Task 04: Set the number of bots in the game.

Measure: time to complete (seconds), bot count configured.
Engine-agnostic structured operation: configure bot count,
assign starting positions, and verify bot spawning.
"""
TASK_NUMBER = 4
TASK_NAME = "set bots"
SUCCESS_MARKER = "bots_configured"
SKIP_REASON = None

# Godot (GDScript) implementation
"""Godot GDScript: Set bot_count autoload, assign random spawn positions, verify bot nodes."""
func set_bots(count):
    bot_count = count
    for i in range(count):
        var bot = Bot {}
        bot.randomize_start_position()
        add_child(bot)
    verify_bots_configured()

# three.js (JavaScript) implementation
"""three.js JS: Set botCount variable, spawn bot meshes at random positions, verify bot meshes."""
function setBots(count) {
    botCount = count;
    bots = [];
    for (let i = 0; i < count; i++) {
        const bot = new THREE.Mesh(
            new THREE.SphereGeometry(0.2, 8, 8),
            new THREE.MeshBasicMaterial({color: 0x00ff00})
        );
        bot.position.set(Math.random()-0.5, Math.random()-0.5, Math.random()-0.5);
        scene.add(bot);
        bots.push(bot);
    }
    verifyBotsConfigured();
}

// Qt Quick 3D (QML/C++) implementation
"""Qt Quick 3D QML: Set botCount property, create bot entities with positions, verify."""
BotEntity {
    id: botsRoot
    property int botCount: count
    onBotsConfigured: { dispatchEvent(new Event('bots_configured')); }
    Repeater {
        model: Bot {}
        delegate: Bot {
            position: QtVector3D { x: Math.random(); y: Math.random(); z: Math.random() }
        }
    }
}
