// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The Lists tab. It shows only once `ready` is true.
QtObject {
    readonly property string id: "lists"
    property string title: qsTr("Lists")
    property string glyph: "checks"
    property int order: 50
    property bool ready: false
    property url page: Qt.resolvedUrl("ListsTab.qml")
}
