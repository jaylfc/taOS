// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The Files tab. It shows only once `ready` is true.
QtObject {
    readonly property string id: "files"
    property string title: qsTr("Files")
    property string glyph: "hard-drive"
    property int order: 30
    property bool ready: false
    property url page: Qt.resolvedUrl("FilesTab.qml")
}
