// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A plugin's name field: the current name with a Rename button that opens an inline field.
Item {
    id: r
    property var face: null
    property var spec: ({})
    property bool editing: false
    readonly property string value: face && face.revision >= 0 ? face.str(spec.bind) : ""
    objectName: "plugin_rename"
    height: editing ? field.height : 26
    Text {
        visible: !r.editing
        anchors.left: parent.left; anchors.right: btn.left; anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        text: (r.spec.label || "") + (r.value.length ? ": " + r.value : "")
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: Theme.textSecondary
        font.family: Theme.fontStack; font.pixelSize: 12; font.weight: Font.Medium
    }
    PillButton {
        id: btn
        objectName: "rename_" + (r.spec.bind || "")
        visible: !r.editing
        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
        text: qsTr("Rename")
        accessibleName: qsTr("Rename %1").arg(r.value)
        onActivated: r.editing = true
    }
    PillField {
        id: field
        objectName: "renameField_" + (r.spec.bind || "")
        visible: r.editing
        width: parent.width
        placeholder: r.spec.label || qsTr("Name")
        actionName: qsTr("Rename")
        onVisibleChanged: if (visible) { text = r.value; Qt.callLater(function () { field.forceActiveFocus() }) }
        onSubmitted: function (t) { if (t.trim().length > 0 && t.trim() !== r.value) r.face.invoke(r.spec.action, t.trim()); r.editing = false }
        onEscaped: r.editing = false
    }
}
