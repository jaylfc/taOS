// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// A line of words on a page, outside the groups: an error, a warning or a state. `alert` announces it.
BodyText {
    property string tone: "neutral"     // neutral | success | warning | danger
    property bool alert: tone === "danger"
    width: parent ? parent.width : 400
    leftPadding: 4
    rightPadding: 4
    visible: text.length > 0
    color: Look.tone(tone)
    font.pixelSize: Look.line
    Accessible.role: alert ? Accessible.AlertMessage : Accessible.StaticText
    Accessible.name: text
}
