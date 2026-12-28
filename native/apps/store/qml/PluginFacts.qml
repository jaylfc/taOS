// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// A taOS plugin: where it shows up and what it asks for.
ColumnLayout {
    id: root
    property var e: ({})
    property bool known: false
    visible: root.known && root.e.kind === "desktopplugin"
    objectName: "pluginFacts"
    Layout.fillWidth: true
    spacing: 6
    TaosText { visible: !!root.e.notice; objectName: "pluginNotice"; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.warning
               text: root.e.notice ? root.e.notice : "" }
    TaosText { text: qsTr("Adds to"); font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textSecondary
               font.capitalization: Font.AllUppercase; font.letterSpacing: 0.6
               Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
    Repeater {
        model: root.e.extensionPoints ? root.e.extensionPoints : []
        delegate: TaosText { required property var modelData; objectName: "pluginPoint"; Layout.fillWidth: true; wrapMode: Text.Wrap
                             text: "•  " + modelData.label }
    }
    TaosText { text: qsTr("Asks for"); font.pixelSize: Look.small; font.weight: Font.DemiBold; color: Look.textSecondary
               font.capitalization: Font.AllUppercase; font.letterSpacing: 0.6; topPadding: 6
               Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
    Repeater {
        model: root.e.grants ? root.e.grants : []
        delegate: ColumnLayout {
            required property var modelData
            objectName: "pluginGrant"
            Layout.fillWidth: true
            spacing: 0
            TaosText { text: modelData.label; font.weight: Font.DemiBold }
            TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.textSecondary; text: modelData.why }
        }
    }
    TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.textSecondary; topPadding: 6
               text: root.e.runtimeText ? root.e.runtimeText : "" }
    TaosText { objectName: "pluginSignature"; Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.textSecondary
               text: root.e.signatureText ? root.e.signatureText : "" }
}
