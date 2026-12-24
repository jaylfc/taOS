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
            enabled: false // filtered by store; count from model
        }
        PillButton {
            text: qsTr("Answered")
            variant: "outline"
            look: look
            implicitHeight: look.space44
            enabled: false
        }
    }

        // ==== RIGHT: decision area, max 660px wide (desktop) or phone "1 of 3" ====
    Column {
        anchors.leftMargin: look.space6
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        maxWidth: look.narrow ? parent.width : 660
        width: look.narrow ? parent.width : Math.min(parent.width - look.space6, 660)
        spacing: look.space4

        // Phone "1 of 3" indicator when on narrow (phone) layout
        if (look.narrow) {
            Row {
                anchors.fill: parent
                spacing: look.space4
                PillButton {
                    text: "1 of 3"
                    look: look
                    variant: "outline"
                    implicitWidth: look.space44
                }
                PillButton {
                    text: "Back"
                    look: look
                    variant: "outline"
                    implicitWidth: look.space44
                    onClicked: {
                        // Return to decisions list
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
                    text: "Website"
                    font: look.fontBody
                    color: look.textTertiary
                }
                TaosText {
                    text: "Asked 4 minutes ago"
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
                text: "How should the server backups be opened if the server is lost?"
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
                    text: "Only your key can open them. This is for the day the server has to be built again."
                    font: look.fontBodyMedium
                    color: look.textSecondary
                }
            }
        }

        // ---- Choices as radio rows - recommended one marked "Recommended" ----
        Row {
            anchors.fill: parent
            spacing: look.space4

            // Radio group: mutually exclusive choices
            // Style matches gen2.py: check mark, "Recommended" label when applicable
            Item {
                role: "radiogroup"
                Repeater {
                    model: 3  // placeholder: replaced by decision.options from store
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
                        // Check mark when selected (simplified)
                        // Actual check mark from gen2.py uses g("check",...)
                        visible: false // placeholder
                    }

                    // Choice text with optional "Recommended" badge
                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        spacing: look.space1

                        TaosText {
                            text: "Option A"
                            font: look.fontBody
                            color: look.text
                            letterSpacing: -0.01
                        }

                        // Rationale
                        TaosText {
                            text: "Rationale goes here, one or two lines"
                            font: look.fontSmall
                            color: look.textSecondary
                        }
                    }

                    // "Recommended" badge - shown for the recommended choice
                    TaosText {
                        anchors.right: parent.right
                        anchors.rightMargin: look.space2
                        text: "Recommended"
                        font: look.fontSmall
                        color: look.accent
                        visible: false // placeholder: set by model
                        fontWeight: Font.Bold
                    }
                }
            }
        }

        // ---- "Add a note" - opens ONE note field ----
        Row {
            anchors.fill: parent
            margins: 0
            spacing: look.space4

            PillButton {
                text: look.accent + "Add a note"
                look: look
                onClicked: {
                    // Open note field dialog - one field only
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
                }
            }

            // ---- "Send answer" - off until a choice is made; page never jumps ----
            PillButton {
                id: sendAnswerBtn
                text: "Send answer"
                look: look
                enabled: false // disabled until a choice is made
                implicitWidth: look.space72
                onClicked: {
                    // Send the recorded answer
                    // Stays in its place; off until choice made
                    // Page never jumps
                }
            }
        }
    }

    // Clock button for archive/withdrawn - stays reachable (phone: visible)
    PillButton {
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        text: "Clock"
        look: look
        implicitWidth: look.space44
        visible: look.narrow
        onClicked: {
            // Show archive/withdrawn decisions
        }
    }
}