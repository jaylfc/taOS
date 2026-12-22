// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The Decisions tab. It shows only once `ready` is true.
QtObject {
    readonly property string id: "decisions"
    property string title: qsTr("Decisions")
    property string glyph: "check-circle"
    property int order: 80
    property bool ready: false
    property url page: Qt.resolvedUrl("DecisionsTab.qml")
}
