// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Dock

// The window previews of one app: a glass panel with a card per window (picture or the app's icon, title, a close
// button on hover or keyboard focus). The surface also covers the gap down to the dock. Many windows fold into rows
// (into columns beside a side dock) and then scroll, with the next row peeking.
Item {
    id: root
    objectName: "dockPreviews"
    property real availableWidth: 1900
    property real availableHeight: 900
    property real panelX: 0
    readonly property int pad: 10
    readonly property int gap: 10
    readonly property int cardW: 226
    readonly property int cardH: 170
    readonly property int peek: 28
    readonly property int count: Previews.cards.length
    readonly property int fitColumns: Math.max(1, Math.floor((availableWidth - 2 * pad + gap) / (cardW + gap)))
    readonly property int fitRows: Math.max(1, Math.floor((availableHeight - 2 * pad + gap) / (cardH + gap)))
    readonly property int columns: {
        if (Dock.vertical) return Math.max(1, Math.min(3, fitColumns, Math.ceil(count / fitRows)))
        var most = Math.min(6, fitColumns)
        var rows = Math.ceil(count / most)
        return Math.max(1, rows <= 2 ? Math.ceil(count / Math.max(1, rows)) : most)
    }
    readonly property int rows: Math.max(1, Math.ceil(count / columns))
    readonly property int shownRows: Math.min(rows, Dock.vertical ? fitRows : Math.min(2, fitRows))
    readonly property real panelWidth: columns * (cardW + gap) - gap + 2 * pad
    readonly property real panelHeight: Math.min(availableHeight, shownRows * (cardH + gap) - gap + 2 * pad + (rows > shownRows ? peek : 0))
    readonly property string fontFamily: Theme.fontStack

    HoverHandler { onHoveredChanged: Previews.hoverPanel(hovered) }

    Item {
        id: panel
        objectName: "glassPanel"
        x: root.panelX
        width: root.panelWidth
        height: root.panelHeight
        Accessible.role: Accessible.Grouping
        Accessible.name: qsTr("Windows of %1").arg(Previews.appName)

        DockGlass { anchors.fill: parent; customRadius: 20; shaped: false }

        Flickable {
            id: flick
            anchors.fill: parent
            anchors.margins: root.pad
            anchors.bottomMargin: root.rows > root.shownRows ? 0 : root.pad
            contentHeight: grid.height
            contentWidth: width
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            function show(item) {
                if (!item) return
                if (item.y < contentY) contentY = item.y
                else if (item.y + item.height > contentY + height) contentY = item.y + item.height - height
            }
            Grid {
                id: grid
                columns: root.columns
                spacing: root.gap
                Repeater {
                    id: cards
                    model: Previews.cards
                    delegate: Item {
                        id: card
                        required property var modelData
                        required property int index
                        readonly property string picture: Previews.pictures[modelData.id] || ""
                        readonly property bool kbd: Previews.keyboard && Previews.current === index
                        readonly property bool lit: hover.hovered || kbd
                        objectName: "dock-preview:" + modelData.id
                        width: root.cardW
                        height: root.cardH
                        Accessible.role: Accessible.Button
                        Accessible.name: modelData.title + (modelData.location !== "" ? ", " + modelData.location : "")
                                         + (modelData.minimised ? qsTr(", minimised") : "")
                        Accessible.focusable: true
                        Accessible.focused: kbd
                        Accessible.onPressAction: Previews.choose(modelData.id)
                        onKbdChanged: if (kbd) { flick.show(card); Dock.announce(card, Accessible.name) }
                        Component.onCompleted: if (kbd) flick.show(card)

                        HoverHandler { id: hover }
                        MouseArea {
                            anchors.fill: parent
                            acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                            onClicked: (m) => m.button === Qt.MiddleButton ? Previews.closeWindow(card.modelData.id)
                                                                           : Previews.choose(card.modelData.id)
                        }
                        Image {
                            id: appIcon
                            x: 1; y: 5; width: 20; height: 20
                            sourceSize: Qt.size(40, 40)
                            source: "image://dockicon/" + (Previews.icon !== "" ? Previews.icon : "taos-app-fallback")
                        }
                        Column {
                            x: 28
                            width: parent.width - x - 26
                            anchors.verticalCenter: appIcon.verticalCenter
                            Text {
                                objectName: "dock-preview-title:" + card.modelData.id
                                width: parent.width
                                text: card.modelData.title
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: Theme.text
                                font.family: root.fontFamily
                                font.pixelSize: 14
                                font.weight: Font.DemiBold
                                Accessible.ignored: true
                            }
                            Text {   // only for a window that does not run on this computer
                                visible: text !== ""
                                width: parent.width
                                text: card.modelData.location
                                textFormat: Text.PlainText
                                elide: Text.ElideRight
                                color: Theme.textSecondary
                                font.family: root.fontFamily
                                font.pixelSize: 11
                                Accessible.ignored: true
                            }
                        }
                        Rectangle {
                            id: plate
                            y: parent.height - height
                            width: parent.width
                            height: 134
                            radius: Math.round(11 * Theme.radiusScale)
                            color: card.lit ? Theme.hover : Theme.surface
                            border.width: card.kbd ? 2 : 1
                            border.color: card.kbd ? Theme.focusRing : card.modelData.focused ? Theme.accent : Theme.hairline
                            Image {   // a window shaped like the plate fills it; a very wide or tall one is shown whole
                                objectName: "dock-preview-picture:" + card.modelData.id
                                anchors.fill: parent
                                anchors.margins: 4
                                visible: card.picture !== ""
                                source: card.picture
                                cache: false
                                readonly property real shape: implicitHeight > 0 ? (implicitWidth / implicitHeight) / (width / height) : 1
                                fillMode: shape > 0.8 && shape < 1.25 ? Image.PreserveAspectCrop : Image.PreserveAspectFit
                                verticalAlignment: Image.AlignTop
                                clip: true
                                smooth: true
                                mipmap: true
                                opacity: card.modelData.minimised ? 0.6 : 1
                            }
                            Image {
                                objectName: "dock-preview-icon:" + card.modelData.id
                                anchors.centerIn: parent
                                width: 48; height: 48
                                sourceSize: Qt.size(96, 96)
                                visible: card.picture === ""
                                source: appIcon.source
                                opacity: card.modelData.minimised ? 0.6 : 1
                            }
                            Rectangle {   // said in words, not only by the dimming
                                visible: card.modelData.minimised
                                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: 10 }
                                width: state.implicitWidth + 18
                                height: state.implicitHeight + 8
                                radius: height / 2
                                color: Theme.ground
                                border.width: 1
                                border.color: Theme.hairline
                                Text {
                                    id: state
                                    anchors.centerIn: parent
                                    text: qsTr("Minimised")
                                    color: Theme.text
                                    font.family: root.fontFamily
                                    font.pixelSize: 11
                                    Accessible.ignored: true
                                }
                            }
                        }
                        Rectangle {
                            id: close
                            objectName: "dock-preview-close:" + card.modelData.id
                            visible: card.lit
                            x: parent.width - width
                            y: 3
                            width: 24; height: 24
                            radius: width / 2
                            color: closeArea.pressed ? Theme.pressed : closeArea.containsMouse ? Theme.hover : "transparent"
                            Accessible.role: Accessible.Button
                            Accessible.name: qsTr("Close %1").arg(card.modelData.title)
                            Accessible.onPressAction: Previews.closeWindow(card.modelData.id)
                            Repeater {
                                model: [45, -45]
                                delegate: Rectangle {
                                    required property int modelData
                                    anchors.centerIn: parent
                                    width: 12; height: 2; radius: 1
                                    rotation: modelData
                                    color: Theme.text
                                    antialiasing: true
                                }
                            }
                            MouseArea {
                                id: closeArea
                                anchors.fill: parent
                                hoverEnabled: true
                                onClicked: Previews.closeWindow(card.modelData.id)
                            }
                        }
                    }
                }
            }
        }
    }
}
