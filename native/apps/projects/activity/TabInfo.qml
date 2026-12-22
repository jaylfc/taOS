// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The Activity tab. It shows only once `ready` is true.
QtObject {
    readonly property string id: "activity"
    property string title: qsTr("Activity")
    property string glyph: "history"
    property int order: 90
    property bool ready: false
    property url page: Qt.resolvedUrl("ActivityTab.qml")
}
