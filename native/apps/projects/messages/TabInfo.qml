// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The Messages tab. It shows only once `ready` is true.
QtObject {
    readonly property string id: "messages"
    property string title: qsTr("Messages")
    property string glyph: "message"
    property int order: 20
    property bool ready: false
    property url page: Qt.resolvedUrl("MessagesTab.qml")
}
