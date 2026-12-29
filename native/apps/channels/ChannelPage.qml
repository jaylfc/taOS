// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// One channel: the switch, its state, and what it was set up with.
Rectangle {
    id: root
    objectName: "channelPage"
    property var engine
    readonly property var c: engine.current
    readonly property bool open: c.id !== undefined
    readonly property bool idle: engine.busy === ""
    readonly property bool compact: Look.isCompact(Window.width)
    signal editAsked()
    signal removeAsked()

    color: Look.ground

    EmptyState {
        anchors.centerIn: parent
        width: Math.min(parent.width - 2 * Look.space5, 320)
        visible: !root.open && root.engine.loaded && root.engine.count > 0
        glyph: "message"
        title: qsTr("Choose a channel")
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
                    name: root.c.kind || ""
                    glyph: "message"
                    offline: root.c.enabled !== true
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    TaosText {
                        objectName: "channelName"
                        Layout.fillWidth: true
                        text: root.c.kind || ""
                        wrapMode: Text.Wrap
                        font.pixelSize: Look.pageTitle
                        font.weight: Font.Bold
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    TaosText {
                        objectName: "statusLine"
                        Layout.fillWidth: true
                        text: root.c.agent ? qsTr("%1 · %2").arg(root.c.agent).arg(root.c.state) : ""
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
                    enabled: root.idle && root.engine.formReady
                    big: true
                    glyph: "pencil"
                    text: qsTr("Edit")
                    onClicked: root.editAsked()
                }
                RoundButton {
                    objectName: "editRound"
                    visible: root.compact
                    enabled: root.idle && root.engine.formReady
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

            CardGroup {
                CardRow {
                    first: true
                    title: qsTr("Switched on")
                    detail: root.c.enabled === true ? qsTr("Kept in use") : qsTr("Kept, but not to be used")
                    TaosSwitch {
                        objectName: "onSwitch"
                        enabled: root.idle
                        label: qsTr("Switched on")
                        checked: root.c.enabled === true
                        onFlipped: function(on) {
                            root.engine.setEnabled(root.c.id, on)
                            checked = Qt.binding(function() { return root.c.enabled === true })
                        }
                    }
                }
                CardRow {
                    objectName: "agentRow"
                    glyph: "bot"
                    title: qsTr("Agent")
                    detail: root.c.agent || ""
                }
            }

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Look.space2
                TaosText {
                    Layout.leftMargin: Look.space1
                    text: qsTr("Set up")
                    font.pixelSize: Look.title
                    font.weight: Font.DemiBold
                    Accessible.ignored: false
                    Accessible.role: Accessible.Heading
                    Accessible.name: text
                }
                CardGroup {
                    CardRow {
                        first: true
                        visible: (root.c.fields || []).length === 0
                        title: qsTr("Nothing to set up")
                    }
                    Repeater {
                        model: root.c.fields || []
                        CardRow {
                            required property var modelData
                            required property int index
                            objectName: "value_" + index
                            first: index === 0
                            title: modelData.label
                            detail: modelData.text
                        }
                    }
                }
                TaosText {
                    objectName: "limits"
                    Layout.fillWidth: true
                    Layout.leftMargin: Look.space1
                    text: qsTr("Saving a channel does not start it: the controller reports what is running, and keeps no record of problems.")
                    wrapMode: Text.Wrap
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                    Accessible.ignored: false
                    Accessible.role: Accessible.StaticText
                    Accessible.name: text
                }
            }

            PillButton {
                objectName: "removeChannel"
                Layout.alignment: root.compact ? Qt.AlignHCenter : Qt.AlignRight
                enabled: root.idle
                big: true
                danger: true
                glyph: "trash"
                text: qsTr("Remove channel")
                onClicked: root.removeAsked()
            }
        }
    }
}
