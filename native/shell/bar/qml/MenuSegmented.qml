// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// One choice out of a few, as segments in a track (noise control, music or calls). The chosen one is raised
// in the track. Announced as radio buttons; Left and Right move, Enter or Space picks.
// `options`: [{ value, label, short, name }]: `label` is shown, `short` replaces it when the labels do not all
// fit, `name` (the full name, when it differs from what is shown) is spoken and shown on hover.
// Segments are sized to their text: each gets at least an equal share, a longer label gets the room it
// needs, with padding kept on both ends. A label is never cut short with an ellipsis.
// Each segment is named `namePrefix + value` (tests find them by that); its text is `segmentLabel`.
Rectangle {
    id: seg
    property var options: []
    property string current: ""
    property string pending: ""          // asked for, not confirmed yet: drawn chosen, announced as changing
    property string label: ""
    property string namePrefix: "seg_"
    readonly property string fontFamily: Theme.fontStack
    signal picked(string value)

    readonly property int pad: 10
    FontMetrics { id: fm; font.family: seg.fontFamily; font.pixelSize: Theme.fontSize; font.weight: Font.DemiBold }
    function shown(o, useShort) { return useShort && o.short ? o.short : o.label }
    function needs(useShort) { return seg.options.map(function (o) { return Math.ceil(fm.advanceWidth(seg.shown(o, useShort))) + 2 * seg.pad }) }
    function sum(a) { return a.reduce(function (x, y) { return x + y }, 0) }
    // Equal shares, except that a segment whose label needs more than its share gets what it needs and the
    // rest is shared again among the others.
    function layout(need, total) {
        const n = need.length
        if (n === 0) return []
        if (sum(need) > total) return need.map(function (w) { return w * total / sum(need) })
        const w = new Array(n).fill(-1)
        for (;;) {
            let left = total, free = 0
            for (let i = 0; i < n; ++i) { if (w[i] >= 0) left -= w[i]; else ++free }
            const share = left / Math.max(1, free)
            let grew = false
            for (let i = 0; i < n; ++i) if (w[i] < 0 && need[i] > share) { w[i] = need[i]; grew = true }
            if (!grew) { for (let i = 0; i < n; ++i) if (w[i] < 0) w[i] = share; return w }
        }
    }
    readonly property bool useShort: sum(needs(false)) > rowItem.width
    readonly property var widths: layout(needs(useShort), rowItem.width)

    readonly property bool fits: sum(needs(true)) <= rowItem.width   // else its owner shows pills that wrap
    implicitHeight: 37
    radius: Theme.radius(14)
    color: Theme.track
    Accessible.role: Accessible.Grouping
    Accessible.name: label

    Row {
        id: rowItem
        x: 3; y: 3
        width: seg.width - 6
        height: seg.height - 6
        Repeater {
            model: seg.options
            delegate: Item {
                id: opt
                required property var modelData
                required property int index
                readonly property bool checked: (seg.pending.length > 0 ? seg.pending : seg.current) === modelData.value
                objectName: seg.namePrefix + modelData.value
                width: seg.widths[index] !== undefined ? seg.widths[index] : 0
                readonly property string shownLabel: seg.shown(modelData, seg.useShort)
                height: rowItem.height
                activeFocusOnTab: true
                Accessible.role: Accessible.RadioButton
                readonly property string fullName: modelData.name !== undefined ? modelData.name : modelData.label
                Accessible.name: seg.pending === modelData.value ? qsTr("%1, changing").arg(fullName) : fullName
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
                    radius: Theme.radius(11)
                    color: opt.checked || tap.pressed ? Theme.pressed : hover.hovered ? Theme.hover : "transparent"
                    Behavior on color { enabled: !Theme.reduceMotion; ColorAnimation { duration: 150 } }
                }
                Rectangle {
                    anchors.fill: parent
                    anchors.margins: -1
                    radius: Theme.radius(12)
                    color: "transparent"
                    border.width: 1.5
                    border.color: Theme.focusRing
                    visible: opt.activeFocus
                }
                Text {
                    objectName: "segmentLabel"
                    anchors.fill: parent
                    anchors.leftMargin: seg.pad - 2; anchors.rightMargin: seg.pad - 2
                    text: opt.shownLabel
                    textFormat: Text.PlainText
                    wrapMode: Text.NoWrap
                    elide: Text.ElideNone
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    color: opt.checked ? Theme.text : Theme.textSecondary
                    font.family: seg.fontFamily; font.pixelSize: Theme.fontSize
                    font.weight: opt.checked ? Font.DemiBold : Font.Medium
                    Accessible.ignored: true
                }
                MouseArea { id: tap; anchors.fill: parent; onClicked: seg.picked(modelData.value) }
                // The full name on hover, when the segment shows a short one.
                Rectangle {
                    visible: hover.hovered && opt.fullName !== opt.shownLabel
                    z: 10
                    anchors.horizontalCenter: parent.horizontalCenter
                    anchors.bottom: parent.top; anchors.bottomMargin: 6
                    width: tip.implicitWidth + 16; height: tip.implicitHeight + 8
                    radius: 6
                    color: Theme.raised
                    border.width: 1; border.color: Theme.stroke
                    Text { id: tip; anchors.centerIn: parent; text: opt.fullName; textFormat: Text.PlainText; color: Theme.text; font.family: seg.fontFamily; font.pixelSize: 11 }
                }
            }
        }
    }
}
