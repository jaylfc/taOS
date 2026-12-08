"""Task 06: Add a GDScript/C#/JavaScript module.

Measure: time to complete (seconds), lines of script added.
Engine-agnostic structured operation: add a new script module
with an initialization function and one exposed API call.
"""
TASK_NUMBER = 6
TASK_NAME = "add script"
SUCCESS_MARKER = "script_added"
SKIP_REASON = None

# Godot (GDScript) implementation
"""Godot GDScript: Create a new script file MyScript.gd with _ready() and exposed call()."""
func _ready():
    pass
export var api_value = "hello"
func exposed_call(): return api_value

# three.js (JavaScript) implementation
"""three.js JS: Create a new module file myScript.js with init() and one exposed API call."""
function addScript() {
    const scriptContent = `
function init() {
    apiValue = "hello";
}
function exposedCall() { return apiValue; }
`;
    require('fs').writeFileSync('myScript.js', scriptContent);
    dispatchEvent(new Event('script_added'));
}

// Qt Quick 3D (QML/C++) implementation
"""Qt Quick 3D QML: Create a new QML module file MyScript.qml with init() and exposed API call."""
import QtQuick
Entity {
    id: newScript
    property string apiValue: "hello"
    function exposedCall(): return apiValue;
}
