// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import Taos.Apps 1.0

// One row of facts about an app: a small name over a value. A fact nothing is known about is left out.
Flow {
    id: root
    property var entry: ({})
    readonly property bool local: entry.kind === "containerapp" || entry.kind === "desktopplugin" || entry.kind === "webapp"
    readonly property string memory: entry.ramText ? entry.ramText : ""
    readonly property string space: entry.sizeText ? entry.sizeText : ""
    readonly property string runs: entry.kind === undefined || entry.kind === "sysapp" ? "" : local ? qsTr("This computer") : qsTr("Controller")
    readonly property string version: (entry.installedVersion ? entry.installedVersion : entry.version ? entry.version : "")
    readonly property string licence: entry.license ? entry.license : ""
    readonly property string stars: entry.stars > 0 ? Number(entry.stars).toLocaleString(Qt.locale("en_GB"), "f", 0) : ""
    readonly property string source: entry.kind === "sysapp" ? entry.sourceLabel : ""
    readonly property var facts: [
        { id: "source", name: qsTr("From"), value: source },
        { id: "memory", name: qsTr("Memory"), value: memory },
        { id: "space", name: qsTr("Space"), value: space },
        { id: "runs", name: qsTr("Runs on"), value: runs },
        { id: "version", name: qsTr("Version"), value: version },
        { id: "licence", name: qsTr("Licence"), value: licence },
        { id: "stars", name: qsTr("Stars"), value: stars }
    ].filter(f => f.value !== "")
    // equal columns, as many as fit
    readonly property int columns: Math.max(1, Math.min(facts.length, Math.floor(width / Look.storeFactMin)))
    spacing: 0

    StableModel { id: stable; source: root.facts }

    Repeater {
        model: stable.value
        delegate: Item {
            required property var modelData
            objectName: "fact-" + modelData.id
            width: Math.floor(root.width / root.columns)
            height: Math.max(Look.storeFact, words.implicitHeight + Look.space2)
            Accessible.role: Accessible.StaticText
            Accessible.name: modelData.name + ": " + modelData.value
            Column {
                id: words
                width: parent.width - Look.space4
                spacing: 3
                TaosText { width: parent.width; text: modelData.name; elide: Text.ElideRight
                           font.pixelSize: Look.small; color: Look.textTertiary }
                TaosText { width: parent.width; text: modelData.value; wrapMode: Text.WrapAtWordBoundaryOrAnywhere; tabular: true
                           font.weight: Font.DemiBold }
            }
        }
    }
}
