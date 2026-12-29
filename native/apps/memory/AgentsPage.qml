// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// What each agent has and how it is set.
PageFrame {
    id: root
    objectName: "agentsPage"

    readonly property var list: engine ? engine.agents : ({ rows: [] })
    readonly property var a: engine ? engine.agent : ({})
    readonly property bool chosen: a.name !== undefined
    readonly property bool mayChange: engine !== undefined && engine.admin
    readonly property bool beside: width >= 760
    readonly property bool idle: engine !== undefined && engine.busy === ""

    title: qsTr("Agents")
    headShown: !(compact && chosen)
    detail: qsTr("What each agent keeps in memory, and how.")
    glyph: "bot"
    discColor: Look.fillHue("orange")
    columnWidth: beside ? 960 : Look.readWidth

    function choose() {
        if (beside && !chosen && list.rows.length > 0 && mayChange)
            engine.chooseAgent(list.rows[0].name)
    }
    onListChanged: Qt.callLater(choose)

    NoteCard {
        objectName: "readOnly"
        visible: !root.mayChange
        glyph: "lock"
        title: qsTr("Only an administrator sees how an agent is set")
    }
    NoteCard {
        objectName: "agentsError"
        visible: !!root.list.error
        tone: "danger"
        glyph: "wifi-off"
        title: root.list.loaded ? qsTr("This list may be old") : qsTr("The agents could not be read")
        detail: root.list.error || ""
        buttonText: qsTr("Try again")
        onPressed: root.engine.refresh()
    }
    Repeater {
        model: root.list.loading && !root.list.loaded ? 3 : 0
        Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 52; radius: Look.radiusRow }
    }
    EmptyState {
        objectName: "noAgents"
        Layout.fillWidth: true
        Layout.topMargin: Look.space6
        visible: root.list.loaded === true && root.list.rows.length === 0
        glyph: "bot"
        title: qsTr("No agent yet")
        detail: qsTr("Add an agent in the Agents app. What it keeps is set here.")
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space5

        ColumnLayout {
            Layout.alignment: Qt.AlignTop
            Layout.fillWidth: !root.beside
            Layout.preferredWidth: 300
            Layout.maximumWidth: root.beside ? 300 : -1
            visible: root.list.rows.length > 0 && (root.beside || !root.chosen)
            CardGroup {
                Repeater {
                    model: root.list.rows.length
                    PickRow {
                        required property int index
                        readonly property var entry: root.list.rows[index] || ({})
                        objectName: "agent_" + entry.name
                        Layout.leftMargin: -10
                        Layout.rightMargin: -10
                        title: entry.title || ""
                        detail: entry.line || ""
                        glyph: "bot"
                        discColor: entry.color || Look.avatarColor(entry.name || "")
                        enabled: root.mayChange
                        opens: root.mayChange && !root.beside
                        selected: root.beside && root.a.name === entry.name
                        onClicked: root.engine.chooseAgent(entry.name)
                    }
                }
            }
        }

        ColumnLayout {
            objectName: "agentDetail"
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            visible: root.chosen && root.mayChange
            spacing: Look.space4

            PillButton {
                objectName: "agentBack"
                visible: !root.beside
                big: true
                glyph: "chevron-left"
                text: qsTr("All agents")
                onClicked: root.engine.chooseAgent("")
            }
            TaosText {
                objectName: "agentName"
                Layout.fillWidth: true
                text: root.a.title || ""
                elide: Text.ElideRight
                font.pixelSize: Look.heading
                font.weight: Font.Bold
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            NoteCard {
                objectName: "agentError"
                visible: !!root.a.error
                tone: "danger"
                glyph: "wifi-off"
                title: qsTr("These settings could not be read, so they cannot be changed")
                detail: root.a.error || ""
                buttonText: qsTr("Try again")
                onPressed: root.engine.refresh()
            }
            Repeater {
                model: root.a.loading && !root.a.loaded ? 3 : 0
                Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 48; radius: Look.radiusRow }
            }

            SectionTitle { visible: root.a.loaded === true; text: qsTr("Strategy") }
            CardGroup {
                visible: root.a.loaded === true
                Repeater {
                    model: (root.a.choices || []).length
                    PickRow {
                        required property int index
                        readonly property var entry: (root.a.choices || [])[index] || ({})
                        objectName: "strategy_" + entry.id
                        Layout.leftMargin: -10
                        Layout.rightMargin: -10
                        title: entry.title || ""
                        choice: true
                        checked_: root.a.strategy === entry.id
                        enabled: root.idle && !root.a.error
                        onClicked: root.engine.setStrategy(root.a.name, entry.id)
                    }
                }
            }

            SectionTitle { visible: root.a.loaded === true; text: qsTr("What it keeps") }
            CardGroup {
                visible: root.a.loaded === true
                Repeater {
                    model: (root.a.layers || []).length
                    CardRow {
                        required property int index
                        readonly property var entry: (root.a.layers || [])[index] || ({})
                        first: index === 0
                        title: entry.title || ""
                        detail: entry.detail || ""
                        TaosSwitch {
                            objectName: "layer_" + entry.id
                            label: entry.title || ""
                            checked: entry.on === true
                            enabled: root.idle && !root.a.error
                            onFlipped: (on) => root.engine.setLayer(root.a.name, entry.id, on)
                        }
                    }
                }
            }
            TaosText {
                objectName: "agentNote"
                Layout.fillWidth: true
                visible: root.a.loaded === true
                text: (root.a.layersSet ? "" : qsTr("Nothing has been chosen yet. "))
                      + qsTr("These choices are kept for this agent. The memory service does not act on them yet.")
                wrapMode: Text.Wrap
                font.pixelSize: Look.small
                color: Look.textSecondary
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
        }
    }
}
