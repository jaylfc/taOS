// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Style 1.0

// A drop down of time choices [{value, text}]. A value that is not one of them (set with `taos-power set`) is added to
// the list so the picker always tells the truth about what is in force.
Picker {
    id: p
    property var choices: []
    property int value: 0
    signal picked(int value)
    readonly property var shown: {
        for (let i = 0; i < choices.length; ++i)
            if (choices[i].value === value) return choices
        const odd = value % 60 === 0 && value >= 120 ? qsTr("%1 hours").arg(value / 60) : qsTr("%1 minutes").arg(value)
        return choices.concat([{ value: value, text: odd }])
    }
    model: shown
    textRole: "text"
    function storedIndex() { for (let i = 0; i < shown.length; ++i) if (shown[i].value === value) return i; return -1 }
    currentIndex: storedIndex()
    // Choosing moves the list by itself. A refused save changes no value, so go back to showing what is stored.
    onActivated: (i) => { p.picked(shown[i].value); p.currentIndex = Qt.binding(p.storedIndex) }
}
