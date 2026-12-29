// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A choice of a few values: one segmented control. When the values do not fit one line, pills that wrap.
Column {
    id: c
    property var options: []      // [{ value, label, short, name }]
    property string current: ""
    property string label: ""
    property string namePrefix: "seg_"
    readonly property bool fits: seg.fits
    signal picked(string value)

    width: parent ? parent.width : 360

    MenuSegmented {
        id: seg
        visible: fits
        width: c.width
        options: c.options
        current: c.current
        label: c.label
        namePrefix: c.namePrefix
        onPicked: function (v) { c.picked(v) }
    }
    Flow {
        visible: !c.fits
        width: c.width
        spacing: 6
        Accessible.role: Accessible.Grouping
        Accessible.name: c.label
        Repeater {
            model: c.fits ? [] : c.options
            delegate: ChoiceChip {
                required property var modelData
                objectName: c.namePrefix + modelData.value
                text: modelData.label
                checked: modelData.value === c.current
                accessibleName: modelData.name !== undefined ? modelData.name : modelData.label
                onActivated: c.picked(modelData.value)
            }
        }
    }
}
