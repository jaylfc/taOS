// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Controls.Basic as C
import Taos.Style 1.0

// The one button style for the whole wizard (msg 10125 item 3). `kind`:
// "primary" (the default) = the one filled accent action, "secondary" = quiet
// (transparent, hairline outline). Same radius (10) and height (40) everywhere,
// so no page shows a flat light-grey block next to a different one.
C.Button {
    id: btn
    TouchTarget {}
    property string kind: "primary"
    implicitHeight: 40
    leftPadding: 18
    rightPadding: 18
    contentItem: Txt {
        text: btn.text
        color: !btn.enabled ? TaosStyle.textTertiary
             : btn.kind === "primary" ? TaosStyle.accentText
             : TaosStyle.text
        font.pixelSize: TaosStyle.bodySize
        font.weight: Font.DemiBold
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
    }
    background: Rectangle {
        radius: 10
        color: !btn.enabled ? TaosStyle.track
             : btn.kind === "primary" ? (btn.down ? Qt.darker(TaosStyle.accent, 1.18) : TaosStyle.accent)
             : (btn.down ? TaosStyle.raised : "transparent")
        border.width: btn.kind === "secondary" ? 1 : 0
        border.color: btn.visualFocus ? TaosStyle.focusRing : TaosStyle.hairline
        Behavior on color { ColorAnimation { duration: TaosStyle.reduceMotion ? 0 : 120 } }
    }
}
