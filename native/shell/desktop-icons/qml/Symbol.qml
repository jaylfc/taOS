// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.DesktopIcons

// A menu glyph from the icon theme's symbolic set, painted in a theme colour (the glyph is a mask, so it follows a
// theme switch exactly). `full: true` shows an app's own colour icon instead (Open with rows).
Item {
    id: s
    property string name: ""
    property color color: Theme.text
    property bool full: false
    implicitWidth: 16
    implicitHeight: 16
    visible: name !== ""

    Image {
        id: glyph
        anchors.fill: parent
        source: s.name === "" ? "" : "image://desktopicon/" + (s.full ? "" : "sym:") + encodeURIComponent(s.name) + (Desk.iconRevision ? "?r=" + Desk.iconRevision : "")
        sourceSize: Qt.size(s.width * 2, s.height * 2)
        smooth: true
        visible: s.full
        layer.enabled: !s.full
    }
    Rectangle {
        id: ink
        anchors.fill: parent
        color: s.color
        visible: false
        layer.enabled: !s.full
    }
    MultiEffect {
        visible: !s.full
        anchors.fill: parent
        source: ink
        maskEnabled: true
        maskSource: glyph
        maskThresholdMin: 0.3
        maskSpreadAtMin: 0.3
    }
}
