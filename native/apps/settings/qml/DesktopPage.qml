// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0

PageFrame {
    id: page
    sectionId: "desktop"
    readonly property var desk: Settings.desktop
    readonly property var frame: Settings.frame
    // looked up when the page is made and each time it is shown again: a keyboard may have been connected since
    property bool shortcutsApply: Settings.catalog.shortcutsApply()
    onVisibleChanged: if (visible) shortcutsApply = Settings.catalog.shortcutsApply()

    Note { tone: "danger"; text: page.desk.errorText }
    Note { tone: "danger"; text: page.frame.errorText }
    SettingGroup {
        heading: qsTr("Windows")
        footnote: qsTr("Applies to new windows and to workspaces that have no choice of their own. Change one workspace with Super + Shift + T.")
        SettingRow {
            settingId: "desktop.mode"
            Choice {
                label: qsTr("Window style")
                options: [{ value: "desktop", label: qsTr("Desktop") }, { value: "tiling", label: qsTr("Tiling") }]
                current: page.desk.defaultMode
                onPicked: (v) => page.desk.setDefaultMode(v)
            }
        }
        Repeater {
            model: page.desk.workspaces
            delegate: SettingRow {
                required property var modelData
                title: qsTr("Workspace %1").arg(modelData.name)
                description: modelData.mode === "tiling" ? qsTr("Tiling, its own choice") : qsTr("Desktop, its own choice")
                PillButton { big: true; text: qsTr("Use the default"); onClicked: page.desk.useDefaultFor(modelData.name) }
            }
        }
    }
    SettingGroup {
        heading: qsTr("Window frame")
        footnote: page.frame.noteText
        visible: !Look.phoneRoom(Window.width)
        SettingRow {
            settingId: "desktop.frame"
            title: qsTr("Frame")
            Row {
                id: frameChoice
                spacing: 8
                Repeater {
                    id: frameRepeater
                    model: [{ value: "islands", label: qsTr("Islands") }, { value: "glass", label: qsTr("Glass frame") }]
                    delegate: C.AbstractButton {
                        id: frameBtn
                        required property var modelData
                        required property int index
                        objectName: "frame-" + modelData.value
                        width: 104
                        height: 84
                        padding: 0
                        checked: page.frame.style === modelData.value
                        focusPolicy: Qt.StrongFocus
                        Accessible.role: Accessible.RadioButton
                        Accessible.name: modelData.label
                        Accessible.checked: checked
                        Accessible.onPressAction: clicked()
                        onClicked: if (page.frame.set("style", modelData.value)) Settings.announce(page, qsTr("Window frame: %1").arg(modelData.label))
                        Keys.onLeftPressed: if (index > 0) frameRepeater.itemAt(index - 1).forceActiveFocus()
                        Keys.onRightPressed: if (index < 1) frameRepeater.itemAt(index + 1).forceActiveFocus()
                        background: Rectangle {
                            radius: 10
                            color: Look.control
                            border.width: frameBtn.checked ? 2 : 1
                            border.color: frameBtn.checked ? Look.accent : Look.hairline
                            Rectangle {
                                anchors { fill: parent; margins: -3 }
                                radius: parent.radius + 3
                                color: "transparent"
                                border.width: frameBtn.visualFocus ? 2 : 0
                                border.color: Look.focusRing
                            }
                        }
                        contentItem: Item {
                            // a small drawing of the frame itself: two islands above the page, or one pane around it
                            Item {
                                id: drawing
                                readonly property bool glass: frameBtn.modelData.value === "glass"
                                x: 14; y: 10
                                width: parent.width - 28; height: 44
                                Rectangle {
                                    visible: drawing.glass
                                    anchors.fill: parent
                                    radius: 7
                                    color: Look.hairline
                                    border.width: 1
                                    border.color: Look.textSecondary
                                }
                                Row {
                                    visible: drawing.glass
                                    x: 6; y: 4
                                    spacing: 3
                                    Repeater {
                                        model: 3
                                        Rectangle { width: 4; height: 4; radius: 2; color: "transparent"; border.width: 1; border.color: Look.textSecondary }
                                    }
                                }
                                Row {
                                    visible: !drawing.glass
                                    spacing: 3
                                    Rectangle { width: 20; height: 8; radius: 4; color: Look.textSecondary }
                                    Rectangle { width: 28; height: 8; radius: 4; color: Look.textSecondary }
                                }
                                Rectangle {
                                    x: drawing.glass ? 4 : 0
                                    y: drawing.glass ? 12 : 11
                                    width: parent.width - 2 * x
                                    height: parent.height - y - x
                                    color: Look.control
                                    border.width: 1
                                    border.color: Look.textSecondary
                                }
                            }
                            Text {
                                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: 8 }
                                horizontalAlignment: Text.AlignHCenter
                                text: frameBtn.modelData.label
                                color: Look.text
                                font.family: Look.family
                                font.pixelSize: 12
                                font.weight: frameBtn.checked ? Font.DemiBold : Font.Normal
                            }
                        }
                    }
                }
            }
        }
        SettingRow {
            settingId: "desktop.hide"
            visible: page.frame.style === "islands"
            title: qsTr("Hide islands on inactive windows")
            TaosSwitch { label: qsTr("Hide islands on inactive windows"); checked: page.frame.hideInactive; onFlipped: (on) => page.frame.set("hideInactive", on) }
        }
    }
    SettingGroup {
        id: topBar
        readonly property var bar: Settings.bar
        heading: qsTr("Top bar")
        SettingRow {
            settingId: "desktop.barMenus"
            TaosSwitch { label: qsTr("App menus in the top bar"); checked: topBar.bar.globalMenu; onFlipped: (on) => topBar.bar.globalMenu = on }
        }
        SettingRow {
            settingId: "desktop.foreignMenus"
            unavailable: !topBar.bar.globalMenu
            TaosSwitch { label: qsTr("Menus of other programs too"); checked: topBar.bar.foreignMenus; onFlipped: (on) => topBar.bar.foreignMenus = on }
        }
        SettingRow {
            settingId: "desktop.statusIcons"
            TaosSwitch { label: qsTr("Status icons in the top bar"); checked: topBar.bar.statusIcons; onFlipped: (on) => topBar.bar.statusIcons = on }
        }
        // The order of the icons the bar has seen, first at the left.
        Repeater {
            model: topBar.bar.statusIcons ? topBar.bar.statusOrder : []
            delegate: SettingRow {
                id: place
                required property string modelData
                required property int index
                // The program's name where it is known, its id otherwise.
                readonly property string name: topBar.bar.statusNames[modelData] || modelData
                title: name
                Row {
                    spacing: 6
                    PillButton {
                        text: qsTr("Earlier")
                        Accessible.name: qsTr("Move %1 earlier").arg(place.name)
                        enabled: place.index > 0
                        onClicked: topBar.bar.move(topBar.bar.statusOrder, place.modelData, -1)
                    }
                    PillButton {
                        text: qsTr("Later")
                        Accessible.name: qsTr("Move %1 later").arg(place.name)
                        enabled: place.index < topBar.bar.statusOrder.length - 1
                        onClicked: topBar.bar.move(topBar.bar.statusOrder, place.modelData, 1)
                    }
                }
            }
        }
    }
    SettingGroup {
        id: keys
        settingId: "desktop.shortcuts"
        visible: page.shortcutsApply
        heading: qsTr("Keyboard shortcuts")
        footnote: qsTr("These are fixed for now.")
        Repeater {
            model: Settings.shortcuts
            delegate: SettingRow {
                required property var modelData
                title: modelData.action
                BodyText {
                    text: modelData.keys
                    color: Look.textSecondary
                    wrapMode: Text.NoWrap
                }
            }
        }
    }
}
