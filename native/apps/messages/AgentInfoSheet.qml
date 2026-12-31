// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Who an agent is: name, handle, state, framework and model, as far as the controller says.
C.Popup {
    id: root
    objectName: "agentInfo"
    required property var engine
    property var info: ({})
    readonly property var facts: [
        { label: qsTr("Handle"), value: info.handle ? "@" + info.handle : "" },
        { label: qsTr("State"), value: info.state ? info.state.charAt(0).toUpperCase() + info.state.slice(1) : "" },
        { label: qsTr("Framework"), value: info.framework || "" },
        { label: qsTr("Model"), value: info.model || "" }
    ].filter(f => f.value !== "")
    function show(agent) { info = engine.agentInfo(agent); open() }

    modal: true
    focus: true
    padding: Look.space4
    width: Math.min(360, parent ? parent.Window.width - 24 : 360)
    anchors.centerIn: C.Overlay.overlay
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    onOpened: closeButton.forceActiveFocus(Qt.TabFocusReason)
    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: Rectangle { color: Look.ground; radius: Look.radiusCard; border.width: 1; border.color: Look.hairline }
    contentItem: ColumnLayout {
        spacing: Look.space3
        TaosText {
            objectName: "agentInfoName"
            Layout.fillWidth: true
            text: root.info.name || ""
            font.pixelSize: Look.cardTitle
            font.weight: Font.DemiBold
            wrapMode: Text.Wrap
            Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
        }
        Repeater {
            model: root.facts
            RowLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: Look.space3
                Accessible.role: Accessible.StaticText
                Accessible.name: modelData.label + ": " + modelData.value
                TaosText { Layout.preferredWidth: 90; Layout.alignment: Qt.AlignTop; text: modelData.label; color: Look.textSecondary; font.pixelSize: Look.line }
                TaosText { Layout.fillWidth: true; text: modelData.value; font.pixelSize: Look.line; wrapMode: Text.WrapAnywhere }
            }
        }
        TaosButton {
            id: closeButton
            objectName: "agentInfoClose"
            Layout.alignment: Qt.AlignRight
            text: qsTr("Close")
            onClicked: root.close()
        }
    }
}
