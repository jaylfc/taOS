// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Choosing the model memory uses, from those the providers list.
FormSheet {
    id: root
    objectName: "modelSheet"
    property var engine
    property string query: ""
    readonly property var m: engine.modelView
    readonly property var found: (m.choices || []).filter(c => c.toLowerCase().indexOf(query.toLowerCase()) >= 0)
    title: qsTr("Memory model")
    busy: engine.busy === "model"

    function ask() {
        query = ""
        engine.clearMessages()
        engine.loadModelChoices()
        open()
    }

    TaosText { text: root.title; font.pixelSize: Look.heading; font.weight: Font.DemiBold
               Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
    SearchField {
        objectName: "modelSearch"
        Layout.fillWidth: true
        accessibleName: qsTr("Search models")
        placeholderText: qsTr("Search models")
        text: root.query
        onTextChanged: root.query = text
    }
    NoteCard {
        objectName: "modelError"
        visible: root.engine.actionError !== "" || !!root.m.choicesError
        tone: "danger"
        glyph: "alert"
        title: root.engine.actionError !== "" ? root.engine.actionError : qsTr("The models could not be read")
        detail: root.engine.actionError !== "" ? "" : root.m.choicesError || ""
    }
    TaosText {
        Layout.fillWidth: true
        visible: root.found.length === 0 && !root.m.choicesError
        text: root.m.choicesLoading ? qsTr("Asking the providers...") : qsTr("No model found")
        horizontalAlignment: Text.AlignHCenter
        color: Look.textSecondary
    }
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 2
        Repeater {
            model: root.found.slice(0, 60)
            PickRow {
                required property string modelData
                objectName: "model_" + modelData
                title: modelData
                choice: true
                checked_: root.m.name === modelData
                enabled: !root.busy
                onClicked: root.engine.setModel(modelData)
            }
        }
    }
    TaosText {
        Layout.fillWidth: true
        visible: root.found.length > 60
        text: qsTr("%1 more. Search to narrow the list.").arg(root.found.length - 60)
        font.pixelSize: Look.small
        color: Look.textSecondary
    }
    RowLayout {
        Layout.fillWidth: true
        Item { Layout.fillWidth: true }
        PillButton { objectName: "modelCancel"; big: true; text: qsTr("Cancel"); enabled: !root.busy
                     onClicked: root.close() }
    }
}
