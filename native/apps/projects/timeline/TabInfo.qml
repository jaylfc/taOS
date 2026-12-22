// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The Timeline tab. It shows only once `ready` is true.
QtObject {
    readonly property string id: "timeline"
    property string title: qsTr("Timeline")
    property string glyph: "clock"
    property int order: 100
    property bool ready: false
    property url page: Qt.resolvedUrl("TimelineTab.qml")
}
