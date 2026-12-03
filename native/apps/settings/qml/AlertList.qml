// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Settings 1.0
import Taos.Style 1.0

// The alert sounds as one list: pick one to keep it and hear it. Up and down keys move and play, Enter or Space
// plays the current one again. A sound the person imported has a Remove button.
FocusScope {
    id: root
    property var sounds: Settings.sounds
    readonly property var rows: sounds.alerts
    implicitHeight: view.contentHeight
    height: implicitHeight
    activeFocusOnTab: true
    Accessible.role: Accessible.List
    Accessible.name: qsTr("Alert sounds")

    ListView {
        id: view
        anchors.fill: parent
        interactive: false
        model: root.rows
        focus: true
        keyNavigationEnabled: false
        currentIndex: { for (let i = 0; i < root.rows.length; ++i) if (root.rows[i].active) return i; return -1 }
        Keys.onUpPressed: root.move(-1)
        Keys.onDownPressed: root.move(1)
        Keys.onReturnPressed: root.replay()
        Keys.onSpacePressed: root.replay()
        delegate: Item {
            id: del
            required property var modelData
            required property int index
            readonly property bool current: modelData.active
            width: ListView.view.width
            height: 48
            Accessible.role: Accessible.RadioButton
            Accessible.name: modelData.name
            Accessible.checked: current
            Accessible.description: current && root.sounds.alertIsDefault ? qsTr("Chosen by the theme") : modelData.kind === "imported" ? qsTr("Your sound") : ""
            Accessible.onPressAction: root.sounds.chooseAlert(modelData.id)

            Rectangle {
                anchors { fill: parent; leftMargin: 6; rightMargin: 6; topMargin: 2; bottomMargin: 2 }
                radius: 8
                color: del.current ? TaosStyle.selection : (hover.hovered ? TaosStyle.raised : "transparent")
                border.width: root.activeFocus && view.currentIndex === del.index ? 2 : 0
                border.color: TaosStyle.focusRing
                Behavior on color { ColorAnimation { duration: TaosStyle.reduceMotion ? 0 : 150 } }
            }
            RowLayout {
                anchors { fill: parent; leftMargin: 16; rightMargin: 16 }
                spacing: 12
                Item {
                    Layout.preferredWidth: 18; Layout.preferredHeight: 18
                    Icon { anchors.centerIn: parent; name: "check"; size: 16; color: TaosStyle.accent; visible: del.current }
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    Txt { Layout.fillWidth: true; text: del.modelData.name; font.weight: del.current ? Font.DemiBold : Font.Normal; wrapMode: Text.NoWrap; elide: Text.ElideRight; Accessible.ignored: true }
                    Txt {
                        Layout.fillWidth: true
                        visible: text.length > 0
                        text: del.current && root.sounds.alertIsDefault ? qsTr("Theme default")
                            : del.modelData.kind === "imported" ? qsTr("Your sound") : ""
                        font.pixelSize: 12
                        color: TaosStyle.textSecondary
                        wrapMode: Text.NoWrap
                        Accessible.ignored: true
                    }
                }
                Btn {
                    visible: del.modelData.kind === "imported"
                    text: qsTr("Remove")
                    kind: "danger"
                    implicitHeight: 28
                    onClicked: root.sounds.removeImported(del.modelData.id)
                    Accessible.name: qsTr("Remove %1").arg(del.modelData.name)
                }
                Icon { name: "play"; size: 14; color: TaosStyle.textSecondary; opacity: hover.hovered || del.current ? 1 : 0 }
            }
            HoverHandler { id: hover }
            TapHandler {
                onTapped: { view.forceActiveFocus(); root.sounds.chooseAlert(del.modelData.id) }
            }
        }
    }
    function move(d) {
        const n = rows.length
        if (n === 0) return
        const cur = view.currentIndex < 0 ? (d > 0 ? -1 : n) : view.currentIndex
        const next = Math.max(0, Math.min(n - 1, cur + d))
        sounds.chooseAlert(rows[next].id)
    }
    function replay() { if (view.currentIndex >= 0) sounds.preview(rows[view.currentIndex].id) }
    onActiveFocusChanged: if (activeFocus) view.forceActiveFocus()
}
