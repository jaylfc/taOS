// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Where the person is: Files, then each folder. Every step but the last is a button. A long path keeps its end in
// view; on a phone a Back button comes first.
RowLayout {
    id: root
    required property var engine
    property bool narrow: false
    spacing: Look.space1
    readonly property int bar: narrow ? Look.minHit : 34
    Layout.preferredHeight: bar
    Layout.maximumHeight: bar

    TaosButton {
        objectName: "filesUp"
        visible: root.narrow && root.engine.path !== ""
        glyph: "chevron-left"; variant: "ghost"
        implicitWidth: Look.minHit; implicitHeight: Look.minHit
        accessibleName: qsTr("Back to the folder above")
        onClicked: root.engine.up()
    }
    ListView {
        id: trail
        objectName: "filesCrumbs"
        Layout.fillWidth: true
        Layout.fillHeight: true
        orientation: ListView.Horizontal
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        model: root.engine.crumbs
        onCountChanged: Qt.callLater(positionViewAtEnd)
        onContentWidthChanged: Qt.callLater(positionViewAtEnd)
        onWidthChanged: Qt.callLater(positionViewAtEnd)
        delegate: Row {
            id: crumb
            required property var modelData
            required property int index
            readonly property bool last: index === trail.count - 1
            height: trail.height
            spacing: 0
            Glyph { visible: crumb.index > 0; anchors.verticalCenter: parent.verticalCenter
                    name: "chevron-right"; size: 14; stroke: 1.8; color: Look.textTertiary }
            C.AbstractButton {
                id: step
                objectName: crumb.index === 0 ? "crumb-root" : "crumb-" + crumb.modelData.name
                height: parent.height
                leftPadding: Look.space2; rightPadding: Look.space2
                enabled: !crumb.last
                focusPolicy: crumb.last ? Qt.NoFocus : Qt.StrongFocus
                hoverEnabled: true
                Accessible.role: crumb.last ? Accessible.Heading : Accessible.Button
                Accessible.name: crumb.last ? crumb.modelData.name : qsTr("Go to %1").arg(crumb.modelData.name)
                Accessible.onPressAction: clicked()
                Keys.onReturnPressed: clicked()
                onClicked: root.engine.openFolder(crumb.modelData.path)
                background: Rectangle {
                    anchors.verticalCenter: parent.verticalCenter
                    height: 30; radius: Look.radiusControl
                    color: step.down ? Look.pressed : step.hovered && !crumb.last ? Look.hover : "transparent"
                    border.width: step.visualFocus ? 2 : 0
                    border.color: Look.focusRing
                }
                contentItem: TaosText {
                    text: crumb.modelData.name
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideMiddle
                    width: Math.min(implicitWidth, 260)
                    font.pixelSize: crumb.last ? Look.cardTitle : Look.body
                    font.weight: crumb.last ? Font.DemiBold : Font.Medium
                    color: crumb.last ? Look.text : Look.textSecondary
                }
                HoverHandler { enabled: !crumb.last; cursorShape: Qt.PointingHandCursor }
            }
        }
    }
}
