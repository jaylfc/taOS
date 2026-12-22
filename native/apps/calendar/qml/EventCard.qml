// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Event card on the week grid
Rectangle {
    id: root
    property variant event
    property bool selected: false
    property bool dragging: false
    property bool resizing: false

    signal clicked(variant event)
    signal dragStart(variant event, real x, real y)
    signal resizeStart(variant event, real x, real y)

    radius: 6
    color: event.color || Look.accent
    border.width: selected ? 2 : 0
    border.color: Look.focusRing
    opacity: dragging ? 0.8 : 1
    z: selected ? 10 : (dragging || resizing) ? 20 : 1

    Behavior on x { SpringAnimation { spring: 2; damping: 0.8 } }
    Behavior on y { SpringAnimation { spring: 2; damping: 0.8 } }
    Behavior on height { SpringAnimation { spring: 2; damping: 0.8 } }

    // Title
    TaosText {
        id: titleText
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 6 }
        text: event.title
        font.pixelSize: Look.small
        font.weight: Font.Medium
        color: event.color ? Look.accentText : Look.text
        elide: Text.ElideRight
        wrapMode: Text.WordWrap
    }

    // Time (for non-all-day)
    TaosText {
        id: timeText
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 6 }
        visible: !event.allDay && height > 40
        text: formatTime(event.start) + " – " + formatTime(event.end)
        font.pixelSize: Look.caption
        color: event.color ? Qt.tint(Look.accentText, 0.8) : Look.textSecondary
        elide: Text.ElideRight
    }

    // Attendee avatars (if space)
    Row {
        id: attendeeRow
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 6 }
        visible: event.attendees && event.attendees.length > 0 && height > 50
        spacing: -6
        Repeater {
            model: event.attendees.slice(0, 4)
            delegate: AttendeeAvatar {
                name: modelData
            }
        }
        Item {
            visible: event.attendees.length > 4
            implicitWidth: 16
            TaosText {
                anchors.centerIn: parent
                text: "+" + (event.attendees.length - 4)
                font.pixelSize: Look.caption - 1
                color: event.color ? Look.accentText : Look.textSecondary
            }
        }
    }

    // Mouse handling
    MouseArea {
        id: clickArea
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: root.clicked(event)
        onDoubleClicked: root.clicked(event) // Open popover on double-click too
        drag.target: root.dragging ? root : undefined
        drag.axis: Drag.XAndYAxis
        drag.minimumX: root.timeColumnWidth
        drag.maximumX: root.timeColumnWidth + 7 * root.dayWidth - root.width
        drag.minimumY: root.headerHeight
        drag.maximumY: root.headerHeight + 24 * root.hourHeight - root.height
        onPressAndHold: {
            if (!root.resizing) {
                root.dragging = true
                root.dragStart(event, mouseX, mouseY)
            }
        }
    }

    // Resize handle (bottom edge)
    MouseArea {
        id: resizeHandle
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: -4; height: 8 }
        hoverEnabled: true
        cursorShape: Qt.SizeVerCursor
        visible: height > 40 && !root.dragging
        onPressAndHold: {
            root.resizing = true
            root.resizeStart(event, mouseX, mouseY)
        }
    }

    // Accessibility
    Accessible.role: Accessible.Button
    Accessible.name: qsTr("%1, %2 – %3").arg(event.title, formatTime(event.start), formatTime(event.end))
    Accessible.onPressAction: root.clicked(event)

    function formatTime(dt) {
        const d = new Date(dt)
        return d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
    }
}

// Small attendee avatar
Item {
    id: attendeeAvatarRoot
    property string name

    implicitWidth: 16
    implicitHeight: 16

    Rectangle {
        anchors.centerIn: parent
        width: 16
        height: 16
        radius: 8
        color: tileFill(name)
        border.width: 1.5
        border.color: Look.ground
    }
    TaosText {
        anchors.centerIn: parent
        text: initials(name)
        font.pixelSize: 7
        font.weight: Font.Medium
        color: Look.text
    }

    function initials(name) {
        const parts = name.split(/\s+/).filter(Boolean)
        if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase()
        return name.slice(0, 2).toUpperCase()
    }

    function tileFill(name) {
        let h = 7
        for (let i = 0; i < name.length; i++) h = (h * 31 + name.charCodeAt(i)) & 0x7fffffff
        return Qt.rgba(Look.text.r, Look.text.g, Look.text.b, 0.07 + (h % 6) * 0.02)
    }
}
