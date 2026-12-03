// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Settings 1.0
import Taos.Style 1.0

// One default app: what it is for, the app that opens it now, and a choice among the installed apps that declare the
// type (each with the group it lives in). Wide: the choice sits at the right. Compact (a phone): it sits under the title.
// `entry` is a kind, a scheme or a group's browser from the Default apps model.
Item {
    id: row
    property string settingId: ""
    property string title: settingId.length ? Settings.catalog.title(settingId) : ""
    property string description: settingId.length ? Settings.catalog.description(settingId) : ""
    property var entry: ({})
    property bool compact: false
    property string unsetLabel: qsTr("Not chosen yet: ask the first time")
    property bool allowAsk: true
    readonly property var candidates: entry.candidates ? entry.candidates : []
    readonly property string mode: entry.mode ? entry.mode : "unset"
    readonly property string current: entry.current ? entry.current : ""
    readonly property bool targeted: settingId.length > 0 && Settings.nav.setting === settingId
    signal chosen(string value)    // "" means back to the unset state
    signal findApp()

    // the picker's list: unset, ask, then every candidate
    readonly property var options: {
        const o = [{ value: "", label: unsetLabel }]
        if (allowAsk) o.push({ value: "ask", label: qsTr("Ask every time") })
        for (const c of candidates)
            o.push({ value: c.id, label: c.name + "  ·  " + c.group_name })
        if (mode === "missing") o.push({ value: current, label: qsTr("%1 (not installed any more)").arg(current) })
        return o
    }
    readonly property int currentIndex: {
        for (let i = 0; i < options.length; ++i)
            if (options[i].value === current) return i
        return 0
    }

    width: parent ? parent.width : 400
    implicitHeight: lay.implicitHeight + 24
    objectName: "defaultRow-" + (settingId.length ? settingId : title)
    Accessible.role: Accessible.Grouping
    Accessible.name: title
    Accessible.description: description

    Rectangle { anchors.fill: parent; color: TaosStyle.selection; opacity: row.targeted ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: TaosStyle.reduceMotion ? 0 : 200 } } }
    Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 16 } height: 1; color: TaosStyle.hairline }

    GridLayout {
        id: lay
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter; leftMargin: 16; rightMargin: 16 }
        columns: row.compact ? 1 : 2
        columnSpacing: 16
        rowSpacing: 8
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 2
            Txt { Layout.fillWidth: true; text: row.title; font.weight: Font.DemiBold; Accessible.ignored: true }
            Txt { Layout.fillWidth: true; visible: text.length > 0; text: row.description; font.pixelSize: 12; color: TaosStyle.textSecondary; Accessible.ignored: true }
            Txt {
                Layout.fillWidth: true
                visible: row.mode === "missing"
                text: qsTr("The app chosen here is not installed any more. Links ask again until you choose another.")
                font.pixelSize: 12
                color: TaosStyle.warning
                Accessible.role: Accessible.AlertMessage
            }
        }
        RowLayout {
            Layout.alignment: row.compact ? Qt.AlignLeft : Qt.AlignVCenter
            Layout.fillWidth: row.compact
            spacing: 8
            Picker {
                id: pick
                visible: row.candidates.length > 0 || row.mode !== "unset"
                Layout.fillWidth: row.compact
                Layout.preferredWidth: row.compact ? -1 : 280
                implicitWidth: 280
                label: row.title
                model: row.options
                textRole: "label"
                currentIndex: row.currentIndex
                onActivated: (i) => row.chosen(row.options[i].value)
            }
            Btn {
                visible: row.candidates.length === 0 && row.mode === "unset"
                objectName: "findApp"
                text: qsTr("Find an app in the Store")
                Accessible.name: qsTr("Find an app for %1 in the Store").arg(row.title)
                onClicked: row.findApp()
            }
            Txt {
                visible: row.candidates.length === 0 && row.mode === "unset" && !row.compact
                text: qsTr("None installed")
                font.pixelSize: 12
                color: TaosStyle.textTertiary
                wrapMode: Text.NoWrap
            }
        }
    }
}
