// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// The clock widget of the Custom zone: the time in the theme's data face, on one line along a bottom dock and on two
// (hours over minutes) on a side dock. Updates on the minute.
Item {
    id: face
    property bool vertical: false
    property string text: ""
    readonly property string format: Qt.locale().timeFormat(Locale.ShortFormat).indexOf("AP") >= 0 || Qt.locale().timeFormat(Locale.ShortFormat).indexOf("ap") >= 0 ? "h:mm" : "HH:mm"
    function tick() { face.text = Qt.formatTime(new Date(), face.format) }
    Component.onCompleted: tick()
    Timer {
        interval: 1000 * (60 - new Date().getSeconds()) + 50   // the first tick on the minute, then every minute
        running: true
        repeat: true
        onTriggered: { face.tick(); interval = 60000 }
    }
    Column {
        anchors.centerIn: parent
        spacing: 0
        Repeater {
            model: face.vertical ? face.text.split(":") : [face.text]
            Text {
                required property string modelData
                anchors.horizontalCenter: parent.horizontalCenter
                text: modelData
                color: Theme.text
                font.family: Theme.fontDataStack
                font.pixelSize: Math.max(10, Math.round(Dock.iconSize * (face.vertical ? 0.36 : 0.34)))
                font.weight: Font.DemiBold
                font.features: { "tnum": 1 }
            }
        }
    }
}
