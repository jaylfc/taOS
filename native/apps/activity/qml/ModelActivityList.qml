// SPDX-License-Identifier: AGPL-3.0-or-later
// The event rows of the model-activity feed. Up and Down move along it.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Activity 1.0

ListView {
    id: list
    property var feed
    property var eng
    property double nowSec: 0
    property bool compact: false
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    activeFocusOnTab: true
    keyNavigationEnabled: true
    Accessible.role: Accessible.List
    Accessible.name: qsTr("Model activity events")
    model: feed.model
    TaosScrollBar.vertical: TaosScrollBar {}

    delegate: Item {
        id: row
        required property int index
        required property int seq
        required property real ts
        required property string event
        required property string model
        required property string worker
        required property var duration_ms
        required property var tokens_out
        required property var token_rate
        width: ListView.view.width
        height: 34
        readonly property string where: list.eng ? (list.eng.controllerLabel, list.eng.place(worker)) : worker
        readonly property var ev: ({ tokens_out: tokens_out, token_rate: token_rate })
        readonly property var tones: ["neutral", "success", "warning", "danger", "accent"]
        Accessible.role: Accessible.ListItem
        Accessible.name: (model || qsTr("unknown")) + ", " + Fmt.eventLabel(event) + ", " + where + ", " + Fmt.relative(ts, list.nowSec)
        Rectangle {
            anchors.fill: parent
            radius: Look.radiusControl
            color: list.activeFocus && list.currentIndex === row.index ? Look.selection : "transparent"
        }
        RowLayout {
            anchors { fill: parent; leftMargin: Look.space1; rightMargin: Look.space1 }
            spacing: Look.space3
            TaosText { text: row.model || qsTr("unknown"); font.pixelSize: Look.small; Layout.fillWidth: true
                       Layout.minimumWidth: 80; elide: Text.ElideRight }
            TaosText { visible: !list.compact; text: row.where; font.pixelSize: Look.small; color: Look.textTertiary
                       Layout.preferredWidth: 96; elide: Text.ElideRight }
            Chip { text: Fmt.eventLabel(row.event); tone: row.tones[Fmt.eventTone(row.event)] }
            TaosText {
                visible: !list.compact
                text: row.event === "request.finish" && row.duration_ms !== null ? Fmt.duration(row.duration_ms) : ""
                font.pixelSize: Look.small; color: Look.textTertiary; horizontalAlignment: Text.AlignRight; Layout.preferredWidth: 64
            }
            TaosText {
                visible: !list.compact
                text: Fmt.tokens(row.ev)
                font.pixelSize: Look.small; color: Look.textSecondary; horizontalAlignment: Text.AlignRight; Layout.preferredWidth: 130
            }
            TaosText { text: Fmt.relative(row.ts, list.nowSec); font.pixelSize: Look.small; color: Look.textTertiary
                       horizontalAlignment: Text.AlignRight; Layout.preferredWidth: 64 }
        }
    }
}
