// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// "Keep this display setting?": the countdown and the two answers.
Column {
    id: root
    width: parent ? parent.width : 360
    spacing: 8
    function focusRevert() { revertRow.forceActiveFocus() }

    Text {
        width: parent.width
        leftPadding: 4; rightPadding: 4
        text: qsTr("Keep this display setting?")
        wrapMode: Text.WordWrap
        color: Theme.text
        font.family: Theme.fontStack; font.pixelSize: Theme.fontSize + 1; font.weight: Font.Bold
        Accessible.role: Accessible.Heading
        Accessible.name: text
    }
    PanelNote { text: qsTr("%1 now runs at %2.").arg(Display.trialLabel).arg(Display.trialText); color: Theme.text }
    PanelNote {
        text: qsTr("If you cannot see this, wait: it goes back by itself in %1 seconds.").arg(Display.trialSecondsLeft)
        font.features: { "tnum": 1 }
    }
    MenuRow {
        id: revertRow
        title: qsTr("Go back")
        subtitle: qsTr("Escape does the same")
        accessibleName: qsTr("Go back to the previous setting")
        onActivated: Display.revert()
        MonitorGlyph { anchors.centerIn: parent; color: revertRow.glyphColor }
    }
    MenuRow {
        id: keepRow
        title: qsTr("Keep this setting")
        accessibleName: qsTr("Keep this display setting")
        emphasized: true
        onActivated: Display.confirm()
        MonitorGlyph { anchors.centerIn: parent; color: keepRow.glyphColor }
    }
}
