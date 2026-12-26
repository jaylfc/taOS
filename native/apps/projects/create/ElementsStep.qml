// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

C.ScrollView {
    id: root
    objectName: "elementsStep"
    anchors.fill: parent
    policy: C.ScrollView.Auto
    clip: true

    C.ColumnLayout {
        id: column
        anchors.fill: parent
        anchors margins: 0
        spacing: Look.space4

        // Existing step 1 fields are NOT shown here; only the element rows

        // Element rows
        C.ColumnLayout {
            id: rowsLayout
            anchors.fill: parent
            anchors margins: Look.space4
            spacing: Look.space4

            // Rows are populated dynamically by CreateElements QObject
            // Each row has: name field, kind select, remove button
        }

        // "Add another" button at the bottom
        C.RowLayout {
            id: addLayout
            anchors.bottom: parent.bottom
            anchors.centerIn: true
            spacing: Look.space2
            C.Button {
                text: qsTr("Add another element")
                onClicked: elements.addRow(qsTr(""))
                enabled: !elements.busy
            }
            C.Button {
                text: qsTr("Remove")
                visible: rowsLayout.count > 0
                onClicked: elements.removeRow(rowsLayout.count - 1)
                enabled: !elements.busy
            }
        }
    }

    // Error display at top
    C.RowLayout {
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        C.Glyph { Layout.alignment: Qt.AlignTop; Layout.topMargin: 2; name: "alert"; size: 16; stroke: 2; color: Look.danger }
        C.Text {
            objectName: "elementFormError"
            Layout.fillWidth: true
            text: elements.formError
            wrapMode: Text.WordWrap
            Accessible.ignored: false
            Accessible.role: Accessible.AlertMessage
            Accessible.name: qsTr("Element form error")
        }
        visible: !elements.formError.isEmpty()
    }
}