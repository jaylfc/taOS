// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock
import "qrc:/taos/bar/qml" as BarQml

// One slider of the dock's settings panel (size, magnification), as on a Mac: the dock follows while it moves and
// dock.json is written once, on release.
Item {
    id: row
    property string label
    property string key             // "size" | "magnify"
    property int from: 0
    property int to: 100
    property int chosen: 0          // what the dock shows now
    property string lowText
    property string highText
    property string spoken
    property int labelWidth: 0      // above 0: the label stands in a column of its own, left of the slider
    property int pending: chosen
    readonly property int start: labelWidth > 0 ? labelWidth : 4
    width: parent ? parent.width : 0
    height: labelWidth > 0 ? 40 : 58

    Text {
        text: row.label
        color: Theme.textSecondary
        font.family: Theme.fontStack
        font.pixelSize: row.labelWidth > 0 ? 14 : 12
        x: row.labelWidth > 0 ? 0 : 4
        y: row.labelWidth > 0 ? 8 : 0
    }
    BarQml.LevelSlider {
        objectName: row.objectName + ":slider"
        x: row.start
        y: row.labelWidth > 0 ? 0 : 18
        width: row.width - row.start - 4
        label: row.label
        value: Math.round((row.chosen - row.from) * 100 / (row.to - row.from))
        Accessible.description: row.spoken
        onMoved: (v) => { row.pending = row.from + Math.round(v * (row.to - row.from) / 100); Dock.previewSetting(row.key, row.pending) }
        onReleased: Dock.commitSetting(row.key, row.pending)
    }
    Text { x: row.start; y: row.labelWidth > 0 ? 22 : 38; text: row.lowText; color: Theme.textSecondary; font.family: Theme.fontStack; font.pixelSize: 11 }
    Text { x: row.width - width - 4; y: row.labelWidth > 0 ? 22 : 38; text: row.highText; color: Theme.textSecondary; font.family: Theme.fontStack; font.pixelSize: 11 }
}
