// SPDX-License-Identifier: AGPL-3.0-or-later
// Before there is a reading: loading (shapes of what is coming), refused, offline or failed.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Activity 1.0

Item {
    id: root
    property var eng
    readonly property bool loading: eng.phase === ActivityEngine.Loading
    readonly property string kind: eng.errorKind

    ColumnLayout {
        objectName: "loading"
        visible: root.loading
        anchors { fill: parent; margins: Look.isCompact(Window.width) ? Look.space4 : Look.space6 }
        spacing: Look.space4
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("Loading activity")
        RowLayout {
            spacing: Look.space4
            Skeleton { implicitWidth: Look.discHead; implicitHeight: Look.discHead; radius: width / 2 }
            Column {
                spacing: Look.space2
                Skeleton { width: 160; height: 22 }
                Skeleton { width: 240; height: 14 }
            }
        }
        Repeater {
            model: 5
            Skeleton { Layout.fillWidth: true; implicitHeight: Look.chartHeight + Look.space4; radius: Look.radiusCard }
        }
        Item { Layout.fillHeight: true }
    }
    ColumnLayout {
        objectName: "unavailable"
        visible: !root.loading
        anchors.centerIn: parent
        width: Math.min(parent.width - 2 * Look.space5, 420)
        spacing: Look.space4
        EmptyState {
            Layout.fillWidth: true
            glyph: root.kind === "refused" ? "lock" : root.kind === "offline" ? "wifi-off" : "alert"
            tone: "warning"
            title: root.kind === "refused" ? qsTr("Activity is not open to this account")
                 : root.kind === "offline" ? qsTr("Can't reach the controller") : qsTr("Activity data unavailable")
            detail: root.eng.errorText
        }
        PillButton {
            big: true
            glyph: "refresh"
            text: qsTr("Try again")
            Layout.alignment: Qt.AlignHCenter
            onClicked: root.eng.refresh()
        }
    }
}
