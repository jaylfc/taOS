// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Toasts

// What stands at the right of a toast: "N more", the word buttons, Reply, the cross and the tick of a controller
// decision, or the time when there is nothing to press. A decision whose text cannot be read whole has only Open.
Flow {
    id: a
    property var actions: []
    property string approveKey: ""
    property string rejectKey: ""
    property bool decision: false  // the buttons answer the controller
    property bool readable: false  // the whole text of a decision is on the card
    property bool canReply: false
    property bool replying: false
    property int moreCount: 0
    property string app: ""
    property bool busy: false
    property string time: ""
    signal action(string key)
    signal reply()
    signal open()
    signal more()

    readonly property Item tick: approveButton // where Enter in a question's note field moves the focus
    readonly property bool pair: approveKey.length > 0
    readonly property bool openOnly: decision && !readable
    readonly property bool showTime: !pair && actions.length === 0 && !canReply && moreCount === 0 && !replying
    // The width of one row of what shows now (a Flow wraps only when it is given less than this).
    readonly property real wanted: {
        let w = 0
        for (let i = 0; i < children.length; ++i)
            if (children[i].visible && children[i].implicitWidth > 0)
                w += children[i].implicitWidth + spacing
        return Math.max(0, w - spacing)
    }
    // The width of a decision's row with everything on it, shown or not: the text is measured against this, so that
    // swapping the answers for Open cannot change what the measure says.
    readonly property real fullWidth: {
        let w = (canReply ? replyPill.implicitWidth + spacing : 0) + (moreCount > 0 ? morePill.implicitWidth + spacing : 0)
        if (pair)
            w += 2 * (36 + spacing)
        else
            for (let i = 0; i < children.length; ++i)
                if (children[i].objectName === "toastButton")
                    w += children[i].implicitWidth + spacing
        return Math.max(0, w - spacing)
    }
    function label(key) {
        for (const x of actions)
            if (x.key === key)
                return x.label
        return key
    }

    spacing: 6

    ToastButton {
        id: morePill
        objectName: "stackBadge"
        visible: a.moreCount > 0
        text: qsTr("%1 more").arg(a.moreCount)
        accessibleName: qsTr("%1 more from %2").arg(a.moreCount).arg(a.app)
        onActivated: a.more()
    }
    Repeater {
        model: a.pair ? [] : a.actions
        delegate: ToastButton {
            objectName: "toastButton"
            required property var modelData
            visible: !a.openOnly
            text: modelData.label
            style: modelData.style || ""
            enabled: !a.busy
            onActivated: a.action(modelData.key)
        }
    }
    ToastButton {
        id: replyPill
        objectName: "replyOpen"
        visible: a.canReply && !a.replying && !a.openOnly
        // the one thing to do on a message, so it carries the accent
        style: !a.pair && a.actions.length === 0 ? "primary" : ""
        enabled: !a.busy
        text: a.decision ? qsTr("Note") : qsTr("Reply")
        onActivated: a.reply()
    }
    ToastButton {
        objectName: "toastReject"
        visible: a.pair && !a.openOnly
        glyph: "x"
        accessibleName: a.label(a.rejectKey)
        enabled: !a.busy
        onActivated: a.action(a.rejectKey)
    }
    ToastButton {
        id: approveButton
        objectName: "toastApprove"
        visible: a.pair && !a.openOnly
        glyph: "check"
        style: "primary"
        accessibleName: a.label(a.approveKey)
        enabled: !a.busy
        onActivated: a.action(a.approveKey)
    }
    ToastButton {
        objectName: "toastOpen"
        visible: a.openOnly
        text: qsTr("Open")
        enabled: !a.busy
        onActivated: a.open()
    }
    Item {
        visible: a.showTime
        implicitWidth: timeText.implicitWidth + 8
        implicitHeight: 18
        width: implicitWidth
        height: implicitHeight
        Text {
            id: timeText
            objectName: "toastTime"
            text: a.time
            textFormat: Text.PlainText
            color: Theme.textTertiary
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize - 1
            font.weight: Font.Medium
        }
    }
}
