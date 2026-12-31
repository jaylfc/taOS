// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Bar

// "Appearance": Dark, Light or Auto, the theme swatches and the window buttons. A click, or Enter or
// Space on the focused choice, applies it live and saves it; the choice is spoken
// ("Theme: Graphite + Ice, dark"). Left and Right move within a group.
Column {
    id: sec
    width: parent ? parent.width : 320
    spacing: 8
    readonly property string fontFamily: Theme.fontStack

    SectionLabel { text: qsTr("Appearance") }
    Choice {
        label: qsTr("Appearance")
        namePrefix: "appearance_"
        options: Themes.modes.map(function (m) { return { value: m.id, label: m.label } })
        current: { const a = Themes.modes.filter(function (m) { return m.current }); return a.length ? a[0].id : "" }
        onPicked: function (v) { Themes.setMode(v) }
    }
    PanelNote { visible: Themes.mode === "auto"; text: qsTr("Light from 07:00 to 19:00, dark otherwise.") }
    Item { width: 1; height: 4 }
    Flow {
        id: chipFlow
        width: parent.width
        spacing: 6
        Repeater {
            model: Themes.themes
            delegate: SwatchChip {
                required property var modelData
                width: Math.floor((chipFlow.width - 2 * chipFlow.spacing) / 3)
                name: modelData.name
                description: modelData.description
                swatches: modelData.swatches
                checked: modelData.current
                onActivated: Themes.setTheme(modelData.id)
            }
        }
    }
    SectionLabel { text: qsTr("Palette") }
    Flow {
        id: paletteFlow
        width: parent.width
        spacing: 6
        Repeater {
            model: Themes.palettes
            delegate: SwatchChip {
                required property var modelData
                width: Math.floor((paletteFlow.width - 2 * paletteFlow.spacing) / 3)
                name: modelData.name
                description: ""
                swatches: modelData.swatches
                checked: modelData.current
                onActivated: Themes.setPalette(modelData.id)
            }
        }
    }
    // Choices the showing theme offers (its accent, for example): one control each.
    Repeater {
        model: Themes.options
        delegate: Column {
            id: option
            required property var modelData
            width: sec.width
            spacing: 8
            SectionLabel { text: option.modelData.label }
            Choice {
                label: option.modelData.label
                namePrefix: "option_" + option.modelData.key + "_"
                options: option.modelData.choices.map(function (c) {
                    return { value: c.id, label: c.label, name: c.available ? c.label : qsTr("%1, not available on this system yet").arg(c.label) }
                })
                current: { const a = option.modelData.choices.filter(function (c) { return c.current }); return a.length ? a[0].id : "" }
                onPicked: function (v) { Themes.chooseOption(option.modelData.key, v) }
            }
        }
    }
    Text {
        visible: Themes.notes.length > 0
        width: parent.width
        leftPadding: 4; rightPadding: 4; topPadding: 4
        wrapMode: Text.WordWrap
        text: Themes.notes.join("\n")
        color: Theme.warning
        font.family: sec.fontFamily; font.pixelSize: 11
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    SectionLabel { text: qsTr("Window buttons") }
    Choice {
        label: qsTr("Window buttons")
        namePrefix: "buttons_"
        options: [{ value: "left", label: qsTr("Left") }, { value: "right", label: qsTr("Right") }, { value: "theme", label: qsTr("Theme") }]
        current: Themes.windowButtonsChoice
        onPicked: function (v) { Themes.setWindowButtons(v) }
    }
    Item { width: 1; height: 4 }
    // Spoken, not shown.
    Item { id: live; width: 1; height: 1; Accessible.role: Accessible.StaticText; Accessible.name: "" }
    Connections { target: Themes; function onAnnounce(t) { MenuHost.announce(live, t) } }
}
