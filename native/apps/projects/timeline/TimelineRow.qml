// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// One row of the Timeline: a bar from the card's claim to its close (open work runs to now), placed by
// time over the full width of the range and clipped to it, with a small mark at created_at and claimed /
// closed marks at their moments. The row says real dates and times in the person's own time zone:
// "Mon 14 Dec, 10:20 to Tue 15 Dec, 16:05", "Mon 14 Dec, 10:20 to now", or "Created 14 Dec, not claimed"
// for a card that was never claimed (no bar). On a phone the row is the full width of the list column.
Item {
    id: root
    required property var row       // the engine's bar for one card
    required property bool narrow   // phone layout
    /// set by the delegate when this row is the one the person moved to with the keyboard
    required property bool selected
    readonly property string title: row.title
    readonly property bool isOpen: row.isOpen
    readonly property string toText: row.toText
    readonly property string who: row.who
    readonly property string id: row.id
    /// start / end of the shown time window, seconds since the epoch (from the engine)
    required property real rangeStart
    required property real rangeEnd
    /// now, seconds since the epoch: the now line sits here
    required property real now
    signal activated(string id)

    objectName: "timelineRow-" + row.id
    implicitHeight: (narrow ? Look.space6 * 2 : Look.space6 * 2 + Look.space2) + Look.space4
    width: parent ? parent.width : 0

    Accessible.ignored: false
    Accessible.role: Accessible.ListItem
    Accessible.name: row.accessible

    readonly property real span: Math.max(rangeEnd - rangeStart, 1)
    /// where one second falls on the track, in pixels
    readonly property real scale: width / span
    /// the bar's left edge, clipped to the window
    readonly property real barX: Math.max(0, Math.min(width, (row.start - rangeStart) * scale))
    /// the bar's width, clipped to the window
    /// a very short bar still gets a visible width (6 px), kept inside the row
    readonly property real barWidth: {
        const w = Math.max(0, Math.min(width - barX, (row.end - row.start) * scale))
        return row.hasBar ? Math.min(width, Math.max(w, 6)) : w
    }
    /// the position of a moment on the track, clipped to the window
    function within(when) { return when >= rangeStart && when <= rangeEnd }
    function at(when) { return Math.max(0, Math.min(width, (when - rangeStart) * scale)); }

    // the time track: the full width of the range, the bar sits on it
    Item {
        id: track
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.bottomMargin: Look.space1
        height: Look.space2

        Rectangle {   // the track line, so a card with no bar still shows where it would sit
            anchors.fill: parent
            color: Look.tint(Look.text, 0.10)
            radius: height / 2
        }
        Rectangle {   // the bar: claim to close, or open work to now
            id: bar
            objectName: "timelineBar"
            x: root.barX
            width: root.barWidth
            anchors.top: parent.top
            height: parent.height
            radius: height / 2
            color: row.isOpen ? Look.success : Look.textSecondary
            visible: row.hasBar && row.start < root.rangeEnd && row.end >= root.rangeStart
        }
        // a small mark at created_at
        Rectangle {
            x: root.at(row.created)
            anchors.top: parent.top
            width: Look.space1 * 2
            height: parent.height * 1.5
            radius: Look.space1
            color: Look.accent
            visible: row.createdMark && root.within(row.created)
        }
        // a mark at claimed_at
        Rectangle {
            x: root.at(row.claimed)
            anchors.top: parent.top
            width: Look.space1 * 2
            height: parent.height * 1.5
            radius: Look.space1
            color: Look.accent
            visible: row.claimMark && root.within(row.claimed) && row.claimed !== row.created
        }
        // a mark at closed_at
        Rectangle {
            x: root.at(row.closed)
            anchors.top: parent.top
            width: Look.space1 * 3
            height: parent.height * 1.5
            radius: Look.space1 * 2
            color: "transparent"
            border.width: 2
            border.color: Look.textSecondary
            visible: row.closeMark && root.within(row.closed)
        }
        // the now line: open work runs to it
        Rectangle {
            visible: root.within(root.now)
            x: root.at(root.now)
            anchors.top: parent.top
            width: 2
            height: parent.height
            color: Look.accent
        }
    }

    // the words: title, who, and from to in real dates and times
    Column {
        anchors.left: parent.left
        anchors.leftMargin: Look.space3
        anchors.right: parent.right
        anchors.rightMargin: Look.space2
        anchors.top: parent.top
        anchors.topMargin: Look.space1
        anchors.bottom: track.top
        anchors.bottomMargin: Look.space2
        spacing: Look.space1
        width: parent.width - Look.space3 - Look.space2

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
            text: row.hasBar
                  ? row.startText + " " + qsTr("to") + " " + row.endText
                  : qsTr("Created %1, not claimed").arg(row.createdText)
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
        color: "transparent"
        border.width: 2
        border.color: Look.focusRing
        visible: selected
    }

    TapHandler {
        acceptedButtons: Qt.LeftButton
        onTapped: root.activated(root.row.id)
    }
}
