// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Toasts

// The toasts of one screen, stacked in the corner the person chose. The surface is sized to this item's implicit
// size (taos-toasts resizes the layer surface to it), so nothing around the stack is covered or takes clicks.
// When more toasts wait than fit, a line under the stack says so and opens the Notifications app.
Item {
    id: stack
    readonly property string position: Toasts.settings.position
    readonly property bool atBottom: position.indexOf("bottom") === 0
    readonly property bool onRight: position.indexOf("right") > 0
    readonly property int pad: 16            // room for the shadow around the cards
    // The screen the surface is on: cards are 440 wide, and on a narrow one (a phone is about 360) the screen less
    // 12 on each side, which the stack's own padding then makes up alone (the surface takes no side margin there).
    property int screenWidth: Screen.width > 0 ? Screen.width : 1920
    readonly property bool narrow: screenWidth < 440 + 2 * (pad + 8)
    readonly property int sidePad: narrow ? 12 : pad
    readonly property int edgeMargin: narrow ? 0 : 8 // the layer surface's left and right margins (taos-toasts reads it)
    readonly property int cardWidth: narrow ? Math.max(240, Math.min(440, screenWidth - 2 * sidePad)) : 440
    readonly property int motion: Theme.reduceMotion ? 0 : 180

    implicitWidth: cardWidth + 2 * sidePad
    implicitHeight: list.count === 0 ? 0 : list.contentHeight + (overflow.visible ? overflow.height + 10 : 0) + 2 * pad
    Accessible.role: Accessible.Pane
    Accessible.name: qsTr("Notifications")

    ListView {
        id: list
        x: stack.sidePad
        y: stack.atBottom ? stack.height - stack.pad - height : stack.pad
        width: stack.cardWidth
        height: contentHeight
        interactive: false
        spacing: 10
        model: Toasts.model
        verticalLayoutDirection: stack.atBottom ? ListView.BottomToTop : ListView.TopToBottom
        delegate: Toast {}

        add: Transition {
            enabled: stack.motion > 0
            ParallelAnimation {
                NumberAnimation { property: "opacity"; from: 0; to: 1; duration: stack.motion; easing.type: Easing.OutCubic }
                NumberAnimation { property: "x"; from: stack.onRight ? 40 : -40; to: 0; duration: stack.motion; easing.type: Easing.OutCubic }
            }
        }
        remove: Transition {
            enabled: stack.motion > 0
            ParallelAnimation {
                NumberAnimation { property: "opacity"; to: 0; duration: stack.motion * 0.8; easing.type: Easing.InCubic }
                NumberAnimation { property: "x"; to: stack.onRight ? 60 : -60; duration: stack.motion * 0.8; easing.type: Easing.InCubic }
            }
        }
        displaced: Transition {
            enabled: stack.motion > 0
            NumberAnimation { properties: "y"; duration: stack.motion; easing.type: Easing.OutCubic }
        }
    }

    // The keyboard way (`taos-toasts focus`, its key, or an agent): the surface asks for the keyboard and the newest
    // card takes it. Tab walks the cards, Enter activates, Escape leaves (and gives the keyboard back); when the
    // focus leaves the surface for good, the manager gives the keyboard back too.
    Connections {
        target: Toasts
        function onFocusRequested() {
            // The newest card is the first row; give it the focus (Tab, Enter and Escape work from there).
            if (list.count > 0) {
                list.currentIndex = 0
                if (list.currentItem)
                    list.currentItem.forceActiveFocus()
            }
        }
    }

    Rectangle {
        id: overflow
        objectName: "overflow"
        visible: list.count > 0 && Toasts.model.hiddenCount > 0
        anchors.horizontalCenter: list.horizontalCenter
        y: stack.atBottom ? list.y - height - 10 : list.y + list.height + 10
        height: 30
        width: overflowText.implicitWidth + 28
        radius: height / 2
        color: tap.pressed ? Theme.pressed : tap.containsMouse || activeFocus ? Theme.hover : Theme.surface
        border.width: activeFocus ? 2 : 1
        border.color: activeFocus ? Theme.focusRing : Theme.glassStroke
        activeFocusOnTab: true
        Accessible.role: Accessible.Button
        Accessible.name: overflowText.text
        Accessible.onPressAction: Toasts.openHistory()
        Keys.onReturnPressed: Toasts.openHistory()
        Keys.onSpacePressed: Toasts.openHistory()
        Text {
            id: overflowText
            anchors.centerIn: parent
            text: Toasts.model.hiddenCount === 1 ? qsTr("1 more notification") : qsTr("%1 more notifications").arg(Toasts.model.hiddenCount)
            textFormat: Text.PlainText
            color: Theme.textSecondary
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize - 1
            font.weight: Font.Medium
            Accessible.ignored: true
        }
        MouseArea { id: tap; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Toasts.openHistory() }
    }
}
