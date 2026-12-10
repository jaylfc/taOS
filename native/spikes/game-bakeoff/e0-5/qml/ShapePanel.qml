import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtWebSockets

// E0-5 spike: a QML "Shape" panel (outline + properties) that drives a
// live scene over a local WebSocket. The same panel works with the
// native-runtime bridge and the web-canvas bridge because both speak the same
// tiny JSON protocol (see ../shared/protocol.md).
Item {
    id: root
    width: 320
    height: 540

    property url bridgeUrl: "ws://127.0.0.1:9876"
    property string statusText: "Connecting..."
    property bool statusOk: false
    property var shapes: []
    property string selectedId: ""
    property var selectedShape: null

    function send(obj) {
        if (socket.status === WebSocket.Open)
            socket.sendTextMessage(JSON.stringify(obj))
    }

    function refreshSelected() {
        var found = null
        for (var i = 0; i < shapes.length; i++) {
            if (shapes[i].id === selectedId) { found = shapes[i]; break }
        }
        if (!found && shapes.length > 0) {
            found = shapes[0]
            selectedId = found.id
        }
        selectedShape = found
    }

    function selectShape(id) {
        selectedId = id
        refreshSelected()
        send({ op: "select", id: id })
    }

    function setProp(prop, value) {
        if (!selectedId) return
        send({ op: "set", id: selectedId, prop: prop, value: value })
    }

    WebSocket {
        id: socket
        url: root.bridgeUrl
        active: true
        onStatusChanged: {
            if (status === WebSocket.Open) {
                root.statusText = "Connected to scene bridge"
                root.statusOk = true
                send({ op: "list" })
            } else if (status === WebSocket.Connecting) {
                root.statusText = "Connecting..."
                root.statusOk = false
            } else if (status === WebSocket.Error) {
                root.statusText = "Bridge error"
                root.statusOk = false
            } else if (status === WebSocket.Closed) {
                root.statusText = "Disconnected. Retrying..."
                root.statusOk = false
                reconnectTimer.restart()
            }
        }
        onTextMessageReceived: function(message) {
            var msg = JSON.parse(message)
            if (msg.op === "scene") {
                root.shapes = msg.shapes || []
                if (msg.selected !== undefined && msg.selected !== "")
                    root.selectedId = msg.selected
                refreshSelected()
            } else if (msg.op === "error") {
                root.statusText = msg.message
                root.statusOk = false
            }
        }
    }

    Timer {
        id: reconnectTimer
        interval: 1000
        repeat: false
        onTriggered: socket.active = true
    }

    Rectangle {
        anchors.fill: parent
        color: "#1a1d24"

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 56
                color: "transparent"
                Column {
                    anchors.fill: parent
                    anchors.margins: 14
                    spacing: 4
                    Text { text: "Shape"; color: "#e8eaee"; font.pixelSize: 13; font.bold: true }
                    Text { text: "Outline + properties (drives live scene)"; color: "#9aa3b2"; font.pixelSize: 11 }
                }
            }

            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: "#2a2f3a" }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 150
                color: "transparent"
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 14
                    spacing: 8
                    Text { text: "OUTLINE"; color: "#9aa3b2"; font.pixelSize: 11; font.bold: true }
                    ListView {
                        id: outline
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        model: root.shapes
                        spacing: 4
                        delegate: Rectangle {
                            required property var modelData
                            width: outline.width
                            height: 32
                            radius: 6
                            color: modelData.id === root.selectedId ? "#1f2d3a" : (ma.containsMouse ? "#232833" : "transparent")
                            border.color: modelData.id === root.selectedId ? "#2e5f7a" : "transparent"
                            Row {
                                anchors.verticalCenter: parent.verticalCenter
                                anchors.left: parent.left
                                anchors.leftMargin: 8
                                spacing: 6
                                Text { text: modelData.name; color: "#e8eaee"; font.pixelSize: 13 }
                                Text { text: modelData.type; color: "#9aa3b2"; font.pixelSize: 11 }
                            }
                            MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; onClicked: root.selectShape(modelData.id) }
                        }
                    }
                }
            }

            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: "#2a2f3a" }

            Rectangle {
                Layout.fillWidth: true
                Layout.fillHeight: true
                color: "transparent"
                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: 14
                    spacing: 8
                    Text { text: "PROPERTIES"; color: "#9aa3b2"; font.pixelSize: 11; font.bold: true }

                    ScrollView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        clip: true
                        Column {
                            width: parent ? parent.width : 280
                            spacing: 8
                            visible: root.selectedShape !== null

                            RowLayout {
                                width: parent.width
                                spacing: 8
                                Text { text: "Name"; color: "#9aa3b2"; font.pixelSize: 11; Layout.preferredWidth: 64 }
                                TextField {
                                    Layout.fillWidth: true
                                    text: root.selectedShape ? root.selectedShape.name : ""
                                    color: "#e8eaee"; placeholderTextColor: "#9aa3b2"
                                    background: Rectangle { color: "#111318"; radius: 6; border.color: "#2a2f3a" }
                                    onEditingFinished: root.setProp("name", text)
                                }
                            }

                            Repeater {
                                model: [
                                    { label: "Position", prop: "position" },
                                    { label: "Rotation", prop: "rotation" },
                                    { label: "Scale", prop: "scale" }
                                ]
                                delegate: RowLayout {
                                    required property var modelData
                                    width: parent.width
                                    spacing: 8
                                    property string propName: modelData.prop
                                    Text { text: modelData.label; color: "#9aa3b2"; font.pixelSize: 11; Layout.preferredWidth: 64 }
                                    Repeater {
                                        model: ["x", "y", "z"]
                                        delegate: TextField {
                                            required property string modelData
                                            property string axis: modelData
                                            Layout.fillWidth: true
                                            text: {
                                                var s = root.selectedShape
                                                if (!s) return ""
                                                return String(s[propName][axis])
                                            }
                                            color: "#e8eaee"; placeholderTextColor: "#9aa3b2"
                                            validator: DoubleValidator {}
                                            background: Rectangle { color: "#111318"; radius: 6; border.color: "#2a2f3a" }
                                            onEditingFinished: root.setProp(propName + "." + axis, Number(text))
                                        }
                                    }
                                }
                            }

                            RowLayout {
                                width: parent.width
                                spacing: 8
                                Text { text: "Color"; color: "#9aa3b2"; font.pixelSize: 11; Layout.preferredWidth: 64 }
                                TextField {
                                    Layout.fillWidth: true
                                    text: root.selectedShape ? root.selectedShape.color : ""
                                    color: "#e8eaee"; placeholderTextColor: "#9aa3b2"
                                    background: Rectangle { color: "#111318"; radius: 6; border.color: "#2a2f3a" }
                                    onEditingFinished: root.setProp("color", text)
                                }
                            }
                        }
                    }

                    Text {
                        visible: root.selectedShape === null
                        text: "Select a shape."
                        color: "#9aa3b2"; font.pixelSize: 12
                    }
                }
            }

            Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: "#2a2f3a" }

            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 36
                color: "transparent"
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.left: parent.left
                    anchors.leftMargin: 14
                    text: root.statusText
                    color: root.statusOk ? "#7dd97d" : "#f28b82"
                    font.pixelSize: 11
                }
            }
        }
    }
}
