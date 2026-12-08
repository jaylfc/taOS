"""Task 07: Configure input mappings for the game.

Measure: time to complete (seconds), input actions defined.
Engine-agnostic structured operation: define keyboard,
gamepad, and touch input mappings for movement, jump, and action.
"""
TASK_NUMBER = 7
TASK_NAME = "configure input"
SUCCESS_MARKER = "input_configured"
SKIP_REASON = None

# Godot (GDScript) implementation
"""Godot GDScript: Define InputMap actions: ui_left, ui_right, ui_up, ui_down, ui_accept, ui_cancel."""
func _ready():
    InputMap.action_add_ui_accept("ui_accept")
    InputMap.action_add_ui_cancel("ui_cancel")
    InputMap.action_map_key("ui_accept", "UI_ACCEPT")
    InputMap.action_map_key("ui_cancel", "UI_CANCEL")
    input_configured = true
    emit_signal("input_configured")

# three.js (JavaScript) implementation
"""three.js JS: Define keyboard mappings in an InputMapper module for movement, jump, action."""
function configureInput() {
    const mapper = {
        keys: { 'ArrowLeft': 'left', 'ArrowRight': 'right', 'ArrowUp': 'up', 'ArrowDown': 'down',
                'Space': 'jump', 'Enter': 'action' },
        isActionPressed: function(action) { return keys[action] && keys[action].pressed; }
    };
    dispatchEvent(new Event('input_configured'));
}

// Qt Quick 3D (QML/C++) implementation
"""Qt Quick 3D QML: Define input mappings using QtQuick.Controls and TouchArea for movement, jump, action."""
InputMapping {
    id: inputMap
    action: "ui_left"; pattern: ["KeyA", "ArrowLeft"]
    action: "ui_right"; pattern: ["KeyD", "ArrowRight"]
    action: "ui_up"; pattern: ["KeyW", "ArrowUp"]
    action: "ui_down"; pattern: ["KeyS", "ArrowDown"]
    action: "ui_accept"; pattern: ["Space", "Enter"]
    action: "ui_jump"; pattern: ["KeyS", "ArrowUp"]
    onMappingChanged: { dispatchEvent(new Event('input_configured')); }
}
