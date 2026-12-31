// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Settings 1.0

// Which app opens each kind of thing. The words of the rows come from the catalogue.
PageFrame {
    id: page
    sectionId: "defaultapps"
    readonly property var defaults: Settings.defaults

    Note { tone: "danger"; text: page.defaults.errorText }
    SettingGroup {
        Repeater {
            model: page.defaults.rows.length    // a number: a choice keeps the rows, and the keyboard its place
            delegate: SettingRow {
                id: row
                required property int index
                readonly property var kind: page.defaults.rows[index]
                readonly property int at: kind.choices.findIndex(c => c.id === kind.currentId)
                settingId: "defaultapps." + kind.id
                note: kind.mixed ? qsTr("Different apps")
                    : kind.currentName === "" ? qsTr("No app yet")
                    : at < 0 ? kind.currentName : ""

                Picker {
                    id: picker
                    objectName: "default-" + row.kind.id
                    visible: row.kind.choices.length > 0
                    label: row.title
                    model: row.kind.choices.map(c => c.name)
                    displayText: currentIndex < 0 ? qsTr("Choose an app") : currentText
                    onActivated: (i) => page.defaults.choose(row.kind.id, row.kind.choices[i].id)
                    function follow() { currentIndex = row.at }
                    onModelChanged: Qt.callLater(follow)
                    Component.onCompleted: follow()
                    Connections {
                        target: page.defaults
                        function onChanged() { Qt.callLater(picker.follow) }
                    }
                }
                PillButton {
                    objectName: "default-store-" + row.kind.id
                    visible: row.kind.choices.length === 0
                    text: qsTr("Find one in the Store")
                    onClicked: page.defaults.openStore()
                }
            }
        }
    }
}
