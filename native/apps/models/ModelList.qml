// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// The models of one provider: a search box, the first few, and the rest on request.
ColumnLayout {
    id: root
    property var models: []
    property string provider: ""
    property bool all: false
    readonly property int few: 4
    readonly property var found: {
        const q = search.text.trim().toLowerCase()
        return q === "" ? models : models.filter(m => m.toLowerCase().indexOf(q) >= 0)
    }
    onProviderChanged: { all = false; search.text = "" }
    spacing: Look.space3

    RowLayout {
        Layout.fillWidth: true
        TaosText {
            Layout.fillWidth: true
            text: qsTr("Models")
            font.pixelSize: Look.bodyLarge
            font.weight: Font.DemiBold
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        SearchField {
            id: search
            objectName: "modelSearch"
            visible: root.models.length > root.few
            Layout.preferredWidth: Look.isCompact(Window.width) ? 160 : 200
            placeholderText: qsTr("Search models")
            accessibleName: qsTr("Search models")
        }
    }
    CardGroup {
        Repeater {
            model: root.all ? root.found : root.found.slice(0, root.few)
            ColumnLayout {
                id: line
                required property string modelData
                required property int index
                Layout.fillWidth: true
                spacing: 0
                Rectangle { Layout.fillWidth: true; implicitHeight: 1; visible: line.index > 0; color: Look.hairline }
                TaosText {
                    Layout.fillWidth: true
                    Layout.minimumHeight: Look.minHit
                    verticalAlignment: Text.AlignVCenter
                    text: line.modelData
                    elide: Text.ElideMiddle
                    font.weight: Font.DemiBold
                    Accessible.ignored: false
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
            }
        }
        TaosText {
            objectName: "noModels"
            Layout.fillWidth: true
            Layout.minimumHeight: Look.minHit
            verticalAlignment: Text.AlignVCenter
            visible: root.found.length === 0
            text: root.models.length === 0 ? qsTr("No models listed") : qsTr("No model matches")
            color: Look.textSecondary
            Accessible.ignored: false
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }
        C.AbstractButton {
            id: more
            objectName: "showMore"
            TouchTarget {}
            Layout.fillWidth: true
            implicitHeight: Look.minHit
            visible: !root.all && root.found.length > root.few
            text: qsTr("Show %1 more").arg(root.found.length - root.few)
            focusPolicy: Qt.StrongFocus
            Accessible.role: Accessible.Button
            Accessible.name: text
            Accessible.onPressAction: clicked()
            Keys.onReturnPressed: clicked()
            onClicked: root.all = true
            background: Rectangle {
                color: "transparent"
                radius: Look.radiusControl
                border.width: more.visualFocus ? 2 : 0
                border.color: Look.focusRing
            }
            contentItem: TaosText {
                text: more.text
                verticalAlignment: Text.AlignVCenter
                font.weight: Font.DemiBold
                color: Look.accent
            }
            HoverHandler { cursorShape: Qt.PointingHandCursor }
        }
    }
}
