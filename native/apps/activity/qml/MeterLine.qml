// SPDX-License-Identifier: AGPL-3.0-or-later
// One part of the machine: its name and detail, a small chart, a big number. Wide: a line with a hairline above
// (but the first). `card`: a card for a phone. A line with more to say (the note; on a card also the small figure
// and the cores) opens on a tap or Enter, and an arrow beside its name says so.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Style 1.0

Item {
    id: line
    objectName: machine !== "" ? baseObjectName + "_" + machine : baseObjectName
    property string baseObjectName: ""
    property string title: ""
    property string detail: ""
    property string note: ""             // the smaller third line
    property string value: ""            // "" = no reading: no number is shown
    property string sub: ""
    property string message: ""          // said where the chart would be when there is nothing to draw
    property var words: []               // legend of two lines
    property var values: []
    property var values2: []
    property string chartTitle: title
    property string chartTitle2: ""
    property real maxValue: 100
    property var format: function (v) { return Math.round(v) + " %" }
    property var cores: []
    property bool card: false
    property bool open: false
    property string machine: ""          // another machine than the controller: nothing past to draw, no value is "Not known"
    readonly property string accessibleName: machine !== "" ? qsTr("%1 on %2").arg(title).arg(machine) : title
    readonly property bool hasMore: note !== "" || (card && (sub !== "" || cores.length > 0))
    readonly property string figures: bars.picked !== "" ? bars.picked : sub
    readonly property bool notKnown: machine !== "" && value === ""

    implicitWidth: 320
    implicitHeight: card ? body.implicitHeight + 28 : Math.max(Look.meterRow, body.implicitHeight + Look.space4)
    Accessible.role: Accessible.Grouping
    Accessible.name: [accessibleName, notKnown ? qsTr("not known") : value, sub].filter(function (s) { return s !== "" }).join(", ")
    Accessible.description: [detail, note, message, hasMore ? (open ? qsTr("Press to show less") : qsTr("Press to show more")) : ""]
                            .filter(function (s) { return s !== "" }).join(". ")
    TouchTarget {}

    function toggle() { if (hasMore) open = !open }
    activeFocusOnTab: hasMore
    Keys.onReturnPressed: toggle()
    Keys.onEnterPressed: toggle()
    Keys.onSpacePressed: toggle()
    Accessible.onPressAction: toggle()

    Rectangle {
        visible: line.card
        anchors.fill: parent
        radius: Look.radiusAskNarrow
        color: Look.card
        border.width: line.activeFocus ? 2 : 0
        border.color: Look.focusRing
    }
    MouseArea { anchors.fill: parent; enabled: line.hasMore; onClicked: line.toggle()
                cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
    Rectangle { visible: !line.card && line.y > 0; width: parent.width; height: 1; color: Look.hairline }
    Rectangle {   // keyboard focus on a line
        visible: !line.card && line.activeFocus
        anchors { fill: parent; margins: 2 }
        radius: Look.radiusControl; color: "transparent"; border.width: 2; border.color: Look.focusRing
    }

    GridLayout {
        id: body
        anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter
                  leftMargin: line.card ? Look.space4 : 0; rightMargin: line.card ? Look.space4 : 0 }
        columns: line.card ? 2 : 3
        columnSpacing: line.card ? Look.space3 : 28
        rowSpacing: Look.space3

        Column {
            Layout.row: 0; Layout.column: 0
            Layout.preferredWidth: line.card ? -1 : Look.meterName
            Layout.fillWidth: line.card || line.machine !== ""
            Layout.alignment: Qt.AlignVCenter
            Row {
                spacing: Look.space1
                TaosText { text: line.title; font.weight: Font.DemiBold; font.pixelSize: line.card ? Look.title : Look.body }
                Glyph { visible: line.hasMore; anchors.verticalCenter: parent.verticalCenter; size: 12; stroke: 2
                        name: line.open ? "chevron-up" : "chevron-down"; color: Look.textTertiary }
            }
            TaosText { width: parent.width; visible: text !== ""; text: line.detail; wrapMode: Text.Wrap
                       font.pixelSize: Look.line; color: Look.textSecondary }
            TaosText { width: parent.width; visible: text !== "" && line.open; text: line.note
                       wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.textTertiary }
            Legend { visible: line.machine === "" && line.words.length > 0; words: line.words }
        }
        RowLayout {
            Layout.row: line.card ? 1 : 0; Layout.column: line.card ? 0 : 1
            Layout.columnSpan: line.card ? 2 : 1
            Layout.fillWidth: line.machine === ""
            visible: line.machine === "" || bars.fits
            spacing: 20
            Sparkline {
                objectName: "chart"
                visible: line.message === "" && line.machine === ""
                Layout.fillWidth: true
                Layout.preferredHeight: line.card ? Look.coreHeight : Look.chartHeight
                Layout.minimumWidth: 60
                values: line.values
                values2: line.values2
                title: line.chartTitle
                title2: line.chartTitle2
                maxValue: line.maxValue
                format: line.format
            }
            TaosText { visible: line.machine === "" && text !== ""; Layout.fillWidth: true; text: line.message; wrapMode: Text.Wrap
                       font.pixelSize: Look.small; color: Look.textTertiary }
            CoreBars { id: bars; readonly property bool fits: !line.card && line.cores.length > 0 && line.width >= (line.machine !== "" ? 480 : 620)
                       visible: fits; machine: line.machine; cores: visible ? line.cores : [] }
        }
        CoreBars {
            id: cardBars
            Layout.row: 2; Layout.column: 0; Layout.columnSpan: 2
            visible: line.card && line.open && line.cores.length > 0
            maxWidth: line.width - 2 * Look.space4
            machine: line.machine
            cores: visible ? line.cores : []
        }
        Column {
            Layout.row: 0; Layout.column: line.card ? 1 : 2
            Layout.preferredWidth: line.card ? -1 : Look.meterValue
            Layout.alignment: Qt.AlignVCenter | Qt.AlignRight
            TaosText { anchors.right: parent.right; visible: text !== ""; text: line.value; tabular: true
                       font.pixelSize: Look.heading; font.weight: Font.DemiBold }
            TaosText {
                objectName: "notKnown"
                anchors.right: parent.right
                visible: line.notKnown
                text: qsTr("Not known")
                font.pixelSize: Look.small
                color: Look.textTertiary
            }
            TaosText { anchors.right: parent.right; visible: !line.card && text !== ""; text: line.figures; tabular: true
                       width: Math.min(implicitWidth, Look.meterValue); horizontalAlignment: Text.AlignRight
                       wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.textTertiary }
        }
        TaosText {
            Layout.row: 3; Layout.column: 0; Layout.columnSpan: 2
            Layout.fillWidth: true
            visible: line.card && line.open && text !== ""
            text: cardBars.picked !== "" ? cardBars.picked : line.sub
            wrapMode: Text.Wrap; font.pixelSize: Look.small; color: Look.textSecondary
        }
    }
}
