// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The Members tab. It shows only once `ready` is true.
QtObject {
    readonly property string id: "members"
    property string title: qsTr("Members")
    property string glyph: "users"
    property int order: 110
    property bool ready: false
    property url page: Qt.resolvedUrl("MembersTab.qml")
}
