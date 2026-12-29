// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Apps 1.0
import "Words.js" as Words

// The curated pick, once: icon, name, one line, Get, Look closer, and its cover at the right. Where the width does
// not hold both (a phone, a small window) the cover is on top and fades into the card. A press opens the app.
C.ItemDelegate {
    id: root
    property var engine
    property var entry: ({})
    readonly property bool stacked: width < Look.storeHeroSplit
    readonly property string name: entry.name ? entry.name : ""
    readonly property string line: Words.line(entry)
    readonly property url logo: entry.iconUrl ? entry.iconUrl : ""
    readonly property url cover: entry.coverUrl ? entry.coverUrl : ""
    signal open()

    implicitHeight: stacked ? Look.storeHeroStacked : Look.storeHeroHeight
    padding: 0
    topPadding: 0; bottomPadding: 0
    hoverEnabled: true
    focusPolicy: Qt.StrongFocus
    Accessible.role: Accessible.Button
    Accessible.name: qsTr("Featured: %1").arg(name)
    Accessible.description: line
    Accessible.onPressAction: root.open()
    onClicked: root.open()
    Keys.onReturnPressed: root.open()
    Keys.onEnterPressed: root.open()

    background: Rectangle {
        radius: Look.storeHeroRadius
        color: Look.surface
    }
    contentItem: Loader { sourceComponent: root.stacked ? stackedView : wideView }

    // the ring is over the picture, which covers the card to its edges
    Rectangle {
        anchors.fill: parent; z: 2
        radius: Look.storeHeroRadius
        color: "transparent"
        border.width: root.visualFocus ? 2 : 0
        border.color: Look.focusRing
    }
    HoverHandler { cursorShape: Qt.PointingHandCursor }

    Component {
        id: wideView
        Item {
            Column {
                id: words
                x: Look.storeHeroPad
                width: Look.storeHeroWords - 2 * Look.storeHeroPad
                anchors.verticalCenter: parent.verticalCenter
                spacing: Look.space4 + Look.space1
                AppTile { size: Look.storeHeroIcon; plate: true; name: root.name; iconUrl: root.logo
                          letter: root.entry.letter ? root.entry.letter : "" }
                Column {
                    width: parent.width
                    spacing: Look.space1
                    TaosText { width: parent.width; text: root.name; elide: Text.ElideRight
                               font.pixelSize: Look.storeHeroName; font.weight: Font.Bold
                               Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text }
                    TaosText { objectName: "heroLine"; width: parent.width; text: root.line; elide: Text.ElideRight
                               font.pixelSize: Look.bodyLarge; color: Look.textSecondary }
                }
                Row {
                    spacing: Look.space2
                    GetButton { engine: root.engine; entry: root.entry; compact: false; prominent: true; onReview: root.open() }
                    PillButton {
                        objectName: "lookCloser"
                        big: true
                        text: qsTr("Look closer")
                        accessibleName: qsTr("Look closer at %1").arg(root.name)
                        onClicked: root.open()
                    }
                }
            }
            Item {
                x: Look.storeHeroWords
                y: Look.storeHeroInset
                width: parent.width - x
                height: parent.height - y
                clip: true
                Image {
                    objectName: "heroCover"
                    anchors.fill: parent
                    source: root.cover
                    sourceSize.width: Math.min(2400, Math.ceil(width) * 2)
                    fillMode: Image.PreserveAspectCrop
                    horizontalAlignment: Image.AlignLeft
                    verticalAlignment: Image.AlignTop
                    asynchronous: true
                    smooth: true
                }
                CornerCaps { radius: Look.storeCoverRadius; color: Look.surface; topRight: false }
                CornerCaps { radius: Look.storeHeroRadius; color: Look.ground; topLeft: false; topRight: false; bottomRight: true }
            }
        }
    }
    Component {
        id: stackedView
        Item {
            Image {
                objectName: "heroCover"
                anchors.fill: parent
                source: root.cover
                sourceSize.width: Math.min(2400, Math.ceil(width) * 2)
                fillMode: Image.PreserveAspectCrop
                verticalAlignment: Image.AlignTop
                asynchronous: true
                smooth: true
            }
            Rectangle {
                anchors.fill: parent
                gradient: Gradient {
                    GradientStop { position: 0.24; color: Look.tint(Look.surface, 0) }
                    GradientStop { position: 0.74; color: Look.surface }
                }
            }
            CornerCaps { radius: Look.storeHeroRadius; color: Look.ground; bottomLeft: true; bottomRight: true }
            Item {
                anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: Look.space4 }
                height: Look.storeHeroRowIcon
                AppTile { id: small; size: Look.storeHeroRowIcon; plate: true; name: root.name; iconUrl: root.logo
                          letter: root.entry.letter ? root.entry.letter : "" }
                Column {
                    anchors.left: small.right; anchors.leftMargin: Look.space3
                    anchors.right: act.left; anchors.rightMargin: Look.space3
                    anchors.verticalCenter: parent.verticalCenter
                    TaosText { width: parent.width; text: root.name; elide: Text.ElideRight
                               font.pixelSize: Look.storeShelfTitle; font.weight: Font.DemiBold }
                    TaosText { objectName: "heroLine"; width: parent.width; text: root.line; elide: Text.ElideRight
                               font.pixelSize: Look.line; color: Look.textSecondary }
                }
                GetButton { id: act; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                            engine: root.engine; entry: root.entry; prominent: true; onReview: root.open() }
            }
        }
    }
}
