// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The phone's pull-down panel, under the bar. It draws what the engine (phoneshade.h) decides: under the finger while
// one holds it, else on its way to where it belongs.
Item {
    id: root
    required property var shade
    required property int barHeight
    property Component content: null        // what the panel shows
    readonly property bool scrolls: inside.item !== null && inside.item.scrolls === true  // its list takes the finger
    readonly property bool held: inside.item !== null && inside.item.held === true        // a slider does
    property real shown: 0                  // 0 closed, 1 first step, 2 full: where the panel is drawn now
    readonly property real panelHeight: shown <= 1
        ? shown * shade.stepHeight
        : shade.stepHeight + (shown - 1) * (shade.fullHeight - shade.stepHeight)

    visible: shown > 0

    function follow() {
        run.stop()
        if (shade.following) {
            shown = shade.progress
        } else if (shade.instant || Theme.reduceMotion || shown === shade.progress) {
            shown = shade.progress
            shade.settled()
        } else {
            run.to = shade.progress
            run.start()
        }
    }
    Component.onCompleted: follow()
    Connections {
        target: root.shade
        function onChanged() { root.follow() }
    }
    NumberAnimation {
        id: run
        target: root
        property: "shown"
        duration: 180
        easing.type: Easing.OutCubic
        onFinished: root.shade.settled()
    }
    Shortcut {
        sequence: "Escape"
        enabled: root.shade.tall
        onActivated: root.shade.close()
    }

    Rectangle {
        objectName: "shadeScrim"
        anchors.fill: parent
        color: Theme.scrim
        opacity: Math.min(1, root.shown)
        Accessible.role: Accessible.Button
        Accessible.name: qsTr("Close the panel")
        Accessible.onPressAction: root.shade.close()
        MouseArea { anchors.fill: parent; onClicked: root.shade.close() }
    }
    Item {
        id: panel
        objectName: "shadePanel"
        x: 8
        y: root.barHeight
        width: parent.width - 16
        height: root.panelHeight
        Accessible.role: Accessible.Pane
        Accessible.name: qsTr("Quick panel")

        MouseArea { anchors.fill: parent }  // a tap on the panel is not a tap beside it
        Rectangle {   // solid: a shadow or live glass would be painted again at every movement of the finger
            anchors.fill: parent
            radius: Math.min(height / 2, Math.round(28 * Theme.radiusScale))
            color: Theme.surface
            border.width: Theme.borderWidth
            border.color: Theme.glassStroke
        }
        Item {
            anchors.fill: parent
            anchors.margins: 16
            anchors.bottomMargin: 24
            clip: true
            Loader {
                id: inside
                anchors.fill: parent
                sourceComponent: root.content
            }
        }
        Rectangle {
            objectName: "shadeHandle"
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 10
            width: 40
            height: 4
            radius: 2
            color: Theme.textSecondary
            visible: panel.height > 24
        }
    }
}
