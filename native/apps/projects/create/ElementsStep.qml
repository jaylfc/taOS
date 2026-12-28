// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Projects 1.0

// The rows of step two: a name and a kind each. On a phone the kind goes under the name. Once the project exists
// the rows are what was asked for: each says whether it is there, or why not.
ColumnLayout {
    id: root
    objectName: "elementsStep"

    required property var elements      // CreateElements
    property bool sheet: false
    property bool locked: false         // the project exists
    signal reveal(var item)             // a control the form should scroll to

    spacing: Look.space4

    readonly property var kinds: [
        {value: "generic", text: qsTr("Element")},
        {value: "code", text: qsTr("Code repo")},
        {value: "website", text: qsTr("Website")},
        {value: "design", text: qsTr("Design collection")},
        {value: "docs", text: qsTr("Docs")},
        {value: "marketing", text: qsTr("Marketing")},
        {value: "business", text: qsTr("Business planning")}
    ]

    function focusRow(index) {
        const row = rows.itemAt(index)
        if (row)
            row.focusName()
    }
    function addRow() {
        root.elements.add()
        Qt.callLater(root.focusRow, root.elements.count - 1)
    }

    TaosText {
        Layout.fillWidth: true
        text: root.locked ? qsTr("The project was made. Some elements may still be missing from it.")
                          : qsTr("Optional. Parts of the project, such as a website or its documents. Rows without a name are left out.")
        wrapMode: Text.WordWrap
        font.pixelSize: Look.small
        color: Look.textSecondary
    }

    Repeater {
        id: rows
        model: root.elements
        delegate: ColumnLayout {
            id: row
            required property int index
            required property string name
            required property string kind
            required property string problem
            required property bool sent

            function focusName() { field.forceActiveFocus(Qt.TabFocusReason) }

            Layout.fillWidth: true
            spacing: Look.space1

            GridLayout {
                Layout.fillWidth: true
                columns: root.sheet ? 2 : 3
                columnSpacing: Look.space2
                rowSpacing: Look.space2
                TaosField {
                    id: field
                    objectName: "elementName" + row.index
                    Layout.fillWidth: true
                    implicitHeight: root.sheet ? Look.minHit : 34
                    text: row.name
                    readOnly: root.locked || root.elements.busy
                    invalid: row.problem !== ""
                    placeholderText: qsTr("Element name")
                    accessibleName: qsTr("Element %1 name").arg(row.index + 1)
                    onTextEdited: root.elements.setName(row.index, text)
                    onActiveFocusChanged: if (activeFocus) root.reveal(row)
                }
                TaosCombo {
                    objectName: "elementKind" + row.index
                    Layout.row: root.sheet ? 1 : 0
                    Layout.column: root.sheet ? 0 : 1
                    Layout.fillWidth: root.sheet
                    Layout.preferredWidth: root.sheet ? -1 : 170
                    implicitHeight: root.sheet ? Look.minHit : 34
                    enabled: !root.locked && !root.elements.busy
                    model: root.kinds
                    textRole: "text"
                    valueRole: "value"
                    currentIndex: Math.max(0, root.kinds.findIndex(k => k.value === row.kind))
                    accessibleName: qsTr("Element %1 kind").arg(row.index + 1)
                    onActivated: root.elements.setKind(row.index, currentValue)
                }
                Item {
                    Layout.row: 0
                    Layout.column: root.sheet ? 1 : 2
                    implicitWidth: root.sheet ? Look.minHit : 34
                    implicitHeight: implicitWidth
                    TaosButton {
                        objectName: "elementRemove" + row.index
                        anchors.fill: parent
                        visible: !root.locked
                        enabled: !root.elements.busy
                        glyph: "x"
                        variant: "ghost"
                        accessibleName: qsTr("Remove element %1").arg(row.index + 1)
                        onClicked: root.elements.remove(row.index)
                    }
                    Glyph {
                        anchors.centerIn: parent
                        visible: root.locked && (row.sent || row.problem !== "")
                        name: row.sent ? "check" : "alert"
                        size: 16
                        stroke: 2
                        color: row.sent ? Look.success : Look.danger
                        Accessible.role: Accessible.StaticText
                        Accessible.name: row.sent ? qsTr("Added") : qsTr("Not added")
                    }
                }
            }
            TaosText {
                objectName: "elementProblem" + row.index
                visible: row.problem !== ""
                Layout.fillWidth: true
                text: row.problem
                wrapMode: Text.WordWrap
                font.pixelSize: Look.small
                Accessible.ignored: false
                Accessible.role: Accessible.AlertMessage
                Accessible.name: qsTr("Element %1: %2").arg(row.index + 1).arg(text)
            }
        }
    }

    TaosButton {
        objectName: "addElementRow"
        visible: !root.locked
        enabled: !root.elements.busy
        implicitHeight: root.sheet ? Look.minHit : 34
        glyph: "plus"
        text: qsTr("Add another element")
        onClicked: root.addRow()
    }
}
