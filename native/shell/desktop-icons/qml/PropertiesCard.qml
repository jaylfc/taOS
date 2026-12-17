// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.DesktopIcons

// A small card with what the desktop knows about one item (phase 1 of Properties: a full window comes with Files).
Item {
    id: card
    property var info: ({})
    signal done()
    focus: true
    objectName: "desktop-properties"
    Keys.onEscapePressed: card.done()
    Keys.onReturnPressed: { Desk.open([card.info.key]); card.done() }

    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onPressed: card.done() }

    Item {
        id: box
        readonly property real unit: Theme.spacingFactor
        width: Math.round(360 * unit)
        height: body.implicitHeight + Math.round(40 * unit)
        anchors.centerIn: parent
        Rectangle { id: shade; anchors.fill: parent; radius: Theme.radius(14); color: Theme.raised; visible: false; layer.enabled: true }
        MultiEffect {
            anchors.fill: shade
            source: shade
            autoPaddingEnabled: true
            shadowEnabled: Theme.shadowStrength > 0
            shadowColor: Theme.shadow
            shadowOpacity: Math.min(1, (Theme.dark ? 0.5 : 0.22) * Theme.shadowStrength)
            shadowBlur: 1.0
            shadowVerticalOffset: 12
        }
        Rectangle { anchors.fill: parent; radius: Theme.radius(14); color: Theme.raised; border.width: 1; border.color: Theme.glassStroke }
        MouseArea { anchors.fill: parent }

        Column {
            id: body
            x: Math.round(20 * box.unit)
            y: Math.round(20 * box.unit)
            width: box.width - 2 * x
            spacing: Math.round(12 * box.unit)
            Row {
                spacing: Math.round(14 * box.unit)
                Image {
                    // a picture is a cropped 4:3 print, as on its tile; an icon keeps its own shape
                    readonly property bool photo: (card.info.thumbnail || "") !== ""
                    width: 56
                    height: photo ? 42 : 56
                    anchors.verticalCenter: parent.verticalCenter
                    sourceSize: photo ? Qt.size(224, 0) : Qt.size(112, 112)
                    fillMode: photo ? Image.PreserveAspectCrop : Image.PreserveAspectFit
                    clip: photo
                    source: (card.info.thumbnail || "") !== "" ? card.info.thumbnail : (card.info.iconSource || "")
                }
                Column {
                    anchors.verticalCenter: parent.verticalCenter
                    width: body.width - 70
                    spacing: 2
                    Text {
                        width: parent.width
                        wrapMode: Text.Wrap
                        maximumLineCount: 3
                        elide: Text.ElideRight
                        text: card.info.name || ""
                        color: Theme.text
                        font.family: Theme.fontDisplayStack
                        font.pixelSize: Theme.fontSize + 3
                        font.weight: Font.DemiBold
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    Text {
                        text: card.info.kind || ""
                        color: Theme.textSecondary
                        font.family: Theme.fontStack
                        font.pixelSize: Theme.fontSize
                    }
                }
            }
            Rectangle { width: body.width; height: 1; color: Theme.hairline }
            Grid {
                columns: 2
                columnSpacing: Math.round(14 * box.unit)
                rowSpacing: Math.round(6 * box.unit)
                Text { visible: (card.info.size || "") !== ""; text: qsTr("Size"); color: Theme.textSecondary; font.family: Theme.fontStack; font.pixelSize: Theme.fontSize }
                Text { visible: (card.info.size || "") !== ""; text: card.info.size || ""; color: Theme.text; font.family: Theme.fontStack; font.pixelSize: Theme.fontSize }
                Text { text: qsTr("Where"); color: Theme.textSecondary; font.family: Theme.fontStack; font.pixelSize: Theme.fontSize }
                Text { text: card.info.where || ""; color: Theme.text; font.family: Theme.fontStack; font.pixelSize: Theme.fontSize; width: body.width - 90; elide: Text.ElideMiddle }
                Text { visible: (card.info.modified || "") !== ""; text: qsTr("Modified"); color: Theme.textSecondary; font.family: Theme.fontStack; font.pixelSize: Theme.fontSize }
                Text { visible: (card.info.modified || "") !== ""; text: card.info.modified || ""; color: Theme.text; font.family: Theme.fontStack; font.pixelSize: Theme.fontSize; width: body.width - 90; wrapMode: Text.Wrap }
            }
        }
    }
}
