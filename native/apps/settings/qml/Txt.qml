// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Style 1.0

// Text in the app's voice: Inter and theme colours. `tabular` gives figures one width, for numbers only: on
// words it spreads the hyphens apart ("Wi - Fi").
Text {
    color: TaosStyle.text
    font.family: "Inter"
    font.pixelSize: TaosStyle.bodySize
    property bool tabular: false
    font.features: tabular ? ({ "tnum": 1 }) : ({})
    wrapMode: Text.Wrap
    textFormat: Text.PlainText   // never markup: some of what Settings shows comes from plugins and devices
    renderType: Text.NativeRendering
}
