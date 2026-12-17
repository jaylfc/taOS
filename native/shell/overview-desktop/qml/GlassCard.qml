// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Window
import QtQuick.Effects
import Taos.OverviewDesktop

// One widget's frame: frosted glass cut from the blurred wallpaper copy (the greeter's GlassPanel recipe),
// the theme's glass tint, veil, highlight and hairline, a soft shadow; a title row and the widget's content.
// Accessible as a group named after the title whose description is the widget's text summary (BoardState),
// so a screen reader and an agent read the same words.
FocusScope {
    id: card
    property string widgetId: ""
    property string title: ""
    property string summary: ""
    property string trailing: ""          // small text at the right of the title row
    property Item backdrop: null          // the blurred wallpaper item (null: solid tint)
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

    ShaderEffectSource {
        id: crop
        visible: false
        sourceItem: card.backdrop
        sourceRect: card.backdrop ? card.mapToItem(card.backdrop, 0, 0, card.width, card.height) : Qt.rect(0, 0, 1, 1)
        textureSize: Qt.size(Math.max(1, card.width), Math.max(1, card.height))
        live: true
    }
    Item {
        id: maskItem
        visible: false
        layer.enabled: true
        width: card.width; height: card.height
        Rectangle { anchors.fill: parent; radius: card.radius; color: "black" }
    }
    MultiEffect {
        anchors.fill: parent
        source: card.backdrop ? crop : maskItem
        maskEnabled: card.backdrop !== null
        maskSource: maskItem
        opacity: card.backdrop ? 1 : 0
        shadowEnabled: Style.shadowStrength > 0
        shadowColor: "black"
        shadowOpacity: Math.min(1, (Style.dark ? 0.34 : 0.22) * Style.shadowStrength)
        shadowBlur: 1.0
        shadowVerticalOffset: Math.round(8 * card.s)
        autoPaddingEnabled: true
    }
    Rectangle {
        anchors.fill: parent
        radius: card.radius
        // On the blurred copy the theme's glass tint; with no copy a denser ground so text keeps its contrast.
        color: card.backdrop ? Style.glassTint : Qt.rgba(Style.ground.r, Style.ground.g, Style.ground.b, 0.9)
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
