import QtQuick
import QtQuick.Window

Window {
    id: win
    width: 360
    height: 600
    visible: true
    title: "Shape panel spike (QML)"
    color: "#1a1d24"

    // Pass bridgeUrl via: qml6 -e '...' or environment; default matches Godot bridge.
    property string bridge: Qt.application.arguments.length > 1 ? Qt.application.arguments[Qt.application.arguments.length - 1] : "ws://127.0.0.1:9876"

    ShapePanel {
        anchors.fill: parent
        bridgeUrl: win.bridge
    }
}
