// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick

// The Settings tab.
QtObject {
    readonly property string id: "settings"
    property string title: qsTr("Settings")
    property string glyph: "sliders"
    property int order: 120
    property bool ready: true
    property url page: Qt.resolvedUrl("SettingsTab.qml")
}
