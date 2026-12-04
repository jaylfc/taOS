// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// A plugin's button: a label and the action it asks the engine for.
Item {
    id: b
    property var face: null
    property var spec: ({})
    objectName: "plugin_button"
    height: 26
    PillButton {
        objectName: "button_" + (b.spec.action || "")
        text: b.spec.label || ""
        onActivated: b.face.invoke(b.spec.action)
    }
}
