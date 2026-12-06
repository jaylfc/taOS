// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The agent conversation a Studio carries beside its rooms: one thread per project, proposals as cards with
// Accept and Reject, and a line that says what the agent is doing while it works. `chat` is the studio's chat
// object: `state` (signed-out | no-project | connecting | no-agent | ready | error), `rows` (kind, own, author,
// body, timeText, sendState, errorText, localId, proposal, groupStart), `statusText`, `live`, `sendError`,
// `agentName`, `projectTitle`, send(), retry(), discard(), accept(project, id), reject(project, id), reconnect().
// The panel shows nothing the agent did not say: every state without a conversation says why, and what to do.
ColumnLayout {
    id: root
    property var chat: null
    property string studio: ""
    property var examples: []
    property bool poppedOut: false
    property bool showPopOut: true
    signal popOutRequested()
    signal signInRequested()
    spacing: 0
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Agent")

    readonly property string st: chat ? chat.state : "no-project"
    property var cardErrors: ({})
    function focusComposer() { composer.forceFocus() }
    function prefill(text) { composer.text = text; composer.forceFocus() }
    function submit() {
        const t = composer.text.trim()
        if (t === "" || root.st !== "ready") return
        root.chat.send(t)
        composer.text = ""
    }
    function decide(proposal, accept) {
        const err = accept ? root.chat.accept(proposal.project, proposal.id) : root.chat.reject(proposal.project, proposal.id)
        const e = Object.assign({}, root.cardErrors)
        e[proposal.id] = err
        root.cardErrors = e
    }

    // ---- header
    RowLayout {
        Layout.fillWidth: true
        Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space3
        Layout.topMargin: Look.space3; Layout.bottomMargin: Look.space3
        spacing: Look.space3
        Glyph { name: "sparkles"; size: 18; stroke: 1.8; color: Look.textSecondary }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 0
            TaosText { text: root.st === "ready" && root.chat.agentName !== "" ? root.chat.agentName : qsTr("Agent")
                       objectName: "agentTitle"
                       Layout.fillWidth: true; elide: Text.ElideRight; font.pixelSize: Look.title; font.weight: Font.DemiBold
                       Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
            TaosText { visible: text !== ""; Layout.fillWidth: true; elide: Text.ElideRight; font.pixelSize: Look.small; color: Look.textSecondary
                       text: root.chat && root.chat.projectTitle !== "" ? root.chat.projectTitle : "" }
        }
        Chip {
            visible: root.st === "ready"
            objectName: "agentLive"
            text: root.chat && root.chat.live ? qsTr("Connected") : qsTr("Reconnecting")
            tone: root.chat && root.chat.live ? "neutral" : "warning"
            glyph: root.chat && root.chat.live ? "radio" : "refresh"
        }
        TaosButton {
            visible: root.showPopOut
            glyph: root.poppedOut ? "panel-right" : "external"
            compact: true
            variant: "ghost"
            accessibleName: root.poppedOut ? qsTr("Dock the agent panel") : qsTr("Pop the agent out into its own window")
            onClicked: root.popOutRequested()
        }
    }
    Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }

    // ---- the body: one of the states, or the conversation
    Item {
        Layout.fillWidth: true
        Layout.fillHeight: true

        // no conversation, and why
        ColumnLayout {
            objectName: "agentState-" + root.st
            visible: root.st !== "ready" && root.st !== "connecting"
            anchors.centerIn: parent
            width: Math.min(parent.width - Look.space5 * 2, 320)
            spacing: Look.space4
            EmptyState {
                Layout.fillWidth: true
                glyph: root.st === "error" ? "alert" : root.st === "signed-out" ? "user" : root.st === "no-agent" ? "bot" : "message"
                tone: root.st === "error" ? "danger" : "neutral"
                title: root.st === "signed-out" ? qsTr("Sign in to work with an agent")
                     : root.st === "no-agent" ? qsTr("No agent yet")
                     : root.st === "error" ? qsTr("The conversation could not be opened")
                     : qsTr("No project open")
                detail: root.st === "signed-out" ? qsTr("Your projects stay on this computer either way. An agent needs your taOS sign-in to join you here.")
                      : root.st === "no-agent" ? qsTr("Add an agent in the Agents app and it can build beside you: you describe, it proposes, you approve.")
                      : root.st === "error" ? (root.chat ? root.chat.errorText : "")
                      : qsTr("Open or create a project and its conversation appears here. Each project keeps its own thread.")
            }
            TaosButton {
                visible: root.st === "error" || root.st === "signed-out"
                Layout.alignment: Qt.AlignHCenter
                objectName: "agentStateAction"
                glyph: root.st === "error" ? "refresh" : ""
                text: root.st === "error" ? qsTr("Try again") : qsTr("Sign in")
                onClicked: root.st === "error" ? root.chat.reconnect() : root.signInRequested()
            }
        }
        // connecting: the shape of a conversation
        ColumnLayout {
            visible: root.st === "connecting"
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: Look.space4 }
            spacing: Look.space3
            Skeleton { Layout.preferredWidth: parent.width * 0.7; Layout.preferredHeight: 38 }
            Skeleton { Layout.preferredWidth: parent.width * 0.5; Layout.preferredHeight: 38; Layout.alignment: Qt.AlignRight }
            Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 120; radius: Look.radiusCard }
        }
        // ready, nothing said yet: ways to start
        ColumnLayout {
            objectName: "agentStarters"
            visible: root.st === "ready" && list.count === 0
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: Look.space4 }
            spacing: Look.space2
            TaosText { text: qsTr("Ask for a change"); font.pixelSize: Look.bodyLarge; font.weight: Font.DemiBold }
            TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.textSecondary; lineHeight: 1.3
                       text: qsTr("The agent works in proposals: it shows you what it would change, with pictures, and nothing happens until you accept.") }
            Repeater {
                model: root.examples
                delegate: C.AbstractButton {
                    id: ex
                    required property var modelData
                    Layout.fillWidth: true
                    Layout.topMargin: 2
                    implicitHeight: exText.implicitHeight + Look.space3 * 2
                    hoverEnabled: true
                    focusPolicy: Qt.StrongFocus
                    Accessible.role: Accessible.Button
                    Accessible.name: qsTr("Use this request: %1").arg(modelData)
                    onClicked: root.prefill(modelData)
                    background: Rectangle {
                        radius: Look.radiusControl
                        color: ex.down ? Look.pressed : ex.hovered ? Look.hover : Look.field
                        border.width: ex.visualFocus ? 2 : 1
                        border.color: ex.visualFocus ? Look.focusRing : Look.hairline
                    }
                    contentItem: TaosText { id: exText; text: ex.modelData; wrapMode: Text.Wrap; leftPadding: Look.space3; rightPadding: Look.space3
                                            verticalAlignment: Text.AlignVCenter; lineHeight: 1.25 }
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                }
            }
        }
        // the conversation
        ListView {
            id: list
            objectName: "agentRows"
            visible: root.st === "ready" && count > 0
            anchors { fill: parent; leftMargin: Look.space4; rightMargin: Look.space3 }
            clip: true
            // The software renderer draws a line icon without regard to the list's clip, so an icon of a row that is
            // being laid out below the fold can land on the composer and stay there. Drawing the list into its own
            // layer keeps everything inside it. The GPU renderer clips properly and does not need the layer.
            layer.enabled: GraphicsInfo.api === GraphicsInfo.Software
            // the layer is drawn on the panel's own colour, so it is not seen as a layer in any theme
            Rectangle { parent: list; anchors.fill: parent; z: -1; visible: list.layer.enabled; color: Look.ground }
            spacing: Look.space3
            topMargin: Look.space4; bottomMargin: Look.space3
            boundsBehavior: Flickable.StopAtBounds
            model: root.chat ? root.chat.rows : null
            onCountChanged: Qt.callLater(positionViewAtEnd)
            // the status line under the list comes and goes: the newest message stays in sight
            onHeightChanged: Qt.callLater(positionViewAtEnd)
            C.ScrollBar.vertical: C.ScrollBar { policy: C.ScrollBar.AsNeeded
                contentItem: Rectangle { implicitWidth: 6; radius: 3; color: Look.scrollbar } }
            delegate: Item {
                id: row
                required property string kind
                required property bool own
                required property string author
                required property string body
                required property string timeText
                required property string sendState
                required property string errorText
                required property string localId
                required property var proposal
                required property bool groupStart
                width: list.width - Look.space2
                implicitHeight: content.implicitHeight
                ColumnLayout {
                    id: content
                    width: parent.width
                    spacing: Look.space1 + 2
                    // who and when, at the start of a run of someone else's messages
                    RowLayout {
                        visible: !row.own && row.groupStart
                        spacing: Look.space2
                        TaosText { text: row.author; font.pixelSize: Look.small; font.weight: Font.DemiBold }
                        TaosText { text: row.timeText; font.pixelSize: Look.caption; color: Look.textTertiary }
                    }
                    // the person's own message: a filled bubble on the right
                    Rectangle {
                        visible: row.own
                        Layout.alignment: Qt.AlignRight
                        Layout.maximumWidth: Math.min(parent.width * 0.88, 640)
                        implicitWidth: Math.min(ownText.implicitWidth + Look.space3 * 2, Math.min(content.width * 0.88, 640))
                        implicitHeight: ownText.implicitHeight + Look.space2 * 2
                        radius: Look.radiusCard
                        color: Look.selection
                        opacity: row.sendState === "sending" ? 0.6 : 1
                        TaosText { id: ownText; anchors { fill: parent; leftMargin: Look.space3; rightMargin: Look.space3; topMargin: Look.space2; bottomMargin: Look.space2 }
                                   text: row.body; wrapMode: Text.Wrap; lineHeight: 1.3
                                   Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: qsTr("You: %1").arg(row.body) }
                    }
                    // a message that did not go: why, and the two ways on (made only for such a row)
                    Loader {
                        active: row.own && row.sendState === "failed"
                        visible: active
                        Layout.alignment: Qt.AlignRight
                        sourceComponent: RowLayout {
                            objectName: "sendFailed"
                            spacing: Look.space2
                            TaosText { text: row.errorText !== "" ? qsTr("Not sent: %1").arg(row.errorText) : qsTr("Not sent"); color: Look.danger; font.pixelSize: Look.small
                                       Layout.maximumWidth: content.width * 0.6; wrapMode: Text.Wrap }
                            TaosButton { compact: true; text: qsTr("Try again"); onClicked: root.chat.retry(row.localId) }
                            TaosButton { compact: true; variant: "ghost"; glyph: "x"; accessibleName: qsTr("Discard the message"); onClicked: root.chat.discard(row.localId) }
                        }
                    }
                    // what the agent said
                    TaosText {
                        visible: !row.own && row.body !== ""
                        Layout.fillWidth: true
                        Layout.maximumWidth: 640
                        text: row.body
                        wrapMode: Text.Wrap
                        lineHeight: 1.35
                        Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: row.author + ": " + row.body
                    }
                    // what it proposes (made only for a row that carries a proposal: an ordinary message holds no card)
                    Loader {
                        active: row.kind !== "message"
                        visible: active
                        Layout.fillWidth: true
                        Layout.maximumWidth: 640
                        sourceComponent: ProposalCard {
                            objectName: "proposalCard"
                            proposal: row.proposal
                            errorText: root.cardErrors[row.proposal.id] || ""
                            onAccept: root.decide(row.proposal, true)
                            onReject: root.decide(row.proposal, false)
                        }
                    }
                }
            }
        }
    }

    // ---- what the agent is doing right now
    RowLayout {
        objectName: "agentStatus"
        visible: root.st === "ready" && !!root.chat && root.chat.statusText !== ""
        Layout.fillWidth: true
        Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4; Layout.bottomMargin: Look.space2
        spacing: Look.space2
        Rectangle {
            id: statusDot
            width: 8; height: 8; radius: 4; color: Look.live
            SequentialAnimation on opacity {
                running: statusDot.visible && !Look.reduceMotion
                loops: Animation.Infinite
                NumberAnimation { from: 1; to: 0.35; duration: 700; easing.type: Easing.InOutSine }
                NumberAnimation { from: 0.35; to: 1; duration: 700; easing.type: Easing.InOutSine }
            }
        }
        TaosText { objectName: "agentStatusText"; text: root.chat ? root.chat.statusText : ""; Layout.fillWidth: true; elide: Text.ElideRight
                   font.pixelSize: Look.small; color: Look.textSecondary
                   Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text }
    }
    RowLayout {
        visible: root.st === "ready" && !!root.chat && root.chat.sendError !== ""
        Layout.fillWidth: true
        Layout.leftMargin: Look.space4; Layout.rightMargin: Look.space4; Layout.bottomMargin: Look.space2
        spacing: Look.space2
        Glyph { name: "alert"; size: 13; stroke: 2; color: Look.danger }
        TaosText { text: root.chat ? root.chat.sendError : ""; Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.danger }
    }

    // ---- the composer
    Rectangle { Layout.fillWidth: true; height: 1; color: Look.hairline }
    RowLayout {
        Layout.fillWidth: true
        Layout.margins: Look.space3
        spacing: Look.space2
        opacity: root.st === "ready" ? 1 : 0.5
        TaosArea {
            id: composer
            objectName: "agentComposer"
            Layout.fillWidth: true
            rows: 2
            enabled: root.st === "ready"
            placeholderText: root.st === "ready" ? qsTr("Ask for a change, or describe what you want")
                           : root.st === "signed-out" ? qsTr("Sign in to talk to the agent")
                           : root.st === "no-project" ? qsTr("Open a project to talk to the agent")
                           : root.st === "connecting" ? qsTr("Opening the conversation")
                           : qsTr("The agent is not available right now")
            accessibleName: qsTr("Message to the agent")
            submitOnReturn: true
            onSubmitted: root.submit()
        }
        TaosButton {
            objectName: "agentSend"
            Layout.alignment: Qt.AlignBottom
            variant: "primary"
            glyph: "send"
            enabled: root.st === "ready" && composer.text.trim() !== ""
            accessibleName: qsTr("Send")
            onClicked: root.submit()
        }
    }
}
