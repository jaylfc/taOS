// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// The detail of one agent: who it is and its state, what can be done with it,
// what it did last and what the controller reports about it. Every control can be
// refused by the controller (403); the refusal sits next to the controls, in words.
Item {
    id: pane
    property var dir: null
    property string agentName: ""
    property bool narrow: false
    signal back()

    readonly property bool isTaos: agentName === "taos-agent"
    // re-evaluated when the rows change
    readonly property var a: { dir.revision; return isTaos ? dir.taosAgent : dir.agent(agentName) }
    readonly property bool present: isTaos ? true : (a && a.name !== undefined)
    readonly property string title: isTaos ? qsTr("taOS Agent") : (a.shown_name ? a.shown_name : (a.display_name ? a.display_name : agentName))
    readonly property string agentState: isTaos ? "running" : (a.state ? a.state : "")
    readonly property var device: (a && a.device) ? a.device : ({})
    readonly property string busy: { dir.revision; return dir.busyAction(agentName) }
    readonly property string failure: { dir.revision; return dir.actionError(agentName) }
    readonly property var actions: (!isTaos && a && a.deployed !== false && a.actions) ? a.actions : []
    readonly property string agentId: (!isTaos && a && a.id) ? a.id : ""
    readonly property string ownName: (!isTaos && a && a.ownName) ? a.ownName : title
    readonly property string handle: (!isTaos && a && a.handle) ? a.handle : ""
    readonly property string agentColour: (!isTaos && a && a.colour) ? a.colour : ""
    readonly property int agentGroupId: (!isTaos && a && a.group_id) ? a.group_id : 0
    readonly property var agentLabels: (!isTaos && a && a.labels) ? a.labels : []
    readonly property var agentLabelIds: (!isTaos && a && a.labelIds) ? a.labelIds : []
    readonly property bool canOrganise: !isTaos && pane.present && pane.dir && pane.dir.viewSupported && pane.agentId !== ""
    readonly property bool filterActive: pane.dir && (pane.dir.filterText !== "" || pane.dir.stateFilter !== "" || pane.dir.deviceFilter !== "" || pane.dir.labelFilter > 0)
    readonly property bool canReorder: pane.dir && !pane.dir.incomplete && !pane.dir.groupWriteBusy && !pane.filterActive && !pane.dir.groupByDevice
    readonly property string reorderReason: !pane.dir ? ""
        : pane.dir.groupWriteBusy ? qsTr("Saving...")
        : pane.dir.incomplete ? qsTr("Waiting for all devices to load")
        : pane.dir.groupByDevice ? qsTr("Turn off group by device to reorder")
        : pane.filterActive ? qsTr("Clear search or filter to reorder")
        : ""
    property string confirming: ""

    Shortcut {
        sequence: "F2"
        enabled: pane.visible && pane.canOrganise && !renameSheet.visible && !labelsSheet.visible
        onActivated: renameSheet.open()
    }

    OrganiseMenu {
        id: organiseMenu
        anchor: organiseButton
        canReorder: pane.canReorder
        canGroup: pane.dir && !pane.dir.incomplete && !pane.dir.groupWriteBusy
        reorderReason: pane.reorderReason
        canMoveUp: { pane.dir.revision; return pane.agentId !== "" && pane.dir.canMoveAgentUp(pane.agentId) }
        canMoveDown: { pane.dir.revision; return pane.agentId !== "" && pane.dir.canMoveAgentDown(pane.agentId) }
        onRenameRequested: renameSheet.open()
        onGroupRequested: groupPickerSheet.open()
        onLabelsRequested: labelsSheet.open()
        onColourRequested: colourSheet.open()
        onMoveUpRequested: if (pane.agentId !== "") pane.dir.moveAgentUp(pane.agentId)
        onMoveDownRequested: if (pane.agentId !== "") pane.dir.moveAgentDown(pane.agentId)
        onHideRequested: {
            if (pane.agentId !== "")
                pane.dir.setAgentHidden(pane.agentId, true)
        }
    }

    GroupPickerSheet {
        id: groupPickerSheet
        dir: pane.dir
        agentId: pane.agentId
        agentTitle: pane.title
        currentGroupId: pane.agentGroupId
    }

    ColourSheet {
        id: colourSheet
        heading: qsTr("Colour for %1").arg(pane.title)
        currentColour: pane.agentColour
        onPicked: (c) => {
            if (pane.agentId !== "")
                pane.dir.setAgentColour(pane.agentId, c)
        }
    }

    Connections {
        target: pane.dir
        function onAgentHiddenSucceeded(hiddenId) {
            if (hiddenId === pane.agentId)
                pane.back()
        }
    }

    RenameSheet {
        id: renameSheet
        dir: pane.dir
        agentId: pane.agentId
        currentShownName: pane.title
        ownName: pane.ownName
        handle: pane.handle
    }

    LabelsSheet {
        id: labelsSheet
        dir: pane.dir
        agentId: pane.agentId
        agentTitle: pane.title
    }

    onAgentNameChanged: {
        confirming = ""
        flick.contentY = 0
        if (agentName !== "" && !isTaos) dir.loadActivity(agentName); else dir.clearActivity()
    }
    Connections { target: pane.dir; function onActionFinished(name, action, ok, text) { if (name === pane.agentName) pane.confirming = "" } }

    function run(action) {
        if (Tone.needsConfirm(action) && confirming !== action) { confirming = action; return }
        confirming = ""
        dir.act(agentName, action)
    }

    RoundButton {
        id: backButton
        objectName: "backButton"
        z: 1
        x: 12; y: 12
        visible: pane.narrow
        glyph: "chevron-left"
        accessibleName: qsTr("Back to agents")
        onClicked: pane.back()
    }

    Flickable {
        id: flick
        anchors.fill: parent
        anchors.topMargin: pane.narrow ? backButton.height + 20 : 0
        visible: pane.present
        contentWidth: width
        contentHeight: col.implicitHeight + col.y + Look.space5
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        C.ScrollBar.vertical: TaosScrollBar { interactive: !Look.phoneRoom(Window.width) }
        ColumnLayout {
            id: col
            readonly property int side: pane.narrow ? 20 : 36
            x: side
            y: pane.narrow ? Look.space1 : 26
            // on a very wide window the column stops growing, so the controls stay near the name
            width: Math.min(flick.width - 2 * side, Look.readWidth * 4 / 3)
            spacing: 22

            // ---- header ------------------------------------------------------
            GridLayout {
                id: header
                Layout.fillWidth: true
                // the pills stand beside the name when both fit, else under it
                columns: !pane.narrow && width >= 64 + Look.space4 + Math.min(who.implicitWidth, 200) + Look.space4 + pills.natural ? 2 : 1
                columnSpacing: Look.space4
                rowSpacing: 20
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Look.space4
                    Avatar {
                        filled: true
                        size: pane.narrow ? 60 : 64
                        name: pane.title
                        key: pane.agentName
                        agentColor: pane.agentColour !== "" ? Look.hue(pane.agentColour) : "transparent"
                        offline: pane.device.reach === "offline"
                    }
                    ColumnLayout {
                        id: who
                        Layout.fillWidth: true
                        spacing: 2
                        Flow {
                            Layout.fillWidth: true
                            spacing: Look.space2
                            TaosText {
                                id: detailNameText
                                width: Math.min(implicitWidth, parent.width)
                                text: pane.title; elide: Text.ElideRight
                                font.pixelSize: Look.pageTitle; font.weight: Font.Bold
                                Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
                            }
                            Flow {
                                id: detailLabels
                                objectName: "detailLabels"
                                readonly property real natural: {
                                    let w = 0
                                    for (const c of children) if (c.implicitWidth > 0) w += c.implicitWidth + spacing
                                    return Math.max(0, w - spacing)
                                }
                                width: Math.min(natural, parent.width)
                                visible: pane.agentLabels.length > 0
                                spacing: Look.space2
                                Repeater {
                                    model: pane.agentLabels
                                    delegate: Item {
                                        required property var modelData
                                        implicitWidth: labelChip.implicitWidth
                                        width: labelChip.implicitWidth
                                        height: detailNameText.height
                                        ColorLabel {
                                            id: labelChip
                                            anchors.verticalCenter: parent.verticalCenter
                                            text: modelData.text
                                            tone: modelData.tone || (modelData.colour ? modelData.colour : "grey")
                                        }
                                    }
                                }
                            }
                        }
                        TaosText {
                            objectName: "detailState"
                            text: pane.busy !== "" ? pane.dir.progressLabel(pane.busy) + "..." : Tone.stateLabel(pane.agentState)
                            color: pane.agentState === "error" && pane.busy === "" ? Look.danger : Look.textSecondary
                            Accessible.ignored: false; Accessible.role: Accessible.StaticText
                            Accessible.name: qsTr("State: %1").arg(text)
                        }
                    }
                }
                Flow {
                    id: pills
                    visible: !pane.isTaos
                    spacing: Look.space2
                    readonly property real natural: {
                        let w = 0
                        for (const c of children) if (c.implicitWidth > 0) w += c.implicitWidth + spacing
                        return Math.max(0, w - spacing)
                    }
                    // when one line is too short, Message has a line of its own and the others share one
                    readonly property bool stacked: pane.narrow || natural > header.width
                    readonly property real share: pane.actions.length > 0
                        ? Math.floor((width - (pane.actions.length - 1) * spacing) / pane.actions.length) : 0
                    Layout.fillWidth: header.columns === 1
                    Layout.preferredWidth: header.columns === 2 ? Math.ceil(natural) : -1

                    PillButton {
                        objectName: "messageButton"
                        width: pills.stacked ? pills.width : implicitWidth
                        big: true
                        variant: "primary"
                        glyph: "message"
                        text: qsTr("Message")
                        accessibleName: qsTr("Message %1").arg(pane.title)
                        enabled: pane.dir.canMessage
                        onClicked: pane.dir.messageAgent(pane.agentName)
                        C.ToolTip.visible: hovered && !pane.dir.canMessage
                        C.ToolTip.text: qsTr("The Messages app is not installed on this device.")
                    }
                    PillButton {
                        id: organiseButton
                        objectName: "organiseButton"
                        visible: pane.canOrganise
                        big: true
                        glyph: "folder"
                        text: qsTr("Organise")
                        accessibleName: qsTr("Organise %1").arg(pane.title)
                        onClicked: organiseMenu.visible ? organiseMenu.close() : organiseMenu.open()
                    }
                    Repeater {
                        model: pane.actions
                        delegate: PillButton {
                            big: true
                            required property string modelData
                            objectName: "action_" + modelData
                            width: pills.stacked ? pills.share : implicitWidth
                            text: Tone.actionLabel(modelData)
                            glyph: Tone.actionGlyph(modelData)
                            danger: modelData === "stop"
                            enabled: pane.busy === ""
                            accessibleName: qsTr("%1 %2").arg(Tone.actionLabel(modelData)).arg(pane.title)
                            onClicked: pane.run(modelData)
                        }
                    }
                }
            }
            TaosText {
                visible: !pane.isTaos && pane.actions.length === 0 && pane.agentState === "deploying"
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: qsTr("Deploying. Controls return when it is done.")
                color: Look.textSecondary; font.pixelSize: Look.small
            }

            // confirmation, inline so the keyboard stays where it was
            Rectangle {
                objectName: "confirmBar"
                visible: pane.confirming !== ""
                Layout.fillWidth: true
                implicitHeight: ask.implicitHeight + 2 * Look.space4
                radius: Look.radiusAskNarrow
                color: Look.card
                border.width: 1
                border.color: Look.hairline
                Accessible.role: Accessible.Grouping
                Accessible.name: qsTr("Confirm %1").arg(Tone.actionLabel(pane.confirming))
                GridLayout {
                    id: ask
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: Look.space4 }
                    columns: width < 460 ? 1 : 2
                    columnSpacing: Look.space4
                    rowSpacing: Look.space3
                    TaosText {
                        Layout.fillWidth: true; wrapMode: Text.Wrap
                        text: pane.confirming === "stop"
                            ? qsTr("Stop %1? Its container shuts down and it stops answering until you start it again.").arg(pane.title)
                            : qsTr("Restart %1? Work in progress may be interrupted.").arg(pane.title)
                    }
                    RowLayout {
                        Layout.alignment: Qt.AlignRight
                        spacing: Look.space2
                        PillButton {
                            big: true
                            objectName: "confirmNo"
                            text: qsTr("Cancel")
                            onClicked: pane.confirming = ""
                        }
                        PillButton {
                            big: true
                            objectName: "confirmYes"
                            text: Tone.actionLabel(pane.confirming)
                            danger: pane.confirming === "stop"
                            variant: pane.confirming === "stop" ? "tint" : "primary"
                            accessibleName: qsTr("Confirm %1").arg(Tone.actionLabel(pane.confirming))
                            onClicked: pane.run(pane.confirming)
                        }
                    }
                }
            }

            // refusal or failure
            RowLayout {
                objectName: "failureBar"
                visible: pane.failure !== ""
                Layout.fillWidth: true
                spacing: Look.space3
                Accessible.role: Accessible.AlertMessage
                Accessible.name: pane.failure
                Glyph { name: pane.failure.indexOf("not allowed") >= 0 ? "lock" : "alert"; size: 16; color: Look.danger }
                TaosText { Layout.fillWidth: true; text: pane.failure; wrapMode: Text.Wrap }
                PillButton { text: qsTr("Dismiss"); big: true; onClicked: pane.dir.clearActionError(pane.agentName) }
            }
            RowLayout {
                objectName: "viewErrorBar"
                visible: pane.dir && pane.dir.viewActionError !== ""
                Layout.fillWidth: true
                spacing: Look.space3
                Accessible.role: Accessible.AlertMessage
                Accessible.name: pane.dir ? pane.dir.viewActionError : ""
                Glyph { name: "alert"; size: 16; color: Look.danger }
                TaosText { Layout.fillWidth: true; text: pane.dir ? pane.dir.viewActionError : ""; wrapMode: Text.Wrap }
                PillButton { text: qsTr("Dismiss"); big: true; onClicked: pane.dir.clearViewActionError() }
            }

            ActivityList { visible: !pane.isTaos; Layout.fillWidth: true; dir: pane.dir }

            AgentFacts {
                objectName: "facts"
                Layout.fillWidth: true
                dir: pane.dir
                agent: pane.a
                device: pane.device
                isTaos: pane.isTaos
            }

            TaosText {
                visible: !pane.isTaos
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: qsTr("Model and permissions, skills, logs, budget and persona are not in this version of the native app yet. They are in the web app.")
                color: Look.textTertiary; font.pixelSize: Look.small
            }
        }
    }

    EmptyState {
        anchors.centerIn: parent
        width: parent.width - Look.space5
        visible: !pane.present && pane.agentName !== ""
        glyph: "info"
        title: qsTr("This agent is not in your list")
        detail: qsTr("It may have been archived, or it is not yours to see.")
    }
}
