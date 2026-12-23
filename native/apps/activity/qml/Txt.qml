// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Style 1.0

// Text with the app's defaults: Inter and the theme colour. `tabular` gives figures one width, for numbers only:
// on words it spreads the hyphens apart.
Text {
    font.family: Pal.family
    font.pixelSize: 13
    property bool tabular: false
    font.features: tabular ? ({ "tnum": 1 }) : ({})
    color: TaosStyle.text
    renderType: Text.QtRendering
    elide: Text.ElideRight
}
