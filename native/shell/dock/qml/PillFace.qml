// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import Taos.Dock

// The dock's pill island: face of taos-pilld (my.taos.Pilld).
// States: rest ("Nothing needs you"), volume/brightness (1.5 s level bar), notification (elided, never overflows),
// agent question (expanded >= 60 px height, radius 24, 10x14 padding, robot icon, title/body, answer buttons),
// login code, music and timer (PillMedia, PillTimerStatus, the open PillCard) and a privacy fallback. All untrusted text uses Text.PlainText; colours from Theme only.
Item {
    id: pf
    property bool vertical: false
    property bool keyboardFocused: false
    property int focusedActionIndex: 0

    readonly property bool hasPill: typeof Pill !== "undefined" && Pill !== null
    readonly property string kind: hasPill ? Pill.kind : "rest"
    readonly property bool expanded: hasPill && Pill.expanded
    readonly property bool locked: hasPill && Pill.locked
    readonly property var actions: hasPill ? Pill.actions : []
    readonly property bool cardShown: hasPill && Pill.cardShown
    readonly property var media: hasPill ? Pill.media : ({})
    readonly property var timer: hasPill ? Pill.timer : ({})
    // Nothing moves and nothing ticks in a hidden window or a dock that has slid away.
    readonly property bool onScreen: visible && Window.visibility !== Window.Hidden
                                     && !(Dock.autohide === true && Dock.revealed === false)
    readonly property int floorPx: Dock.pillExpanded ? 10 : Dock.minText
    readonly property int labelPx: Math.max(floorPx, 11, Math.round(Theme.fontSize * 14 / 13))
    readonly property int subPx: Math.max(floorPx, Math.round(Theme.fontSize * 12.5 / 13))
    readonly property color ink: Theme.text
    readonly property color mutedInk: Theme.textSecondary
    readonly property color trackBg: Qt.rgba(Theme.text.r, Theme.text.g, Theme.text.b, Theme.variant === "light" ? 0.12 : 0.16)
    readonly property color btnBg: Qt.rgba(Theme.text.r, Theme.text.g, Theme.text.b, Theme.variant === "light" ? 0.12 : 0.15)
    readonly property string iconVer: (Theme.variant === "light" ? "light" : "dark") + "-" + Dock.iconRevision

    readonly property string sndPath: "M4 9v6h4l5 4V5L8 9zM16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"
    readonly property string sndMutedPath: "M4 9v6h4l5 4V5L8 9zM16 9l6 6M22 9l-6 6"
    readonly property string sunPath: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5 19 19M19 5l-1.5 1.5M6.5 17.5 5 19"
    readonly property string bellPath: "M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15zM10 21h4"
    readonly property string keyPath: "M14.5 4a5.5 5.5 0 1 0 0 11 5.5 5.5 0 0 0 0-11zM10.5 13.5 4 20v-3"
    readonly property string closePath: "M6 6l12 12M18 6 6 18"
    // Rule from Toast.qml/ToastActions.qml: never allow answering a question whose title or body is truncated,
    // or a reply-only question with no actions; show "Open" instead so the person reads/answers in the full card.
    // Measured against real font-shaped button widths (actionProbeRow) and fixed-width text probes so wide
    // scripts (CJK, capitals) are measured accurately and toggling buttons never causes a layout loop.
    readonly property real actionsReserveW: pf.actions.length > 0 ? (actionProbeRow.implicitWidth + 12) : 0
    readonly property real questionTextProbeW: Math.max(40, content.width - 38 - 12 - actionsReserveW)
    readonly property bool questionReadable: pf.actions.length > 0 && !qTitleProbe.truncated && !qBodyProbe.truncated

    // A stray Enter must never approve: a new question starts on the refusing answer, else on the first. -1 (nothing
    // but an approval) makes Enter open the question. The open card keeps its own place until it goes.
    readonly property string actionsKey: actions.map(a => a.notifyId + ":" + a.key + ":" + a.role).join("|")
    function safeStop() {
        const no = actions.findIndex(a => a.role === "danger")
        return no >= 0 ? no : actions.findIndex(a => a.role !== "primary")
    }
    onActionsKeyChanged: if (!cardShown) focusedActionIndex = safeStop()
    onCardShownChanged: if (!cardShown) focusedActionIndex = safeStop()

    function outputName() {
        return (typeof Screen !== "undefined" && Screen && Screen.name) ? Screen.name : ""
    }

    function openCard() {
        if (!hasPill || vertical) return
        Pill.setOpen(true)
        focusedActionIndex = cardLoader.item ? cardLoader.item.firstStop() : 0
    }

    // What the resting pill says, for the dock slot that holds the keyboard and screen reader focus.
    readonly property string spokenRest: hasPill && kind === "rest" ? Pill.restText : ""
    // The press goes where the words point: Decisions (also when it could not be asked), or Notifications when nothing
    // waits. A timer is started from the pill's menu, and stands in the open card beside the music.
    readonly property bool nothingWaits: hasPill && Pill.waiting === 0
    function openRest() {
        if (!hasPill || locked) return
        if (nothingWaits) Dock.openNotificationsApp()
        else Dock.openDecisionsApp()
    }
    function activatePrimary() {
        if (!hasPill) return
        if (cardShown && cardLoader.item) {
            var list = cardLoader.item.controls()
            if (list.length > 0) list[Math.max(0, Math.min(focusedActionIndex, list.length - 1))].activated()
        } else if (kind === "media" && (locked || vertical)) {
            Pill.mediaControl("playpause")
        } else if (kind === "rest") {
            openRest()
        } else if (kind === "media" || kind === "timer" || kind === "timer_end") {
            openCard()
        } else if (kind === "question") {
            if (questionReadable && focusedActionIndex >= 0 && focusedActionIndex < actions.length) {
                Pill.invokeAction(Pill.notifyId, actions[focusedActionIndex].key)
            } else {
                Pill.openCard(Pill.notifyId, outputName())
            }
        } else if (kind === "code" && Pill.itemId !== "") {
            Pill.copyCode(Pill.itemId)
        } else if (kind === "notification" && Pill.notifyId > 0) {
            Pill.openCard(Pill.notifyId, outputName())
        }
    }

    readonly property Item card: cardLoader.item

    function moveActionFocus(delta) {
        var count = cardShown && cardLoader.item ? cardLoader.item.controls().length : actions.length
        if (count <= 1) return false
        var next = focusedActionIndex + delta
        if (next < 0 || next >= count) return false
        focusedActionIndex = next
        return true
    }

    // Offscreen probe measuring exact action button row width using the same font and padding (+30, min 54).
    Row {
        id: actionProbeRow
        opacity: 0
        enabled: false
        Accessible.ignored: true
        spacing: 8
        Repeater {
            model: pf.actions
            delegate: Item {
                required property var modelData
                width: Math.max(54, probeLbl.implicitWidth + 30)
                height: 1
                Text {
                    id: probeLbl
                    text: modelData.label
                    textFormat: Text.PlainText
                    font.family: Theme.fontStack
                    font.pixelSize: pf.labelPx
                    font.weight: Font.DemiBold
                }
            }
        }
    }

    // Fixed-width offscreen probes for question truncation (breaks any layout feedback loop with action buttons).
    // opacity: 0 (not visible: false) so Qt Quick always lays out text and updates `truncated`.
    Text {
        id: qTitleProbe
        opacity: 0
        enabled: false
        Accessible.ignored: true
        width: pf.questionTextProbeW
        text: pf.hasPill ? Pill.title : ""
        textFormat: Text.PlainText
        elide: Text.ElideRight
        font.family: Theme.fontStack
        font.pixelSize: pf.labelPx
        font.weight: Font.DemiBold
    }
    Text {
        id: qBodyProbe
        opacity: 0
        enabled: false
        Accessible.ignored: true
        width: pf.questionTextProbeW
        text: pf.hasPill ? Pill.body : ""
        textFormat: Text.PlainText
        elide: Text.ElideRight
        maximumLineCount: 2
        wrapMode: Text.Wrap
        font.family: Theme.fontStack
        font.pixelSize: pf.subPx
        font.weight: Font.Normal
    }

    // Screen reader live announcement node: fires once per new question ID.
    Item {
        objectName: "pillLiveAnnouncement"
        width: 0; height: 0
        Accessible.role: Accessible.AlertMessage
        Accessible.name: pf.hasPill ? Pill.announcement : ""
    }

    // Compact vertical fallback for side docks.
    Item {
        visible: pf.vertical
        anchors.fill: parent
        PillGlyph {
            objectName: "pillSideGlyph"
            readonly property bool resting: pf.hasPill && pf.kind === "rest"
            Accessible.role: resting && !pf.locked ? Accessible.Button : Accessible.StaticText
            Accessible.name: resting ? Pill.restText : ""
            Accessible.ignored: !resting
            Accessible.onPressAction: if (resting && !pf.locked) pf.openRest()
            anchors.centerIn: parent
            MouseArea {  // the side dock has no words to press
                anchors.fill: parent
                enabled: parent.resting && !pf.locked
                cursorShape: Qt.PointingHandCursor
                onClicked: pf.openRest()
            }
            svgPath: pf.kind === "volume" ? (pf.hasPill && Pill.muted ? pf.sndMutedPath : pf.sndPath)
                   : pf.kind === "brightness" ? pf.sunPath
                   : pf.kind === "code" ? pf.keyPath
                   : pf.kind === "media" ? "M9 18V5l10-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM19 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z"
                   : (pf.kind === "timer" || pf.kind === "timer_end") ? "M12 6a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 10v4l2.5 2M9.5 2h5"
                   : pf.bellPath
            color: pf.kind === "question" || (pf.kind === "rest" && pf.hasPill && Pill.decisionsWaiting) ? Theme.accent
                   : pf.kind === "rest" ? pf.mutedInk : pf.ink
        }
    }

    // Horizontal pill content.
    Item {
        id: content
        visible: !pf.vertical
        anchors.fill: parent
        anchors.topMargin: pf.cardShown ? 8 : (pf.expanded ? 6 : 0)
        anchors.bottomMargin: pf.cardShown ? 8 : (pf.expanded ? 6 : 0)
        // the zone pads the sides already
        clip: true

        // 1. Rest state: PillRest.qml
        PillRest { face: pf }

        // 2. Volume / Brightness state (1.5 s from taos-pilld)
        RowLayout {
            objectName: "pillLevelRow"
            visible: !pf.cardShown && (pf.kind === "volume" || pf.kind === "brightness")
            anchors.fill: parent
            spacing: 10

            PillGlyph {
                Layout.alignment: Qt.AlignVCenter
                svgPath: pf.kind === "brightness" ? pf.sunPath
                       : (pf.hasPill && Pill.muted ? pf.sndMutedPath : pf.sndPath)
                color: pf.ink
            }
            Rectangle {
                objectName: "pillLevelTrack"
                Layout.fillWidth: true
                Layout.minimumWidth: 60
                Layout.preferredHeight: 5
                Layout.alignment: Qt.AlignVCenter
                radius: 3
                color: pf.trackBg
                Rectangle {
                    objectName: "pillLevelFill"
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.bottom: parent.bottom
                    width: parent.width * Math.max(0, Math.min(100, pf.hasPill ? Pill.percent : 0)) / 100.0
                    radius: 3
                    color: (pf.kind === "volume" && pf.hasPill && Pill.muted) ? pf.mutedInk : Theme.accent
                    Behavior on width {
                        enabled: !Theme.reduceMotion
                        NumberAnimation { duration: 120; easing.type: Easing.OutCubic }
                    }
                }
            }
            Text {
                objectName: "pillLevelText"
                Layout.alignment: Qt.AlignVCenter
                text: (pf.kind === "volume" && pf.hasPill && Pill.muted)
                      ? qsTr("Muted")
                      : ((pf.hasPill ? Pill.percent : 0) + " %")
                textFormat: Text.PlainText
                font.family: Theme.fontStack
                font.pixelSize: pf.labelPx
                font.weight: Font.DemiBold
                color: pf.ink
            }
        }

        // 3. Notification state (elided, never pushes the row off screen; click opens full toast card, X dismisses)
        Item {
            objectName: "pillNotificationRow"
            visible: !pf.locked && !pf.cardShown && pf.kind === "notification"
            anchors.fill: parent

            MouseArea {
                objectName: "pillNotificationOpenArea"
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: if (pf.hasPill && Pill.notifyId > 0) Pill.openCard(Pill.notifyId, pf.outputName())
            }
            RowLayout {
                anchors.fill: parent
                spacing: 9

                PillGlyph {
                    Layout.alignment: Qt.AlignVCenter
                    svgPath: pf.bellPath
                    color: Theme.accent
                }
                Text {
                    objectName: "pillNotificationTitle"
                    Layout.alignment: Qt.AlignVCenter
                    Layout.fillWidth: pf.hasPill && Pill.body === ""
                    Layout.maximumWidth: pf.hasPill && Pill.body === "" ? parent.width : parent.width * 0.42
                    text: pf.hasPill ? Pill.title : ""
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.family: Theme.fontStack
                    font.pixelSize: pf.labelPx
                    font.weight: Font.DemiBold
                    color: pf.ink
                }
                Text {
                    objectName: "pillNotificationBody"
                    visible: pf.hasPill && Pill.body !== ""
                    Layout.alignment: Qt.AlignVCenter
                    Layout.fillWidth: true
                    text: pf.hasPill ? Pill.body : ""
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.family: Theme.fontStack
                    font.pixelSize: pf.subPx
                    font.weight: Font.Normal
                    color: pf.mutedInk
                }
                Rectangle {
                    objectName: "pillDismissButton"
                    Layout.alignment: Qt.AlignVCenter
                    Layout.preferredWidth: 22
                    Layout.preferredHeight: 22
                    radius: 11
                    color: dismissArea.containsMouse ? Theme.hover : "transparent"
                    Accessible.role: Accessible.Button
                    Accessible.name: qsTr("Dismiss")
                    Accessible.onPressAction: if (pf.hasPill && Pill.itemId !== "") Pill.dismiss(Pill.itemId)
                    PillGlyph {
                        anchors.centerIn: parent
                        width: 12; height: 12
                        svgPath: pf.closePath
                        color: pf.mutedInk
                    }
                    MouseArea {
                        id: dismissArea
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: if (pf.hasPill && Pill.itemId !== "") Pill.dismiss(Pill.itemId)
                    }
                }
            }
        }

        // 4. Agent Question state (expanded >= 60 px height, radius 24, 10x14 padding, robot icon + text + answer buttons)
        RowLayout {
            objectName: "pillQuestionRow"
            visible: !pf.locked && pf.kind === "question"
            anchors.fill: parent
            spacing: 12

            Image {
                objectName: "pillQuestionIcon"
                Layout.alignment: Qt.AlignVCenter
                Layout.preferredWidth: 38
                Layout.preferredHeight: 38
                source: (!pf.locked && pf.kind === "question") ? ("image://dockicon/my.taos.agents?v=" + pf.iconVer) : ""
                sourceSize: Qt.size(76, 76)
                fillMode: Image.PreserveAspectFit
                smooth: true
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
                spacing: 1
                Text {
                    id: qTitle
                    objectName: "pillQuestionTitle"
                    Layout.fillWidth: true
                    text: pf.hasPill ? Pill.title : ""
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    font.family: Theme.fontStack
                    font.pixelSize: pf.labelPx
                    font.weight: Font.DemiBold
                    color: pf.ink
                }
                Text {
                    id: qBody
                    objectName: "pillQuestionBody"
                    visible: pf.hasPill && Pill.body !== ""
                    Layout.fillWidth: true
                    text: pf.hasPill ? Pill.body : ""
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    maximumLineCount: 2
                    wrapMode: Text.Wrap
                    font.family: Theme.fontStack
                    font.pixelSize: pf.subPx
                    font.weight: Font.Normal
                    color: pf.mutedInk
                }
            }
            // Truncated or reply-only question: show ONLY "Open" (never allow answering on unreadable text).
            Rectangle {
                id: openBtn
                objectName: "pillOpenButton"
                visible: !pf.questionReadable
                Layout.alignment: Qt.AlignVCenter
                height: 34
                width: Math.max(64, openLabel.implicitWidth + 30)
                radius: 17
                color: openArea.containsMouse ? Theme.hover : pf.btnBg
                border.width: pf.keyboardFocused ? 2 : 0
                border.color: Theme.focusRing
                Accessible.role: Accessible.Button
                Accessible.name: qsTr("Open")
                Accessible.focusable: true
                Accessible.focused: pf.keyboardFocused
                Accessible.onPressAction: if (pf.hasPill && Pill.notifyId > 0) Pill.openCard(Pill.notifyId, pf.outputName())

                Text {
                    id: openLabel
                    anchors.centerIn: parent
                    text: qsTr("Open")
                    textFormat: Text.PlainText
                    font.family: Theme.fontStack
                    font.pixelSize: pf.labelPx
                    font.weight: Font.DemiBold
                    color: pf.ink
                }
                MouseArea {
                    id: openArea
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: if (pf.hasPill && Pill.notifyId > 0) Pill.openCard(Pill.notifyId, pf.outputName())
                }
            }
            Row {
                objectName: "pillQuestionActions"
                visible: pf.questionReadable
                Layout.alignment: Qt.AlignVCenter
                spacing: 8
                Repeater {
                    model: pf.questionReadable ? pf.actions : []
                    delegate: Rectangle {
                        id: actBtn
                        required property var modelData
                        required property int index
                        // The question these buttons were made for, from the model and not from the pill's present
                        // item, so a swap under the pointer can never send an answer for the newly arrived question.
                        readonly property int boundNotifyId: modelData.notifyId
                        readonly property bool isPrimary: modelData.role === "primary" && index === pf.actions.length - 1
                        readonly property bool isKbdFocus: pf.keyboardFocused && pf.focusedActionIndex === index
                        objectName: "pillAction:" + modelData.key
                        height: 34
                        width: Math.max(54, actLabel.implicitWidth + 30)
                        radius: 17
                        color: isPrimary ? Theme.accent : (actArea.containsMouse ? Theme.hover : pf.btnBg)
                        border.width: isKbdFocus ? 2 : 0
                        border.color: Theme.focusRing
                        Accessible.role: Accessible.Button
                        Accessible.name: modelData.label
                        Accessible.focusable: true
                        Accessible.focused: isKbdFocus
                        Accessible.onPressAction: if (pf.hasPill) Pill.invokeAction(actBtn.boundNotifyId, modelData.key)

                        Text {
                            id: actLabel
                            anchors.centerIn: parent
                            text: actBtn.modelData.label
                            textFormat: Text.PlainText
                            font.family: Theme.fontStack
                            font.pixelSize: pf.labelPx
                            font.weight: Font.DemiBold
                            color: actBtn.isPrimary ? Theme.accentText : pf.ink
                        }
                        MouseArea {
                            id: actArea
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: if (pf.hasPill) Pill.invokeAction(actBtn.boundNotifyId, actBtn.modelData.key)
                        }
                    }
                }
            }
        }

        // 5. Login code state (never displays raw code; Copy puts it on the clipboard, then consumes it)
        PillCode {
            objectName: "pillCodeRow"
            visible: !pf.locked && !pf.cardShown && pf.kind === "code"
            anchors.fill: parent
            labelPx: pf.labelPx
            subPx: pf.subPx
        }

        // 6. Music and timer at rest, the open card over both, and the privacy fallback
        PillMedia {
            id: restMedia
            visible: !pf.cardShown && pf.kind === "media"
            anchors.fill: parent
            media: pf.media
            locked: pf.locked
            moving: pf.onScreen && visible
            focusedControl: pf.locked && pf.keyboardFocused ? 1 : -1
            onOpenRequested: pf.openCard()
        }
        PillTimerStatus {
            visible: !pf.cardShown && !pf.locked && (pf.kind === "timer" || pf.kind === "timer_end")
            anchors.fill: parent
            timer: pf.timer
            ticking: pf.onScreen && visible
            onOpenRequested: pf.openCard()
        }
        Loader {
            id: cardLoader
            active: pf.cardShown && !pf.vertical
            anchors.fill: parent
            sourceComponent: PillCard {
                media: pf.media
                timer: pf.timer
                ticking: pf.onScreen
                focusedControl: pf.keyboardFocused ? pf.focusedActionIndex : -1
                onCloseRequested: Pill.setOpen(false)
            }
        }
        Text {
            objectName: "pillOtherRow"
            visible: !pf.locked && !pf.cardShown && pf.kind === "privacy"
            anchors.fill: parent
            text: pf.hasPill && Pill.title !== "" ? Pill.title : pf.kind
            textFormat: Text.PlainText
            elide: Text.ElideRight
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
            font.family: Theme.fontStack
            font.pixelSize: pf.labelPx
            font.weight: Font.DemiBold
            color: pf.ink
        }
    }
}
