// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Is memory working, what needs attention, how much it holds and for whom.
PageFrame {
    id: root
    objectName: "overviewPage"
    signal pageAsked(string page)

    readonly property var o: engine ? engine.overview : ({})
    readonly property bool waiting: o.verdict === undefined || o.verdict === "loading"

    title: o.headline || ""
    detail: o.line || ""
    glyph: o.verdict === "ok" ? "check-circle" : o.verdict === "attention" ? "alert"
           : o.verdict === "limited" ? "lock" : "info"
    discColor: Look.fillHue(o.verdict === "ok" ? "green" : o.verdict === "attention" ? "orange"
                            : o.verdict === "limited" ? "blue" : "grey")
    actions: RoundButton {
        objectName: "refresh"
        glyph: "refresh"
        accessibleName: qsTr("Refresh")
        onClicked: root.engine.refresh()
    }

    ColumnLayout {
        objectName: "overviewSkeleton"
        Layout.fillWidth: true
        visible: root.waiting
        spacing: Look.space3
        Accessible.ignored: false
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("Looking at the memory service")
        Repeater {
            model: 5
            Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 56; radius: Look.radiusRow }
        }
    }

    Repeater {
        model: root.waiting ? [] : (root.o.attention || [])
        NoteCard {
            required property var modelData
            objectName: "attention_" + modelData.id
            tone: modelData.tone
            glyph: "alert"
            title: modelData.title
            detail: modelData.detail
            readonly property bool unread: modelData.id === "stats" || modelData.id === "catalog"
            buttonText: unread ? qsTr("Try again") : qsTr("Look")
            onPressed: unread ? root.engine.refresh() : root.pageAsked(modelData.page)
        }
    }

    ColumnLayout {
        objectName: "figures"
        Layout.fillWidth: true
        visible: !root.waiting
        spacing: 0
        Repeater {
            model: root.o.figures || []
            ColumnLayout {
                id: meter
                required property var modelData
                required property int index
                objectName: "figure_" + modelData.id
                Layout.fillWidth: true
                spacing: 0
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: modelData.label + ": " + modelData.value + ", " + modelData.note
                Rectangle { Layout.fillWidth: true; implicitHeight: 1; visible: meter.index > 0; color: Look.hairline }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: 12
                    Layout.bottomMargin: 12
                    spacing: Look.space3
                    Disc { glyph: meter.modelData.glyph; hue: meter.modelData.color }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 0
                        TaosText { Layout.fillWidth: true; text: meter.modelData.label; wrapMode: Text.Wrap
                                   font.weight: Font.DemiBold }
                        TaosText { Layout.fillWidth: true; text: meter.modelData.note; wrapMode: Text.Wrap
                                   font.pixelSize: Look.small; color: Look.textSecondary }
                    }
                    TaosText {
                        text: meter.modelData.value
                        tabular: true
                        // a number is the large thing on the line; words that say there is none are not
                        readonly property bool numeral: /^[0-9]/.test(text)
                        font.pixelSize: numeral ? Look.heading : Look.body
                        font.weight: numeral ? Font.DemiBold : Font.Normal
                        color: numeral ? Look.text : Look.textSecondary
                    }
                }
            }
        }
    }

    SectionTitle {
        visible: !root.waiting
        text: qsTr("Who it remembers for")
    }
    CardGroup {
        objectName: "rememberedFor"
        visible: !root.waiting
        Repeater {
            model: (root.o.agents || []).slice(0, 5)
            PickRow {
                required property var modelData
                objectName: "who_" + modelData.name
                Layout.leftMargin: -10
                Layout.rightMargin: -10
                title: modelData.title
                detail: modelData.line
                glyph: "bot"
                discColor: modelData.color || Look.avatarColor(modelData.name)
                opens: true
                onClicked: {
                    root.engine.chooseAgent(modelData.name)
                    root.pageAsked("agents")
                }
            }
        }
        PickRow {
            objectName: "allAgents"
            Layout.leftMargin: -10
            Layout.rightMargin: -10
            visible: (root.o.agents || []).length > 5
            title: qsTr("All %1 agents").arg((root.o.agents || []).length)
            opens: true
            onClicked: root.pageAsked("agents")
        }
        CardRow {
            visible: (root.o.agents || []).length === 0
            first: true
            glyph: "bot"
            title: root.o.agentsError ? qsTr("The agents could not be read") : qsTr("No agent yet")
            detail: root.o.agentsError || qsTr("Add an agent in the Agents app and it is listed here.")
        }
    }
}
