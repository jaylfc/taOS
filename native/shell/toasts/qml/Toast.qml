// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Toasts

// One toast, one row: the app's picture, the title over the text, what can be done at the right (on a second row when
// the text would get under 150 px), and the reply field below when it is open. The pointer over it (or keyboard focus
// in it) stops its clock; a click opens its source; a swipe sideways, Escape or the Hide button takes it away without
// answering. A controller decision gets its answers (a tick and a cross, or words) only while its whole text can be
// read.
FocusScope {
    id: toast
    objectName: "toast"
    required property int index
    required property string key
    required property string app
    required property string icon
    required property string summary
    required property string body
    required property string location
    required property bool critical
    required property var actions
    required property bool hasDefault
    required property bool inlineReply
    required property string replyPlaceholder
    required property int stackCount
    required property string approveKey
    required property string rejectKey
    required property bool decision
    required property string error // why the last answer was not taken
    required property var postedAt
    // Whether this toast's reply field is open, kept on the model (a role, so it updates live) and not only the
    // typed text, so an open-but-empty field survives a new toast of the same app and its card stays on screen.
    required property bool replyOpen
    // A controller item that is waiting for its answer: its buttons dim and its clock stops until notifyd
    // hides it or shows it again.
    required property bool busy

    readonly property bool hovered: hover.hovered || toast.activeFocus || replyOpen
    readonly property string accessibleName: app + ": " + summary
    readonly property string title: summary.length ? summary : app
    property int ticks: 0 // the time label is read again as time passes

    width: ListView.view ? ListView.view.width : 440
    height: card.height
    z: hovered ? 1 : 0 // its tooltip lies over the card below
    activeFocusOnTab: true
    Accessible.role: Accessible.AlertMessage
    Accessible.name: accessibleName
    Accessible.description: (error.length ? body + " " + error : body) + (location.length ? " (" + location + ")" : "")
    Accessible.focusable: true

    onHoveredChanged: Toasts.model.setHovered(key, hovered)
    Keys.onEscapePressed: toast.replyOpen ? toast.closeReply() : Toasts.model.dismiss(key)
    Keys.onReturnPressed: Toasts.model.activate(key)
    Keys.onEnterPressed: Toasts.model.activate(key)

    function openReplyField() {
        Toasts.model.setReplyOpen(toast.key, true) // the model records it; replyOpen follows and the field opens
        Toasts.requestKeyboard(true)
    }
    function closeReply() {
        Toasts.model.setReplyOpen(toast.key, false)
        Toasts.model.setDraft(toast.key, "") // Escape also clears the draft, so the old card cannot stay in front
        Toasts.requestKeyboard(false)
        toast.forceActiveFocus()
    }

    component Title: Text {
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        maximumLineCount: 2
        elide: Text.ElideRight
        lineHeightMode: Text.FixedHeight
        lineHeight: Theme.fontSize + 6
        color: Theme.text
        font.family: Theme.fontStack
        font.pixelSize: Theme.fontSize + 1
        font.weight: Font.DemiBold
    }
    component Body: Text {
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        maximumLineCount: 4
        elide: Text.ElideRight
        lineHeightMode: Text.FixedHeight
        lineHeight: Theme.fontSize + 5
        color: Theme.textSecondary
        font.family: Theme.fontStack
        font.pixelSize: Theme.fontSize
    }

    Timer { interval: 15000; repeat: true; running: true; onTriggered: ++toast.ticks }

    Item {
        id: card
        objectName: "card"
        readonly property real radius: Math.round(30 * Theme.radiusScale)
        readonly property int pad: 10
        readonly property int gap: 12
        readonly property real inner: width - 2 * pad
        readonly property real besidePicture: inner - picture.width - gap
        // A decision keeps the place of its buttons whether they show or not, so its text never gets narrower
        // than what it was measured at (opening the reply takes Reply away).
        readonly property real held: toast.decision ? buttons.fullWidth : buttons.wanted
        readonly property bool twoRows: held > 0 && besidePicture - held - gap < 150
        readonly property real textWidth: twoRows || buttons.wanted === 0 ? besidePicture : besidePicture - buttons.wanted - gap
        readonly property real measureWidth: twoRows ? besidePicture : besidePicture - buttons.fullWidth - gap
        readonly property real rowHeight: Math.max(40, texts.height, twoRows ? 0 : buttons.height)
        readonly property real rowsBottom: twoRows ? buttons.y + buttons.height : pad + rowHeight

        property real swiped: 0 // how far the last swipe went (the handler forgets it as it ends)
        x: drag.active ? swiped : 0
        width: parent.width
        height: reply.active ? reply.y + reply.height + pad : Math.max(60, rowsBottom + pad)
        opacity: 1 - Math.min(0.6, Math.abs(x) / (width * 1.2))

        ToastPanel { id: panel; anchors.fill: parent; radius: card.radius }
        Rectangle { // keyboard focus
            anchors.fill: parent
            anchors.margins: -3
            radius: card.radius + 3
            color: "transparent"
            border.width: 2
            border.color: Theme.focusRing
            visible: toast.activeFocus && !toast.replyOpen // while replying the field shows its own
        }
        HoverHandler { id: hover; margin: 8 } // the Hide button sits a little outside the corner
        MouseArea { // under the buttons, so a press on one of them is never also a click on the card
            anchors.fill: parent
            cursorShape: toast.hasDefault && !toast.busy ? Qt.PointingHandCursor : Qt.ArrowCursor
            onClicked: if (toast.hasDefault && !toast.busy) Toasts.model.activate(toast.key)
            // the swipe lives on this area: a handler on the card would never see a press the area has taken
            DragHandler {
                id: drag
                xAxis.enabled: true
                yAxis.enabled: false
                target: null
                onActiveChanged: {
                    if (!active && Math.abs(card.swiped) > card.width * 0.3)
                        Toasts.model.dismiss(toast.key)
                }
                onActiveTranslationChanged: if (active) card.swiped = activeTranslation.x
            }
        }

        ToastButton {
            objectName: "toastHide"
            z: 2
            x: -6
            y: -6
            size: 24
            glyph: "minus"
            tipOnLeftEdge: true
            accessibleName: qsTr("Hide")
            shown: hover.hovered || toast.activeFocus
            onActivated: Toasts.model.dismiss(toast.key)
            Rectangle { // solid under the faint fill: it lies over the edge of the card
                z: -1
                anchors.fill: parent
                radius: height / 2
                color: panel.fill
                border.width: 1
                border.color: Theme.hairline
            }
        }

        ToastPicture {
            id: picture
            x: card.pad
            y: card.pad + (card.rowHeight - height) / 2
            icon: toast.icon
            app: toast.app
            critical: toast.critical
            stacked: toast.stackCount > 1
            cardColor: panel.fill
        }
        Column {
            id: texts
            x: card.pad + picture.width + card.gap
            y: card.pad + (card.rowHeight - height) / 2
            width: card.textWidth
            Title {
                objectName: "toastTitle"
                width: parent.width
                text: toast.title
                color: toast.critical ? Theme.danger : Theme.text
            }
            Body {
                objectName: "toastBody"
                width: parent.width
                visible: text.length > 0
                text: toast.body
            }
            Body { // outside the measure above: a reason must not take the answers away
                objectName: "toastError"
                width: parent.width
                visible: text.length > 0
                text: toast.error
                color: Theme.danger
            }
        }
        // The same texts at the width they have beside a decision's buttons: does everything fit?
        Title { id: titleMeasure; visible: false; width: Math.max(1, card.measureWidth); text: toast.title }
        Body { id: bodyMeasure; visible: false; width: Math.max(1, card.measureWidth); text: toast.body }

        ToastActions {
            id: buttons
            z: 1
            x: card.width - card.pad - width
            y: card.twoRows ? card.pad + card.rowHeight + card.pad : card.pad + (card.rowHeight - height) / 2
            width: Math.ceil(Math.min(wanted, card.inner))
            actions: toast.actions
            approveKey: toast.approveKey
            rejectKey: toast.rejectKey
            decision: toast.decision
            readable: card.measureWidth > 0 && !titleMeasure.truncated && !bodyMeasure.truncated
            canReply: toast.inlineReply
            replying: toast.replyOpen
            moreCount: toast.stackCount - 1
            app: toast.app
            busy: toast.busy
            time: (toast.ticks, Toasts.model.age(toast.postedAt))
            onAction: (actionKey) => {
                if (toast.decision && toast.inlineReply) {
                    const draft = Toasts.model.draft(toast.key).trim()
                    if (draft.length > 0) {
                        Toasts.model.reply(toast.key, JSON.stringify({value: actionKey, note: draft}))
                        Toasts.requestKeyboard(false)
                        return
                    }
                }
                Toasts.model.invoke(toast.key, actionKey)
            }
            onReply: toast.openReplyField()
            onOpen: toast.hasDefault ? Toasts.model.activate(toast.key) : Toasts.openHistory()
            onMore: Toasts.openHistory()
        }

        Loader {
            id: reply
            x: card.pad
            y: card.rowsBottom + card.pad
            width: card.inner
            active: toast.replyOpen
            visible: active
            // No key on the Loader: the delegate is the toast itself, and the field is rebuilt with the
            // delegate whenever the model says the reply is open (the open state lives on the model).
            sourceComponent: ReplyField {
                objectName: "replyField"
                width: reply.width
                toastKey: toast.key
                placeholder: toast.replyPlaceholder
                noteOnly: toast.decision
                tickButton: buttons.approveButton
                onSent: (text) => {
                    if (toast.decision) {
                        // A question never sends the note on its own; the tick or the cross carries it. The text
                        // stays in the field (the model keeps the draft) until one of the two is pressed.
                        Toasts.model.setDraft(toast.key, text)
                        return
                    }
                    Toasts.model.reply(toast.key, text); Toasts.requestKeyboard(false)
                }
                onCancelled: toast.closeReply()
            }
        }
    }
}
