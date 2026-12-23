// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// "New card": a title, a description, a priority and labels. A dialog on a desktop, a bottom sheet on a phone.
C.Popup {
    id: root
    required property var engine
    property bool sheet: false
    objectName: "newCardPopup"
    modal: true
    dim: true
    focus: true
    padding: 18
    width: sheet && parent ? parent.width : 460
    x: sheet ? 0 : (parent ? (parent.width - width) / 2 : 0)
    y: sheet && parent ? parent.height - height : (parent ? Math.max(40, (parent.height - height) / 3) : 0)
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    C.Overlay.modal: Rectangle { color: Look.scrim }
    onOpened: { titleField.text = ""; bodyField.text = ""; prio.currentIndex = 0; labelField.text = ""; titleField.forceActiveFocus() }
    background: Rectangle { radius: sheet ? 16 : Look.radiusCard; color: Look.ground; border.width: 1; border.color: Look.hairline }
    function create() {
        if (titleField.text.trim() === "") return
        const labels = labelField.text.split(",").map(s => s.trim()).filter(s => s !== "")
        engine.createCard(titleField.text, bodyField.text, labels, prio.currentValue)
        root.close()
    }
    contentItem: ColumnLayout {
        spacing: 10
        TaosText { text: qsTr("New card"); font.pixelSize: Look.title; font.weight: Font.DemiBold
                   Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
        TaosField { id: titleField; objectName: "newTitle"; Layout.fillWidth: true; placeholderText: qsTr("What needs doing?")
                    accessibleName: qsTr("Title"); onAccepted: root.create() }
        TaosArea { id: bodyField; objectName: "newBody"; Layout.fillWidth: true; rows: 4; placeholderText: qsTr("Details (optional)")
                   accessibleName: qsTr("Description") }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            TaosCombo {
                id: prio
                accessibleName: qsTr("Priority")
                Layout.preferredWidth: 130
                textRole: "text"; valueRole: "id"
                model: [{id: 0, text: qsTr("Normal")}, {id: 1, text: qsTr("Medium")}, {id: 2, text: qsTr("High")}, {id: 3, text: qsTr("Urgent")}]
            }
            TaosField { id: labelField; Layout.fillWidth: true; placeholderText: qsTr("Labels, separated by commas"); accessibleName: qsTr("Labels") }
        }
        RowLayout {
            Layout.fillWidth: true
            // on a phone the reaches of the labels field and of the buttons under it share no point
            Layout.topMargin: Look.phoneRoom(Window.width)
                              ? Math.max(0, Math.ceil(Look.minHit - (labelField.implicitHeight + cancel.implicitHeight) / 2 - parent.spacing) + 1) : 0
            Item { Layout.fillWidth: true }
            TaosButton { id: cancel; text: qsTr("Cancel"); variant: "ghost"; onClicked: root.close() }
            TaosButton { objectName: "createCard"; text: qsTr("Create"); variant: "primary"; enabled: titleField.text.trim() !== ""; onClicked: root.create() }
        }
    }
}
