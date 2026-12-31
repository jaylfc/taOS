// SPDX-License-Identifier: AGPL-3.0-or-later
// The phone's first page: title, one line, the meters as cards, the other machines, then the sections as rows.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import "ModelWords.js" as ModelWords

PageScroll {
    id: root
    objectName: "page_now"
    property var eng
    property var feed
    property bool admin: false
    signal opened(string page)
    phone: true

    RowLayout {
        Layout.fillWidth: true
        Layout.leftMargin: Look.space1
        TaosText {
            Layout.fillWidth: true
            text: qsTr("Activity")
            font.pixelSize: Look.phoneTitle
            font.weight: Font.Bold
            Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
        }
        RoundButton {
            id: more
            objectName: "moreButton"
            glyph: "more"
            accessibleName: qsTr("More")
            onClicked: menu.open()
            MoreMenu {
                id: menu
                x: more.width - width
                y: more.height + Look.space1
                admin: root.admin
                onRestart: root.eng.askRestart()
                onRefresh: root.eng.refresh()
            }
        }
    }
    ControllerLine { eng: root.eng; Layout.fillWidth: true; Layout.leftMargin: Look.space1 }
    Meters { eng: root.eng; card: true; Layout.fillWidth: true }
    MachineSections { eng: root.eng; admin: root.admin }
    Panel {
        gap: 0
        inset: Look.space1
        Repeater {
            model: [
                { page: "models", text: qsTr("Models"), glyph: "cpu", hue: "purple" },
                { page: "jobs", text: qsTr("Jobs"), glyph: "play", hue: "orange" },
                { page: "devices", text: qsTr("Devices"), glyph: "server", hue: "teal" },
                { page: "programs", text: qsTr("Programs"), glyph: "list", hue: "grey" }
            ]
            PhoneRow {
                required property var modelData
                page: modelData.page; text: modelData.text; glyph: modelData.glyph; hue: modelData.hue
                visible: modelData.page !== "jobs" || root.eng.hasScheduler
                figure: root.eng.lines[modelData.page + "Short"] || ""
                onClicked: root.opened(modelData.page)
            }
        }
    }
}
