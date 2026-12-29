// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// One routine: the switch, when it comes due, who it is for and what it asks for.
Rectangle {
    id: root
    objectName: "routinePage"
    property var engine
    readonly property var r: engine.current
    readonly property bool open: r.id !== undefined
    readonly property bool idle: engine.busy === ""
    readonly property bool compact: Look.isCompact(Window.width)
    signal editAsked()
    signal removeAsked()

    color: Look.ground

    EmptyState {
        anchors.centerIn: parent
        width: Math.min(parent.width - 2 * Look.space5, 320)
        visible: !root.open && root.engine.loaded && root.engine.count > 0
        glyph: "clock"
        title: qsTr("Choose a routine")
    }

    Flickable {
        id: scroll
        objectName: "pageScroll"
        anchors.fill: parent
        visible: root.open
        contentHeight: column.implicitHeight + (root.compact ? 2 * Look.space4 : 88)
        boundsBehavior: Flickable.StopAtBounds
        clip: true
        C.ScrollBar.vertical: TaosScrollBar {}

        ColumnLayout {
            id: column
            x: Math.round((scroll.width - width) / 2)
            y: root.compact ? Look.space4 : 44
            width: Math.min(700, scroll.width - 2 * (root.compact ? Look.space4 : Look.space5))
            spacing: 22

            RowLayout {
                Layout.fillWidth: true
                spacing: Look.space4
                Avatar {
                    size: 60
                    filled: true
                    name: root.r.agentName || ""
                    glyph: root.r.agentName ? "" : "clock"
                    offline: root.r.enabled !== true || !root.r.agentName
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    TaosText {
                        objectName: "routineName"
                        Layout.fillWidth: true
                        text: root.r.name || ""
                        wrapMode: Text.Wrap
                        maximumLineCount: 2
                        elide: Text.ElideRight
                        font.pixelSize: Look.pageTitle
                        font.weight: Font.Bold
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    TaosText {
                        objectName: "statusLine"
                        Layout.fillWidth: true
                        text: root.r.words || ""
                        wrapMode: Text.Wrap
                        font.pixelSize: Look.line
                        color: Look.textSecondary
                        Accessible.ignored: false
                        Accessible.role: Accessible.StaticText
                        Accessible.name: text
                    }
                }
                PillButton {
                    objectName: "edit"
                    visible: !root.compact
                    enabled: root.idle
                    big: true
                    glyph: "pencil"
                    text: qsTr("Edit")
                    onClicked: root.editAsked()
                }
                RoundButton {
                    objectName: "editRound"
                    visible: root.compact
                    enabled: root.idle
                    glyph: "pencil"
                    accessibleName: qsTr("Edit")
                    onClicked: root.editAsked()
                }
            }

            NoteCard {
                objectName: "actionError"
                visible: root.engine.actionError !== ""
                tone: "danger"
                glyph: "alert"
                title: root.engine.actionError
            }
            NoteCard {
                objectName: "actionNotice"
                visible: root.engine.notice !== ""
                tone: "success"
                glyph: "check-circle"
                title: root.engine.notice
            }
            NoteCard {
                objectName: "unreadable"
                visible: root.r.readable === false
                tone: "warning"
                glyph: "alert"
                title: qsTr("This schedule cannot be read")
                detail: qsTr("It may never come due. Edit it to set a new time.")
            }

            CardGroup {
                CardRow {
                    first: true
                    title: qsTr("Switched on")
                    detail: root.r.enabled === true ? qsTr("Comes due on its schedule") : qsTr("Waits until you switch it on")
                    TaosSwitch {
                        objectName: "onSwitch"
                        enabled: root.idle
                        label: qsTr("Switched on")
                        checked: root.r.enabled === true
                        onFlipped: function(on) {
                            root.engine.setEnabled(root.r.id, on)
                            checked = Qt.binding(function() { return root.r.enabled === true })
                        }
                    }
                }
                CardRow {
                    objectName: "scheduleRow"
                    glyph: "repeat"
                    title: root.r.words || ""
                    detail: qsTr("Cron %1, in UTC on the controller").arg(root.r.schedule)
                }
                CardRow {
                    objectName: "nextRow"
                    glyph: "calendar"
                    title: qsTr("Next")
                    detail: root.r.nextText || ""
                }
                CardRow {
                    objectName: "lastRow"
                    glyph: "history"
                    title: qsTr("Last due")
                    detail: root.r.lastText || ""
                }
                CardRow {
                    objectName: "agentRow"
                    glyph: "bot"
                    title: qsTr("Agent")
                    detail: root.r.agent || qsTr("None")
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Look.space2
                TaosText {
                    Layout.leftMargin: Look.space1
                    text: qsTr("What it does")
                    font.pixelSize: Look.title
                    font.weight: Font.DemiBold
                    Accessible.ignored: false
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }
                CardGroup {
                    CardRow {
                        objectName: "instructions"
                        first: true
                        visible: (root.r.description || "") !== ""
                        title: qsTr("Instructions")
                        detail: root.r.description || ""
                    }
                    CardRow {
                        objectName: "commandRow"
                        first: (root.r.description || "") === ""
                        title: qsTr("Command")
                        detail: root.r.command || ""
                    }
                }
                TaosText {
                    objectName: "limits"
                    Layout.fillWidth: true
                    Layout.leftMargin: Look.space1
                    text: qsTr("The controller only carries out commands that are built into it, and keeps no result. \"Last due\" is when the time came, not proof that it ran.")
                    wrapMode: Text.Wrap
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                    Accessible.ignored: false
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
            }

            PillButton {
                objectName: "removeRoutine"
                Layout.alignment: root.compact ? Qt.AlignHCenter : Qt.AlignRight
                enabled: root.idle
                big: true
                danger: true
                glyph: "trash"
                text: qsTr("Delete routine")
                onClicked: root.removeAsked()
            }
        }
    }
}
