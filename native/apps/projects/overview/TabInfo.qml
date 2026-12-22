// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The Overview tab. It shows only once `ready` is true.
QtObject {
    readonly property string id: "overview"
    property string title: qsTr("Overview")
    property string glyph: "home"
    property int order: 0
    property bool ready: false
    property url page: Qt.resolvedUrl("OverviewTab.qml")
}
