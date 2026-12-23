// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Toasts

// One toast: the app's icon, its name and where it runs, the title, the text, up to three buttons and, when the
// sender takes one, an inline reply. The pointer over it (or keyboard focus in it) stops its clock; a click opens
// its source; a swipe sideways or Escape dismisses it. A critical toast is marked and stays until handled.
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
    // Whether this toast's reply field is open, kept on the model (a role, so it updates live) and not only the
    // typed text, so an open-but-empty field survives a new toast of the same app and its card stays on screen.
    required property bool replyOpen
    // A controller item that is waiting for its answer: its buttons dim and its clock stops until notifyd
    // hides it or shows it again.
    required property bool busy

    readonly property bool hovered: hover.hovered || toast.activeFocus || replyOpen
    readonly property string accessibleName: app + ": " + summary
    readonly property int pad: 14
    readonly property int peek: stackCount > 1 ? 8 : 0

    width: ListView.view ? ListView.view.width : 360
    height: card.height + peek
    activeFocusOnTab: true
    Accessible.role: Accessible.AlertMessage
    Accessible.name: accessibleName
    Accessible.description: body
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

    // More toasts of this app wait under this one: their edges show below it.
    // Only the strip below the card is drawn: the card is translucent, so a full card under it would show through.
    Item {
        visible: toast.stackCount > 1
        x: 10
        y: card.height
        width: card.width - 20
        height: toast.peek
        clip: true
        ToastPanel {
            shadow: false
            width: parent.width
            height: 40
            y: parent.height - height
            opacity: 0.75
        }
    }

    Item {
        id: card
        x: drag.active ? drag.translation.x : 0
        width: parent.width
        height: content.implicitHeight + 2 * toast.pad
        opacity: 1 - Math.min(0.6, Math.abs(x) / (width * 1.2))

        ToastPanel { anchors.fill: parent }
        Rectangle { // the mark of a critical toast
            visible: toast.critical
            x: 0
            y: Math.round(14 * Theme.radiusScale) // starts below the rounded corner, so it never pokes out of it
            width: 3
            height: parent.height - y * 2
            radius: 1.5
            color: Theme.danger
        }
        Rectangle { // keyboard focus
            anchors.fill: parent
            anchors.margins: -3
            radius: Math.round(14 * Theme.radiusScale) + 3
            color: "transparent"
            border.width: 2
            border.color: Theme.focusRing
            visible: toast.activeFocus
        }
        HoverHandler { id: hover }
        TapHandler {
            enabled: toast.hasDefault && !toast.busy
            cursorShape: Qt.PointingHandCursor
            onTapped: Toasts.model.activate(toast.key)
        }
        DragHandler {
            id: drag
            xAxis.enabled: true
            yAxis.enabled: false
            target: null
            onActiveChanged: {
                if (!active && Math.abs(translation.x) > card.width * 0.3)
                    Toasts.model.dismiss(toast.key)
            }
        }

        Row {
            id: content
            x: toast.pad
            y: toast.pad
            width: card.width - 2 * toast.pad
            spacing: 12

            Item { // the app icon; its initial when it has none
                id: iconBox
                width: 36
                height: 36
                Image {
                    id: img
                    anchors.fill: parent
                    source: toast.icon.length ? "image://toasticon/" + encodeURIComponent(toast.icon) + (Toasts.iconRevision ? "?r=" + Toasts.iconRevision : "") : ""
                    sourceSize: Qt.size(72, 72)
                    fillMode: Image.PreserveAspectFit
                    smooth: true
                    asynchronous: true
                    visible: status === Image.Ready && implicitWidth > 1
                }
                Rectangle {
                    anchors.fill: parent
                    visible: !img.visible
                    radius: Math.round(9 * Theme.radiusScale)
                    color: Theme.accent
                    Text {
                        anchors.centerIn: parent
                        text: (toast.app.length ? toast.app : "?").charAt(0).toUpperCase()
                        textFormat: Text.PlainText
                        color: Theme.accentText
                        font.family: Theme.fontDisplayStack
                        font.pixelSize: Theme.fontSize + 4
                        font.weight: Font.DemiBold
                    }
                }
            }

            Column {
                width: content.width - iconBox.width - content.spacing
                spacing: 3

                Item { // the app, where it runs, and the close button
                    width: parent.width
                    height: 20
                    Row {
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - closeBtn.width - 6
                        spacing: 6
                        Text {
                            id: appName
                            width: Math.min(implicitWidth, parent.width * 0.6)
                            text: toast.app
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            color: Theme.textSecondary
                            font.family: Theme.fontStack
                            font.pixelSize: Theme.fontSize - 2
                            font.weight: Font.DemiBold
                        }
                        Text {
                            visible: toast.location.length > 0
                            text: "\u00b7"
                            color: Theme.textTertiary
                            font.family: Theme.fontStack
                            font.pixelSize: Theme.fontSize - 2
                            Accessible.ignored: true
                        }
                        Text {
                            visible: toast.location.length > 0
                            width: Math.min(implicitWidth, parent.width - appName.width - (badge.visible ? badge.width + 6 : 0) - 24)
                            text: toast.location
                            textFormat: Text.PlainText
                            elide: Text.ElideRight
                            color: Theme.textTertiary
                            font.family: Theme.fontStack
                            font.pixelSize: Theme.fontSize - 2
                        }
                        Rectangle {
                            id: badge
                            objectName: "stackBadge"
                            visible: toast.stackCount > 1
                            height: 16
                            width: badgeText.implicitWidth + 10
                            radius: 8
                            color: Theme.raised
                            Accessible.role: Accessible.StaticText
                            Accessible.name: qsTr("%1 more from %2").arg(toast.stackCount - 1).arg(toast.app)
                            Text {
                                id: badgeText
                                anchors.centerIn: parent
                                text: "+" + (toast.stackCount - 1)
                                textFormat: Text.PlainText
                                color: Theme.textSecondary
                                font.family: Theme.fontStack
                                font.pixelSize: Theme.fontSize - 3
                                font.weight: Font.DemiBold
                                Accessible.ignored: true
                            }
                        }
                    }
                    Rectangle {
                        id: closeBtn
                        objectName: "toastClose"
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        width: 22
                        height: 22
                        radius: 11
                        visible: toast.hovered || toast.critical
                        color: closeTap.pressed ? Theme.pressed : closeTap.containsMouse ? Theme.hover : Theme.raised
                        border.width: 1
                        border.color: Theme.hairline
                        Accessible.role: Accessible.Button
                        Accessible.name: qsTr("Dismiss")
                        Accessible.onPressAction: Toasts.model.dismiss(toast.key)
                        Rectangle { anchors.centerIn: parent; width: 10; height: 1.6; radius: 0.8; rotation: 45; color: Theme.textSecondary }
                        Rectangle { anchors.centerIn: parent; width: 10; height: 1.6; radius: 0.8; rotation: -45; color: Theme.textSecondary }
                        MouseArea { id: closeTap; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Toasts.model.dismiss(toast.key) }
                    }
                }
                Text {
                    width: parent.width
                    visible: text.length > 0
                    text: toast.summary
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    color: Theme.text
                    font.family: Theme.fontStack
                    font.pixelSize: Theme.fontSize + 1
                    font.weight: Font.DemiBold
                }
                Text {
                    width: parent.width
                    visible: text.length > 0
                    text: toast.body
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    maximumLineCount: 4
                    elide: Text.ElideRight
                    color: Theme.textSecondary
                    font.family: Theme.fontStack
                    font.pixelSize: Theme.fontSize
                    lineHeight: 1.15
                }
                Item { width: 1; height: 6; visible: buttons.visible || reply.active }
                Flow {
                    id: buttons
                    width: parent.width
                    spacing: 8
                    visible: !toast.replyOpen && (toast.actions.length > 0 || toast.inlineReply)
                    Repeater {
                        model: toast.actions
                        delegate: ToastButton {
                            objectName: "toastButton"
                            required property var modelData
                            text: modelData.label
                            style: modelData.style || ""
                            enabled: !toast.busy
                            onActivated: Toasts.model.invoke(toast.key, modelData.key)
                        }
                    }
                    ToastButton {
                        objectName: "replyOpen"
                        visible: toast.inlineReply
                        enabled: !toast.busy
                        text: qsTr("Reply")
                        onActivated: toast.openReplyField()
                    }
                }
                Loader {
                    id: reply
                    width: parent.width
                    active: toast.replyOpen
                    visible: active
                    // No key on the Loader: the delegate is the toast itself, and the field is rebuilt with the
                    // delegate whenever the model says the reply is open (the open state lives on the model).
                    sourceComponent: ReplyField {
                        objectName: "replyField"
                        width: reply.width
                        toastKey: toast.key
                        placeholder: toast.replyPlaceholder
                        onSent: (text) => { Toasts.model.reply(toast.key, text); Toasts.requestKeyboard(false) }
                        onCancelled: toast.closeReply()
                    }
                }
            }
        }
    }
}
