// SPDX-License-Identifier: AGPL-3.0-or-later
import Taos.Apps 1.0

// The icon of a channel's state. Always beside the state's word: the shape and the colour only repeat it.
Glyph {
    objectName: "stateGlyph"
    property string stateKey: "unknown"
    size: 16
    stroke: 2
    name: stateKey === "on" ? "check-circle" : stateKey === "off" ? "pause" : stateKey === "attention" ? "alert" : "circle-dashed"
    color: Look.tone(stateKey === "on" ? "success" : stateKey === "attention" ? "warning" : "neutral")
}
