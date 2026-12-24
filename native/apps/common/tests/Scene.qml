// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The approved picture Main.png, built from the parts: the list, and beside it (on a wide window) the question.
// variant: scene | empty | offline | long
Item {
    id: scene
    property string variant: "scene"
    readonly property bool wide: !Look.isCompact(width)
    readonly property string longName: "The agent with the longest name anybody ever gave one of them"
    readonly property var groups: variant === "empty" ? [] : [
        { title: "Coding team", hue: "blue", rows: [
            { name: "taOS lead", c: "purple", g: "code", s: "Running a command, 33 s", t: "now", l: [{text: "leads", tone: "purple"}] },
            { name: variant === "long" ? longName : "Slate", c: "teal", g: "code", t: "now", l: [{text: "devices", tone: "teal"}],
              s: variant === "long" ? "Building the new version and writing down everything that happens on the way" : "Building the new version" },
            { name: "Phone", c: "blue", g: "code", s: "Wants to know something", t: "2 min", l: [{text: "devices", tone: "teal"}], ask: true },
            { name: "Terminal windows", c: "orange", g: "code", s: "Finished 0.4.1", t: "6 min", l: [{text: "leads", tone: "purple"}] } ] },
        { title: "Builders", hue: "green", rows: [
            { name: "Kilo Build 1", c: "green", g: "bot", s: "Writing tests", t: "now", n: variant === "long" ? 140 : 0 },
            { name: "Kilo Build 2", c: "green", g: "bot", s: "Idle since 18:40", t: "1 h" },
            { name: "Grok Build 1", c: "green", g: "bot", s: "Offline since yesterday", t: "1 d", off: true } ] },
        { title: "Not grouped", hue: "", rows: [ { name: "Stanley", c: "pink", g: "bot", s: "Idle since 14:05", t: "6 h" } ] }
    ]

    RowLayout {
        anchors.fill: parent
        spacing: 0
        SideList {
            id: side
            Layout.fillHeight: true
            Layout.preferredWidth: implicitWidth
            title: "Agents"
            actionGlyph: "plus"; actionName: "New agent"
            filterGlyph: "tag"; filterName: "Filter by label"
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                Column {
                    width: parent.width
                    spacing: 12
                    Repeater {
                        model: scene.groups
                        delegate: Column {
                            id: group
                            required property var modelData
                            width: parent.width
                            spacing: 2
                            GroupHeader {
                                id: head
                                width: parent.width
                                title: group.modelData.title
                                count: group.modelData.rows.length
                                groupColor: group.modelData.hue !== "" ? Look.hue(group.modelData.hue) : Look.textSecondary
                            }
                            Repeater {
                                model: group.modelData.rows
                                delegate: PersonRow {
                                    required property var modelData
                                    width: group.width
                                    visible: head.open
                                    name: modelData.name
                                    status: scene.variant === "offline" ? "Offline since 20:10" : modelData.s
                                    time: modelData.t
                                    labels: modelData.l || []
                                    glyph: modelData.g
                                    agentColor: Look.fillHue(modelData.c)
                                    offline: scene.variant === "offline" || !!modelData.off
                                    attention: !!modelData.ask && scene.variant !== "offline"
                                    dot: attention
                                    newCount: modelData.n || 0
                                    selected: scene.wide && modelData.name === "Phone"
                                }
                            }
                        }
                    }
                }
                EmptyState {
                    anchors.centerIn: parent
                    width: parent.width - 24
                    visible: scene.variant === "empty"
                    glyph: "bot"
                    title: "No agents yet"
                    detail: "Add one with the round button at the top."
                }
            }
        }
        Item {
            visible: scene.wide
            Layout.fillWidth: true
            Layout.fillHeight: true
            Column {
                visible: scene.variant !== "empty"
                width: Math.min(parent.width - 72, Look.readWidth + 112)
                x: (parent.width - width) / 2
                y: 56
                spacing: 22
                RowLayout {
                    width: parent.width
                    spacing: 16
                    Avatar { filled: true; size: 64; glyph: "code"; agentColor: Look.fillHue("blue") }
                    Column {
                        Layout.fillWidth: true
                        spacing: 2
                        Row {
                            spacing: 12
                            TaosText { text: "Phone"; font.pixelSize: Look.pageTitle; font.weight: Font.Bold }
                            ColorLabel { text: "devices"; tone: "teal"; anchors.verticalCenter: parent.verticalCenter }
                        }
                        TaosText { width: parent.width; text: "Waiting for your answer for 2 minutes"; elide: Text.ElideRight; color: Look.textSecondary }
                    }
                    PillButton { big: true; variant: "primary"; glyph: "message"; text: "Message" }
                    PillButton { big: true; glyph: "terminal"; text: "Session" }
                    PillButton { big: true; glyph: "folder"; text: "Organise" }
                    RoundButton { glyph: "more"; accessibleName: "More: pause, restart, stop" }
                }
                AskCard {
                    width: parent.width
                    question: "Can I restart your phone tonight?"
                    detail: scene.variant === "long"
                        ? "It takes about two minutes. Before that the phone copies its photos, notes and recordings to the home server, "
                          + "checks every copy, and only then restarts. If one copy does not match, nothing is restarted and you are told "
                          + "which file it was, so you can look at it yourself before anything else happens to the phone."
                        : "It takes about two minutes. Nothing is deleted."
                }
            }
        }
    }
}
