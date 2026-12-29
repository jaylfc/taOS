// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The one place an address is typed: pointing at a memory service on another computer.
FormSheet {
    id: root
    objectName: "serviceSheet"
    property var engine
    title: qsTr("Memory on another computer")
    busy: engine.busy === "service"

    function ask() {
        address.text = ""
        engine.clearMessages()
        open()
        address.forceActiveFocus()
    }

    TaosText { Layout.fillWidth: true; text: root.title; wrapMode: Text.Wrap; font.pixelSize: Look.heading
               font.weight: Font.DemiBold
               Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
    TaosText {
        Layout.fillWidth: true
        text: qsTr("New memories go to that service from now on. What is kept here stays here; it is not copied over. "
                   + "The address is saved even if nothing answers there.")
        wrapMode: Text.Wrap
        color: Look.textSecondary
        Accessible.ignored: false
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    TaosField {
        id: address
        objectName: "serviceAddress"
        Layout.fillWidth: true
        Layout.preferredHeight: root.compactLayout ? Look.minHit : 36
        accessibleName: qsTr("Address of the memory service")
        placeholderText: "http://computer-name:7900"
        inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoAutoUppercase
        onAccepted: if (text.trim() !== "") root.engine.connectService(text)
    }
    NoteCard {
        objectName: "serviceError"
        visible: root.engine.actionError !== ""
        tone: "danger"
        glyph: "alert"
        title: root.engine.actionError
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        Item { Layout.fillWidth: true }
        PillButton { objectName: "serviceCancel"; big: true; text: qsTr("Cancel"); enabled: !root.busy
                     onClicked: root.close() }
        PillButton {
            objectName: "serviceConnect"
            big: true
            variant: "primary"
            text: root.busy ? qsTr("Connecting...") : qsTr("Use this service")
            enabled: !root.busy && address.text.trim() !== ""
            onClicked: root.engine.connectService(address.text)
        }
    }
}
