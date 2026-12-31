// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The phone's bar with its pull-down panel. The window is as high as the bar and grows to the screen's height while
// the panel is out (BarManager follows PhoneShade::tall); the bar itself stays the same at the top.
Item {
    id: root
    property alias barHeight: bar.barHeight
    property alias barEdge: bar.barEdge
    property alias outputName: bar.outputName
    property alias safeAreaLeft: bar.safeAreaLeft
    property alias safeAreaTop: bar.safeAreaTop
    property alias safeAreaRight: bar.safeAreaRight
    property alias phoneProfile: bar.phoneProfile
    property alias content: panel.content
    required property var shade

    implicitWidth: bar.implicitWidth
    implicitHeight: bar.implicitHeight

    PhoneShade {
        id: panel
        objectName: "phoneShade"
        anchors.fill: parent
        shade: root.shade
        barHeight: bar.height
    }
    Bar {
        id: bar
        width: parent.width
        shade: root.shade
    }

    // One finger, up or down, from anywhere in the window. A tap goes to what lies under it; from 12 px on the way
    // is a pull and what lies under it lets go.
    DragHandler {
        id: drag
        target: null
        xAxis.enabled: false
        dragThreshold: 12
        acceptedDevices: PointerDevice.TouchScreen
        grabPermissions: PointerHandler.CanTakeOverFromAnything | PointerHandler.ApprovesTakeOverByAnything
        property real speed: 0
        property double speedAt: 0
        function moved() {
            speed = centroid.velocity.y
            speedAt = Date.now()
            root.shade.move(centroid.position.x, centroid.position.y)
        }
        onActiveChanged: {
            if (active) {
                root.shade.begin(centroid.pressPosition.x, centroid.pressPosition.y, panel.shown)
                moved()
            } else {
                root.shade.end(Date.now() - speedAt <= 80 ? speed : 0)  // a finger that rested first did not flick
            }
        }
        onCentroidChanged: if (active) moved()
    }
}
