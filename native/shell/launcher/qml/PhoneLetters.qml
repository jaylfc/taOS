// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Launcher

// The letter rail beside the phone's list of all apps: one control as wide as a finger (48 px). A tap or a drag jumps
// to the letter under the finger and shows a large floating letter bubble beside the rail; a pale letter has no apps
// and jumps to the next one that has.
Item {
    id: rail
    objectName: "letterRail"
    readonly property var letters: "ABCDEFGHIJKLMNOPQRSTUVWXYZ#".split("")
    readonly property real step: height / letters.length
    property int at: -1               // the letter last jumped to
    property bool holding: false
    property string activeLetter: ""
    property real bubbleY: 0
    signal jump(int row)

    function go(i) {
        const n = Math.max(0, Math.min(letters.length - 1, i));
        const row = Launcher.menu.rowForLetter(letters[n]);
        const resolved = row >= 0 ? Launcher.menu.letterForRow(row) : letters[n];
        bubbleY = Math.max(0, Math.min(rail.height - bubble.height, (n + 0.5) * rail.step - bubble.height / 2));
        activeLetter = resolved !== "" ? resolved : letters[n];
        if (n === at) return;
        at = n;
        if (row >= 0) jump(row);
    }
    function walk(by) {               // a screen reader steps over the letters without apps
        for (let i = at + by; i >= 0 && i < letters.length; i += by)
            if (Launcher.menu.hasLetter(letters[i])) { go(i); return; }
    }
    onVisibleChanged: { at = -1; holding = false; activeLetter = ""; }

    Accessible.role: Accessible.Slider
    Accessible.name: at < 0 ? qsTr("Jump to a letter") : qsTr("Jump to a letter, %1").arg(activeLetter !== "" ? activeLetter : letters[at])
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

    Rectangle {
        id: bubble
        visible: rail.holding && rail.activeLetter !== ""
        x: -width - Style.space(12)
        y: rail.bubbleY
        width: Style.space(64)
        height: Style.space(64)
        radius: width / 2
        color: Style.raised
        border.width: Math.max(1, Style.borderWidth)
        border.color: Style.hairline
        Accessible.ignored: true
        Text {
            objectName: "letterBubble"
            anchors.centerIn: parent
            text: rail.activeLetter
            color: Style.text
            font.family: Style.fontStack
            font.pixelSize: Math.round(Style.fontSize * 2.1)
            font.weight: Font.Bold
            Accessible.ignored: true
        }
    }

    MouseArea {
        anchors.fill: parent
        preventStealing: true
        onPressed: (e) => { rail.holding = true; rail.at = -1; rail.go(Math.floor(e.y / rail.step)); }
        onPositionChanged: (e) => { if (rail.holding) rail.go(Math.floor(e.y / rail.step)); }
        onReleased: { rail.holding = false; }
        onCanceled: { rail.holding = false; }
        Accessible.ignored: true
    }
}
