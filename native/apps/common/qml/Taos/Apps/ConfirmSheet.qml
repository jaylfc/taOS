// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// Asks before something is done: a dialog in the middle of a wide window, a sheet from the bottom of a narrow one.
// `accepted` does not close it: the owner does the work, sets `busy` while it runs, and then calls close() or sets
// `errorText`. Cancel, Escape and a press outside close it and send `rejected`; none of them works while `busy`.
C.Popup {
    id: root
    objectName: "confirmSheet"

    property string title: ""
    property string detail: ""
    property string confirmText: qsTr("OK")
    property bool destructive: false // cannot be undone: the focus starts on Cancel
    property bool busy: false
    property string errorText: ""
    property alias extras: more.data // a second choice, under the words
    signal accepted()
    signal rejected()

    readonly property bool compactLayout: parent ? Look.isCompact(parent.width) : false
    property Item opener: null       // what had the focus before; it gets it back
    property bool openerRing: false

    function reject() {
        if (busy || !opened)
            return
        close()
        rejected()
    }
    function focusStart() {
        if (!opened || busy)
            return
        const button = destructive ? cancel : confirm
        button.forceActiveFocus(Qt.TabFocusReason)
        button.focusReason = Qt.TabFocusReason // it may have had the focus back already, and then without its ring
    }

    parent: C.Overlay.overlay
    modal: true
    dim: true
    focus: true
    padding: 0
    // Escape and a press outside are answered below: left to the popup they would close it without a word to the owner
    closePolicy: C.Popup.NoAutoClose
    // The popup covers the window and the box stands in it: Overlay's own `pressed` does not say where the press was
    width: parent ? parent.width : 0
    height: parent ? parent.height : 0

    C.Overlay.modal: Rectangle { color: Look.scrim }
    background: null
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.base; easing.type: Look.ease } }

    onAboutToShow: {
        opener = parent && parent.Window.window ? parent.Window.window.activeFocusItem : null
        openerRing = opener !== null && opener.visualFocus === true
    }
    onOpened: focusStart()
    onClosed: {
        if (opener && opener.visible && opener.enabled)
            opener.forceActiveFocus(openerRing ? Qt.TabFocusReason : Qt.PopupFocusReason)
        opener = null
    }
    onBusyChanged: {
        if (!opened)
            return
        if (busy)
            contentItem.Accessible.announce(working.text)
        else
            Qt.callLater(focusStart) // the buttons lost the focus while they were off, and are on again only after this
    }
    onErrorTextChanged: if (visible && errorText !== "") contentItem.Accessible.announce(errorText, Accessible.Assertive)

    contentItem: FocusScope {
        Accessible.role: Accessible.Dialog
        Accessible.name: root.title
        Accessible.description: root.detail
        Keys.onEscapePressed: root.reject()

        MouseArea { anchors.fill: parent; onClicked: root.reject() }
        Rectangle {
            objectName: "confirmBox"
            width: root.compactLayout ? parent.width : Math.min(420, parent.width - 2 * Look.space5)
            height: Math.min(column.implicitHeight + 2 * Look.space5, parent.height - 2 * Look.space5)
            x: Math.round((parent.width - width) / 2)
            y: root.compactLayout ? parent.height - height : Math.round((parent.height - height) / 2)
            topLeftRadius: Look.radiusCard
            topRightRadius: Look.radiusCard
            bottomLeftRadius: root.compactLayout ? 0 : Look.radiusCard
            bottomRightRadius: bottomLeftRadius
            color: Look.surface
            border.width: 1
            border.color: Look.hairline

            MouseArea { anchors.fill: parent } // a press on the box, beside the buttons, is no answer
            ColumnLayout {
                id: column
                anchors.fill: parent
                anchors.margins: Look.space5
                spacing: Look.space4

                Flickable { // a long text scrolls, and the buttons stay
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    implicitHeight: words.implicitHeight
                    contentHeight: words.implicitHeight
                    boundsBehavior: Flickable.StopAtBounds
                    clip: true
                    C.ScrollBar.vertical: TaosScrollBar {}
                    ColumnLayout {
                        id: words
                        width: parent.width
                        spacing: Look.space2
                        TaosText {
                            objectName: "confirmTitle"
                            Layout.fillWidth: true
                            text: root.title
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            font.pixelSize: Look.heading
                            font.weight: Font.DemiBold
                            Accessible.ignored: false
                            Accessible.role: Accessible.Heading
                            Accessible.name: text
                        }
                        TaosText {
                            objectName: "confirmDetail"
                            Layout.fillWidth: true
                            visible: text !== ""
                            text: root.detail
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            color: Look.textSecondary
                            Accessible.ignored: false
                            Accessible.role: Accessible.StaticText
                            Accessible.name: text
                        }
                        ColumnLayout {
                            id: more
                            Layout.fillWidth: true
                            Layout.topMargin: Look.space2
                            enabled: !root.busy
                            visible: children.length > 0
                        }
                    }
                }
                TaosText {
                    id: working
                    objectName: "confirmWorking"
                    Layout.fillWidth: true
                    visible: root.busy
                    text: qsTr("Working...")
                    color: Look.textSecondary
                }
                RowLayout {
                    Layout.fillWidth: true
                    visible: root.errorText !== "" && !root.busy
                    spacing: Look.space2
                    Glyph { name: "alert"; size: 16; color: Look.danger; Layout.alignment: Qt.AlignTop }
                    TaosText {
                        objectName: "confirmError"
                        Layout.fillWidth: true
                        text: root.errorText
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                        color: Look.danger
                        Accessible.ignored: false
                        Accessible.role: Accessible.AlertMessage
                        Accessible.name: text
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Look.space2
                    Item { Layout.fillWidth: true; visible: !root.compactLayout }
                    TaosButton {
                        id: cancel
                        objectName: "confirmCancel"
                        Layout.fillWidth: root.compactLayout
                        Layout.preferredWidth: root.compactLayout ? 1 : implicitWidth // two equal halves on a sheet
                        Layout.preferredHeight: root.compactLayout ? 48 : implicitHeight
                        enabled: !root.busy
                        text: qsTr("Cancel")
                        onClicked: root.reject()
                        Keys.onReturnPressed: (event) => { if (!event.isAutoRepeat) clicked() }
                        Keys.onEnterPressed: (event) => { if (!event.isAutoRepeat) clicked() }
                    }
                    TaosButton {
                        id: confirm
                        objectName: "confirmAccept"
                        Layout.fillWidth: root.compactLayout
                        Layout.preferredWidth: root.compactLayout ? 1 : implicitWidth
                        Layout.preferredHeight: root.compactLayout ? 48 : implicitHeight
                        enabled: !root.busy
                        variant: root.destructive ? "danger" : "primary"
                        text: root.confirmText
                        onClicked: root.accepted()
                        Keys.onReturnPressed: (event) => { if (!event.isAutoRepeat) clicked() }
                        Keys.onEnterPressed: (event) => { if (!event.isAutoRepeat) clicked() }
                    }
                }
            }
        }
    }
}
