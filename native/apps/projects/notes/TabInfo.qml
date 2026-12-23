// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The Notes tab. It shows only once `ready` is true.
QtObject {
    readonly property string id: "notes"
    property string title: qsTr("Notes")
    property string glyph: "pencil"
    property int order: 60
    property bool ready: false
    property url page: Qt.resolvedUrl("NotesTab.qml")
}
