// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

// A kanban card as a tile: the title (two lines), labels, a priority mark that has a shape, the holder with how
// long they have held it, strikes, comment count and a blocked mark. A pending action shows what is happening;
// a refusal shows in plain words under the title. The tile only presents: the owner of the board wires it up.
Item {
    id: root
    property string cardId: ""
    property string title: ""
    property string status: "open"
    property int priority: 0
    property string priorityName: ""
    property var labels: []
    property string holder: ""
    property string holderName: holder
    property bool holderIsMe: false
    property string age: ""
    property string held: ""
    property int strikes: 0
    property string strikeStep: ""
    property bool pending: false
    property string pendingText: ""
    property string errorText: ""
    property bool blocked: false
    property bool isNew: false
    property int comments: 0
    property string preview: ""
    property bool selected: false         // open in the inspector
    property bool cursor: false           // the keyboard is here
    property bool dragging: false
    property bool compact: false          // phone: roomier touch target
    property bool showPreview: false
    signal activated()
    signal menuRequested()
    signal longPressed()
    property bool _skipTap: false

    implicitHeight: body.implicitHeight + 20
    implicitWidth: 240
    opacity: dragging ? 0.35 : pending ? 0.78 : 1
    Behavior on opacity { NumberAnimation { duration: Look.fast } }

    Accessible.role: Accessible.Button
    Accessible.name: qsTr("%1, %2%3%4").arg(title).arg(status === "claimed" ? qsTr("in progress") : status === "closed" ? qsTr("done") : status === "open" ? qsTr("ready") : status)
        .arg(priority > 0 ? qsTr(", %1 priority").arg(priorityName) : "").arg(holderName !== "" ? qsTr(", held by %1").arg(holderName) : "")
    Accessible.onPressAction: root.activated()

    Rectangle {
        id: frame
        anchors.fill: parent
        radius: 10
        color: root.selected ? Look.selection : hover.hovered ? Look.raised : Look.card
        border.width: root.cursor ? 2 : 1
        border.color: root.cursor ? Look.focusRing : root.errorText !== "" ? Look.tint(Look.danger, 0.6)
                    : root.selected ? Look.tint(Look.accent, 0.7) : Look.hairline
        Behavior on color { ColorAnimation { duration: Look.fast } }
        // a card that arrived while the board was open blinks once
        Rectangle {
            id: flash
            anchors.fill: parent; radius: parent.radius; color: Look.tint(Look.accent, 0.22)
            opacity: 0
            SequentialAnimation on opacity {
                running: root.isNew && !Look.reduceMotion
                NumberAnimation { from: 0.9; to: 0; duration: 1400; easing.type: Easing.OutCubic }
            }
        }
    }

    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler {
        gesturePolicy: TapHandler.ReleaseWithinBounds
        onTapped: { if (root._skipTap) { root._skipTap = false; return } root.activated() }
        onLongPressed: { if (!root._skipTap) root.longPressed() }
    }
    TapHandler {
        acceptedButtons: Qt.RightButton
        onTapped: root.menuRequested()
    }

    ColumnLayout {
        id: body
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 10 }
        spacing: 6

        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Glyph {
                visible: root.priority > 0
                Layout.alignment: Qt.AlignTop
                Layout.topMargin: 1
                name: root.priority >= 3 ? "alert" : root.priority === 2 ? "chevron-up" : "minus"
                size: 14; stroke: 2.2
                color: root.priority >= 3 ? Look.danger : root.priority === 2 ? Look.warning : Look.textTertiary
                Accessible.ignored: true
            }
            TaosText {
                Layout.fillWidth: true
                text: root.title
                wrapMode: Text.Wrap
                maximumLineCount: 2
                elide: Text.ElideRight
                font.pixelSize: root.compact ? Look.bodyMedium : Look.body
                font.weight: Font.Medium
                lineHeight: 1.15
            }
            C.AbstractButton {
                id: more
                TouchTarget {}
                visible: hover.hovered || root.compact || root.cursor
                implicitWidth: root.compact ? 32 : 22; implicitHeight: root.compact ? 32 : 22
                Layout.alignment: Qt.AlignTop
                // on a phone the 44 px reach stays inside the tile
                Layout.topMargin: Look.phoneRoom(Window.width) ? -4 : root.compact ? -6 : -2
                Layout.rightMargin: -4
                focusPolicy: Qt.NoFocus
                hoverEnabled: true
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("Move or change %1").arg(root.title)
                onPressedChanged: if (pressed) root._skipTap = true
                onClicked: root.menuRequested()
                background: Rectangle { radius: 6; color: more.hovered ? Look.hover : "transparent" }
                contentItem: Glyph { anchors.centerIn: parent; name: "more"; size: 16; stroke: 2.4; color: Look.textSecondary }
            }
        }

        TaosText {
            visible: root.showPreview && root.preview !== ""
            Layout.fillWidth: true
            text: root.preview
            wrapMode: Text.Wrap
            maximumLineCount: 1
            elide: Text.ElideRight
            color: Look.textSecondary
            font.pixelSize: Look.small
        }

        Flow {
            visible: root.labels.length > 0
            Layout.fillWidth: true
            spacing: 4
            Repeater {
                model: Math.min(root.labels.length, 3)
                delegate: Chip { required property int index; text: root.labels[index]; implicitHeight: 18 }
            }
            Chip { visible: root.labels.length > 3; text: "+" + (root.labels.length - 3); implicitHeight: 18 }
        }

        TaosText {
            visible: root.errorText !== ""
            Layout.fillWidth: true
            text: root.errorText
            wrapMode: Text.Wrap
            color: Look.danger
            font.pixelSize: Look.small
            Accessible.ignored: false
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }

        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Avatar { visible: root.holder !== ""; name: root.holder; person: root.holderIsMe; size: 20 }
            TaosText {
                visible: root.holder !== ""
                text: root.holderName + (root.held !== "" && root.status === "claimed" ? " " + root.held : "")
                color: Look.textSecondary
                font.pixelSize: Look.small
                elide: Text.ElideRight
                Layout.maximumWidth: root.width - 130
            }
            Item { Layout.fillWidth: true }
            Chip {
                visible: root.blocked
                text: qsTr("Blocked"); tone: "warning"; glyph: "clock"; implicitHeight: 18
            }
            Chip {
                visible: root.strikes > 0
                text: String(root.strikes); tone: "danger"; glyph: "alert"; implicitHeight: 18
                accessibleName: qsTr("%n failed attempt(s)", "", root.strikes)
            }
            RowLayout {
                visible: root.comments > 0
                spacing: 3
                Glyph { name: "message"; size: 12; stroke: 1.8; color: Look.textTertiary }
                TaosText { text: root.comments; color: Look.textTertiary; font.pixelSize: Look.caption }
            }
            TaosText {
                text: root.pending ? root.pendingText + "..." : root.age
                color: root.pending ? Look.accent : Look.textTertiary
                font.pixelSize: Look.caption
                font.features: { "tnum": 1 }
            }
        }
    }
}
