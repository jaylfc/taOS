// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// A change someone proposes, as a card: what it is in plain words, pictures (before and after, or the pictures
// around a made object), which files change and by how much, the checks that ran, and Accept or Reject. Nothing
// has changed until Accept. `proposal` is the engine's record plus `beforeUrl`/`afterUrl` or `turntable`, `added`,
// `removed`; with `missing` the card says the proposal is not on this computer instead of showing nothing.
GlassPanel {
    id: root
    property var proposal: ({})
    property string errorText: ""
    signal accept()
    signal reject()

    readonly property bool missing: !!proposal.missing
    readonly property string state_: proposal.state || "open"
    readonly property bool isAsset: proposal.kind === "asset"
    readonly property var shots: proposal.turntable || []
    property int shot: 0
    implicitHeight: col.implicitHeight + Look.space3 * 2
    implicitWidth: 320
    radius: Look.radiusCard
    Accessible.role: Accessible.Grouping
    Accessible.name: missing ? qsTr("A proposal that is not on this computer") : qsTr("Proposal: %1").arg(proposal.title || "")

    component Shot: Item {
        id: shotItem
        property url picture: ""
        property string label: ""
        property real ratio: 9 / 16          // height over width: a level picture is 16:9, an object is square
        Layout.fillWidth: true
        implicitHeight: Math.round(width * ratio) + (label !== "" ? 18 : 0)
        Rectangle {
            id: frame
            width: parent.width; height: Math.round(width * shotItem.ratio)
            radius: Look.radiusControl
            color: Look.field
            border.width: 1; border.color: Look.hairline
            clip: true
            Image { anchors { fill: parent; margins: 1 } source: shotItem.picture; fillMode: Image.PreserveAspectCrop
                    asynchronous: true; cache: false; sourceSize.width: 640 }
        }
        TaosText { visible: shotItem.label !== ""; anchors { top: frame.bottom; topMargin: 3; left: frame.left }
                   text: shotItem.label; font.pixelSize: Look.caption; color: Look.textTertiary }
    }

    ColumnLayout {
        id: col
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: Look.space3 }
        spacing: Look.space3

        // ---- a reference to a proposal this computer does not hold
        RowLayout {
            visible: root.missing
            Layout.fillWidth: true
            spacing: Look.space3
            Glyph { name: "alert"; size: 18; stroke: 1.8; color: Look.warning; Layout.alignment: Qt.AlignTop }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                TaosText { text: qsTr("This proposal is not on this computer"); Layout.fillWidth: true; wrapMode: Text.Wrap
                           font.pixelSize: Look.bodyMedium; font.weight: Font.DemiBold }
                TaosText { Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.textSecondary; lineHeight: 1.3
                           text: qsTr("The message points at proposal %1, but it is not in this project's folder. It may have been made on another device. Ask the agent to send it again.").arg(root.proposal.id || "") }
            }
        }

        // ---- the proposal
        RowLayout {
            visible: !root.missing
            Layout.fillWidth: true
            spacing: Look.space2
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                TaosText { objectName: "proposalTitle"; text: root.proposal.title || ""; Layout.fillWidth: true; wrapMode: Text.Wrap
                           maximumLineCount: 2; elide: Text.ElideRight; font.pixelSize: Look.bodyLarge; font.weight: Font.DemiBold }
                TaosText { visible: text !== ""; Layout.fillWidth: true; elide: Text.ElideRight; font.pixelSize: Look.small; color: Look.textSecondary
                           text: (root.proposal.agent ? qsTr("Proposed by %1").arg(root.proposal.agent) : qsTr("Proposed here")) }
            }
            Chip {
                objectName: "proposalState"
                Layout.alignment: Qt.AlignTop
                text: root.state_ === "accepted" ? qsTr("Accepted") : root.state_ === "rejected" ? qsTr("Rejected") : qsTr("Waiting for you")
                tone: root.state_ === "accepted" ? "success" : "neutral"
                glyph: root.state_ === "accepted" ? "check" : root.state_ === "rejected" ? "x" : "clock"
            }
        }
        TaosText { visible: !root.missing && text !== ""; text: root.proposal.summary || ""; Layout.fillWidth: true; wrapMode: Text.Wrap
                   lineHeight: 1.3; color: Look.textSecondary }

        // before and after, side by side
        RowLayout {
            visible: !root.missing && !root.isAsset && !!root.proposal.afterUrl
            Layout.fillWidth: true
            spacing: Look.space2
            Shot { picture: root.proposal.beforeUrl || ""; label: qsTr("Before") }
            Shot { picture: root.proposal.afterUrl || ""; label: qsTr("After") }
        }
        // a made object: the pictures around it, one at a time
        ColumnLayout {
            visible: !root.missing && root.isAsset && root.shots.length > 0
            Layout.fillWidth: true
            spacing: Look.space2
            Shot { picture: root.shots.length > 0 ? root.shots[Math.min(root.shot, root.shots.length - 1)] : ""; ratio: 1
                   Layout.maximumWidth: 320; Layout.alignment: Qt.AlignHCenter }
            RowLayout {
                Layout.fillWidth: true
                spacing: Look.space2
                TaosButton { compact: true; variant: "ghost"; glyph: "chevron-left"; accessibleName: qsTr("Turn left")
                             onClicked: root.shot = (root.shot + root.shots.length - 1) % root.shots.length }
                TaosText { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; font.pixelSize: Look.small; color: Look.textSecondary
                           font.features: { "tnum": 1 }
                           text: qsTr("View %1 of %2").arg(Math.min(root.shot, root.shots.length - 1) + 1).arg(root.shots.length) }
                TaosButton { compact: true; variant: "ghost"; glyph: "chevron-right"; accessibleName: qsTr("Turn right")
                             onClicked: root.shot = (root.shot + 1) % root.shots.length }
            }
        }

        // what changes, file by file
        ColumnLayout {
            visible: !root.missing && (root.proposal.files || []).length > 0
            Layout.fillWidth: true
            spacing: 2
            Repeater {
                model: root.proposal.files || []
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Look.space2
                    Glyph { name: "file"; size: 13; stroke: 1.8; color: Look.textTertiary }
                    TaosText { text: modelData.path; Layout.fillWidth: true; elide: Text.ElideMiddle; font.family: Look.monoFamily; font.pixelSize: Look.small }
                    TaosText { text: "+" + modelData.added; color: Look.success; font.pixelSize: Look.small; font.features: { "tnum": 1 }
                               Accessible.ignored: false; Accessible.name: qsTr("%1 added").arg(modelData.added) }
                    TaosText { text: "-" + modelData.removed; color: Look.danger; font.pixelSize: Look.small; font.features: { "tnum": 1 }
                               Accessible.ignored: false; Accessible.name: qsTr("%1 removed").arg(modelData.removed) }
                }
            }
        }
        // the checks the engine ran
        Flow {
            visible: !root.missing && (root.proposal.checks || []).length > 0
            Layout.fillWidth: true
            spacing: Look.space1 + 2
            Repeater {
                model: root.proposal.checks || []
                delegate: Chip {
                    required property var modelData
                    text: modelData.name
                    tone: modelData.state === "failed" ? "danger" : "neutral"
                    glyph: modelData.state === "passed" ? "check" : modelData.state === "failed" ? "x" : "minus"
                    accessibleName: modelData.name + ", " + modelData.state
                }
            }
        }

        // an error from Accept or Reject, said here and not lost
        RowLayout {
            visible: root.errorText !== ""
            Layout.fillWidth: true
            spacing: Look.space2
            Glyph { name: "alert"; size: 14; stroke: 2; color: Look.danger; Layout.alignment: Qt.AlignTop }
            TaosText { objectName: "proposalError"; text: root.errorText; Layout.fillWidth: true; wrapMode: Text.Wrap; color: Look.danger
                       Accessible.ignored: false; Accessible.role: Accessible.AlertMessage; Accessible.name: text }
        }

        RowLayout {
            visible: !root.missing && root.state_ === "open"
            Layout.fillWidth: true
            spacing: Look.space2
            TaosButton { objectName: "proposalAccept"; Layout.fillWidth: true; variant: "primary"; glyph: "check"; text: qsTr("Accept")
                         accessibleName: qsTr("Accept: %1").arg(root.proposal.title || ""); onClicked: root.accept() }
            TaosButton { objectName: "proposalReject"; Layout.fillWidth: true; text: qsTr("Reject")
                         accessibleName: qsTr("Reject: %1").arg(root.proposal.title || ""); onClicked: root.reject() }
        }
        TaosText {
            visible: !root.missing && root.state_ !== "open"
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            font.pixelSize: Look.small
            color: Look.textTertiary
            text: root.state_ === "accepted"
                  ? (root.isAsset ? qsTr("Added to the project by %1.").arg(root.proposal.decidedBy || "") : qsTr("Applied to the project by %1.").arg(root.proposal.decidedBy || ""))
                  : qsTr("Rejected by %1. Nothing was changed.").arg(root.proposal.decidedBy || "")
        }
    }
}
