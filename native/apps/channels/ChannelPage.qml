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
    signal addAsked()
    /// Why there is no channel here. One just added counts as being read until the list has it.
    readonly property string without: open ? ""
        : engine.errorText !== "" && (!engine.loaded || engine.selected !== 0) ? "error"
        : !engine.loaded || (engine.selected !== 0 && engine.loading) ? "loading"
        : engine.selected !== 0 ? "error"
        : engine.count === 0 ? "empty" : engine.groups.length === 0 ? "none" : "choose"

    color: Look.ground

    // only while this pane is the one being read: the narrow list has its own
    Loader {
        anchors.fill: parent
        active: !root.open && (!root.compact || root.engine.selected !== 0)
        sourceComponent: NoChannel { engine: root.engine; what: root.without; onAddAsked: root.addAsked() }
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
                KindTile {
                    size: 60
                    kind: root.c.type || ""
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
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 6
                        StateGlyph { stateKey: root.c.stateKey || "unknown" }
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
                    title: qsTr("Use this channel")
                    detail: root.c.stateDetail || ""
                    TaosSwitch {
                        objectName: "onSwitch"
                        enabled: root.idle
                        label: qsTr("Use this channel")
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
                    text: qsTr("Saving a channel does not start it, and the controller keeps no record of problems.")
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
