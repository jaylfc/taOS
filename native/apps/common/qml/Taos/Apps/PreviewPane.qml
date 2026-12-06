// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The preview of a piece of work: a 16:9 stage and one row of status and controls under it. The pane never knows
// how the picture is made. `source` is any object with `stateName` (idle | loading | live | paused | error),
// `kind` (a moving source, or "snapshot" for one still picture), `frame`, `detail` and `errorText`; without a
// source the pane shows `placeholder` and `caption`. `resumable` says whether a paused source can continue. Every state is a finished screen: idle offers Start, loading
// shows the stage being prepared, an error says what happened in plain words and offers another try.
Item {
    id: root
    property var source: null
    property url placeholder: ""
    property string caption: ""
    property string note: ""              // why this is a still picture, when it is one
    property string startText: qsTr("Start preview")
    property bool centered: true           // false: the stage keeps to the left edge of the pane
    signal startRequested()
    signal pauseRequested()
    signal resumeRequested()
    signal stopRequested()

    readonly property string st: source ? source.stateName : "none"
    readonly property bool still: !!source && source.kind === "snapshot"
    // the height that shows the whole stage at a width: callers that know only their width use this
    function heightFor(w) { return Math.round(w * 9 / 16) + 32 + Look.space3 + extra }
    // the line beside the state: what the source is doing, or why the picture is still
    readonly property string line: st === "none" ? caption
                                 : still && st !== "error" && note !== "" ? note
                                 : source && st !== "error" ? source.detail : ""
    // in a narrow pane that line goes under the controls and wraps, instead of being cut short
    readonly property bool stacked: width < 560 && line !== ""
    readonly property real extra: stacked ? under.implicitHeight + Look.space2 : 0
    implicitHeight: heightFor(width)
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Preview")

    Rectangle {
        id: stage
        objectName: "previewStage"
        width: Math.min(root.width, Math.floor((root.height - bar.height - Look.space3 - root.extra) * 16 / 9))
        height: Math.round(width * 9 / 16)
        x: root.centered ? Math.round((root.width - width) / 2) : 0
        radius: Look.radiusCard
        color: Look.surface
        border.width: 1
        border.color: Look.hairline
        clip: true

        // the picture: the placeholder until there is a frame, then the newest frame
        Image {
            id: picture
            objectName: "previewPicture"
            anchors { fill: parent; margins: 1 }
            readonly property bool hasFrame: !!root.source && String(root.source.frame) !== "" && root.st !== "idle" && root.st !== "error"
            source: hasFrame ? root.source.frame : root.placeholder
            fillMode: Image.PreserveAspectCrop
            asynchronous: !hasFrame
            cache: false
            smooth: true
            visible: root.st !== "error"
            opacity: root.st === "live" ? 1 : root.st === "paused" ? 0.55 : root.st === "none" ? 1 : 0.35
            Behavior on opacity { NumberAnimation { duration: Look.base; easing.type: Look.ease } }
        }
        CornerCaps { radius: Look.radiusCard; color: Look.ground; bottomLeft: true; bottomRight: true; visible: picture.visible }

        // idle: one clear thing to do
        TaosButton {
            objectName: "previewStart"
            visible: root.st === "idle"
            anchors.centerIn: parent
            variant: "primary"
            glyph: "play"
            text: root.startText
            onClicked: root.startRequested()
        }
        // loading: the stage is being prepared (on a veil, so the words read over any picture)
        Rectangle {
            visible: root.st === "loading"
            anchors.centerIn: parent
            width: loadingCol.width + Look.space5 * 2
            height: loadingCol.implicitHeight + Look.space4 * 2
            radius: Look.radiusCard
            color: Look.veil(0.82)
        }
        ColumnLayout {
            id: loadingCol
            visible: root.st === "loading"
            anchors.centerIn: parent
            width: Math.min(parent.width - Look.space6 * 2, 280)
            spacing: Look.space3
            TaosText { Layout.alignment: Qt.AlignHCenter; text: root.source && root.source.detail !== "" ? root.source.detail : qsTr("Getting the preview ready")
                       font.pixelSize: Look.bodyMedium; font.weight: Font.Medium }
            ProgressTrack { Layout.fillWidth: true; indeterminate: true }
        }
        // paused: the frame stays, dimmed, with the pause mark over it
        Rectangle {
            visible: root.st === "paused"
            anchors.centerIn: parent
            width: 56; height: 56; radius: 28
            color: Look.veil(0.78)
            Glyph { anchors.centerIn: parent; name: "pause"; size: 22; stroke: 1.8; color: Look.text }
        }
        // error: what happened, and another try
        ColumnLayout {
            objectName: "previewError"
            visible: root.st === "error"
            anchors.centerIn: parent
            width: Math.min(parent.width - Look.space6 * 2, 480)
            spacing: Look.space3
            Glyph { Layout.alignment: Qt.AlignHCenter; name: "alert"; size: 28; stroke: 1.6; color: Look.danger }
            TaosText { Layout.alignment: Qt.AlignHCenter; text: qsTr("The preview could not run"); font.pixelSize: Look.title; font.weight: Font.DemiBold
                       Accessible.ignored: false; Accessible.role: Accessible.AlertMessage
                       Accessible.name: text + ". " + (root.source ? root.source.errorText : "") }
            TaosText { Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; maximumLineCount: 5; elide: Text.ElideRight
                       text: root.source ? root.source.errorText : ""; color: Look.textSecondary; lineHeight: 1.3 }
            TaosButton { Layout.alignment: Qt.AlignHCenter; objectName: "previewRetry"; glyph: "refresh"; text: qsTr("Try again"); onClicked: root.startRequested() }
        }
    }

    RowLayout {
        id: bar
        anchors { left: stage.left; right: stage.right; top: stage.bottom; topMargin: Look.space3 }
        height: 32
        spacing: Look.space2
        Chip {
            objectName: "previewState"
            text: root.st === "none" ? qsTr("Template")
                : root.st === "idle" ? qsTr("Not running")
                : root.st === "loading" ? qsTr("Starting")
                : root.st === "error" ? qsTr("Stopped")
                : root.st === "paused" ? qsTr("Paused")
                : root.still ? qsTr("Still picture") : qsTr("Live")
            tone: root.st === "error" ? "danger" : root.st === "live" && !root.still ? "success" : "neutral"
            glyph: root.st === "live" && !root.still ? "radio" : root.st === "error" ? "alert" : root.still && root.st === "live" ? "image" : ""
        }
        TaosText {
            Layout.fillWidth: true
            elide: Text.ElideRight
            color: Look.textSecondary
            font.pixelSize: Look.small
            text: root.stacked ? "" : root.line
        }
        TaosButton {
            objectName: "previewPause"
            visible: root.st === "live" && !root.still
            glyph: "pause"; text: qsTr("Pause")
            accessibleName: qsTr("Pause the preview")
            onClicked: root.pauseRequested()
        }
        TaosButton {
            objectName: "previewResume"
            visible: root.st === "paused" && root.source.resumable
            glyph: "play"; text: qsTr("Continue")
            accessibleName: qsTr("Continue the preview")
            onClicked: root.resumeRequested()
        }
        TaosButton {
            // the run ended by itself: there is nothing to continue, only to run again
            objectName: "previewAgain"
            visible: root.st === "paused" && !root.source.resumable
            glyph: "refresh"; text: qsTr("Run again")
            onClicked: { root.stopRequested(); root.startRequested() }
        }
        TaosButton {
            objectName: "previewStop"
            visible: root.st === "live" || root.st === "paused" || root.st === "loading"
            variant: "ghost"; glyph: "square"; text: qsTr("Stop")
            accessibleName: qsTr("Stop the preview")
            onClicked: root.stopRequested()
        }
    }
    TaosText {
        id: under
        objectName: "previewLine"
        visible: root.stacked
        // as wide as the pane, not the stage: its height feeds the stage's size, so it must not depend on it
        anchors { left: parent.left; right: parent.right; top: bar.bottom; topMargin: Look.space2 }
        text: root.line
        wrapMode: Text.Wrap
        maximumLineCount: 3
        elide: Text.ElideRight
        lineHeight: 1.3
        color: Look.textSecondary
        font.pixelSize: Look.small
    }
}
