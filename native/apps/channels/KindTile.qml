// SPDX-License-Identifier: AGPL-3.0-or-later
import Taos.Apps 1.0
import "kinds.js" as Kinds

// The round tile of a kind of channel (see kinds.js).
Avatar {
    objectName: "kindTile"
    property string kind: ""
    filled: true
    name: kind
    glyph: Kinds.glyph(kind)
}
