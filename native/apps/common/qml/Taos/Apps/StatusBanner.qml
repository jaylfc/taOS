// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// A strip under the toolbar for a state that is not an error page: reconnecting, showing the saved copy,
// "12 cards changed while you were away". It slides in and out; with reduced motion it just appears.
Item {
    id: root
    property string text: ""
    property string tone: "warning"       // neutral | accent | warning | danger | success
    property string glyph: "alert"
    property string actionText: ""
    property string actionObjectName: ""
    property string actionAccessibleName: ""
    property bool wrap: false             // a long sentence goes on to a second line instead of being cut
    property bool shown: text !== ""
    signal action()
    clip: true
    implicitHeight: !shown ? 0 : wrap ? Math.max(36, words.implicitHeight + 16) : 36
    visible: implicitHeight > 0
    Behavior on implicitHeight { NumberAnimation { duration: Look.base; easing.type: Look.ease } }
    Accessible.role: Accessible.StaticText
    Accessible.name: text
    Rectangle {
        anchors.fill: parent
        color: Look.tint(Look.tone(root.tone), 0.12)
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Look.tint(Look.tone(root.tone), 0.30) }
    }
    RowLayout {
        anchors { fill: parent; leftMargin: 14; rightMargin: 10 }
        spacing: 8
        Glyph { name: root.glyph; size: 15; stroke: 1.9; color: Look.tone(root.tone) }
        TaosText {
            id: words
            Layout.fillWidth: true
            text: root.text
            wrapMode: root.wrap ? Text.Wrap : Text.NoWrap
            elide: root.wrap ? Text.ElideNone : Text.ElideRight
            font.pixelSize: Look.body
            color: Look.text
        }
        TaosButton {
            visible: root.actionText !== ""
            objectName: root.actionObjectName
            accessibleName: root.actionAccessibleName
            text: root.actionText
            variant: "ghost"
            compact: true
            onClicked: root.action()
        }
    }
}
