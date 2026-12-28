// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The shared segmented control for a stored choice. options: [{value, label}]; `picked(value)` when the person
// chooses; the marked segment follows `current`, what is stored.
Segmented {
    id: choice
    property var options: []
    property string current: ""
    property string label: ""
    signal picked(string value)
    pill: true
    held: true
    fill: !!parent && parent.stackedRow === true
    Layout.fillWidth: fill
    model: options.map(function (o) { return { id: o.value, text: o.label } })
    currentId: current
    accessibleName: label
    onActivated: (id) => picked(id)
}
