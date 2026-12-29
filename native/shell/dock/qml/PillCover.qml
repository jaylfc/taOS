// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Effects
import Taos.Dock

// A track's cover (file: or data: only, taos-pilld drops the rest), or the player's own icon.
Item {
    id: cover
    property var media: ({})
    property real radius: 8
    readonly property string art: media.artUrl || ""
    readonly property bool usesArt: art !== "" && picture.status !== Image.Error

    Image {
        id: picture
        objectName: "pillCoverImage"
        anchors.fill: parent
        source: cover.art
        sourceSize: Qt.size(Math.ceil(cover.width * 2 * Math.max(1, Dock.unit)), Math.ceil(cover.height * 2 * Math.max(1, Dock.unit)))
        fillMode: Image.PreserveAspectCrop
        asynchronous: true
        visible: cover.usesArt
        // Rounded by a mask where the renderer has shaders; a square picture on the software renderer.
        layer.enabled: GraphicsInfo.api !== GraphicsInfo.Software
        layer.effect: MultiEffect {
            maskEnabled: true
            maskSource: rounded
        }
    }
    Rectangle {
        id: rounded
        anchors.fill: parent
        radius: cover.radius
        visible: false
        layer.enabled: true
    }
    Image {
        objectName: "pillCoverIcon"
        anchors.fill: parent
        visible: !cover.usesArt && !!cover.media.icon
        // taos-pilld passes only a plain desktop id here (letters, digits, ". - _").
        source: visible ? "image://dockicon/" + cover.media.icon + "?v=" + Theme.variant + "-" + Dock.iconRevision : ""
        sourceSize: Qt.size(Math.ceil(cover.width * 2 * Math.max(1, Dock.unit)), Math.ceil(cover.height * 2 * Math.max(1, Dock.unit)))
        fillMode: Image.PreserveAspectFit
    }
    PillGlyph {  // a player that names no icon
        anchors.centerIn: parent
        visible: !cover.usesArt && !cover.media.icon
        width: cover.width * 0.6; height: width
        svgPath: "M9 18V5l10-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM19 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z"
        color: Theme.textSecondary
    }
}
