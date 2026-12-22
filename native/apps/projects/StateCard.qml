// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The designed screen for each state the board can be in that is not a board: the home device cannot be
// reached and nothing is cached, the person is not a member, the project is empty, no projects at all, signed
// out. Plain words, one action, never a form.
Item {
    id: root
    required property var engine
    signal retry()
    signal newCard()
    signal newProject()
    objectName: "stateCard"
    readonly property string kind: engine.state
    readonly property var spec: ({
        "unreachable": {glyph: "wifi-off", tone: "warning", title: qsTr("Can't reach your home device"),
                        detail: qsTr("Nothing is saved on this device yet, so there is no board to show. Check that your home device is on and on the same network."), action: qsTr("Try again")},
        "forbidden": {glyph: "lock", tone: "neutral", title: qsTr("You are not a member of this project"),
                      detail: qsTr("Ask the person who runs it to add you."), action: ""},
        "signedout": {glyph: "lock", tone: "neutral", title: qsTr("Signed out"),
                      detail: qsTr("Your session ended, so the saved boards were removed from this device."), action: qsTr("Try again")},
        "noprojects": {glyph: "columns", tone: "neutral", title: qsTr("Create your first project"),
                       detail: qsTr("A project keeps the cards, people and agents for one goal together."), action: qsTr("New project")},
        "empty": {glyph: "columns", tone: "neutral", title: qsTr("This board is empty"),
                  detail: qsTr("Add the first card and it shows up in Ready."), action: qsTr("New card")}
    })
    readonly property var cur: spec[kind] || ({glyph: "alert", tone: "warning", title: qsTr("Something went wrong"), detail: root.engine.errorText, action: qsTr("Try again")})

    ColumnLayout {
        anchors.centerIn: parent
        spacing: 14
        EmptyState {
            Layout.alignment: Qt.AlignHCenter
            glyph: root.cur.glyph
            tone: root.cur.tone
            title: root.cur.title
            detail: root.cur.detail
        }
        TaosButton {
            readonly property bool adds: root.kind === "empty" || root.kind === "noprojects"
            objectName: root.kind === "noprojects" ? "stateNewProject" : "stateAction"
            Layout.alignment: Qt.AlignHCenter
            visible: root.cur.action !== ""
            text: root.cur.action
            variant: adds ? "primary" : "default"
            glyph: adds ? "plus" : "refresh"
            enabled: root.kind !== "empty" || root.engine.actionsEnabled
            onClicked: root.kind === "empty" ? root.newCard() : root.kind === "noprojects" ? root.newProject() : root.retry()
        }
    }
}
