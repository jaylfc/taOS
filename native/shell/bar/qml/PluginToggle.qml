// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A plugin's on/off setting: title, note, a switch bound to a state key, an action when flipped.
SwitchRow {
    property var face: null
    property var spec: ({})
    objectName: "plugin_toggle"
    switchName: "toggle_" + (spec.bind || "")
    title: spec.title || ""
    note: spec.note || ""
    checked: face && face.revision >= 0 ? face.flag(spec.bind) : false
    onToggled: function (on) { face.invoke(spec.action, on) }
}
