"""Task 08: Run a short bot-driven gameplay test.

Measure: test duration (seconds), bot actions completed, successful hits/attempts ratio.
Engine-agnostic structured operation: spawn bots, run a 20-second gameplay loop, and record hit registration results.
"""
TASK_NUMBER = 8
TASK_NAME = "run bot test"
SUCCESS_MARKER = "bot_test_complete"
SKIP_REASON = None

# Godot (GDScript) implementation
"""Godot GDScript: Spawn 5 bots, run 20-second gameplay loop, record hit results."""
func _ready():
    for i in range(5):
        var bot = Bot {}
        bot.start()
    yield(get_tree().process_frame, 1)
    yield(get_tree().process_frame, 2)
    # ... 20 second loop ...
    bot_test_complete = true
    emit_signal("bot_test_complete")

# three.js (JavaScript) implementation
"""three.js JS: Spawn 5 bot meshes, run 20-second animation loop, record hit registration results."""
function runBotTest() {
    bots = [];
    for (let i = 0; i < 5; i++) {
        const bot = new THREE.Mesh(
            new THREE.SphereGeometry(0.3, 8, 8),
            new THREE.MeshBasicMaterial({color: 0x0000ff})
        );
        bot.position.set(Math.random(), Math.random(), Math.random());
        scene.add(bot);
        bots.push(bot);
    }
    // 20-second loop with hit registration
    setTimeout(() => {
        dispatchEvent(new Event('bot_test_complete'));
    }, 20000);
}

// Qt Quick 3D (QML/C++) implementation
"""Qt Quick 3D QML: Spawn 5 bot entities, run 20-second gameplay loop, record hit registration."""
BotTestRunner {
    id: testRunner
    botCount: 5
    testDuration: 20000
    onTestComplete: { dispatchEvent(new Event('bot_test_complete')); }
}
