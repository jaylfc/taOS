// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// The open windows. "Quit" asks a window to close; one that stays open then offers "Force quit".
// Only the button acts: a click on the name of an app does nothing.
Column {
    id: list
    spacing: 2
    property int focusedWindow: 0  // the list is built again on every look: keep the keyboard where it was
    signal back()

    MenuRow {
        objectName: "forceQuitBack"
        title: qsTr("‹ Force quit")
        emphasized: true
        onActivated: list.back()
    }
    Rectangle { width: parent.width - 16; x: 8; height: 1; color: Theme.hairline }
    Text {
        objectName: "forceQuitEmpty"
        visible: SystemMenu.runningWindows.length === 0
        width: parent.width - 20
        x: 10
        wrapMode: Text.WordWrap
        text: SystemMenu.windowsKnown ? qsTr("No open windows reported.")
                                      : qsTr("The list of open windows could not be read.")
        color: Theme.textSecondary
        font.family: Theme.fontStack
        font.pixelSize: 12
        renderType: Text.NativeRendering
    }
    Repeater {
        model: SystemMenu.runningWindows
        delegate: MenuRow {
            id: row
            required property var modelData
            objectName: "quitRow_" + modelData.id
            title: modelData.title || ""
            subtitle: modelData.stuck ? qsTr("Did not close")
                    : modelData.appId !== modelData.title ? (modelData.appId || "") : ""
            interactive: false
            trailing: PillButton {
                id: button
                objectName: "quitButton_" + row.modelData.id
                anchors.verticalCenter: parent ? parent.verticalCenter : undefined
                text: row.modelData.stuck ? qsTr("Force quit") : qsTr("Quit")
                accessibleName: row.modelData.stuck ? qsTr("Force quit %1").arg(row.title)
                                                    : qsTr("Quit %1").arg(row.title)
                onActivated: SystemMenu.quitWindow(row.modelData.id)
                onActiveFocusChanged: if (activeFocus) list.focusedWindow = row.modelData.id
                Component.onCompleted: if (list.focusedWindow === row.modelData.id) Qt.callLater(button.forceActiveFocus)
            }
        }
    }
}
