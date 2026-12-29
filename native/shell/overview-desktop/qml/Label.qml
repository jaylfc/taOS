// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Window
import Taos.OverviewDesktop

// Text on the board in one of a few roles, every value from the theme.
//   body (default), title (card title), secondary, caption (small, dim), data (numbers, tabular), hero (the clock)
Text {
    property string role: "body"
    // Large outputs (ultrawide, 4K) are read from further away: everything grows, up to 1.3 times.
    readonly property real zoom: Math.max(1, Math.min(1.25, Math.min(Window.width / 2560, Window.height / 880)))
    readonly property int base: Math.round(Style.fontSize * zoom)
    color: role === "secondary" || role === "caption" ? Style.textSecondary : Style.text
    font.family: role === "data" || role === "hero" ? Style.fontDataStack : role === "title" ? Style.fontDisplayStack : Style.fontStack
    font.pixelSize: role === "hero" ? Math.round(base * 4.6)
                  : role === "title" ? base + 2
                  : role === "caption" ? Math.max(11, base - 2)
                  : base
    font.weight: role === "hero" ? Font.Light : role === "title" ? Font.DemiBold : Font.Normal
    font.letterSpacing: role === "title" && Style.upperTitles ? Style.titleTracking : 0
    font.capitalization: role === "title" && Style.upperTitles ? Font.AllUppercase : Font.MixedCase
    font.features: role === "data" || role === "hero" ? { "tnum": 1 } : ({})
    elide: Text.ElideRight
    renderType: role === "hero" ? Text.QtRendering : Text.NativeRendering
    textFormat: Text.PlainText
    Accessible.role: Accessible.StaticText
    Accessible.name: text
}
