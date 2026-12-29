// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Dock

// A running or finished timer at rest in the pill. Press to open the card; a finished one can be dismissed.
Item {
    id: ts
    property var timer: ({})
    property bool ticking: false
    signal openRequested()
    readonly property bool ended: timer.ended === true

    objectName: "pillTimerStatus"
    Accessible.role: Accessible.Button
    Accessible.name: ended ? qsTr("%1 done").arg(timer.title || "")
                           : (timer.title || "") + " " + left.text + (timer.paused === true ? ", " + qsTr("paused") : "")
    Accessible.focusable: true
    Accessible.onPressAction: ts.openRequested()

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: ts.openRequested()
    }
    RowLayout {
        anchors.fill: parent
        spacing: 9
        PillGlyph {
            svgPath: "M12 6a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 10v4l2.5 2M9.5 2h5"
            color: Theme.accent
        }
        PillTimerText {
            id: left
            visible: !ts.ended
            timer: ts.timer
            ticking: ts.ticking && !ts.ended
            font.family: Theme.fontStack
            font.pixelSize: Math.max(Dock.minText, 11, Math.round(Theme.fontSize * 14 / 13))
            font.weight: Font.DemiBold
            color: Theme.text
        }
        Text {
            Layout.fillWidth: true
            text: ts.ended ? qsTr("%1 done").arg(ts.timer.title || "")
                           : (ts.timer.paused === true ? qsTr("Paused") : (ts.timer.title || ""))
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: Theme.fontStack
            font.pixelSize: Math.max(Dock.minText, 11, Math.round(Theme.fontSize * 14 / 13))
            font.weight: ts.ended ? Font.DemiBold : Font.Normal
            color: ts.ended ? Theme.text : Theme.textSecondary
        }
        PillKey {
            objectName: "pillTimerDismiss"
            visible: ts.ended
            implicitHeight: 26
            bare: true
            name: qsTr("Dismiss timer")
            glyph: "M6 6l12 12M18 6 6 18"
            glyphSize: 12
            onActivated: Pill.cancelTimer()
        }
    }
}
