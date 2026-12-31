// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// One agent of the agents panel: its mark, name, state and last step, the actions that fit its state, and below them a
// refusal in words or the question asked before stopping.
Rectangle {
    id: line
    property var panel: null
    property var row: null
    signal showMe(var item)
    readonly property string subtitle: {
        if (!row) return ""
        var s = panel.stateWords(row), d = panel.doing(row)
        return d === "" ? s : s + " \u00b7 " + d
    }
    // As a string, so that the buttons are only made anew when the controls change, not on every word that does.
    readonly property string controls: row ? panel.ids(row).join(" ") : ""
    objectName: row ? "agentLine:" + row.name : ""
    height: row ? column.implicitHeight + 16 : 0
    visible: row !== null
    radius: Math.round(16 * Theme.radiusScale)
    color: over.hovered ? Theme.hover : Theme.track
    border.width: row && row.waiting ? 1 : 0
    border.color: Theme.attention
    Accessible.role: Accessible.ListItem
    Accessible.name: row ? row.title + ", " + subtitle : ""

    HoverHandler { id: over }
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.RightButton
        onClicked: (m) => {
            var p = mapToItem(line.panel, m.x, m.y)
            line.panel.openMenu(line.row.name, p.x, p.y)
        }
    }

    // press and hold: a passive handler, so a list that is being scrolled ends it
    TapHandler {
        onLongPressed: {
            var p = line.mapToItem(line.panel, point.position.x, point.position.y)
            line.panel.openMenu(line.row.name, p.x, p.y)
        }
    }

    Column {
        id: column
        x: 10; y: 8
        width: parent.width - 20
        spacing: 8

        Item {
            width: parent.width
            height: Math.max(40, words.implicitHeight)
            Rectangle {
                objectName: line.row ? "agentMark:" + line.row.name : ""
                anchors.verticalCenter: parent.verticalCenter
                width: 34; height: 34
                radius: 17
                color: line.row && line.row.waiting ? Theme.attention : Theme.surface
                Text {
                    anchors.centerIn: parent
                    text: line.row ? (line.row.waiting ? "?" : line.row.mark) : ""
                    textFormat: Text.PlainText
                    color: line.row && line.row.waiting ? Theme.attentionText : Theme.text
                    font.family: Theme.fontStack
                    font.pixelSize: Theme.fontSize + 2
                    font.weight: Font.DemiBold
                    Accessible.ignored: true
                }
            }
            Column {
                id: words
                anchors.verticalCenter: parent.verticalCenter
                x: 44
                width: parent.width - x - buttons.width - 6
                spacing: 1
                Text {
                    objectName: line.row ? "agentName:" + line.row.name : ""
                    width: parent.width
                    elide: Text.ElideRight
                    text: line.row ? line.row.title : ""
                    textFormat: Text.PlainText
                    color: Theme.text
                    font.family: Theme.fontStack
                    font.pixelSize: Theme.fontSize + 1
                    font.weight: Font.DemiBold
                    Accessible.ignored: true
                }
                Text {
                    objectName: line.row ? "agentState:" + line.row.name : ""
                    width: parent.width
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    text: line.subtitle
                    textFormat: Text.PlainText
                    color: Theme.textSecondary
                    font.family: Theme.fontStack
                    font.pixelSize: Theme.fontSize
                    Accessible.ignored: true
                }
            }
            Row {
                id: buttons
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4
                Repeater {
                    model: line.row && !line.row.confirm ? line.controls.split(" ").filter(c => c) : []
                    delegate: AgentButton {
                        required property string modelData
                        kind: modelData
                        panel: line.panel
                        name: line.row ? line.row.name : ""
                        title: line.row ? line.row.title : ""
                        enabled: !line.row || line.row.busy === "" || modelData === "message" || modelData === "open"
                        onShowMe: line.showMe(line)
                    }
                }
            }
        }

        Text {
            objectName: line.row ? "agentError:" + line.row.name : ""
            visible: text !== ""
            width: parent.width
            wrapMode: Text.WordWrap
            text: line.row ? line.row.error : ""
            textFormat: Text.PlainText
            color: Theme.danger
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }

        Column {
            visible: line.row !== null && line.row.confirm
            width: parent.width
            spacing: 8
            Text {
                objectName: line.row ? "agentConfirm:" + line.row.name : ""
                width: parent.width
                wrapMode: Text.WordWrap
                text: line.row ? qsTr("Stop %1? What it is doing now is interrupted.").arg(line.row.title) : ""
                textFormat: Text.PlainText
                color: Theme.text
                font.family: Theme.fontStack
                font.pixelSize: Theme.fontSize
                Accessible.role: Accessible.StaticText
                Accessible.name: text
            }
            Row {
                anchors.right: parent.right
                spacing: 8
                Repeater {
                    model: line.row && line.row.confirm ? line.controls.split(" ") : []
                    delegate: DockButton {
                        id: answer
                        required property string modelData
                        readonly property bool kbd: line.row !== null && line.panel.curName === line.row.name && line.panel.curId === modelData
                        objectName: line.row ? "agentAction:" + line.row.name + ":" + modelData : ""
                        text: modelData === "cancel" ? qsTr("Cancel") : qsTr("Stop")
                        destructive: modelData === "confirm"
                        spoken: line.row ? line.panel.word(modelData, line.row.title) : ""
                        border.width: kbd && line.panel.keys ? 2 : 0
                        onKbdChanged: if (kbd) answer.forceActiveFocus()
                        Component.onCompleted: if (kbd) { answer.forceActiveFocus(); line.showMe(line) }
                        onClicked: line.panel.press(line.row.name, modelData)
                        Keys.onPressed: (e) => { line.panel.handle(e); e.accepted = true }
                    }
                }
            }
        }
    }
}
