// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Toasts

// A button on a toast: a 36 px pill with words, or a round one with a line icon (`glyph`) and a tooltip. `style`
// primary fills with the accent, danger draws the words in the danger colour, plain sits on a faint fill.
Rectangle {
    id: b
    property string text: ""
    property string glyph: ""
    property string style: ""
    property string accessibleName: text
    property int size: 36
    property real maxWidth: 220
    property bool tipOnLeftEdge: false // the tooltip lines up with the left edge (a button at the left of the card)
    property bool shown: true          // false: not drawn and no pointer, but still there for keyboard and screen reader
    property bool dim: false           // nothing to do yet: drawn faint, and it still takes its press
    signal activated()

    readonly property bool primary: style === "primary"
    readonly property bool danger: style === "danger"
    readonly property color ink: primary ? Theme.accentText : danger ? Theme.danger : Theme.text
    readonly property bool hot: tap.containsMouse || activeFocus
    implicitWidth: glyph.length ? size : Math.min(maxWidth, Math.ceil(label.implicitWidth) + 28)
    implicitHeight: size
    radius: height / 2
    // (the accent is tinted, not swapped: accentDim is pale in a light theme and would swallow the mark)
    color: primary ? Qt.tint(Theme.accent, tap.pressed ? Theme.pressed : hot ? Theme.hover : "transparent")
                   : tap.pressed || hot ? Theme.pressed : Theme.hover
    opacity: !shown ? 0 : enabled && !dim ? 1 : 0.5 // disabled while its answer is on the way (the model refuses a second one too)
    activeFocusOnTab: true
    Accessible.role: Accessible.Button
    Accessible.name: accessibleName
    Accessible.focusable: true
    Accessible.onPressAction: if (b.enabled) b.activated()
    // A held key repeats: only a press of its own counts (Enter in a note field moves the focus to the tick).
    Keys.onReturnPressed: (event) => { if (b.enabled && !event.isAutoRepeat) b.activated() }
    Keys.onEnterPressed: (event) => { if (b.enabled && !event.isAutoRepeat) b.activated() }
    Keys.onSpacePressed: (event) => { if (b.enabled && !event.isAutoRepeat) b.activated() }
    Behavior on color { enabled: !Theme.reduceMotion; ColorAnimation { duration: 150 } }

    Rectangle { // keyboard focus
        anchors.fill: parent
        anchors.margins: -3
        radius: height / 2
        color: "transparent"
        border.width: 2
        border.color: Theme.focusRing
        visible: b.activeFocus
    }
    Text {
        id: label
        visible: b.glyph.length === 0
        anchors.centerIn: parent
        width: Math.min(Math.ceil(implicitWidth), b.width - 20)
        elide: Text.ElideRight
        text: b.text
        textFormat: Text.PlainText
        color: b.ink
        font.family: Theme.fontStack
        font.pixelSize: Theme.fontSize
        font.weight: Font.DemiBold
        Accessible.ignored: true
    }
    ToastGlyph {
        visible: b.glyph.length > 0
        anchors.centerIn: parent
        name: b.glyph
        size: b.size >= 40 ? 22 : b.size < 30 ? 16 : 20
        color: b.ink
    }
    MouseArea {
        id: tap
        anchors.fill: parent
        enabled: b.shown
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: b.activated()
    }
    Timer { id: tipDelay; interval: 500; running: b.glyph.length > 0 && b.shown && b.hot }
    Rectangle { // the tooltip: an icon alone does not say what it does
        objectName: "toastTooltip"
        readonly property string text: b.accessibleName
        visible: b.glyph.length > 0 && b.shown && b.hot && !tipDelay.running
        x: b.tipOnLeftEdge ? 0 : b.width - width
        y: b.height + 4
        width: tipText.width + 16
        height: tipText.implicitHeight + 8
        radius: Math.round(8 * Theme.radiusScale)
        color: Theme.raised
        border.width: 1
        border.color: Theme.hairline
        Text {
            id: tipText
            anchors.centerIn: parent
            width: Math.min(Math.ceil(implicitWidth), 260)
            elide: Text.ElideRight
            text: b.accessibleName
            textFormat: Text.PlainText
            color: Theme.text
            font.family: Theme.fontStack
            font.pixelSize: Theme.fontSize - 1
            Accessible.ignored: true
        }
    }
}
