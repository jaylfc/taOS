// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Dock

// Music at rest in the pill, as in the approved picture: cover, title over artist, bars. Press to open the card.
// While locked the same island shows only whether something plays and the controls the player offers.
Item {
    id: pm
    property var media: ({})
    property bool locked: false
    property bool moving: false
    property int focusedControl: -1
    signal openRequested()

    readonly property bool playing: media.playing === true

    Item {
        objectName: "pillMediaRow"
        anchors.fill: parent
        visible: !pm.locked
        Accessible.role: Accessible.Button
        Accessible.name: (pm.playing ? qsTr("Playing") : qsTr("Paused")) + ": " + (pm.media.title || "")
                         + (pm.media.artist ? ", " + pm.media.artist : "")
        Accessible.description: qsTr("Opens music and timer controls")
        Accessible.focusable: true
        Accessible.onPressAction: pm.openRequested()

        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.PointingHandCursor
            onClicked: pm.openRequested()
        }
        RowLayout {
            anchors.fill: parent
            spacing: 10
            PillCover {
                objectName: "pillMediaCover"
                Layout.preferredWidth: 28
                Layout.preferredHeight: 28
                media: pm.locked ? ({}) : pm.media
                radius: 8
            }
            Column {
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignVCenter
                Text {
                    objectName: "pillMediaTitle"
                    width: parent.width
                    text: pm.locked ? "" : (pm.media.title || "")
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    maximumLineCount: 1
                    font.family: Theme.fontStack
                    font.pixelSize: Math.max(Dock.minText, 11, Math.round(Theme.fontSize))
                    font.weight: Font.DemiBold
                    lineHeight: 0.95
                    color: Theme.text
                }
                Text {
                    objectName: "pillMediaArtist"
                    visible: text !== ""
                    width: parent.width
                    text: pm.locked ? "" : (pm.media.artist || "")
                    textFormat: Text.PlainText
                    elide: Text.ElideRight
                    maximumLineCount: 1
                    font.family: Theme.fontStack
                    font.pixelSize: Math.max(Dock.minText, Math.round(Theme.fontSize * 12 / 13))
                    lineHeight: 0.95
                    color: Theme.textSecondary
                }
            }
            PillBars {
                objectName: "pillMediaBars"
                Layout.alignment: Qt.AlignVCenter
                Accessible.ignored: true
                playing: pm.playing
                running: pm.moving && pm.playing && !pm.locked && !Theme.reduceMotion
            }
        }
    }

    RowLayout {
        objectName: "pillLockedRow"
        visible: pm.locked
        anchors.fill: parent
        spacing: 2
        Text {
            Layout.fillWidth: true
            text: pm.playing ? qsTr("Playing") : qsTr("Paused")
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: Theme.fontStack
            font.pixelSize: Math.max(Dock.minText, 11, Math.round(Theme.fontSize * 14 / 13))
            font.weight: Font.DemiBold
            color: Theme.text
        }
        PillTransport {
            media: pm.locked ? pm.media : ({})
            compact: true
            focusedControl: pm.focusedControl
        }
    }
}
