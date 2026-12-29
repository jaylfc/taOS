// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// Shared body of the display menu, used by both taos-bar (DisplayMenu.qml) and taos-dock (QuickSettings.qml).
// A control shows only when this machine has it: brightness when the screen (or a backlight) can be set, scale
// and refresh rate for the screens the compositor lets us set.
Column {
    id: root
    objectName: "displayMenuBody"
    property bool showBack: false      // quick settings has somewhere to go back to
    signal back()
    readonly property bool confirmVisible: confirmBox.visible
    readonly property var light: typeof Brightness !== "undefined" ? Brightness : null
    spacing: 8
    function focusConfirm() { confirmBox.focusRevert() }
    Component.onCompleted: {
        Display.refresh()
        if (root.light) root.light.refresh(Screen.name)
    }

    PanelHeader {
        title: qsTr("Display")
        showBack: root.showBack
        backName: qsTr("Back to quick settings")
        onBack: root.back()
    }

    // The question, while a mode change is on trial: nothing else is offered.
    DisplayTrial { id: confirmBox; visible: Display.trialActive }

    ThickSlider {
        id: bright
        objectName: "displayBrightness"
        visible: !Display.trialActive && root.light !== null && root.light.available
        width: parent.width
        label: qsTr("Brightness")
        minimum: 5
        value: root.light ? root.light.percent : 0
        onMoved: function (v) { root.light.setPercent(v) }
        DeviceGlyph { kind: "sun"; color: bright.iconColor; anchors.centerIn: parent }
    }
    PanelNote {
        visible: text.length > 0
        text: root.light ? root.light.errorText : ""
        color: Theme.danger
        Accessible.role: Accessible.AlertMessage
    }

    PanelNote { visible: !Display.trialActive && Display.outputs.length === 0; text: qsTr("No display information is available.") }
    Repeater {
        model: Display.trialActive ? 0 : Display.outputs.length
        delegate: DisplayOutput { width: root.width }
    }

    AppearanceSection { visible: !Display.trialActive; width: parent.width }

    // ---- Errors, in plain words ----
    ErrorNote { width: parent.width; text: Display.errorText; onDismissed: Display.clearError() }
}
