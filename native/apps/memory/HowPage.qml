// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// How what is said and done becomes something to look up, and the ways to run it.
PageFrame {
    id: root
    objectName: "howPage"
    signal rebuildAsked()

    readonly property var s: engine ? engine.sorting : ({ runs: [] })
    readonly property bool mayChange: engine !== undefined && engine.admin
    property string day: ""
    property string from: ""
    property string to: ""

    title: qsTr("How it works")
    detail: qsTr("Everything is kept as it happens. Sorting turns it into sessions you can search and read.")
    glyph: "repeat"
    discColor: Look.fillHue("teal")

    CardGroup {
        Repeater {
            model: [{ n: "1", title: qsTr("Sorted into sessions"), line: qsTr("A day is cut where the talk pauses or turns to something else.") },
                    { n: "2", title: qsTr("Given a title"), line: qsTr("A model names each session and says in a line what it was about.") },
                    { n: "3", title: qsTr("Summed up"), line: qsTr("On a strong enough controller, what was learned is written down as well.") }]
            RowLayout {
                id: step
                required property var modelData
                Layout.fillWidth: true
                Layout.topMargin: 10
                Layout.bottomMargin: 10
                spacing: Look.space3
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: modelData.n + ". " + modelData.title + ". " + modelData.line
                Disc { number: step.modelData.n; hue: "teal"; Layout.alignment: Qt.AlignTop }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 0
                    TaosText { Layout.fillWidth: true; text: step.modelData.title; wrapMode: Text.Wrap
                               font.weight: Font.DemiBold }
                    TaosText { Layout.fillWidth: true; text: step.modelData.line; wrapMode: Text.Wrap
                               font.pixelSize: Look.line; color: Look.textSecondary }
                }
            }
        }
    }

    NoteCard {
        objectName: "readOnly"
        visible: !root.mayChange
        glyph: "lock"
        title: qsTr("Only an administrator can sort")
    }

    SectionTitle { visible: root.mayChange; text: qsTr("Sort now") }
    CardGroup {
        visible: root.mayChange
        CardRow {
            first: true
            title: qsTr("Yesterday")
            detail: qsTr("Days already sorted are left as they are.")
            PillButton {
                objectName: "sortYesterday"
                big: true
                variant: "primary"
                enabled: !root.s.busy
                text: qsTr("Sort yesterday")
                onClicked: root.engine.sortYesterday()
            }
        }
        CardRow {
            title: qsTr("One day")
            DateButton {
                objectName: "dayPick"
                label: qsTr("Choose a day")
                date: root.day
                today: root.s.today || ""
                onPicked: (d) => root.day = d
            }
            PillButton {
                objectName: "sortDay"
                big: true
                enabled: !root.s.busy && root.day !== ""
                text: qsTr("Sort")
                accessibleName: qsTr("Sort the chosen day")
                onClicked: root.engine.sortDay(root.day)
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Look.hairline }
            TaosText { text: qsTr("A range of days"); font.weight: Font.DemiBold; Layout.topMargin: Look.space1 }
            Flow {
                Layout.fillWidth: true
                Layout.bottomMargin: 10
                spacing: Look.space2
                DateButton {
                    objectName: "fromPick"
                    label: qsTr("First day")
                    date: root.from
                    today: root.s.today || ""
                    onPicked: (d) => root.from = d
                }
                DateButton {
                    objectName: "toPick"
                    label: qsTr("Until today")
                    date: root.to
                    today: root.s.today || ""
                    onPicked: (d) => root.to = d
                }
                PillButton {
                    objectName: "sortRange"
                    big: true
                    enabled: !root.s.busy && root.from !== ""
                    text: qsTr("Sort")
                    accessibleName: qsTr("Sort the range of days")
                    onClicked: root.engine.sortRange(root.from, root.to)
                }
            }
        }
    }

    SectionTitle { visible: root.s.runs.length > 0; text: qsTr("Since this window opened") }
    CardGroup {
        objectName: "runs"
        visible: root.s.runs.length > 0
        Repeater {
            model: root.s.runs
            CardRow {
                required property var modelData
                required property int index
                objectName: "run_" + index
                first: index === 0
                glyph: modelData.state === "done" ? "check-circle" : modelData.state === "running" ? "clock" : "alert"
                title: modelData.title + (modelData.state === "running" ? ", " + qsTr("running")
                       : modelData.state === "failed" ? ", " + qsTr("did not finish") : "")
                detail: modelData.detail
                TaosText { text: modelData.at; tabular: true; font.pixelSize: Look.small; color: Look.textSecondary }
            }
        }
    }

    SectionTitle { visible: root.mayChange; text: qsTr("Start over") }
    CardGroup {
        visible: root.mayChange
        CardRow {
            first: true
            title: qsTr("Rebuild every day")
            detail: qsTr("Sorts all kept days again. You are asked first.")
            PillButton {
                objectName: "rebuild"
                big: true
                danger: true
                enabled: !root.s.busy
                text: qsTr("Rebuild...")
                onClicked: root.rebuildAsked()
            }
        }
    }
}
