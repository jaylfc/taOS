// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// One setting the memory service describes: its name, its help, and the control its type asks for.
ColumnLayout {
    id: root
    property var engine
    property var field: ({})
    property bool first: false
    readonly property bool compact: Look.isCompact(Window.width)
    Layout.fillWidth: true
    spacing: 0

    Rectangle { Layout.fillWidth: true; implicitHeight: 1; visible: !root.first; color: Look.hairline }
    GridLayout {
        Layout.fillWidth: true
        Layout.topMargin: 10
        Layout.bottomMargin: 10
        columns: root.compact && root.field.kind !== "bool" ? 1 : 2
        columnSpacing: Look.space4
        rowSpacing: Look.space2
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            TaosText { Layout.fillWidth: true; text: root.field.title || ""; wrapMode: Text.Wrap
                       font.weight: Font.DemiBold }
            TaosText { Layout.fillWidth: true; visible: text !== ""; text: root.field.help || ""; wrapMode: Text.Wrap
                       font.pixelSize: Look.small; color: Look.textSecondary }
            TaosText { objectName: "hint_" + root.field.key; Layout.fillWidth: true; visible: text !== ""
                       text: root.field.problem || root.field.hint || (root.field.secret ? qsTr("Set values are never shown. Type to replace.") : "")
                       wrapMode: Text.Wrap; font.pixelSize: Look.small
                       color: root.field.problem ? Look.danger : Look.textSecondary
                       Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text }
        }
        TaosSwitch {
            objectName: "set_" + root.field.key
            visible: root.field.kind === "bool"
            label: root.field.title || ""
            checked: root.field.kind === "bool" && root.field.value === true
            onFlipped: (on) => root.engine.edit(root.field.key, on)
        }
        TaosCombo {
            objectName: "set_" + root.field.key
            visible: root.field.kind === "choice"
            Layout.preferredWidth: 180
            Layout.fillWidth: root.compact
            Layout.preferredHeight: root.compact ? Look.minHit : 34
            accessibleName: root.field.title || ""
            model: (root.field.choices || []).map(c => String(c).charAt(0).toUpperCase() + String(c).slice(1))
            currentIndex: (root.field.choices || []).indexOf(root.field.value)
            onActivated: (i) => root.engine.edit(root.field.key, root.field.choices[i])
        }
        TaosField {
            objectName: "set_" + root.field.key
            visible: root.field.kind === "number" || root.field.kind === "text"
            Layout.preferredWidth: 180
            Layout.fillWidth: root.compact
            Layout.preferredHeight: root.compact ? Look.minHit : 34
            accessibleName: root.field.title || ""
            invalid: !!root.field.problem
            echoMode: root.field.secret ? TextInput.Password : TextInput.Normal
            inputMethodHints: root.field.kind === "number" ? Qt.ImhFormattedNumbersOnly : Qt.ImhNone
            text: visible ? String(root.field.value) : ""
            onTextEdited: root.engine.edit(root.field.key, text)
        }
    }
}
