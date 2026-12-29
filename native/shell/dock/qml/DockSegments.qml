// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// A few choices side by side in a track, as the Customise screen's Look column draws them. Radio buttons to a screen
// reader; Tab reaches each, Left and Right move and choose, Enter or Space chooses. A segment with `on` set is a
// switch of its own (several may be on).
Rectangle {
    id: seg
    property string label
    property var options: []         // [{value, text, on?}]
    property string current
    property bool switches: false
    signal picked(string value)
    height: 36
    radius: 14
    color: Theme.hover
    Accessible.role: Accessible.Grouping
    Accessible.name: label

    Row {
        id: row
        x: 3; y: 3
        spacing: seg.switches ? 3 : 0
        Repeater {
            model: seg.options.length
            delegate: Rectangle {
                id: s
                required property int index
                readonly property var o: seg.options[index] || ({ value: "", text: "" })
                readonly property bool chosen: seg.switches ? o.on === true : seg.current === o.value
                objectName: seg.objectName + ":" + o.value
                width: (seg.width - 6 - row.spacing * (seg.options.length - 1)) / seg.options.length
                height: seg.height - 6
                radius: 11
                color: chosen ? Theme.pressed : (m.containsMouse ? Theme.hover : "transparent")
                border.width: activeFocus ? 2 : 0
                border.color: Theme.focusRing
                activeFocusOnTab: true
                Accessible.role: seg.switches ? Accessible.CheckBox : Accessible.RadioButton
                Accessible.name: seg.label + ": " + o.text
                Accessible.checkable: true
                Accessible.checked: chosen
                Accessible.focusable: true
                Accessible.onPressAction: seg.picked(o.value)
                Accessible.onToggleAction: seg.picked(o.value)
                Keys.onReturnPressed: seg.picked(o.value)
                Keys.onSpacePressed: seg.picked(o.value)
                Keys.onLeftPressed: step(-1)
                Keys.onRightPressed: step(1)
                function step(d) {
                    var next = row.children[(index + d + seg.options.length) % seg.options.length]
                    next.forceActiveFocus()
                    if (!seg.switches) seg.picked(next.o.value)
                }
                Text {
                    anchors.centerIn: parent
                    width: Math.min(implicitWidth, parent.width - 6)
                    elide: Text.ElideRight
                    text: s.o.text
                    color: s.chosen ? Theme.text : Theme.textSecondary
                    font.family: Theme.fontStack
                    font.pixelSize: 14
                    font.weight: s.chosen ? Font.DemiBold : Font.Medium
                }
                MouseArea { id: m; anchors.fill: parent; hoverEnabled: true; onClicked: seg.picked(s.o.value) }
            }
        }
    }
}
