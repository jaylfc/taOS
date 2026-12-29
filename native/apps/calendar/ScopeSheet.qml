// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// A repeating event is being changed: only this one, or all of them? (The controller has no "this and
// later ones".)
FormSheet {
    id: root
    required property var engine
    readonly property var question: engine.question
    readonly property bool asked: question.kind !== undefined
    title: asked ? (question.kind === "delete" ? qsTr("Delete a repeating event") : qsTr("Change a repeating event")) : ""
    boxWidth: 400
    boxName: "cal.scope"
    onAskedChanged: asked ? open() : close()
    onClosed: engine.cancelQuestion()

    TaosText {
        Layout.fillWidth: true
        text: root.title
        wrapMode: Text.Wrap
        font.pixelSize: Look.heading
        font.weight: Font.DemiBold
        Accessible.ignored: false
        Accessible.role: Accessible.Heading
        Accessible.name: text
    }
    TaosText {
        Layout.fillWidth: true
        text: root.question.title !== undefined ? qsTr("\"%1\" repeats.").arg(root.question.title) : ""
        wrapMode: Text.Wrap
        color: Look.textSecondary
    }
    ColumnLayout {
        Layout.fillWidth: true
        spacing: Look.space2
        PillButton {
            objectName: "cal.scope.one"
            Layout.fillWidth: true
            Layout.preferredHeight: root.compactLayout ? 48 : 36
            visible: root.question.onlyAll !== true
            variant: "primary"
            text: qsTr("Only this one")
            onClicked: root.engine.answer("one")
        }
        PillButton {
            objectName: "cal.scope.all"
            Layout.fillWidth: true
            Layout.preferredHeight: root.compactLayout ? 48 : 36
            text: qsTr("All of them")
            onClicked: root.engine.answer("all")
        }
        PillButton {
            objectName: "cal.scope.cancel"
            Layout.fillWidth: true
            Layout.preferredHeight: root.compactLayout ? 48 : 36
            variant: "outline"
            text: qsTr("Cancel")
            onClicked: root.close()
        }
    }
}
