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
    property url panelUrl: "qrc:/taos/quicksettings/qml/QsPhonePanel.qml"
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
        content: defaultPanel
    }
    Component {
        id: defaultPanel
        Loader {
            readonly property bool scrolls: item !== null && item.scrolls === true
            readonly property bool held: item !== null && item.held === true
            Component.onCompleted: setSource(root.panelUrl, { shade: root.shade })
        }
    }
    Bar {
        id: bar
        width: parent.width
        shade: root.shade
    }

    // One finger, up or down. A tap goes to what lies under it; from 12 px on the way is a pull and what lies under
    // it lets go.
    component Pull: DragHandler {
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
            root.shade.move(centroid.scenePosition.x, centroid.scenePosition.y)
        }
        onActiveChanged: {
            if (active) {
                root.shade.begin(centroid.scenePressPosition.x, centroid.scenePressPosition.y, panel.shown)
                moved()
            } else {
                root.shade.end(Date.now() - speedAt <= 80 ? speed : 0)  // a finger that rested first did not flick
            }
        }
        onCentroidChanged: if (active) moved()
    }
    // From anywhere in the window, but a list longer than the full panel keeps its own finger; then the foot of the
    // panel, where the handle is, still pulls it up.
    Pull { enabled: active || (!panel.held && (root.shade.progress < 2 || !panel.scrolls)) }
    Item {
        objectName: "shadeGrip"
        width: parent.width
        height: 48
        y: bar.height + panel.panelHeight - height + 8
        visible: grip.active || (root.shade.progress >= 2 && panel.scrolls)
        Pull { id: grip }
    }
}
