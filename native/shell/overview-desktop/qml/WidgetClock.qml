// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.OverviewDesktop

// The time, the date and the weather from the login screen's local cache (no network from the desktop).
GlassCard {
    id: w
    widgetId: "clock"
    title: qsTr("Today")
    summary: Board.summaries["clock"] || ""
    property date now: new Date()
    Timer { interval: 1000; running: true; repeat: true; onTriggered: w.now = new Date() }

    Item {
        width: parent.width
        height: Math.max(timeCol.height, wx.height)
        Column {
            id: timeCol
            spacing: Math.round(2 * w.s)
            Label {
                role: "hero"
                text: Qt.formatTime(w.now, "HH:mm")
                Accessible.name: qsTr("Time %1").arg(text)
            }
            Label {
                role: "secondary"
                font.pixelSize: Style.fontSize + 2
                text: Qt.formatDate(w.now, "dddd d MMMM")
            }
        }
        // The weather sits at the right, level with the time.
        Column {
            id: wx
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.topMargin: Math.round(10 * w.s)
            width: Math.min(parent.width - timeCol.width - Math.round(16 * w.s), Math.round(340 * w.s))
            spacing: Math.round(4 * w.s)
            Row {
                visible: Weather.available
                anchors.right: parent.right
                spacing: Math.round(10 * w.s)
                WeatherIcon { width: Math.round(40 * w.s); height: width; icon: Weather.icon; anchors.verticalCenter: parent.verticalCenter }
                Label { role: "data"; font.pixelSize: Style.fontSize * 2; text: Weather.temperature; anchors.verticalCenter: parent.verticalCenter }
            }
            Label {
                visible: Weather.available
                anchors.right: parent.right
                horizontalAlignment: Text.AlignRight
                role: "secondary"
                text: Weather.condition + (Weather.place ? " · " + Weather.place : "")
            }
            Label {
                visible: !Weather.available
                width: parent.width
                horizontalAlignment: Text.AlignRight
                role: "secondary"
                text: qsTr("Weather not available")
            }
            Label {
                visible: !Weather.available
                width: parent.width
                horizontalAlignment: Text.AlignRight
                wrapMode: Text.WordWrap
                role: "caption"
                text: qsTr("Shown once this computer has a location.")
            }
        }
    }
}
