// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// The licence of an asset as a badge. Colour is kept for the two classes a person has to act on: a licence nobody
// stated, and one that limits where the thing may be used. `licenceClass`: free | share-alike | non-commercial |
// unknown.
Chip {
    property string label: ""
    property string licenceClass: "unknown"
    text: label
    tone: licenceClass === "unknown" ? "warning" : licenceClass === "non-commercial" ? "warning" : "neutral"
    glyph: licenceClass === "unknown" ? "alert" : licenceClass === "free" ? "check" : licenceClass === "share-alike" ? "refresh" : "info"
    accessibleName: licenceClass === "unknown" ? qsTr("Licence: none stated")
                  : licenceClass === "free" ? qsTr("Licence: %1, free to use").arg(label)
                  : licenceClass === "share-alike" ? qsTr("Licence: %1, share-alike").arg(label)
                  : qsTr("Licence: %1, free games only").arg(label)
}
