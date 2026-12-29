// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// One provider. Changes are offered only where the row says it is editable.
Rectangle {
    id: root
    objectName: "providerPage"
    property var engine
    readonly property var p: engine.current
    readonly property bool open: p.name !== undefined
    readonly property bool editable: p.editable === true
    readonly property bool idle: engine.busy === ""
    readonly property bool compact: Look.isCompact(Window.width)
    signal keyAsked()
    signal addressAsked()
    signal priorityAsked()
    signal removeAsked()

    color: Look.ground

    EmptyState {
        anchors.centerIn: parent
        width: Math.min(parent.width - 2 * Look.space5, 320)
        visible: !root.open && root.engine.loaded && root.engine.count > 0
        glyph: "plug"
        title: qsTr("Choose a provider")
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
                ProviderMark { mark: root.p.mark || ({}); size: 60 }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    TaosText {
                        objectName: "providerName"
                        Layout.fillWidth: true
                        text: root.p.title || ""
                        elide: Text.ElideRight
                        font.pixelSize: Look.pageTitle
                        font.weight: Font.Bold
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    RowLayout {
                        spacing: 6
                        Glyph {
                            name: root.p.state === "ok" ? "check-circle" : root.p.state === "bad" ? "alert"
                                  : root.p.state === "off" || root.p.state === "idle" ? "pause" : "info"
                            size: 16
                            color: root.p.state === "ok" ? Look.success : root.p.state === "bad" ? Look.danger
                                   : Look.textTertiary
                        }
                        TaosText {
                            objectName: "statusLine"
                            Layout.fillWidth: true
                            text: root.engine.busy === "check" && root.engine.busyName === root.p.name ? qsTr("Checking...") : root.p.statusLine || ""
                            wrapMode: Text.Wrap
                            font.pixelSize: Look.line
                            color: root.p.state === "bad" ? Look.danger : Look.textSecondary
                            Accessible.ignored: false
                            Accessible.role: Accessible.StaticText
                            Accessible.name: text
                        }
                    }
                }
                PillButton {
                    objectName: "checkNow"
                    visible: root.editable && !root.compact
                    enabled: root.idle
                    big: true
                    glyph: "refresh"
                    text: qsTr("Check now")
                    onClicked: root.engine.check(root.p.name)
                }
                RoundButton {
                    objectName: "checkNowRound"
                    visible: root.editable && root.compact
                    enabled: root.idle
                    glyph: "refresh"
                    accessibleName: qsTr("Check now")
                    onClicked: root.engine.check(root.p.name)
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
                objectName: "readOnly"
                visible: !root.engine.admin || (root.p.machine || "") !== ""
                title: (root.p.machine || "") !== "" ? qsTr("Comes from %1").arg(root.p.machine)
                                                     : qsTr("An administrator can change this")
                detail: (root.p.machine || "") !== "" ? qsTr("It can only be changed on that machine.") : ""
                glyph: (root.p.machine || "") !== "" ? "cpu" : "lock"
            }
            NoteCard {
                objectName: "unused"
                visible: root.p.unused === true
                title: qsTr("No agent uses this provider")
                detail: qsTr("You can switch it off or remove it. Nothing else changes.")
                buttonText: root.p.enabled === true ? qsTr("Switch off") : ""
                onPressed: root.engine.setEnabled(root.p.name, false)
            }

            CardGroup {
                CardRow {
                    first: true
                    title: qsTr("Use this provider")
                    detail: !root.editable ? (root.p.enabled === true ? qsTr("On") : qsTr("Off"))
                            : root.compact ? "" : qsTr("Agents can choose its models")
                    TaosSwitch {
                        id: use
                        objectName: "useSwitch"
                        visible: root.editable
                        enabled: root.idle
                        label: qsTr("Use this provider")
                        checked: root.p.enabled === true
                        onFlipped: function(on) {
                            root.engine.setEnabled(root.p.name, on)
                            checked = Qt.binding(function() { return root.p.enabled === true })
                        }
                    }
                }
                CardRow {
                    visible: (root.p.machine || "") === ""
                    glyph: "key"
                    title: qsTr("Key")
                    detail: root.p.keyState === "stored" && root.compact ? qsTr("Saved, never shown")
                                                                         : root.p.keyWords || ""
                    PillButton {
                        objectName: "replaceKey"
                        visible: root.editable
                        enabled: root.idle
                        big: true
                        text: root.p.keyState === "none" ? qsTr("Add key") : qsTr("Replace")
                        accessibleName: root.p.keyState === "none" ? qsTr("Add a key") : qsTr("Replace the key")
                        onClicked: root.keyAsked()
                    }
                }
                CardRow {
                    glyph: "link"
                    title: qsTr("Address")
                    detail: root.p.address || qsTr("None")
                    PillButton {
                        objectName: "changeAddress"
                        visible: root.editable
                        enabled: root.idle
                        big: true
                        text: qsTr("Change")
                        accessibleName: qsTr("Change the address")
                        onClicked: root.addressAsked()
                    }
                }
                CardRow {
                    objectName: "priorityRow"
                    title: qsTr("Priority")
                    detail: qsTr("%1 · Order when several services can answer, lower goes first")
                        .arg(root.p.priority !== undefined ? root.p.priority : 99)
                    PillButton {
                        objectName: "changePriority"
                        visible: root.editable
                        enabled: root.idle
                        big: true
                        text: qsTr("Change")
                        accessibleName: qsTr("Change the priority")
                        onClicked: root.priorityAsked()
                    }
                }
                CardRow {
                    objectName: "usedBy"
                    glyph: "bot"
                    title: qsTr("Used by")
                    // the page has the room: every name, where the list and the questions shorten
                    detail: root.p.usedByKnown === true && root.p.usedByNames.length > 0
                            ? root.p.usedByNames.join(", ") : root.p.usedBy || ""
                }
            }

            CardGroup {
                objectName: "programCard"
                visible: root.editable && root.p.managed === true
                CardRow {
                    first: true
                    glyph: "play"
                    title: qsTr("Program")
                    detail: root.p.lifecycle === "running" ? qsTr("Running")
                            : root.p.lifecycle === "stopped" ? qsTr("Stopped") : qsTr("Not looked after by taOS")
                    PillButton {
                        objectName: "startStop"
                        visible: root.p.autoManage === true
                        enabled: root.idle
                        big: true
                        text: root.p.lifecycle === "running" ? qsTr("Stop") : qsTr("Start")
                        onClicked: root.p.lifecycle === "running" ? root.engine.stop(root.p.name)
                                                                  : root.engine.start(root.p.name)
                    }
                }
                CardRow {
                    title: qsTr("Start by itself")
                    detail: qsTr("taOS starts it when needed and stops it when idle")
                    TaosSwitch {
                        objectName: "autoSwitch"
                        enabled: root.idle
                        label: qsTr("Start by itself")
                        checked: root.p.autoManage === true
                        onFlipped: function(on) {
                            root.engine.setAutoManage(root.p.name, on)
                            checked = Qt.binding(function() { return root.p.autoManage === true })
                        }
                    }
                }
                CardRow {
                    visible: root.p.autoManage === true
                    title: qsTr("Stop after")
                    detail: qsTr("Minutes without work")
                    TaosCombo {
                        id: minutes
                        objectName: "keepAlive"
                        enabled: root.idle
                        accessibleName: qsTr("Minutes before it stops")
                        model: {
                            const list = [5, 10, 15, 30, 60, 120]
                            const now = root.p.keepAlive
                            return list.indexOf(now) >= 0 || now === undefined ? list : [now].concat(list)
                        }
                        currentIndex: model.indexOf(root.p.keepAlive)
                        onActivated: (i) => root.engine.setKeepAlive(root.p.name, model[i])
                    }
                }
            }

            ModelList {
                Layout.fillWidth: true
                models: root.p.models || []
                provider: root.p.name || ""
            }

            PillButton {
                objectName: "removeProvider"
                Layout.alignment: root.compact ? Qt.AlignHCenter : Qt.AlignRight
                visible: root.editable
                enabled: root.idle
                big: true
                danger: true
                glyph: "trash"
                text: qsTr("Remove provider")
                onClicked: root.removeAsked()
            }
        }
    }
}
