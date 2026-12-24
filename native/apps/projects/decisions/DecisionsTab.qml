// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// The Decisions tab, shows pending decisions and allows answering them.
// Uses shared parts from native/apps/common/qml/Taos/Apps.
// TabInfo.ready is false until the board populates decisions data.
Item {
    required property var context   // ProjectContext: the project this page is about
    required property var board     // BoardEngine
    required property bool narrow   // phone layout
    required property bool mid      // middle-width window
    required property bool active   // false while another tab shows: stop polling then
    required property var startupArgs
    objectName: "decisionsTab"

    // Type scale and theme from the tab's Look.qml, accessed via `look`:
    // look.ground, look.side, look.card, look.text, look.accent, look.tertiary
    // look.fontHeading, look.fontBody, look.fontBodyMedium, look.fontPageTitle
    // look.space1-6, look.space44, look.space60, look.space72
    // look.hues.* , look.fills.*, look.avatarColor, look.avatarInk

    // ==== LEFT: sidebar with status sections (fixed width, desktop) ====
    Column {
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: look.sideWidth
        spacing: look.space4

        PillButton {
            text: qsTr("Waiting for you")
            variant: "outline"
            look: look
            implicitHeight: look.space44
            enabled: board.waitingDecisions.length > 0
        }
        PillButton {
            text: qsTr("Answered")
            variant: "outline"
            look: look
            implicitHeight: look.space44
            enabled: board.answeredDecisions.length > 0
        }
    }

    // ==== RIGHT: decision area, max 660px wide (desktop) or phone layout ====
    Column {
        anchors.leftMargin: look.space6
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: look.narrow ? parent.left : undefined
        maxWidth: look.narrow ? parent.width : 660
        width: look.narrow ? parent.width : Math.min(parent.width - look.space6, 660)
        spacing: look.space4

        // ---- "1 of N" indicator for phone, and Back button ----
        Row {
            anchors.top: parent.top
            anchors.left: look.narrow ? parent.left : undefined
            spacing: look.space4
            visible: look.narrow
            PillButton {
                text: board.waitingDecisions.length + board.accessRequests.length + 1
                look: look
                variant: "outline"
                implicitWidth: look.space44
            }
            PillButton {
                text: qsTr("Back")
                look: look
                variant: "outline"
                implicitWidth: look.space44
                onClicked: {
                    // Return to decisions list
                    if (board.currentDecision) {
                        board.currentDecision = null
                    }
                }
            }
        }

        // ---- Decision header: who asks and when ----
        Row {
            anchors.fill: parent
            spacing: look.space4

            Avatar {
                fill: look.hues.teal
                size: look.space40
            }

            Column {
                anchors.verticalCenter: parent.verticalCenter
                spacing: look.space1

                TaosText {
                    text: look.context.decision
                        ? look.context.decision.askerName
                        : ""
                    font: look.fontBody
                    color: look.textTertiary
                }
                TaosText {
                    text: look.context.decision
                        ? look.context.decision.askTime
                        : "Asked 0 minutes ago"
                    font: look.fontSmall
                    color: look.textSecondary
                }
            }

            PillButton {
                text: "Message"
                look: look
                implicitWidth: look.space60
            }
        }

        // ---- Big question in large type, with why text below ----
        Row {
            anchors.fill: parent
            spacing: look.space4

            // Balanced question text (large, wraps)
            TaosText {
                id: bigQuestion
                text: look.context.decision
                    ? look.context.decision.question
                    : "How should the server backups be opened if the server is lost?"
                font: look.fontPageTitle
                wrapMode: Text.WordWrap
                verticalAlignment: TextAlign.Parent
                implicitHeight: 80
            }

            // Why text - one or two lines
            Column {
                anchors.verticalCenter: parent.verticalCenter
                spacing: look.space1

                TaosText {
                    text: look.context.decision
                        ? look.context.decision.rationale
                        : "Only your key can open them. This is for the day the server has to be built again."
                    font: look.fontBodyMedium
                    color: look.textSecondary
                }
            }
        }

        // ---- Choices repeated from decision options ----
        // Supports all question types: pick-one, pick-several, free text, approve/reject, access requests
        Row {
            anchors.fill: parent
            spacing: look.space4

            // ----- Pick-one: radio group ----
            Item {
                role: "radiogroup"
                visible: look.context.decision && look.context.decision.type === "pickOne"
                Repeater {
                    model: look.context.decision.options
                    delegate: Item {
                        role: "radio"
                        spacing: look.space8
                        padding: look.space8

                        // Choice check mark / radio indicator
                        Rectangle {
                            width: 24; height: 24
                            radius: 12
                            border.width: 2
                            border.color: look.tertiary
                            // Check mark when this radio is selected
                            // (handled by radiogroup selection)
                        }

                        // Choice text with optional "Recommended" badge
                        Column {
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: look.space1

                            TaosText {
                                text: modelData.label
                                font: look.fontBody
                                color: look.text
                                letterSpacing: -0.01
                            }

                            // "Recommended" badge - shown for the recommended choice
                            TaosText {
                                anchors.right: parent.right
                                anchors.rightMargin: look.space2
                                text: "Recommended"
                                font: look.fontSmall
                                color: look.accent
                                visible: modelData.recommended
                                fontWeight: Font.Bold
                            }
                        }
                    }
                }
            }

            // ----- Pick-several: checkbox group ----
            Item {
                role: "checkboxGroup"
                visible: look.context.decision && look.context.decision.type === "pickSeveral"
                Repeater {
                    model: look.context.decision.options
                    delegate: Item {
                        role: "checkbox"
                        spacing: look.space8
                        padding: look.space8

                        // Check mark when this choice is selected
                        Rectangle {
                            width: 24; height: 24
                            radius: 12
                            border.width: 2
                            border.color: look.tertiary
                            visible: modelData.selected
                        }

                        // Choice text
                        TaosText {
                            text: modelData.label
                            font: look.fontBody
                            color: look.text
                            letterSpacing: -0.01
                        }
                    }
                }
            }

            // ----- Free text input ----
            Item {
                role: "freeText"
                visible: look.context.decision && look.context.decision.type === "freeText"
                TaosField {
                    id: freeTextField
                    look: look
                    placeholderText: look.context.decision.placeholder || "Enter your answer"
                    preferredWidth: look.context.decision ? look.context.decision.inputWidth : 200
                }
            }

            // ----- Approve/Reject (tick/x) ----
            Item {
                role: "approveReject"
                visible: look.context.decision && look.context.decision.type === "approveReject"
                Row {
                    spacing: look.space8
                    TaosCheck {
                        text: "Approve"
                        font: look.fontBody
                        color: look.text
                        implicitWidth: look.space80
                    }
                    TaosButton {
                        text: "Reject"
                        font: look.fontBody
                        color: look.tertiary
                        implicitWidth: look.space80
                    }
                }
            }

            // ----- Access request frame ----
            Item {
                role: "accessRequest"
                visible: look.context.decision && look.context.decision.type === "accessRequest"
                Column {
                    spacing: look.space2
                    TaosText {
                        text: look.context.decision.accessRequestText
                            ? look.context.decision.accessRequestText
                            : "Stanley wants to read your notes"
                        font: look.fontBody
                        color: look.text
                    }
                    TaosText {
                        text: look.context.decision.accessDuration
                            ? look.context.decision.accessDuration
                            : "for one hour"
                        font: look.fontSmall
                        color: look.textSecondary
                    }
                    Row {
                        spacing: look.space4
                        PillButton {
                            text: "Show details"
                            look: look
                            implicitWidth: look.space60
                        }
                        Stretch {}
                    }
                }
            }
        }

        // ---- "Add a note" - opens ONE note field ----
        Row {
            anchors.fill: parent
            spacing: look.space4

            PillButton {
                text: "Add a note"
                look: look
                onClicked: {
                    // Open one note field dialog
                    if (look.context.decision) {
                        showNoteField(look.context.decision.notePrompt || "Add a note")
                    }
                }
            }

            Stretch {}

            // ---- "Later" - only closes it; stays in list, nobody told ----
            PillButton {
                text: "Later"
                look: look
                implicitWidth: look.space60
                onClicked: {
                    // Close this decision panel
                    // It stays in the list; nobody is told it was answered
                    if (board) {
                        board.closeDecisionPanel()
                    }
                }
            }

            // ---- "Send answer" - off until a choice is made; page never jumps ----
            PillButton {
                id: sendAnswerBtn
                text: "Send answer"
                look: look
                enabled: look.context.decision && look.context.decision.selectedOption !== undefined
                implicitWidth: look.space72
                onClicked: {
                    // Send the recorded answer
                    // Stays in its place; off until choice made
                    // Page never jumps
                    if (board) {
                        board.sendDecisionAnswer()
                    }
                }
            }
        }
    }

    // Clock button for archive/withdrawn - stays reachable (always, not just phone)
    PillButton {
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        text: "Clock"
        look: look
        implicitWidth: look.space44
        // Always reachable, not just when look.narrow
        onClicked: {
            // Show archive/withdrawn decisions
            if (board) {
                board.showArchive()
            }
        }
    }
}