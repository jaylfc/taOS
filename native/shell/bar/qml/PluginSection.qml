// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A plugin's audio.device section, drawn by the bar in taOS style from the plugin's declarative data:
// status lines, a battery row, a segmented choice, switches, a rename field and buttons. The plugin
// supplies data only, so it cannot change how the menu looks or freeze it. Unknown widget types are
// left out. `face` is a PluginFace (see native/shell/plugins).
Column {
    id: sec
    property var face: null
    readonly property var widgets: face ? face.deviceSection : []
    readonly property string fontFamily: Theme.fontStack
    // The only widget files a section can load.
    readonly property var files: ({ "status": "PluginStatus.qml", "battery": "PluginBattery.qml", "segmented": "PluginSegmented.qml",
                                    "toggle": "PluginToggle.qml", "rename": "PluginRename.qml", "button": "PluginButton.qml" })
    objectName: "pluginSection"
    spacing: 10
    Accessible.role: Accessible.Grouping
    Accessible.name: face ? face.name : ""

    onFaceChanged: if (face) face.ensure()
    Component.onCompleted: if (face) face.ensure()

    // The engine is starting: the shape of what is coming.
    Row {
        visible: !!sec.face && !sec.face.available
        x: 10
        spacing: 8
        Spinner { running: parent.visible; anchors.verticalCenter: parent.verticalCenter }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: qsTr("Starting %1…").arg(sec.face ? sec.face.name : "")
            textFormat: Text.PlainText
            color: Theme.textSecondary
            font.family: sec.fontFamily; font.pixelSize: 12
        }
    }
    Repeater {
        model: sec.face && sec.face.available ? sec.widgets : []
        delegate: Loader {
            id: ld
            required property var modelData
            readonly property bool shown: !!sec.face && sec.face.revision >= 0 && sec.face.test(modelData.visibleIf || "")
                                          && sec.files[modelData.type] !== undefined
            x: 10
            width: sec.width - 20
            active: shown
            visible: shown
            source: shown ? sec.files[modelData.type] : ""
            onLoaded: { item.face = sec.face; item.spec = ld.modelData }
        }
    }
    ErrorNote {
        x: 10
        width: sec.width - 20
        text: sec.face ? sec.face.errorText : ""
        onDismissed: sec.face.clearError()
    }
}
