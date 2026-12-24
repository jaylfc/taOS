// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Window
import Taos.OverviewDesktop

// A small state dot. Never the only signal: every dot sits beside a word.
Rectangle {
    property string state: "ok"     // ok | warning | danger | idle | accent
    property color custom: "transparent"
    readonly property real zoom: Math.max(1, Math.min(1.25, Math.min(Window.width / 2560, Window.height / 880)))
    width: Math.round(8 * Style.spacingFactor * zoom); height: width; radius: width / 2
    color: custom.a > 0 ? custom
         : state === "ok" ? Style.ok : state === "warning" ? Style.warning
         : state === "danger" ? Style.danger : state === "accent" ? Style.accent : Style.textTertiary
    Accessible.ignored: true
}
