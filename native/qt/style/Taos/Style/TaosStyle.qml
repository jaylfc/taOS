// SPDX-License-Identifier: AGPL-3.0-or-later
pragma Singleton
import QtQuick
import Taos 1.0

// Style tokens for native taOS apps. The colours come from the shell's own
// `Style` (native/shell/common: Theme + Style, the person's theme from
// ~/.config/taos/appearance.json), exposed as `Taos.style`. Every property
// follows a live theme or mode switch. The literals are only the fallback
// (graphite, dark) when no theme could be loaded at all.
QtObject {
    readonly property QtObject s: Taos.style
    readonly property color ground: s ? s.ground : "#181A1F"
    readonly property color text: s ? s.text : "#ECEEF2"
    readonly property color textSecondary: s ? s.textSecondary : "#A6ACB8"
    readonly property color textTertiary: s ? s.textTertiary : "#A0A7B5"
    readonly property color accent: s ? s.accent : "#6EA8FE"
    readonly property color warning: s ? s.warning : "#E2B15B"
    readonly property color danger: s ? s.danger : "#EB7B73"
    readonly property color stroke: s ? s.stroke : "#14FFFFFF"
    // Explicit surfaces and the optional tokens of a theme package; a theme that
    // lacks them gets them derived from ground and text (as before).
    readonly property color surface: s ? s.surface : Qt.tint(ground, Qt.rgba(text.r, text.g, text.b, 0.05))
    readonly property color raised: s ? s.raised : Qt.tint(ground, Qt.rgba(text.r, text.g, text.b, 0.09))
    readonly property color hairline: s ? s.hairline : stroke
    readonly property color accentText: s ? s.accentText : (dark ? "#111318" : "#FFFFFF")
    readonly property color ok: s ? s.ok : (dark ? "#62C58E" : "#1E8E54")
    readonly property color series1: s ? s.series1 : accent
    readonly property color series2: s ? s.series2 : Qt.rgba(text.r, text.g, text.b, 0.5)
    readonly property color selection: s ? s.selection : Qt.rgba(accent.r, accent.g, accent.b, 0.16)
    readonly property color focusRing: s ? s.focusRing : accent
    readonly property color live: s ? s.live : accent
    readonly property color track: s ? s.track : Qt.rgba(text.r, text.g, text.b, 0.08)
    readonly property color scrollbar: s ? s.scrollbar : Qt.rgba(text.r, text.g, text.b, 0.25)
    // Frosted glass, as the shell paints it (blur needs a compositor that provides it).
    readonly property color glassTint: s ? s.glassTint : "#8521242B"
    readonly property color glassStroke: s ? s.glassStroke : "#3DECEEF2"
    readonly property color glassVeil: s ? s.glassVeil : "#1CECEEF2"
    readonly property color glassHighlight: s ? s.glassHighlight : "#38ECEEF2"
    readonly property color scrim: s ? s.scrim : "#59181A1F"
    readonly property real blurRadius: s ? s.blurRadius : 64
    readonly property bool dark: s ? s.dark : true
    readonly property bool reduceMotion: s ? s.reduceMotion : false

    // Which side the window buttons are on: "left" (default) or "right", from the theme and the person's choice.
    readonly property string windowButtons: s && s.windowButtons !== undefined ? s.windowButtons : "left"

    readonly property int spacing: 12
    readonly property int radius: 14
    readonly property int bodySize: 14
    readonly property int smallSize: 12     // notes, captions, labels over a value
    readonly property int figureSize: 16    // a number that is the point of the row (battery level)
    readonly property int titleSize: 18

    // Touch: in a compact (phone) window every small control answers to at least minHit px (TouchTarget.qml).
    // The one place that decides "compact"; bind it to the shell's form factor when apps can read that.
    readonly property int compactWidth: 720
    readonly property int minHit: 44
    function isCompact(w) { return w > 0 && w < compactWidth }

    // The reach above is invisible and follows the width. The visible room it needs (spacing, taller items) is for
    // a phone only: narrow AND run as the phone runs apps (Taos::phoneChrome). A narrow desktop window looks as
    // it always did. No signal, or no `PhoneChrome` in this engine, means not a phone.
    readonly property bool onPhone: typeof PhoneChrome !== "undefined" && PhoneChrome.on === true
    function phoneRoom(w) { return onPhone && isCompact(w) }
}
