// SPDX-License-Identifier: AGPL-3.0-or-later
// The side column: the five sections, each with one live line.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import "ModelWords.js" as ModelWords

SideList {
    id: side
    property var eng
    property var feed
    property string current: "now"
    signal chosen(string page)
    title: qsTr("Activity")
    searchable: false

    readonly property int answering: ModelWords.answering(eng.loadedModels, feed.states, eng.now)
    readonly property string modelsLine: {
        const base = eng.lines.models || ""
        return base !== "" && answering > 0 ? qsTr("%1, %2 answering").arg(base).arg(answering) : base
    }

    component Section: PersonRow {
        property string page: ""
        property string hue: "grey"
        objectName: "side_" + page
        Layout.fillWidth: true
        agentColor: Look.fillHue(hue)
        selected: side.current === page
        onClicked: side.chosen(page)
        Keys.onUpPressed: { const p = nextItemInFocusChain(false); if (p && p.parent === parent) p.forceActiveFocus(Qt.BacktabFocusReason) }
        Keys.onDownPressed: { const n = nextItemInFocusChain(true); if (n && n.parent === parent) n.forceActiveFocus(Qt.TabFocusReason) }
    }

    Section { page: "now"; wrapWords: true; hue: "blue"; glyph: "bolt"; name: qsTr("Now"); status: qsTr("Everything on %1").arg(side.eng.controllerLabel) }
    Section { page: "models"; hue: "purple"; glyph: "cpu"; name: qsTr("Models"); status: side.modelsLine }
    Section { page: "jobs"; hue: "orange"; glyph: "play"; name: qsTr("Jobs"); status: side.eng.lines.jobs || ""
              visible: side.eng.hasScheduler }
    Section { page: "devices"; hue: "teal"; glyph: "server"; name: qsTr("Devices"); status: side.eng.lines.devices || "" }
    Section { page: "programs"; hue: "grey"; glyph: "list"; name: qsTr("Programs"); status: side.eng.lines.programs || "" }
    Item { Layout.fillHeight: true }
}
