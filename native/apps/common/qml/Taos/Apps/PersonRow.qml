// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0

// One person or agent in a list: avatar, name, one status line, the time, a new-count badge or a dot, and
// optional labels [{text, tone}]. A long name or status ends in "..."; a label that does not fit is left out
// whole, never cut. With `wrapWords` the name and status take a second line first. Return, Enter, Space and a click choose the row. `problem` writes the status in the danger
// colour and bold; an offline row stays quiet.
C.ItemDelegate {
    id: root
    property string name: ""
    property string status: ""
    property string time: ""
    property int newCount: 0
    property bool dot: false
    property bool attention: false        // the status asks something of the reader: accent and bold
    property bool problem: false          // the status says something is wrong: danger colour and bold
    property var labels: []
    property bool selected: false
    property bool offline: false
    property string personKey: ""
    property color agentColor: "transparent"
    property string glyph: ""
    property url picture: ""
    property bool person: false
    property bool wrapWords: false        // for words that must not be cut off, such as which computer
    readonly property bool touch: Look.phoneRoom(Window.width)
    readonly property bool quiet: offline || !enabled
    readonly property string countText: newCount > 99 ? "99+" : String(newCount)
    readonly property string labelText: labels.map(function (l) { return l.text }).join(", ")

    implicitWidth: 312
    // only a second line makes the row taller
    implicitHeight: Math.max(touch ? 44 + 20 : 38 + 16, words.implicitHeight > 41 ? words.implicitHeight + 13 : 0)
    padding: 0
    topPadding: 0; bottomPadding: 0
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.ListItem
    Accessible.name: name
    Accessible.description: [status, time, labelText,
        newCount > 0 ? qsTr("%1 new").arg(newCount) : dot ? qsTr("new") : "",
        offline ? qsTr("offline") : ""].filter(function (s) { return s !== "" }).join(", ")
    Accessible.selected: selected
    Accessible.onPressAction: clicked()
    Keys.onReturnPressed: clicked()
    Keys.onEnterPressed: clicked()

    background: Rectangle {
        radius: Look.radiusRow
        color: root.selected ? Look.selection : root.down ? Look.pressed : root.hovered && root.enabled ? Look.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Look.focusRing
        Behavior on color { ColorAnimation { duration: Look.fast; easing.type: Look.ease } }
    }

    contentItem: Item {
        Avatar {
            id: face
            x: 10
            anchors.verticalCenter: parent.verticalCenter
            size: root.touch ? 44 : 38
            filled: true
            name: root.name
            key: root.personKey
            agentColor: root.agentColor
            offline: root.quiet
            glyph: root.glyph
            picture: root.picture
            person: root.person
        }
        Column {
            id: words
            anchors.left: face.right
            anchors.leftMargin: 12
            anchors.right: parent.right
            anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            spacing: 1
            Item {
                width: parent.width
                height: root.wrapWords ? Math.max(20, who.contentHeight) : 20
                TaosText {
                    id: who
                    objectName: "personName"
                    width: Math.min(implicitWidth, parent.width - (when.width > 0 ? when.width + 8 : 0))
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.name
                    elide: Text.ElideRight
                    wrapMode: root.wrapWords ? Text.Wrap : Text.NoWrap
                    maximumLineCount: root.wrapWords ? 2 : 1
                    font.pixelSize: root.touch ? Look.bodyLarge : Look.body
                    font.weight: Font.DemiBold
                    color: root.quiet ? Look.textTertiary : Look.text
                }
                Row {
                    id: tags
                    x: who.width + 8
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 8
                    readonly property real room: parent.width - x - (when.width > 0 ? when.width + 8 : 0)
                    Repeater {
                        model: root.labels
                        delegate: ColorLabel {
                            required property var modelData
                            objectName: "personLabel"
                            text: modelData.text
                            tone: modelData.tone
                            visible: x + implicitWidth <= tags.room
                        }
                    }
                }
                TaosText {
                    id: when
                    width: text === "" ? 0 : implicitWidth
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.time
                    tabular: true
                    font.pixelSize: Look.small
                    font.weight: Font.Medium
                    color: Look.textTertiary
                }
            }
            Item {
                width: parent.width
                height: root.wrapWords ? Math.max(20, line.contentHeight) : 20
                TaosText {
                    id: line
                    objectName: "personStatus"
                    width: parent.width - (mark.width > 0 ? mark.width + 8 : 0)
                    anchors.verticalCenter: parent.verticalCenter
                    text: root.status.replace(/\s*\n\s*/g, " ")
                    elide: Text.ElideRight
                    wrapMode: root.wrapWords ? Text.Wrap : Text.NoWrap
                    maximumLineCount: root.wrapWords ? 2 : 1
                    font.pixelSize: Look.line
                    font.weight: root.problem || root.attention || root.newCount > 0 ? Font.DemiBold : Font.Normal
                    color: root.quiet ? Look.textTertiary : root.problem ? Look.danger : root.attention ? Look.accent
                         : root.newCount > 0 ? Look.text : Look.textSecondary
                }
                Rectangle {
                    id: mark
                    objectName: "personMark"
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    visible: root.newCount > 0 || root.dot
                    width: !visible ? 0 : root.newCount > 0 ? Math.max(20, num.implicitWidth + 12) : 8
                    height: root.newCount > 0 ? 20 : 8
                    radius: height / 2
                    color: Look.accent
                    TaosText {
                        id: num
                        anchors.centerIn: parent
                        visible: root.newCount > 0
                        text: root.countText
                        font.pixelSize: Look.small
                        font.weight: Font.Bold
                        color: Look.accentText
                    }
                }
            }
        }
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor; enabled: root.enabled }
}
