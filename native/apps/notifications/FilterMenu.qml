// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0
import "qrc:/taos/qml/Taos/Apps/Logic.js" as Logic

// The filter menu: one place for the level pills and the source list the page used to carry. Like MoveMenu.qml,
// a popup beside the button on a desktop and a sheet from the bottom on a phone; Up and Down move, Return
// chooses, Escape closes and gives the focus back to the button. Each line is a check mark that follows the
// filter on, and "Mark all as read" is the last line, off when nothing is unread. Two sources that share a
// name are one line; choosing it sets sourceFilter to both, joined by a comma.
C.Popup {
    id: root
    objectName: "filterMenu"
    property point anchor: Qt.point(0, 0)
    property var sources: []              // the controller's sources, in its order
    property string currentSource: ""     // what the page shows now, comma-joined
    property bool unreadOnly: false
    property bool markAllAvailable: false
    signal chosenSource(string ids)       // the page's sourceFilter
    signal chosenUnread(bool on)
    signal markAllReadClicked()

    modal: true
    dim: false
    focus: true
    padding: 6
    closePolicy: C.Popup.CloseOnEscape | C.Popup.CloseOnPressOutside
    width: 340
    height: contentItem.implicitHeight
    x: sheet ? 0 : Math.max(0, anchor.x - width)
    y: sheet ? Math.max(0, parent.height - height) : anchor.y
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.fast } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: Look.fast } }

    readonly property bool sheet: Look.phoneRoom(Window.width)
    onOpened: list.forceActiveFocus()

    readonly property var onSource: currentSource.split(",").filter(function (s) { return s !== "" })
    function isOn(id) { return onSource.indexOf(id) >= 0 }
function levelOn(line) {
    if (line.id === "__level_everything") return root.levelFilter === ""
    if (line.id === "__level_newonly") return root.unreadOnly
    if (line.id === "__level_info") return root.levelFilter === "info"
    if (line.id === "__level_goodnews") return root.levelFilter === "success"
    if (line.id === "__level_warnings") return root.levelFilter === "warning"
    if (line.id === "__level_problems") return root.levelFilter === "error"
    return false
}

    // One line per distinct source name, then "Unread only", then "Mark all as read".
    // A line carries every source that shares its name, so choosing it shows all of them.
    // Level lines for filtering by notification level, bound to root.levelFilter and root.unreadOnly.
    var levelLines = []
    // "Everything" is on when levelFilter is ""
    levelLines.push({ kind: "level", id: "__level_everything", text: qsTr("Everything"), on: root.levelFilter === "" })
    // "New only" is on when unreadOnly is true
    levelLines.push({ kind: "level", id: "__level_newonly", text: qsTr("New only"), on: root.unreadOnly })
    // "Information" is on when levelFilter is "info"
    levelLines.push({ kind: "level", id: "__level_info", text: qsTr("Information"), on: root.levelFilter === "info" })
    // "Good news" is on when levelFilter is "success"
    levelLines.push({ kind: "level", id: "__level_goodnews", text: qsTr("Good news"), on: root.levelFilter === "success" })
    // "Warnings" is on when levelFilter is "warning"
    levelLines.push({ kind: "level", id: "__level_warnings", text: qsTr("Warnings"), on: root.levelFilter === "warning" })
    // "Problems" is on when levelFilter is "error"
    levelLines.push({ kind: "level", id: "__level_problems", text: qsTr("Problems"), on: root.levelFilter === "error" })
    var groups = {}
    var order = []
    for (var i = 0; i < root.sources.length; i++) {
        var id = root.sources[i]
        var name = Logic.sourceName(id)
        if (name === "Everything")
            continue
        if (groups[name] === undefined) {
            groups[name] = { ids: [] }
            order.push(name)
        }
        groups[name].ids.push(id)
    }
    var out = []
    // Add level lines first
    for (var l = 0; l < levelLines.length; l++) {
        out.push(levelLines[l])
    }
    // Add clear line
    out.push({ kind: "clear", ids: [], id: "__clear", text: qsTr("Clear these"), on: feed.levelFilter !== "" || feed.sourceFilter !== "" || feed.unreadOnly })
    for (var n = 0; n < order.length; n++) {
        var name2 = order[n]
        out.push({ kind: "source", ids: groups[name2].ids, id: groups[name2].ids[0], text: name2 })
    }
    out.push({ kind: "unread", ids: [], id: "__unread", text: qsTr("Unread only") })
    out.push({ kind: "mark", ids: [], id: "__mark", text: qsTr("Mark all as read"), objectName: "markAllRead" })
    return out
    readonly property int count: lines.length
    // The same lines as words, for a screen reader and for a caller that needs them.
    readonly property var lineTexts: lines.map(function (l) { return l.text })
    readonly property var lineIds: lines.map(function (l) { return l.ids })
    readonly property string firstLineIds: lines.length > 0 ? lines[0].ids.join(",") : ""
    property int current: -1
    readonly property int menuCurrent: current
    function fire(index) {
        const line = index >= 0 && index < lines.length ? lines[index] : null
        if (!line)
            return
        if (line.kind === "source") {
            var anyOn = line.ids.some(function (id) { return root.isOn(id) })
            if (anyOn)
                root.chosenSource(onSource.filter(function (s) { return line.ids.indexOf(s) < 0 }).join(","))
            else
                root.chosenSource(onSource.concat(line.ids).join(","))
        } else if (line.kind === "unread") {
            root.chosenUnread(!root.unreadOnly)
        } else if (line.kind === "level") {
            if (line.id === "__level_everything")
                root.levelFilter = ""
            else if (line.id === "__level_newonly")
                root.unreadOnly = !root.unreadOnly
            else if (line.id === "__level_info")
                root.levelFilter = "info"
            else if (line.id === "__level_goodnews")
                root.levelFilter = "success"
            else if (line.id === "__level_warnings")
                root.levelFilter = "warning"
            else if (line.id === "__level_problems")
                root.levelFilter = "error"
        } else if (line.kind === "clear") {
            root.levelFilter = ""
            root.sourceFilter = ""
            root.unreadOnly = false
        } else {
            root.markAllReadClicked()
        }
        root.close()
    }

    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: Rectangle {
        radius: root.sheet ? 16 : Look.radiusCard
        color: Look.ground
        border.width: 1
        border.color: Look.hairline
    }
    contentItem: ColumnLayout {
        id: content
        spacing: 0
        width: root.width - (root.sheet ? 0 : 12)
        TaosText {
            visible: root.sources.length > 0
            text: qsTr("Show only some")
            Layout.fillWidth: true
            Layout.margins: 8
            elide: Text.ElideRight
            color: Look.textSecondary
            font.pixelSize: Look.small
            font.weight: Font.DemiBold
        }
        ListView {
            id: list
            objectName: "filterMenuList"
            Layout.fillWidth: true
            implicitHeight: contentHeight
            interactive: false
            spacing: 0
            model: root.lines
            Keys.onUpPressed: root.current = root.current < 0 ? 0 : Math.max(0, root.current - 1)
            Keys.onDownPressed: root.current = root.current < 0 ? 0 : Math.min(root.count - 1, root.current + 1)
            Keys.onReturnPressed: root.fire(root.current)
            Keys.onSpacePressed: root.fire(root.current)
            Keys.onEscapePressed: root.close()
            delegate: C.ItemDelegate {
                id: row
                required property var modelData
                required property int index
                width: list.width
                implicitHeight: 40
                hoverEnabled: true
readonly property bool on: modelData.kind === "source" ? modelData.ids.some(function (id) { return root.isOn(id) })
                         : modelData.kind === "unread" ? root.unreadOnly
                         : modelData.kind === "level" ? levelOn(modelData)
                         : root.markAllAvailable
                readonly property bool actionEnabled: modelData.kind === "mark" ? root.markAllAvailable : true
                enabled: row.actionEnabled
                Accessible.role: Accessible.MenuItem
                Accessible.checked: row.on
                Accessible.name: row.modelData.text + (row.on ? qsTr(", on") : qsTr(", off"))
                onPressed: root.current = row.index
                onClicked: root.fire(row.index)
                background: Rectangle {
                    radius: Look.radiusControl
                    color: row.down ? Look.pressed : (row.hovered || root.current === row.index) ? Look.hover : "transparent"
                    border.width: root.current === row.index && list.activeFocus ? 2 : 0
                    border.color: Look.focusRing
                }
                contentItem: RowLayout {
                    spacing: 10
                    Layout.fillWidth: true
                    Layout.leftMargin: 10
                    Layout.rightMargin: 10
                    Layout.topMargin: 4
                    Layout.bottomMargin: 4
                    Glyph {
                        name: "check"
                        size: 16
                        stroke: 2.6
                        color: row.on ? Look.accentText : Look.textSecondary
                        opacity: row.on ? 1 : 0
                        Layout.alignment: Qt.AlignVCenter
                    }
                    TaosText {
                        Layout.fillWidth: true
                        text: row.modelData.text
                        font.pixelSize: Look.body
                        color: row.enabled ? Look.text : Look.textTertiary
                    }
                }
            }
        }
    }
}