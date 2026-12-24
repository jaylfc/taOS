// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Window
import QtQuick.Effects
import Taos.OverviewDesktop

// One widget's frame: frosted glass cut from the wallpaper behind it (downscaled and blurred),
// the theme's glass tint, veil, highlight and hairline (no shadow: on frost it read as a dark band); a title row and the widget's content.
// Accessible as a group named after the title whose description is the widget's text summary (BoardState),
// so a screen reader and an agent read the same words.
FocusScope {
    id: card
    property string widgetId: ""
    property string title: ""
    property string summary: ""
    property string trailing: ""          // small text at the right of the title row
    // The frost: the wallpaper's file, how big it is drawn on the output, and where this card's top left sits
    // on that picture. Set by the board; with no source the card is a solid tint.
    property url frostSource: ""
    property size frostSize: Qt.size(0, 0)
    property point frostOrigin: Qt.point(0, 0)
    readonly property bool frosted: frostSource != "" && frostImage.status === Image.Ready
    default property alias content: body.data
    readonly property real zoom: Math.max(1, Math.min(1.25, Math.min(Window.width / 2560, Window.height / 880)))
    readonly property real s: Style.spacingFactor * zoom
    readonly property int pad: Math.round(20 * s)
    readonly property real radius: Math.round(18 * Style.radiusScale)

    objectName: "widget-" + widgetId
    implicitHeight: body.y + body.childrenRect.height + pad
    activeFocusOnTab: true
    Accessible.role: Accessible.Grouping
    Accessible.name: title
    Accessible.description: summary

    // The piece of wallpaper behind the card, from a copy loaded at a twenty-fourth of the output's size and
    // scaled back up: thin bright lines melt into soft light; the blur below smooths what is left. Positioned by
    // frostOrigin, so it follows the card when the board scrolls or re-packs.
    // The frost is cut with a margin all round and masked back to the card, so the blur has real picture to
    // sample at the edges (no dark rim) and never paints outside the card.
    readonly property int bleed: Math.round(48 * s)
    Item {
        id: frostBox
        visible: false
        width: card.width + 2 * card.bleed; height: card.height + 2 * card.bleed
        clip: true
        layer.enabled: true
        Image {
            id: frostImage
            x: card.bleed - card.frostOrigin.x; y: card.bleed - card.frostOrigin.y
            width: card.frostSize.width; height: card.frostSize.height
            source: card.frostSource
            asynchronous: true
            fillMode: Image.PreserveAspectCrop
            sourceSize: Qt.size(Math.max(16, Math.round(card.frostSize.width / 24)), Math.max(9, Math.round(card.frostSize.height / 24)))
            smooth: true
        }
    }
    Item {
        id: maskItem
        visible: false
        layer.enabled: true
        width: frostBox.width; height: frostBox.height
        // The mask reads only the alpha, so any opaque colour does: the theme's ground at full strength.
        Rectangle { x: card.bleed; y: card.bleed; width: card.width; height: card.height; radius: card.radius; color: Qt.rgba(Style.ground.r, Style.ground.g, Style.ground.b, 1) }
    }
    MultiEffect {
        x: -card.bleed; y: -card.bleed
        width: frostBox.width; height: frostBox.height
        source: frostBox
        maskEnabled: true
        maskSource: maskItem
        blurEnabled: true
        blur: 1.0
        blurMax: 48
        saturation: -0.6
        brightness: Style.dark ? -0.08 : 0.04
        opacity: card.frosted ? 1 : 0
        autoPaddingEnabled: false
    }
    Rectangle {
        anchors.fill: parent
        radius: card.radius
        // On the frost the theme's glass tint; with no copy a denser ground so text keeps its contrast.
        color: card.frosted ? Style.glassTint : Qt.rgba(Style.ground.r, Style.ground.g, Style.ground.b, 0.9)
    }
    // A calm surface under the text: the theme's ground over the frost, so small text keeps AA contrast whatever
    // the wallpaper does behind it.
    Rectangle {
        anchors.fill: parent
        radius: card.radius
        visible: card.frosted
        color: Qt.rgba(Style.ground.r, Style.ground.g, Style.ground.b, Style.dark ? 0.42 : 0.5)
    }
    Rectangle {
        anchors.fill: parent
        radius: card.radius
        gradient: Gradient {
            GradientStop { position: 0.0; color: Style.glassVeil }
            GradientStop { position: 1.0; color: Qt.rgba(Style.glassVeil.r, Style.glassVeil.g, Style.glassVeil.b, Style.glassVeil.a * 0.3) }
        }
    }
    Rectangle {
        height: 1; y: 1
        x: card.radius * 0.6
        width: Math.max(0, card.width - card.radius * 1.2)
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 0.5; color: Style.glassHighlight }
            GradientStop { position: 1.0; color: "transparent" }
        }
    }
    Rectangle {
        anchors.fill: parent
        radius: card.radius
        color: "transparent"
        border.width: card.activeFocus ? 2 : Math.max(1, Style.borderWidth)
        border.color: card.activeFocus ? Style.focusRing : Style.glassStroke
    }

    Label {
        id: titleText
        role: "title"
        text: card.title
        x: card.pad; y: card.pad - 2
        width: card.width - 2 * card.pad - trailingText.implicitWidth - 8
        Accessible.ignored: true
    }
    Label {
        id: trailingText
        role: "caption"
        text: card.trailing
        anchors.right: parent.right; anchors.rightMargin: card.pad
        anchors.baseline: titleText.baseline
        Accessible.ignored: true
    }
    Item {
        id: body
        x: card.pad
        y: titleText.y + titleText.height + Math.round(14 * card.s)
        width: card.width - 2 * card.pad
        height: childrenRect.height
    }
}
