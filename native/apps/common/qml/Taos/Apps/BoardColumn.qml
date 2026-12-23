// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import QtQuick.Layouts
import Taos.Apps 1.0

// One column of a board: a header with the column's title and its true count, and a scrolling list of whatever
// the owner puts in as `delegate`. Headers stay put while the list scrolls. `dropActive` lights the column while
// a card is dragged over it. A column with nothing in it says so; while loading it shows skeleton tiles.
Item {
    id: root
    property string title: ""
    property int count: 0                 // the true total, not the rows loaded
    property alias model: list.model
    property alias delegate: list.delegate
    property alias view: list
    property bool loading: false
    property bool dropActive: false
    property string emptyText: qsTr("Nothing here")
    property int shown: list.count
    property bool inLane: false           // a column inside a lane: no header, bounded height
    property string moreText: ""          // "Show 50 more" when the window is smaller than the count
    signal moreRequested()
    Accessible.role: Accessible.List
    Accessible.name: qsTr("%1, %n card(s)", "", count).arg(title)

    Rectangle {
        anchors.fill: parent
        radius: Look.radiusCard
        color: root.dropActive ? Look.tint(Look.accent, 0.10) : Look.field
        border.width: root.dropActive ? 2 : 1
        border.color: root.dropActive ? Look.accent : Look.hairline
        Behavior on color { ColorAnimation { duration: Look.fast } }
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        RowLayout {
            visible: !root.inLane
            Layout.fillWidth: true
            Layout.margins: 12
            Layout.bottomMargin: 8
            spacing: 8
            TaosText {
                text: root.title
                font.pixelSize: Look.bodyMedium
                font.weight: Font.DemiBold
                Accessible.ignored: false
                Accessible.role: Accessible.Heading
                Accessible.name: text
            }
            Rectangle {
                implicitWidth: Math.max(22, cnt.implicitWidth + 12); implicitHeight: 20; radius: 10
                color: Look.raised; border.width: 1; border.color: Look.hairline
                TaosText { id: cnt; anchors.centerIn: parent; text: root.count.toLocaleString(Qt.locale(), "f", 0)
                           font.pixelSize: Look.caption; font.weight: Font.DemiBold; font.features: { "tnum": 1 }
                           color: Look.textSecondary }
            }
            Item { Layout.fillWidth: true }
        }
        ListView {
            id: list
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.margins: 8
            Layout.topMargin: root.inLane ? 8 : 0
            clip: true
            // the software renderer does not clip vector icons to a clipped list: draw the list through a layer there
            layer.enabled: GraphicsInfo.api === GraphicsInfo.Software
            spacing: 8
            boundsBehavior: Flickable.StopAtBounds
            reuseItems: true
            cacheBuffer: 600
            C.ScrollBar.vertical: C.ScrollBar {
                interactive: Look.isCompact(Window.width) ? false : undefined
                policy: C.ScrollBar.AsNeeded
                contentItem: Rectangle { implicitWidth: 4; radius: 2; color: Look.scrollbar; opacity: parent.active ? 1 : 0.0
                                         Behavior on opacity { NumberAnimation { duration: Look.base } } }
            }
            add: Transition {
                enabled: !Look.reduceMotion
                ParallelAnimation {
                    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: Look.base; easing.type: Look.ease }
                    NumberAnimation { property: "scale"; from: 0.94; to: 1; duration: Look.base; easing.type: Look.ease }
                }
            }
            displaced: Transition { enabled: !Look.reduceMotion; NumberAnimation { properties: "y"; duration: Look.base; easing.type: Look.ease } }
            move: Transition { enabled: !Look.reduceMotion; NumberAnimation { properties: "y"; duration: Look.base; easing.type: Look.ease } }
            remove: Transition { enabled: !Look.reduceMotion; NumberAnimation { property: "opacity"; to: 0; duration: Look.fast } }
            footer: Item {
                width: list.width
                height: root.moreText !== "" ? 44 : 0
                visible: root.moreText !== ""
                TaosButton {
                    anchors.centerIn: parent
                    text: root.moreText
                    variant: "ghost"
                    compact: true
                    onClicked: root.moreRequested()
                }
            }
            onAtYEndChanged: if (atYEnd && root.moreText !== "" && contentHeight > height) root.moreRequested()
        }
    }

    // loading: skeleton tiles with the real column title above
    ColumnLayout {
        visible: root.loading && root.shown === 0
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 8; topMargin: root.inLane ? 8 : 48 }
        spacing: 8
        Repeater {
            model: 4
            delegate: Skeleton { Layout.fillWidth: true; implicitHeight: 74 - index * 6; radius: 10 }
        }
    }
    TaosText {
        visible: !root.loading && root.shown === 0
        anchors.centerIn: parent
        text: root.emptyText
        color: Look.textTertiary
        font.pixelSize: Look.body
    }
}
