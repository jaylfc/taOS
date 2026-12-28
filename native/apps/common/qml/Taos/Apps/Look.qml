// SPDX-License-Identifier: AGPL-3.0-or-later
pragma Singleton
import QtQuick
import Taos 1.0
import Taos.Style 1.0

// The look of the first-party native apps: Taos.Style's tokens (the shell's own
// theme) plus the few derived values the apps need, one type scale and the
// motion numbers. Nothing here is a second theme: it follows TaosStyle, so a
// theme change and dark/light reach every app together.
QtObject {
    readonly property QtObject s: Taos.style

    // Inter is the taOS face; the generic family is the fallback when it is not installed.
    readonly property string family: "Inter"
    readonly property string monoFamily: "monospace"   // ids, ports and firmware versions
    readonly property bool dark: TaosStyle.dark
    readonly property color ground: TaosStyle.ground
    readonly property color text: TaosStyle.text
    readonly property color textSecondary: TaosStyle.textSecondary
    readonly property color textTertiary: TaosStyle.textTertiary
    readonly property color accent: TaosStyle.accent
    readonly property color danger: TaosStyle.danger
    readonly property color warning: TaosStyle.warning
    readonly property color success: TaosStyle.ok
    readonly property color live: TaosStyle.live
    readonly property color selection: TaosStyle.selection      // selected row / chip fill
    readonly property color focusRing: TaosStyle.focusRing
    readonly property color scrollbar: TaosStyle.scrollbar
    readonly property color surface: TaosStyle.surface
    readonly property color raised: TaosStyle.raised
    readonly property color series1: TaosStyle.series1
    readonly property color series2: TaosStyle.series2
    readonly property color hairline: TaosStyle.hairline
    readonly property color hover: Qt.rgba(text.r, text.g, text.b, 0.07)
    readonly property color pressed: Qt.rgba(text.r, text.g, text.b, 0.12)
    readonly property color glassTint: TaosStyle.glassTint
    readonly property color glassVeil: s ? s.glassVeil : (dark ? "#0DFFFFFF" : "#40FFFFFF")
    readonly property color glassStroke: TaosStyle.glassStroke
    // A card that sits on the window: translucent surface so the backdrop shows through.
    readonly property color card: TaosStyle.surface
    readonly property color cardUnread: TaosStyle.raised
    readonly property color field: dark ? "#14161B" : Qt.rgba(text.r, text.g, text.b, 0.06)
    readonly property color accentText: TaosStyle.accentText
    // a control that cannot be used: a flat neutral fill with its own words, never a faded accent
    readonly property color disabledFill: Qt.rgba(text.r, text.g, text.b, dark ? 0.08 : 0.04)
    // the fill of a quiet button or field of the new look: it has to show on a card. A dark theme's raised colour
    // does; a light theme's raised colour is the lighter one, so there it is a step of ink down from the surface.
    readonly property color control: dark ? raised : Qt.tint(surface, Qt.rgba(text.r, text.g, text.b, 0.08))
    readonly property color disabledText: textTertiary
    readonly property color scrim: TaosStyle.scrim

    // The colours of people, agents, groups and labels. Two sets per name: `hue` is for words and dots and changes
    // with light and dark so it stays readable on the ground; `fillHue` is a full disc with `avatarInk` on it.
    readonly property var fills: ({ "purple": "#6D4FD6", "blue": "#1F6FE0", "teal": "#0B7D74", "orange": "#B4570C",
                                    "pink": "#B8377A", "green": "#2B7D3B", "red": "#C4362B", "brown": "#7A5733",
                                    "grey": "#5A6170", "yellow": "#8A6A00" })
    readonly property var hues: dark ? ({ "red": "#FF6B63", "orange": "#FF9F43", "yellow": "#F5CE4B", "green": "#5CCB6B",
                                          "teal": "#45C4B8", "blue": "#5AA2FF", "purple": "#A88BFA", "pink": "#F47FB8",
                                          "brown": "#C09A74", "grey": "#9AA3AE" }) : fills
    function hue(name) { return hues[name] !== undefined ? hues[name] : textSecondary }
    function fillHue(name) { return fills[name] !== undefined ? fills[name] : fills["grey"] }
    readonly property var avatarOrder: ["purple", "blue", "teal", "orange", "pink", "green", "red", "brown"]
    function avatarColor(key) { return fills[avatarOrder[hashOf(key) % avatarOrder.length]] }
    readonly property color avatarInk: "#FFFFFF"
    readonly property color avatarOffline: fills["grey"]

    function tone(name) {
        switch (name) {
        case "success": return success
        case "warning": return warning
        case "error": case "danger": return danger
        case "accent": return accent
        default: return textSecondary
        }
    }
    function tint(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    // A veil of the window ground, for text that sits on artwork: it follows the theme, so a light theme gets a light veil.
    function veil(a) { return Qt.rgba(ground.r, ground.g, ground.b, a) }
    function hashOf(s) { let h = 7; const t = String(s); for (let i = 0; i < t.length; i++) h = (h * 31 + t.charCodeAt(i)) & 0x7fffffff; return h }
    // The fill of a stand-in tile or cover for a name: the text colour at a low strength, one of six, so the
    // fallbacks differ a little from each other and never leave the theme's neutral range.
    function tileFill(name) { return tint(text, 0.07 + (hashOf(name) % 6) * 0.02) }

    // type scale (px)
    // The Store's sizes, from its approved pictures (a block of its own).
    readonly property int storeNarrow: 760          // a narrower window has the header on top, not the side column
    readonly property int storeSide: 272            // the side column
    readonly property int storeGroupHead: 34        // "Yours" over its two rows
    readonly property int storeDevice: 56           // the controller at the foot of the side column
    readonly property int storeGutter: 36           // page sides; storeGutterPhone on a phone
    readonly property int storeGutterPhone: 20
    readonly property int storeTop: 44              // above the hero and an app page
    readonly property int storeShelfGap: 22
    readonly property int storeShelfTitle: 17
    readonly property int storeHeroHeight: 262
    readonly property int storeHeroStacked: 210     // the hero with its cover on top
    readonly property int storeHeroSplit: 640       // narrower than this the hero stacks
    readonly property int storeHeroWords: 392       // the column of words beside the cover
    readonly property int storeHeroPad: 28
    readonly property int storeHeroInset: 24        // the cover's top edge
    readonly property int storeHeroRadius: 24
    readonly property int storeCoverRadius: 14
    readonly property int storeHeroName: 32
    readonly property int storeHeroIcon: 64
    readonly property int storeHeroRowIcon: 48
    readonly property int storeRow: 74              // an app in a list
    readonly property int storeRowIcon: 52
    readonly property int storeRowMin: 420          // a column is added when rows stay at least this wide
    readonly property int storeRowMax: 720
    readonly property int storeIconGap: 14
    readonly property int storeCellPad: 10
    readonly property int storePill: 30             // Get in a row, and a section pill
    readonly property int storePillPad: 26          // a section pill's two sides together
    readonly property int storeBar: 3               // the progress line in a pill
    readonly property int storeBarInset: 5
    readonly property int storeCountRoom: 110       // kept free beside a long section title
    readonly property int storeSkelTitle: 160       // the shapes drawn while the page loads
    readonly property int storeSkelTitleHeight: 20
    readonly property int storeSkelName: 120
    readonly property int storeSkelNameHeight: 14
    readonly property int storeSkelLine: 200
    readonly property int storeSkelLineHeight: 12
    readonly property int storePillMin: 54
    readonly property int storeProgress: 76
    readonly property int storeWebIcon: 56
    readonly property int storeWebCell: 92
    readonly property int storeWebGapMax: 76
    readonly property int storeThemeMin: 230
    readonly property int storeThemeCard: 148
    readonly property int storeAppIcon: 96          // the app page
    readonly property int storeAppIconNarrow: 72
    readonly property int storeAppName: 28
    readonly property int storeHeadSplit: 600       // narrower than this Get goes under the name
    readonly property int storeAppCover: 330
    readonly property int storeAppCoverRadius: 20
    readonly property int storeFact: 44
    readonly property int storeFactMin: 118
    readonly property int storeDetailMax: 1080       // an app page reads badly wider than this
    // a logo sits on a white plate in every theme: it was drawn for a light ground
    readonly property color iconPlate: "#FFFFFF"
    readonly property color iconPlateEdge: "#1A000000"

    readonly property int caption: 11
    readonly property int small: 12
    readonly property int line: 13           // a status line, a button of the new look
    readonly property int sideTitle: 22      // the title of a side column
    readonly property int phoneTitle: 30     // the same on a phone
    readonly property int body: 14
    readonly property int bodyMedium: 14
    readonly property int bodyLarge: 15
    readonly property int title: 15
    readonly property int heading: 20
    readonly property int pageTitle: 24      // a page's title
    readonly property int cardTitle: 16      // the name on a card
    readonly property int display: 34        // the name on a hero

    readonly property int space1: 4          // the 4 px grid: 8 is the unit
    readonly property int space2: 8
    readonly property int space3: 12
    readonly property int space4: 16
    readonly property int space5: 24
    readonly property int space6: 32
    readonly property int contentMax: 2400   // the widest a page's content column grows; wider windows centre it
    readonly property int readWidth: 720    // forms, tabs and feeds: the widest a column of reading or filling in grows
    readonly property int gap: 8
    readonly property int pad: 16
    readonly property int radiusCard: 14
    readonly property int radiusControl: 8
    readonly property int radius8: 8
    readonly property int radius10: 10
    readonly property int radius12: 12
    readonly property int radiusRow: 14
    readonly property int radiusAsk: 24
    readonly property int radiusAskNarrow: 22
    readonly property int sideWidth: 336     // the side column on a desktop
    // The two lines of a chart, the first and the second. Coloured, so they tell apart in every theme (the theme's
    // series tokens are two strengths of the text colour).
    readonly property color chart1: accent
    readonly property color chart2: hue("purple")
    readonly property int sideNarrow: 300    // a side column whose rows are short (Activity)
    // A meter line (Activity): a name, a small chart and a big number.
    readonly property int meterRow: 84
    readonly property int meterName: 178
    readonly property int meterValue: 116
    readonly property int chartHeight: 50
    readonly property int coreHeight: 46
    readonly property int discHead: 64       // the disc beside a page's name
    readonly property int discRow: 36        // the disc of a row
    readonly property int sideShort: 272     // the side column of Settings, as its picture draws it
    readonly property int pageWidth: 700     // a settings page's column
    readonly property int radiusGroup: 20    // a group of setting rows

    // Touch: what "compact" is and how big a target is are Taos.Style's (TaosStyle, TouchTarget.qml).
    readonly property int compactWidth: TaosStyle.compactWidth
    readonly property int minHit: TaosStyle.minHit
    function isCompact(w) { return TaosStyle.isCompact(w) }
    function phoneRoom(w) { return TaosStyle.phoneRoom(w) }

    // motion: zero when the user asked for reduced motion
    readonly property bool reduceMotion: TaosStyle.reduceMotion
    readonly property int fast: reduceMotion ? 0 : 120
    readonly property int base: reduceMotion ? 0 : 200
    readonly property int slow: reduceMotion ? 0 : 320
    readonly property int pulse: reduceMotion ? 0 : 1100
    readonly property int ease: Easing.OutCubic
}
