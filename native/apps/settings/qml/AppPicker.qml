// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0

// The picker: shown when a link has no app chosen yet (or the person asked to be asked every time). It lists the
// installed apps that can open the link, each with the group it lives in, and prints the id of the one chosen. Used by
// the link service (taos-appgroups), never started by hand. Escape or Cancel opens nothing.
TaosWindow {
    id: win
    objectName: "appPicker"
    width: 460
    height: Math.min(620, 236 + Math.min(list.contentHeight, 360))
    minimumWidth: 320
    minimumHeight: 300
    title: qsTr("Choose an app")
    palette.window: TaosStyle.ground
    palette.windowText: TaosStyle.text
    palette.text: TaosStyle.text
    palette.base: TaosStyle.surface

    readonly property bool isBrowser: PickerArgs.kind === "browser"
    readonly property bool asksOnce: PickerArgs.mode === "once"
    readonly property var cands: PickerArgs.candidates

    Shortcut { sequence: "Escape"; onActivated: PickerArgs.cancel() }

    ColumnLayout {
        anchors { fill: parent; margins: 20 }
        spacing: 12

        Txt {
            Layout.fillWidth: true
            text: win.isBrowser ? qsTr("Open this link in") : qsTr("Open this with")
            font.pixelSize: TaosStyle.titleSize
            font.weight: Font.DemiBold
            Accessible.role: Accessible.Heading
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: urlText.implicitHeight + 16
            radius: 8
            color: TaosStyle.track
            Txt {
                id: urlText
                anchors { fill: parent; margins: 8 }
                text: PickerArgs.displayUrl
                color: TaosStyle.textSecondary
                font.pixelSize: 12
                wrapMode: Text.NoWrap
                elide: Text.ElideMiddle
                Accessible.name: qsTr("Link: %1").arg(PickerArgs.displayUrl)
            }
        }

        ListView {
            id: list
            objectName: "pickerList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            model: win.cands
            clip: true
            spacing: 4
            focus: true
            keyNavigationEnabled: true
            activeFocusOnTab: true
            currentIndex: 0
            Accessible.role: Accessible.List
            Accessible.name: qsTr("Apps that can open this")
            Keys.onReturnPressed: if (currentIndex >= 0) PickerArgs.choose(win.cands[currentIndex].id)
            Keys.onEnterPressed: if (currentIndex >= 0) PickerArgs.choose(win.cands[currentIndex].id)
            delegate: Rectangle {
                id: del
                required property var modelData
                required property int index
                width: ListView.view.width
                height: 56
                radius: 10
                color: tap.pressed ? TaosStyle.selection : (hover.hovered || ListView.isCurrentItem ? TaosStyle.raised : TaosStyle.surface)
                border.width: ListView.isCurrentItem && list.activeFocus ? 2 : 1
                border.color: ListView.isCurrentItem && list.activeFocus ? TaosStyle.focusRing : TaosStyle.hairline
                Behavior on color { ColorAnimation { duration: TaosStyle.reduceMotion ? 0 : 150 } }
                objectName: "pick-" + modelData.id
                Accessible.role: Accessible.ListItem
                Accessible.name: qsTr("%1, in %2").arg(modelData.name).arg(modelData.group_name)
                RowLayout {
                    anchors { fill: parent; leftMargin: 12; rightMargin: 12 }
                    spacing: 12
                    Rectangle {
                        Layout.preferredWidth: 36; Layout.preferredHeight: 36
                        radius: 9
                        color: TaosStyle.track
                        Image {
                            anchors.centerIn: parent
                            width: 28; height: 28
                            visible: status === Image.Ready
                            source: del.modelData.icon ? "file://" + del.modelData.icon : ""
                            sourceSize: Qt.size(56, 56)
                            fillMode: Image.PreserveAspectFit
                        }
                        Txt { anchors.centerIn: parent; visible: del.modelData.icon === undefined || del.modelData.icon === ""
                              text: del.modelData.name.charAt(0).toUpperCase(); color: TaosStyle.textSecondary; font.weight: Font.DemiBold; wrapMode: Text.NoWrap }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 1
                        Txt { Layout.fillWidth: true; text: del.modelData.name; font.weight: Font.DemiBold; elide: Text.ElideRight; wrapMode: Text.NoWrap; Accessible.ignored: true }
                        Txt { Layout.fillWidth: true; text: del.modelData.group_name; font.pixelSize: 12; color: TaosStyle.textSecondary; elide: Text.ElideRight; wrapMode: Text.NoWrap; Accessible.ignored: true }
                    }
                }
                HoverHandler { id: hover; onHoveredChanged: if (hovered) list.currentIndex = del.index }
                TapHandler { id: tap; onTapped: PickerArgs.choose(del.modelData.id) }
            }
        }

        Txt {
            Layout.fillWidth: true
            text: win.asksOnce ? qsTr("Your choice is remembered. You can change it any time in Settings, Default apps.")
                               : qsTr("You asked to be asked every time. You can change that in Settings, Default apps.")
            font.pixelSize: 12
            color: TaosStyle.textSecondary
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Btn { objectName: "openSettings"; text: qsTr("Default apps settings"); onClicked: PickerArgs.openSettings() }
            Item { Layout.fillWidth: true }
            Btn { objectName: "cancel"; text: qsTr("Cancel"); onClicked: PickerArgs.cancel() }
        }
    }
    onClosing: PickerArgs.cancel()
}
