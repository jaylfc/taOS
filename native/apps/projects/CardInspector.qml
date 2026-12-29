// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One card in full, beside the board: title and body (edit in place), what can be done with it, who holds it,
// the checklist, how it relates to other cards, the comments with a composer, and what happened to it.
Inspector {
    id: root
    required property var engine
    property bool phone: false
    readonly property var card: engine.selected
    readonly property bool found: card.found === true
    property bool editing: false
    property bool conflict: false
    property string theirTitle: ""
    property string theirBody: ""
    signal moveMenuRequested(string id, var item)
    signal openCard(string id)
    objectName: "cardInspector"
    fullScreen: phone
    eyebrow: found ? card.id : ""
    title: found ? card.title : ""

    onCloseRequested: { root.editing = false; engine.clearSelection() }
    // another card (or none) is shown: nothing of the edit in progress may carry over to it
    readonly property string shownId: found ? card.id : ""
    onShownIdChanged: { editing = false; conflict = false }

    Connections {
        target: root.engine
        function onEditedElsewhere(id, t, b) {
            if (root.editing && id === root.card.id && (t !== titleEdit.text || b !== bodyEdit.text)) {
                root.theirTitle = t; root.theirBody = b; root.conflict = true
            }
        }
    }
    function startEdit() {
        titleEdit.text = card.title
        bodyEdit.text = card.body
        conflict = false
        editing = true
        engine.editingCardId = card.id
        titleEdit.forceActiveFocus()
    }
    function endEdit() { editing = false; conflict = false; engine.editingCardId = "" }
    function save() {
        const patch = {}
        if (titleEdit.text.trim() !== card.title && titleEdit.text.trim() !== "") patch.title = titleEdit.text.trim()
        if (bodyEdit.text !== card.body) patch.body = bodyEdit.text
        if (Object.keys(patch).length > 0) engine.updateCard(card.id, patch)
        endEdit()
    }

    headerActions: [
        TaosButton { visible: root.found && !root.editing; text: qsTr("Edit"); glyph: "pencil"; compact: true; variant: "ghost"
                     objectName: "editButton"; enabled: root.engine.actionsEnabled; onClicked: root.startEdit() }
    ]

    // ---- title, body -------------------------------------------------------------------------
    ColumnLayout {
        visible: root.found
        Layout.fillWidth: true
        Layout.leftMargin: 16; Layout.rightMargin: 16
        spacing: 10

        TaosText {
            visible: !root.editing
            Layout.fillWidth: true
            text: root.card.title || ""
            wrapMode: Text.Wrap
            font.pixelSize: Look.pageTitle - 4
            font.weight: Font.DemiBold
            lineHeight: 1.1
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        TaosField { id: titleEdit; objectName: "titleEdit"; visible: root.editing; Layout.topMargin: Look.phoneRoom(Window.width) ? 6 : 0; Layout.fillWidth: true; accessibleName: qsTr("Title")
                    onAccepted: root.save() }
        StatusBanner {
            Layout.fillWidth: true
            Layout.leftMargin: -16; Layout.rightMargin: -16
            text: root.conflict ? qsTr("Changed by someone else just now.") : ""
            actionText: qsTr("Show theirs")
            objectName: "conflictBanner"
            onAction: { titleEdit.text = root.theirTitle; bodyEdit.text = root.theirBody; root.conflict = false }
        }
        TaosButton { visible: root.conflict; text: qsTr("Keep mine"); compact: true; objectName: "keepMine"; onClicked: root.conflict = false }

        // status line
        Flow {
            Layout.fillWidth: true
            spacing: 6
            Chip { text: root.card.statusText || ""; tone: root.card.status === "closed" ? "success" : root.card.status === "claimed" ? "accent"
                                                        : root.card.status === "quarantined" ? "danger" : "neutral"; implicitHeight: 22 }
            Chip { visible: root.card.priority > 0; text: root.card.priorityName || ""; glyph: root.card.priority >= 3 ? "alert" : "chevron-up"
                   tone: root.card.priority >= 3 ? "danger" : "warning"; implicitHeight: 22 }
            Chip { visible: root.card.blocked === true; text: qsTr("Blocked"); tone: "warning"; glyph: "clock"; implicitHeight: 22 }
            Repeater { model: root.card.labels || []; delegate: Chip { required property string modelData; text: modelData; implicitHeight: 22 } }
        }

        // actions
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            visible: !root.editing
            TaosButton {
                objectName: "primaryAction"
                variant: "primary"
                enabled: root.engine.actionsEnabled && !root.card.pending
                text: root.card.status === "open" ? qsTr("Start") : root.card.status === "claimed" ? qsTr("Mark done")
                    : root.card.status === "closed" ? qsTr("Reopen") : root.card.status === "quarantined" ? qsTr("Release from quarantine") : qsTr("Start")
                visible: root.card.status !== "parked" && root.card.status !== "cancelled"
                onClicked: {
                    const s = root.card.status
                    if (s === "open") root.engine.claim(root.card.id)
                    else if (s === "claimed") root.engine.close(root.card.id)
                    else root.engine.moveCard(root.card.id, "ready")
                }
            }
            TaosButton {
                visible: root.card.status === "claimed"
                text: qsTr("Hand back")
                enabled: root.engine.actionsEnabled && !root.card.pending
                onClicked: root.engine.release(root.card.id)
            }
            TaosButton {
                id: moveBtn
                text: qsTr("Move")
                glyph: "more"
                onClicked: root.moveMenuRequested(root.card.id, moveBtn)
            }
            Item { Layout.fillWidth: true }
        }
        TaosText { visible: !root.engine.actionsEnabled; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.warning; font.pixelSize: Look.small
                   text: qsTr("Changes are off while your home device is out of reach. You can still read.") }
        TaosText { visible: root.card.error !== ""; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.danger; font.pixelSize: Look.small
                   text: root.card.error || "" }

        // strikes
        Rectangle {
            visible: (root.card.strikes || 0) > 0
            Layout.fillWidth: true
            implicitHeight: strikeRow.implicitHeight + 20
            radius: Look.radiusControl
            color: Look.tint(Look.danger, 0.10)
            border.width: 1; border.color: Look.tint(Look.danger, 0.35)
            RowLayout {
                id: strikeRow
                anchors { fill: parent; margins: 10 }
                spacing: 8
                Glyph { name: "alert"; size: 16; stroke: 2; color: Look.danger }
                TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.body
                           text: qsTr("Failed %n time(s).", "", root.card.strikes || 0) + (root.card.strikeStep ? " " + qsTr("Last step: %1.").arg(root.card.strikeStep) : "") }
            }
        }

        // body
        TaosText { text: qsTr("Description"); color: Look.textSecondary; font.pixelSize: Look.small; font.weight: Font.DemiBold }
        C.Label {
            visible: !root.editing
            Layout.fillWidth: true
            objectName: "bodyText"
            text: (root.card.body || "").trim() === "" ? "" : root.engine.markdownHtml(root.card.body)
            textFormat: Text.RichText
            wrapMode: Text.Wrap
            color: Look.text
            linkColor: Look.accent
            font.family: Look.family
            font.pixelSize: Look.body
            onLinkActivated: (l) => Qt.openUrlExternally(l)
            Accessible.role: Accessible.StaticText
            Accessible.name: root.card.body || ""
        }
        TaosText { visible: !root.editing && (root.card.body || "").trim() === ""; text: qsTr("No description."); color: Look.textTertiary }
        TaosArea { id: bodyEdit; objectName: "bodyEdit"; visible: root.editing; Layout.fillWidth: true; rows: 8; accessibleName: qsTr("Description") }
        RowLayout {
            visible: root.editing
            spacing: 8
            TaosButton { text: qsTr("Save"); variant: "primary"; objectName: "saveEdit"; onClicked: root.save() }
            TaosButton { text: qsTr("Cancel"); variant: "ghost"; onClicked: root.endEdit() }
        }
    }

    // ---- meta ---------------------------------------------------------------------------------
    GridLayout {
        visible: root.found
        Layout.fillWidth: true
        Layout.leftMargin: 16; Layout.rightMargin: 16
        columns: 2
        columnSpacing: 12
        rowSpacing: 8
        TaosText { text: qsTr("Held by"); color: Look.textSecondary; font.pixelSize: Look.small }
        RowLayout {
            spacing: 6
            Avatar { visible: !!root.card.holder; name: root.card.holder || ""; person: root.card.holder === root.engine.currentUserId; size: 20 }
            TaosText { text: root.card.holder ? (root.card.holderName + (root.card.held ? " " + root.card.held : "")) : qsTr("Nobody"); font.pixelSize: Look.body
                       color: root.card.holder ? Look.text : Look.textTertiary }
        }
        TaosText { text: qsTr("Created"); color: Look.textSecondary; font.pixelSize: Look.small }
        TaosText { text: (root.card.created || "") + (root.card.createdBy ? " by " + root.card.createdBy : ""); font.pixelSize: Look.body }
        TaosText { text: qsTr("Updated"); color: Look.textSecondary; font.pixelSize: Look.small }
        TaosText { text: root.card.updated || ""; font.pixelSize: Look.body }
        TaosText { visible: !!root.card.closed; text: qsTr("Closed"); color: Look.textSecondary; font.pixelSize: Look.small }
        TaosText { visible: !!root.card.closed; text: (root.card.closed || "") + (root.card.closedBy ? " by " + root.card.closedBy : ""); font.pixelSize: Look.body }
    }

    // ---- checklist ----------------------------------------------------------------------------
    ColumnLayout {
        visible: root.found
        Layout.fillWidth: true
        Layout.leftMargin: 16; Layout.rightMargin: 16
        spacing: 6
        RowLayout {
            TaosText { text: qsTr("Checklist"); color: Look.textSecondary; font.pixelSize: Look.small; font.weight: Font.DemiBold }
            TaosText {
                visible: root.engine.checklist.length > 0
                text: qsTr("%1 of %2").arg(root.engine.checklist.filter(c => c.done).length).arg(root.engine.checklist.length)
                color: Look.textTertiary; font.pixelSize: Look.small
            }
        }
        ProgressTrack {
            visible: root.engine.checklist.length > 0
            Layout.fillWidth: true
            value: root.engine.checklist.length > 0 ? root.engine.checklist.filter(c => c.done).length / root.engine.checklist.length : 0
        }
        Repeater {
            model: root.engine.checklist
            delegate: RowLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 8
                Glyph { name: modelData.done ? "check-circle" : "circle-dashed"; size: 16; stroke: 1.8
                        color: modelData.done ? Look.success : Look.textTertiary }
                TaosText { Layout.fillWidth: true; text: modelData.text; wrapMode: Text.Wrap
                           color: modelData.done ? Look.textSecondary : Look.text; font.strikeout: modelData.done }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: Look.phoneRoom(Window.width) ? 7 : 6
            TaosField { id: checkField; objectName: "checklistField"; Layout.fillWidth: true; placeholderText: qsTr("Add a step")
                        enabled: root.engine.actionsEnabled
                        onAccepted: { root.engine.addChecklistItem(text); text = "" } }
            TaosButton { glyph: "plus"; compact: true; accessibleName: qsTr("Add step"); enabled: checkField.text.trim() !== "" && root.engine.actionsEnabled
                         onClicked: { root.engine.addChecklistItem(checkField.text); checkField.text = "" } }
        }
        TaosText { visible: root.engine.checklist.length > 0; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.textTertiary; font.pixelSize: Look.caption
                   text: qsTr("Steps are ticked by the agent that does the work and checked by the one that verifies it.") }
    }

    // ---- relationships ------------------------------------------------------------------------
    ColumnLayout {
        visible: root.found && (root.engine.ancestry.length > 0 || root.engine.children.length > 0)
        Layout.fillWidth: true
        Layout.leftMargin: 16; Layout.rightMargin: 16
        spacing: 4
        TaosText { text: qsTr("Related"); color: Look.textSecondary; font.pixelSize: Look.small; font.weight: Font.DemiBold }
        Repeater {
            model: root.engine.ancestry
            delegate: ListLink { required property var modelData; Layout.fillWidth: true; label: qsTr("Part of: %1").arg(modelData.title); note: modelData.statusText
                                 onClicked: root.openCard(modelData.id) }
        }
        Repeater {
            model: root.engine.children
            delegate: ListLink { required property var modelData; Layout.fillWidth: true; label: modelData.title; note: modelData.statusText
                                 onClicked: root.openCard(modelData.id) }
        }
    }

    // ---- comments -----------------------------------------------------------------------------
    ColumnLayout {
        visible: root.found
        Layout.fillWidth: true
        Layout.leftMargin: 16; Layout.rightMargin: 16
        spacing: 8
        TaosText { text: qsTr("Comments"); color: Look.textSecondary; font.pixelSize: Look.small; font.weight: Font.DemiBold }
        Repeater {
            model: root.engine.comments
            delegate: RowLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 8
                Avatar { Layout.alignment: Qt.AlignTop; name: modelData.author; person: modelData.mine; size: 24 }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    RowLayout {
                        spacing: 8
                        TaosText { text: modelData.author; font.weight: Font.DemiBold; font.pixelSize: Look.body }
                        TaosText { text: modelData.time; color: Look.textTertiary; font.pixelSize: Look.small }
                    }
                    C.Label {
                        Layout.fillWidth: true
                        text: root.engine.markdownHtml(modelData.body)
                        textFormat: Text.RichText
                        wrapMode: Text.Wrap
                        color: Look.text; linkColor: Look.accent
                        font.family: Look.family; font.pixelSize: Look.body
                        onLinkActivated: (l) => Qt.openUrlExternally(l)
                    }
                }
            }
        }
        TaosText { visible: root.engine.comments.length === 0 && !root.engine.detailLoading; text: qsTr("No comments yet."); color: Look.textTertiary }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            TaosField { id: commentField; objectName: "commentField"; Layout.fillWidth: true; placeholderText: qsTr("Write a comment")
                        enabled: root.engine.actionsEnabled
                        onAccepted: { root.engine.addComment(text); text = "" } }
            TaosButton { text: qsTr("Send"); variant: "primary"; enabled: commentField.text.trim() !== "" && root.engine.actionsEnabled
                         objectName: "sendComment"
                         onClicked: { root.engine.addComment(commentField.text); commentField.text = "" } }
        }
    }

    // ---- activity -----------------------------------------------------------------------------
    ColumnLayout {
        visible: root.found
        Layout.fillWidth: true
        Layout.leftMargin: 16; Layout.rightMargin: 16
        Layout.bottomMargin: 20
        spacing: 6
        TaosText { text: qsTr("Activity"); color: Look.textSecondary; font.pixelSize: Look.small; font.weight: Font.DemiBold }
        Repeater {
            model: root.engine.activity
            delegate: RowLayout {
                required property var modelData
                Layout.fillWidth: true
                spacing: 8
                Rectangle { implicitWidth: 6; implicitHeight: 6; radius: 3; color: Look.textTertiary; Layout.alignment: Qt.AlignVCenter }
                TaosText { Layout.fillWidth: true; text: modelData.actor + " " + modelData.text; elide: Text.ElideRight; font.pixelSize: Look.body; color: Look.textSecondary }
                TaosText { text: modelData.time; color: Look.textTertiary; font.pixelSize: Look.small }
            }
        }
        TaosText { visible: root.engine.activity.length === 0 && !root.engine.detailLoading; text: qsTr("Nothing recorded yet."); color: Look.textTertiary }
    }

    EmptyState {
        visible: !root.found
        Layout.alignment: Qt.AlignHCenter
        Layout.topMargin: 40
        glyph: "circle-x"
        title: qsTr("That card is gone")
    }

    component ListLink: C.AbstractButton {
        id: link
        property string label: ""
        property string note: ""
        implicitHeight: Look.phoneRoom(Window.width) ? Look.minHit : 32
        hoverEnabled: true
        Accessible.role: Accessible.Link
        Accessible.name: label
        background: Rectangle { radius: 6; color: link.hovered ? Look.hover : "transparent" }
        contentItem: RowLayout {
            spacing: 8
            Glyph { name: "link"; size: 13; stroke: 1.9; color: Look.textTertiary }
            TaosText { Layout.fillWidth: true; text: link.label; elide: Text.ElideRight; font.pixelSize: Look.body }
            TaosText { text: link.note; color: Look.textTertiary; font.pixelSize: Look.small }
        }
    }
}
