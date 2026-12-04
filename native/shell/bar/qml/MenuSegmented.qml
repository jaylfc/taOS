// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// One choice out of a few, as equal segments in a track (noise control, music or calls). The chosen one
// is filled with the accent colour. Announced as radio buttons; Left and Right move, Enter or Space picks.
// `options`: [{ value, label }]. Each segment is named `namePrefix + value` (tests find them by that).
Rectangle {
    id: seg
    property var options: []
    property string current: ""
    property string pending: ""          // asked for, not confirmed yet: drawn chosen, announced as changing
    property string label: ""
    property string namePrefix: "seg_"
    readonly property string fontFamily: Theme.fontStack
    signal picked(string value)

    implicitHeight: 40
    radius: 10
    color: Theme.hover
    border.width: 1
    border.color: Theme.stroke
    Accessible.role: Accessible.Grouping
    Accessible.name: label

    Row {
        id: rowItem
        x: 2; y: 2
        width: seg.width - 4
        height: seg.height - 4
        Repeater {
            model: seg.options
            delegate: Item {
                id: opt
                required property var modelData
                required property int index
                readonly property bool checked: (seg.pending.length > 0 ? seg.pending : seg.current) === modelData.value
                objectName: seg.namePrefix + modelData.value
                width: rowItem.width / Math.max(1, seg.options.length)
                height: rowItem.height
                activeFocusOnTab: true
                Accessible.role: Accessible.RadioButton
                Accessible.name: seg.pending === modelData.value ? qsTr("%1, changing").arg(modelData.label) : modelData.label
                Accessible.checkable: true
                Accessible.checked: checked
                Accessible.focusable: true
                Accessible.onPressAction: seg.picked(modelData.value)
                function step(d) {
                    const n = seg.options.length
                    const kids = rowItem.children
                    for (let k = 0; k < kids.length; ++k)
                        if (kids[k].objectName === seg.namePrefix + seg.options[(index + d + n) % n].value) { kids[k].forceActiveFocus(); return }
                }
                Keys.onLeftPressed: step(-1)
                Keys.onRightPressed: step(1)
                Keys.onReturnPressed: seg.picked(modelData.value)
                Keys.onSpacePressed: seg.picked(modelData.value)
                HoverHandler { id: hover }
                Rectangle {
                    anchors.fill: parent
                    radius: 8
                    color: opt.checked ? Theme.accent : tap.pressed ? Theme.pressed : hover.hovered ? Theme.hover : "transparent"
                    Behavior on color { enabled: !Theme.reduceMotion; ColorAnimation { duration: 150 } }
                }
                Rectangle {
                    anchors.fill: parent
                    anchors.margins: -1
                    radius: 9
                    color: "transparent"
                    border.width: 1.5
                    border.color: Theme.focusRing
                    visible: opt.activeFocus
                }
                Text {
                    anchors.fill: parent
                    anchors.leftMargin: 3; anchors.rightMargin: 3
                    text: modelData.label
                    // a long name ("Noise cancellation") wraps, then shrinks a little, never cut
                    fontSizeMode: Text.HorizontalFit
                    minimumPixelSize: 9
                    textFormat: Text.PlainText
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    color: opt.checked ? Theme.accentText : Theme.text
                    font.family: seg.fontFamily; font.pixelSize: 11
                    font.weight: opt.checked ? Font.DemiBold : Font.Medium
                    Accessible.ignored: true
                }
                MouseArea { id: tap; anchors.fill: parent; onClicked: seg.picked(modelData.value) }
            }
        }
    }
}
