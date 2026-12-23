// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// One row of the Timeline: the bar from the claim to the close (open work runs to now), the marks for
// created, claimed and closed, and the words a person reads: title, who, from, to. A card that was never
// claimed has no bar; it shows its marks and says so. On a phone the bar is a narrow column.
Item {
    id: root
    required property var row       // the engine's bar for one card
    required property bool narrow
    /// set by the delegate when this row is the one the person moved to with the keyboard
    required property bool selected
    signal activated(string id)

    objectName: "timelineRow-" + row.id
    implicitHeight: narrow ? Look.space6 * 2 : Look.space6 * 3
    Layout.preferredWidth: parent.width
    Layout.fillWidth: true

    readonly property double span: Math.max(1, row.end - row.start)
    readonly property double from0: Math.max(0, Math.min(row.start, row.end) - span * 0.25)
    readonly property double to1: Math.max(0, Math.max(row.start, row.end) + span * 0.25)

    Accessible.ignored: false
    Accessible.role: Accessible.ListItem
    Accessible.name: row.accessible

    // the column the bar lives in, with the marks beside it
    Item {
        id: track
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: narrow ? Look.space1 * 2 : Look.space1 * 5

        Rectangle {   // the track, so a card with no bar still shows where it would sit
            anchors.fill: parent
            radius: width / 2
            color: Look.tint(Look.text, 0.10)
        }
        Rectangle {   // the bar: claim to close, or open work to now
            anchors.left: parent.left
            anchors.top: parent.top
            anchors.bottom: parent.bottom
            width: row.hasBar ? Math.max(4, track.width * 0.75) : 0
            radius: width / 2
            color: row.isOpen ? Look.success : Look.textSecondary
        }
        // the marks, one for each moment the card had
        Rectangle {
            anchors.verticalCenter: parent.verticalCenter
            anchors.right: parent.right
            width: Look.space1 * 2
            height: Look.space1 * 2
            radius: Look.space1
            color: Look.accent
            visible: row.createdMark
        }
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.verticalCenter: parent.verticalCenter
            width: Look.space1 * 2
            height: Look.space1 * 2
            radius: Look.space1
            color: Look.accent
            visible: row.claimMark && !row.createdMark
        }
        Rectangle {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.verticalCenter: parent.verticalCenter
            width: Look.space1 * 3
            height: Look.space1 * 3
            radius: Look.space1 * 2
            color: Qt.rgba(0, 0, 0, 0)
            border.width: 2
            border.color: Look.textSecondary
            visible: row.closeMark
        }
    }

    // the words: title, who, and from to
    Column {
        anchors.left: track.right
        anchors.leftMargin: Look.space3
        anchors.right: parent.right
        anchors.rightMargin: Look.space2
        anchors.top: parent.top
        anchors.topMargin: Look.space1
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Look.space1
        spacing: Look.space1
        width: parent.width - track.width - Look.space3 - Look.space2

        TaosText {
            text: row.title
            font.pixelSize: narrow ? Look.body : Look.cardTitle
            font.weight: Font.DemiBold
            elide: Text.ElideRight
            wrapMode: Text.NoWrap
            Accessible.ignored: true
            Accessible.role: Accessible.StaticText
        }
        TaosText {
            text: row.who
            color: Look.textSecondary
            font.pixelSize: Look.small
            elide: Text.ElideRight
            wrapMode: Text.NoWrap
            Accessible.ignored: true
        }
        TaosText {
            text: narrow
                  ? row.fromText + " to " + row.toText
                  : (row.hasBar ? row.fromText + " to " + row.toText : "no bar: never claimed")
            color: Look.textTertiary
            font.pixelSize: Look.small
            elide: Text.ElideRight
            wrapMode: Text.NoWrap
            Accessible.ignored: true
        }
    }

    Rectangle {
        anchors.fill: parent
        anchors.margins: -3
        radius: Look.radiusControl + 3
        color: Qt.rgba(0, 0, 0, 0)
        border.width: 2
        border.color: Look.focusRing
        visible: selected
    }

    TapHandler {
        acceptedButtons: Qt.LeftButton
        onTapped: root.activated(root.row.id)
    }
    MouseArea {
        anchors.fill: parent
        onClicked: root.activated(root.row.id)
        cursorShape: Qt.PointingHandCursor
        Accessible.ignored: true
    }
}
