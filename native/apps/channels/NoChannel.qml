// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// What stands where a channel would, when there is none to show: what is going on, and what to do about it.
// A wide window has it on the right, a narrow one in place of the list.
Item {
    id: root
    property var engine
    /// loading | error | empty | none (the search finds nothing) | choose
    property string what: "loading"
    /// It stands for the list and not for a page: what loads has the shape of rows.
    property bool inList: false
    signal addAsked()

    ColumnLayout {
        objectName: "paneLoading"
        visible: root.what === "loading"
        anchors.horizontalCenter: parent.horizontalCenter
        y: root.inList ? 0 : Look.isCompact(root.Window.width) ? Look.space4 : 44
        width: root.inList ? parent.width : Math.min(700, parent.width - 2 * Look.space4)
        spacing: root.inList ? Look.space2 : Look.space4
        RowLayout {
            Layout.leftMargin: root.inList ? 10 : 0
            Layout.bottomMargin: root.inList ? Look.space1 : 0
            spacing: Look.space4
            Skeleton { visible: !root.inList; Layout.preferredWidth: 60; Layout.preferredHeight: 60; radius: 30 }
            TaosText {
                Layout.fillWidth: true
                text: qsTr("Reading the channels...")
                color: Look.textSecondary
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
        }
        Repeater {
            model: root.inList ? [64, 64, 64, 64] : [112, 168]
            Skeleton {
                required property int modelData
                Layout.fillWidth: true
                Layout.preferredHeight: modelData
                radius: root.inList ? Look.radiusRow : Look.heading
            }
        }
    }

    ColumnLayout {
        visible: root.what !== "loading"
        anchors.centerIn: parent
        width: Math.min(parent.width - 2 * Look.space4, 340)
        spacing: Look.space4
        EmptyState {
            objectName: root.what === "error" ? "loadError" : root.what === "empty" ? "emptyChannels"
                        : root.what === "none" ? "nothingFound" : "chooseChannel"
            Layout.fillWidth: true
            tone: root.what === "error" ? "danger" : "neutral"
            glyph: root.what === "error" ? "wifi-off" : root.what === "none" ? "search" : "message"
            title: root.what === "error" ? qsTr("The channels could not be read")
                 : root.what === "empty" ? qsTr("No channel yet")
                 : root.what === "none" ? qsTr("Nothing found") : qsTr("Choose a channel")
            detail: root.what === "error" ? root.engine.errorText || qsTr("This channel is not in the list.")
                  : root.what === "empty" ? qsTr("A channel lets people reach an agent from another app, such as email. Add one to start.")
                  : root.what === "none" ? qsTr("No agent or channel has that name. Change or clear the search.")
                  : qsTr("Pick one in the list to see its state, change it or switch it off.")
        }
        PillButton {
            objectName: "retry"
            Layout.alignment: Qt.AlignHCenter
            visible: root.what === "error"
            big: true
            glyph: "refresh"
            text: qsTr("Try again")
            onClicked: root.engine.refresh()
        }
        PillButton {
            objectName: "emptyAdd"
            Layout.alignment: Qt.AlignHCenter
            visible: root.what === "empty"
            big: true
            variant: "primary"
            glyph: "plus"
            text: qsTr("Add channel")
            onClicked: root.addAsked()
        }
    }
}
