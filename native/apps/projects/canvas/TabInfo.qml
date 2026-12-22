// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The Canvas tab. It shows only once `ready` is true.
QtObject {
    readonly property string id: "canvas"
    property string title: qsTr("Canvas")
    property string glyph: "palette"
    property int order: 40
    property bool ready: false
    property url page: Qt.resolvedUrl("CanvasTab.qml")
}
