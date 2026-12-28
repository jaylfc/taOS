// SPDX-License-Identifier: AGPL-3.0-or-later
// The phone's one line about the controller.
import QtQuick
import Taos.Apps 1.0
import "Words.js" as Words

TaosText {
    property var eng
    readonly property var cpu: eng.activity.cpu || ({})
    readonly property real mb: eng.hardware.ram_mb > 0 ? eng.hardware.ram_mb : (eng.activity.memory || ({})).total_mb || 0
    text: Words.join([eng.controllerLabel, cpu.cores && cpu.cores.length ? qsTr("%1 cores").arg(cpu.cores.length) : "",
                      mb > 0 ? qsTr("%1 GB memory").arg(Math.round(mb / 1024)) : ""])
    color: Look.textSecondary
    wrapMode: Text.Wrap
    Accessible.ignored: false
    Accessible.role: Accessible.StaticText
    Accessible.name: text
}
