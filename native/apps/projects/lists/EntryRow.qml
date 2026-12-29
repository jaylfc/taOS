// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One entry of a list. Space ticks, Delete asks to remove it. Enter, Return, F2 or a double click asks the
// view to open the one editor. The status is a chip that can be pressed. A category chip is shown only when
// the entry has one. The pencil and the trash show on hover, on focus, or on a phone. On a phone the text is
// the first line and the chips sit under it. The pencil and the trash keep their place while they are hidden,
// so a hover moves nothing and never covers the text.
C.ItemDelegate {
    id: root
    required property var entry
    property int rowIndex: -1
    property bool narrow: false
    property bool dropHighlightTop: false
    property bool dropHighlightBottom: false
    property bool isDragging: false
    readonly property string entryText: entry.text !== undefined ? entry.text : ""
    readonly property string originalText: entry.originalText !== undefined ? entry.originalText : ""
    readonly property string status: entry.status !== undefined ? entry.status : "new"
    readonly property string category: entry.category !== undefined ? entry.category : ""
    readonly property bool done: entry.done === true
    readonly property bool pending: entry.pending === true
    readonly property bool showsOriginal: root.originalText !== "" && root.originalText !== root.entryText
    property bool showingOriginal: false
    readonly property bool focusInside: {
        let item = root.Window.activeFocusItem
        while (item) {
            if (item === root)
                return true
            item = item.parent
        }
        return false
    }
    readonly property bool showTools: root.narrow || root.hovered || root.focusInside

    signal tickRequested(bool done)
    signal removeAsked()
    signal editAsked()
    signal statusAsked()
    signal categoryAsked()
    signal moveMenuAsked()
    signal moveRequested(bool up)
    signal dragMoved(real listY)
    signal dragDropped(real listY)
    signal dragCancelled()
    signal focusTaken()
    onActiveFocusChanged: if (activeFocus) focusTaken()
    onEntryChanged: root.showingOriginal = false
    Component.onDestruction: if (root.isDragging) root.dragCancelled()

    objectName: "entryRow-" + entry.id
    width: ListView.view ? ListView.view.width : implicitWidth
    padding: 0
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.ListItem
    Accessible.name: root.entryText + (root.done ? qsTr(", done") : qsTr(", open"))
    Keys.onSpacePressed: function (event) {
        if (root.pending)
            return
        event.accepted = true
        root.tickRequested(!root.done)
    }
    Keys.onDeletePressed: if (!root.pending) root.removeAsked()
    Keys.onPressed: function (event) {
        if (root.pending)
            return
        // Alt+Up and Alt+Down move the entry one place, keeping the hidden ones in the list
        if (event.modifiers & Qt.AltModifier && (event.key === Qt.Key_Up || event.key === Qt.Key_Down)) {
            event.accepted = true
            root.moveRequested(event.key === Qt.Key_Up)
            return
        }
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_F2) {
            event.accepted = true
            root.editAsked()
        }
    }
    onClicked: if (!root.pending) forceActiveFocus()
    onDoubleClicked: if (!root.pending) root.editAsked()

    function statusWord(s) {
        if (s === "new")
            return qsTr("new")
        if (s === "seen")
            return qsTr("seen")
        if (s === "actioned")
            return qsTr("actioned")
        if (s === "discuss")
            return qsTr("discuss")
        return s
    }

    // The chip is the hit target. A press on the word reaches this area, not the row behind it.
    component EntryChip: MouseArea {
        id: hit
        property bool phone: false
        property string text: ""
        property string accessibleName: text
        signal triggered()
        implicitWidth: Math.max(hit.phone ? Look.minHit : 0, pill.implicitWidth)
        implicitHeight: hit.phone ? Look.minHit : 20
        Layout.minimumWidth: implicitWidth
        Layout.minimumHeight: implicitHeight
        Layout.alignment: Qt.AlignVCenter
        hoverEnabled: true
        preventStealing: true
        cursorShape: Qt.PointingHandCursor
        enabled: !root.pending
        onClicked: hit.triggered()
        Accessible.role: Accessible.Button
        Accessible.name: hit.accessibleName
        Accessible.onPressAction: hit.triggered()
        // a long category is cut, so it leaves room for the text
        TextMetrics {
            id: words
            text: hit.text
            font.family: Look.family
            font.pixelSize: Look.caption
            font.weight: Font.Medium
            elide: Qt.ElideRight
            elideWidth: 110
        }
        Chip {
            id: pill
            anchors.centerIn: parent
            text: words.elidedText
        }
    }

    component EntryTools: Row {
        id: tools
        property bool phone: false
        spacing: Look.space2
        TaosButton {
            id: moveButton
            objectName: "moveEntryButton-" + root.entry.id
            visible: !root.pending
            variant: "ghost"
            glyph: "more"
            compact: !tools.phone
            Accessible.name: qsTr("Move %1").arg(root.entryText)
            onClicked: root.moveMenuAsked()
        }
        TaosButton {
            id: editButton
            objectName: "editEntryButton-" + root.entry.id
            visible: !root.pending
            variant: "ghost"
            glyph: "pencil"
            compact: !tools.phone
            Accessible.name: qsTr("Edit %1").arg(root.entryText)
            onClicked: root.editAsked()
        }
        TaosButton {
            id: removeButton
            objectName: "removeEntry-" + root.entry.id
            visible: !root.pending
            variant: "ghost"
            glyph: "trash"
            compact: !tools.phone
            Accessible.name: qsTr("Remove %1").arg(root.entryText)
            onClicked: root.removeAsked()
        }
        states: State {
            when: tools.phone
            PropertyChanges { target: moveButton; width: Look.minHit; height: Look.minHit }
            PropertyChanges { target: editButton; width: Look.minHit; height: Look.minHit }
            PropertyChanges { target: removeButton; width: Look.minHit; height: Look.minHit }
        }
    }

    background: Rectangle {
        radius: Look.radiusControl
        color: root.isDragging ? Look.pressed : root.down ? Look.pressed : root.hovered ? Look.hover : "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Look.focusRing
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            height: 2
            color: Look.accent
            visible: root.dropHighlightTop
        }
        Rectangle {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            height: root.dropHighlightBottom ? 2 : 1
            color: root.dropHighlightBottom ? Look.accent : Look.hairline
        }
    }
    contentItem: ColumnLayout {
        spacing: Look.space1
        Item {
            Layout.fillWidth: true
            implicitHeight: mainRow.implicitHeight
            RowLayout {
                id: mainRow
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: Look.space2
                Item {
                    id: dragHandle
                    objectName: "dragHandle-" + root.entry.id
                    visible: !root.narrow && !root.pending
                    Layout.leftMargin: Look.space1
                    Layout.preferredWidth: 20
                    Layout.preferredHeight: 32
                    opacity: root.showTools || root.isDragging ? 0.85 : 0.35
                    Grid {
                        anchors.centerIn: parent
                        columns: 2
                        spacing: 3
                        Repeater {
                            model: 6
                            Rectangle { width: 3; height: 3; radius: 1.5; color: Look.textSecondary }
                        }
                    }
                    MouseArea {
                        id: dragMouse
                        anchors.fill: parent
                        enabled: !root.pending
                        preventStealing: true
                        cursorShape: root.isDragging ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                        property real pressX: 0
                        property real pressY: 0
                        property bool dragActive: false
                        onPressed: (mouse) => {
                            pressX = mouse.x
                            pressY = mouse.y
                            dragActive = false
                        }
                        onPositionChanged: (mouse) => {
                            if (!pressed)
                                return
                            if (!dragActive) {
                                const dx = mouse.x - pressX
                                const dy = mouse.y - pressY
                                const dist = Math.sqrt(dx * dx + dy * dy)
                                if (dist < Application.styleHints.startDragDistance)
                                    return
                                dragActive = true
                            } else if (!root.isDragging) {
                                // drag was cancelled (e.g. Escape) while button remained held
                                return
                            }
                            const p = mapToItem(root.ListView.view, mouse.x, mouse.y)
                            root.dragMoved(p.y)
                        }
                        onReleased: (mouse) => {
                            const active = dragActive && root.isDragging
                            dragActive = false
                            if (!active)
                                return
                            const p = mapToItem(root.ListView.view, mouse.x, mouse.y)
                            root.dragDropped(p.y)
                        }
                        onCanceled: {
                            const active = dragActive
                            dragActive = false
                            if (active)
                                root.dragCancelled()
                        }
                    }
                }
                Item {
                    Layout.leftMargin: root.narrow ? Look.space1 : 0
                    Layout.preferredWidth: root.narrow ? Look.minHit : 32
                    Layout.preferredHeight: root.narrow ? Look.minHit : 32
                    Rectangle {
                        anchors.centerIn: parent
                        width: 18; height: 18; radius: 5
                        color: root.done ? Look.accent : Look.field
                        border.width: 1
                        border.color: root.done ? Look.accent : Look.textTertiary
                        Glyph { anchors.centerIn: parent; name: "check"; size: 12; stroke: 2.6; color: Look.accentText; visible: root.done }
                    }
                    MouseArea {
                        objectName: "entryDone-" + root.entry.id
                        anchors.fill: parent
                        enabled: !root.pending
                        cursorShape: Qt.PointingHandCursor
                        onClicked: root.tickRequested(!root.done)
                        readonly property bool checked: root.done
                        Accessible.role: Accessible.CheckBox
                        Accessible.name: qsTr("Done: %1").arg(root.entryText)
                        Accessible.checked: root.done
                        Accessible.checkable: true
                        Accessible.onToggleAction: if (!root.pending) root.tickRequested(!root.done)
                    }
                }
                TaosText {
                    Layout.fillWidth: true
                    Layout.topMargin: 6
                    Layout.bottomMargin: 6
                    text: root.entryText
                    font.pixelSize: Look.body
                    font.strikeout: root.done
                    color: root.done || root.pending ? Look.textTertiary : Look.text
                    wrapMode: Text.Wrap
                    maximumLineCount: 3
                    elide: Text.ElideRight
                }
                TaosText {
                    visible: root.done || root.pending
                    text: root.pending ? qsTr("Adding...") : qsTr("Done")
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                }
                Item {
                    visible: !root.narrow && !root.pending
                    Layout.preferredWidth: deskTools.implicitWidth
                    Layout.preferredHeight: deskTools.implicitHeight
                    EntryTools { id: deskTools; visible: root.showTools }
                }
                EntryChip {
                    objectName: "statusChip-" + root.entry.id
                    visible: !root.narrow && !root.pending
                    text: root.statusWord(root.status)
                    accessibleName: qsTr("Status: %1").arg(root.statusWord(root.status))
                    onTriggered: root.statusAsked()
                }
                EntryChip {
                    objectName: "categoryChip-" + root.entry.id
                    visible: !root.narrow && !root.pending && root.category !== ""
                    text: root.category
                    accessibleName: qsTr("Category: %1").arg(root.category)
                    onTriggered: root.categoryAsked()
                }
            }
        }
        RowLayout {
            visible: root.narrow
            Layout.fillWidth: true
            spacing: Look.space2
            // under the text, not under the box
            Item { implicitWidth: Look.space1 + Look.minHit; implicitHeight: 1 }
            EntryChip {
                objectName: "statusChip-" + root.entry.id
                phone: true
                visible: !root.pending
                text: root.statusWord(root.status)
                accessibleName: qsTr("Status: %1").arg(root.statusWord(root.status))
                onTriggered: root.statusAsked()
            }
            EntryChip {
                objectName: "categoryChip-" + root.entry.id
                phone: true
                visible: !root.pending && root.category !== ""
                text: root.category
                accessibleName: qsTr("Category: %1").arg(root.category)
                onTriggered: root.categoryAsked()
            }
            Item { Layout.fillWidth: true }
            EntryTools { phone: true; visible: !root.pending }
        }
        TaosButton {
            objectName: "originalButton-" + root.entry.id
            visible: root.showsOriginal
            text: root.showingOriginal ? qsTr("Hide original") : qsTr("Show original")
            variant: "ghost"
            compact: !root.narrow
            Layout.leftMargin: Look.space2
            Layout.minimumHeight: root.narrow ? Look.minHit : 0
            Accessible.name: root.showingOriginal ? qsTr("Hide original") : qsTr("Show original")
            onClicked: root.showingOriginal = !root.showingOriginal
        }
        TaosText {
            objectName: "originalText-" + root.entry.id
            visible: root.showsOriginal && root.showingOriginal
            Layout.fillWidth: true
            Layout.leftMargin: Look.space2
            Layout.rightMargin: Look.space2
            text: qsTr("Original: %1").arg(root.originalText)
            font.pixelSize: Look.small
            color: Look.textSecondary
            wrapMode: Text.Wrap
            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("Original text")
        }
    }
}
