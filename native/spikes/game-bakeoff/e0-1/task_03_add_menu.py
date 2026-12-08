"""Task 03: Add a menu to the game's UI.

Measure: time to complete (seconds), menu items added.
Engine-agnostic structured operation: add a main menu
with start, options, and quit entries, wired to engine APIs.
"""
TASK_NUMBER = 3
TASK_NAME = "add a menu"
SUCCESS_MARKER = "menu_added"
SKIP_REASON = None

# Godot (GDScript) implementation
"""Godot GDScript: Add CenterMenu with Start, Option, Quit buttons connected to engine APIs."""
func _ready():
    var menu = Control {}
    menu.size = Vector2(200, 200)
    var startBtn = Button {} .setup("Start")
    startBtn.pressed.connect(start_game)
    var optBtn = Button {} .setup("Options")
    optBtn.pressed.connect(show_options)
    var quitBtn = Button {} .setup("Quit")
    quitBtn.pressed.connect(get_tree().quit)
    menu.add_child(startBtn)
    menu.add_child(optBtn)
    menu.add_child(quitBtn)
    add_child(menu)
    menu_added = true

# three.js (JavaScript) implementation
"""three.js JS: Create a HTML overlay with Start, Options, Quit buttons wired to API calls."""
function addMenu() {
    const menu = document.createElement('div');
    menu.style.position = 'absolute';
    menu.style.top = '50%';
    menu.style.left = '50%';
    menu.style.transform = 'translate(-50%, -50%)';
    menu.style.background = 'rgba(0,0,0,0.8)';
    menu.style.padding = '20px';
    menu.style.color = 'white';
    menu.style.borderRadius = '8px';
    const createBtn = (label, onClick) => {
        const btn = document.createElement('button');
        btn.innerText = label;
        btn.style.margin = '5px';
        btn.onclick = onClick;
        return btn;
    };
    menu.appendChild(createBtn('Start', () => { window.startGame(); dispatchEvent(new Event('menu_added')); }));
    menu.appendChild(createBtn('Options', () => { window.showOptions(); }));
    menu.appendChild(createBtn('Quit', () => { window.close(); }));
    document.body.appendChild(menu);
}

# Qt Quick 3D (QML/C++) implementation
"""Qt Quick 3D QML: Import QtQuick.Controls, add a MainMenu with Start/Options/Quit buttons."""
import QtQuick.Controls
import QtQuick3D
Entity {
    id: mainMenu
    width: 200; height: 200
    ColumnLayout {
        anchors.centerIn: parent
        Button { text: "Start"; onPressed: { startGame(); menu_added.emit(); } }
        Button { text: "Options"; onPressed: { showOptions(); } }
        Button { text: "Quit"; onPressed: { Qt.quit(); } }
    }
}
