// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Shapes
import Taos.Dock

// A round button with one line drawing, for an action on an agent. Its words are its name for a screen reader and its
// tip for the pointer.
Rectangle {
    id: b
    property var panel: null
    property string kind: ""
    property string name: ""
    property string title: ""
    signal showMe()
    readonly property bool kbd: panel !== null && panel.curName === name && panel.curId === kind
    readonly property string label: panel ? panel.word(kind, title) : ""
    readonly property var paths: ({
        "pause": "M9 6v12M15 6v12",
        "resume": "M8 5l11 7-11 7z",
        "start": "M8 5l11 7-11 7z",
        "stop": "M7 7h10v10H7z",
        "message": "M4 5h16v11H10l-5 4v-4H4z",
        "open": "M13 5h6v6M19 5l-8 8M17 14v5H5V7h5"
    })
    objectName: "agentAction:" + name + ":" + kind
    width: 32; height: 32
    radius: 16
    opacity: enabled ? 1 : 0.4
    color: press.pressed ? Theme.pressed : press.containsMouse ? Theme.hover : Theme.surface
    border.width: kbd && panel.keys ? 2 : 0
    border.color: Theme.focusRing
    Accessible.role: Accessible.Button
    Accessible.name: label
    Accessible.focusable: true
    Accessible.onPressAction: if (enabled) panel.press(name, kind)
    onKbdChanged: if (kbd) { forceActiveFocus(); showMe() }
    Component.onCompleted: if (kbd) forceActiveFocus()
    Keys.onPressed: (e) => { panel.handle(e); e.accepted = true }

    Shape {
        anchors.centerIn: parent
        width: 24; height: 24
        scale: 0.7
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: Theme.text
            strokeWidth: 2
            fillColor: "transparent"
            capStyle: ShapePath.RoundCap
            joinStyle: ShapePath.RoundJoin
            PathSvg { path: b.paths[b.kind] || "" }
        }
    }
    MouseArea {
        id: press
        anchors.fill: parent
        hoverEnabled: true
        onClicked: b.panel.press(b.name, b.kind)
    }
    Rectangle {   // the tip: what the drawing means
        visible: press.containsMouse || (b.kbd && b.panel.keys)
        z: 5
        anchors.right: parent.right
        anchors.bottom: parent.top
        anchors.bottomMargin: 4
        width: tip.implicitWidth + 16
        height: tip.implicitHeight + 8
        radius: 8
        color: Theme.ground
        border.width: 1
        border.color: Theme.hairline
        Text {
            id: tip
            anchors.centerIn: parent
            text: b.label
            textFormat: Text.PlainText
            color: Theme.text
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize - 1
            Accessible.ignored: true
        }
    }
}
