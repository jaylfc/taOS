// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The Routines tab. It shows only once `ready` is true.
QtObject {
    readonly property string id: "routines"
    property string title: qsTr("Routines")
    property string glyph: "refresh"
    property int order: 70
    property bool ready: false
    property url page: Qt.resolvedUrl("RoutinesTab.qml")
}
