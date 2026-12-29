// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0
import Taos.Settings 1.0

// The dock's size or magnification, with its two ends named. The dock follows while the knob moves; dock.json is
// written once, on release.
ColumnLayout {
    id: ds
    property string key
    property string label
    property string lowText
    property string highText
    property alias from: slider.from
    property alias to: slider.to
    property alias value: slider.value
    spacing: 0
    Layout.fillWidth: !!parent && parent.stackedRow === true
    SettingSlider {
        id: slider
        objectName: "setting-dock." + ds.key
        label: ds.label
        Layout.fillWidth: true
        Accessible.description: Math.round(value)
        onChangedByPerson: (v) => Settings.dock.preview(ds.key, v)
        onReleased: (v) => Settings.dock.set(ds.key, v)
    }
    RowLayout {
        Layout.fillWidth: true
        TaosText { text: ds.lowText; font.pixelSize: Look.line; color: Look.textSecondary; Layout.fillWidth: true }
        TaosText { text: ds.highText; font.pixelSize: Look.line; color: Look.textSecondary }
    }
}
