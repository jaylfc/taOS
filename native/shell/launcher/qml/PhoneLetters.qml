// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Launcher

// The letter rail beside the phone's list of all apps: one control as wide as a finger. A tap or a drag jumps to the
// letter under the finger; a pale letter has no apps and jumps to the next one that has.
Item {
    id: rail
    objectName: "letterRail"
    readonly property var letters: "ABCDEFGHIJKLMNOPQRSTUVWXYZ#".split("")
    readonly property real step: height / letters.length
    property int at: -1               // the letter last jumped to
    signal jump(int row)
    function go(i) {
        const n = Math.max(0, Math.min(letters.length - 1, i));
        if (n === at) return;
        at = n;
        jump(Launcher.menu.rowForLetter(letters[n]));
    }
    function walk(by) {               // a screen reader steps over the letters without apps
        for (let i = at + by; i >= 0 && i < letters.length; i += by)
            if (Launcher.menu.hasLetter(letters[i])) { go(i); return; }
    }
    onVisibleChanged: at = -1

    Accessible.role: Accessible.Slider
    Accessible.name: at < 0 ? qsTr("Jump to a letter") : qsTr("Jump to a letter, %1").arg(letters[at])
    Accessible.focusable: true
    Accessible.onIncreaseAction: rail.walk(1)
    Accessible.onDecreaseAction: rail.walk(-1)

    Repeater {
        model: rail.letters
        delegate: Text {
            required property int index
            required property string modelData
            // asked again whenever the list changes
            readonly property bool present: { Launcher.menu.allCount; Launcher.menu.sort; return Launcher.menu.hasLetter(modelData); }
            y: index * rail.step
            width: rail.width; height: rail.step
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            text: modelData
            color: Style.text
            opacity: present ? 1 : 0.35
            font.family: Style.fontStack
            font.pixelSize: Math.max(8, Math.min(Style.fontSize - 1, Math.floor(rail.step * 0.8)))
            font.weight: rail.at === index ? Font.Bold : Font.Medium
            Accessible.ignored: true
        }
    }
    MouseArea {
        anchors.fill: parent
        preventStealing: true
        onPressed: (e) => { rail.at = -1; rail.go(Math.floor(e.y / rail.step)); }
        onPositionChanged: (e) => rail.go(Math.floor(e.y / rail.step))
        Accessible.ignored: true
    }
}
