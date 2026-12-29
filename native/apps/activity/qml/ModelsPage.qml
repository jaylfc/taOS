// SPDX-License-Identifier: AGPL-3.0-or-later
// Models: what is in memory, and what the models have been doing.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Activity 1.0
import "ModelWords.js" as ModelWords

PageScroll {
    id: page
    objectName: "page_models"
    property var eng
    property var feed
    title: qsTr("Models")

    function detail(m) {
        const p = [ModelWords.doing(m, page.feed.states, page.eng.now)]
        if (m.backend && p[0].indexOf(m.backend) < 0) p.push(m.backend)
        if (m.ram_mb > 0) p.push(qsTr("%1 memory").arg(Fmt.mb(m.ram_mb)))
        if (m.vram_mb > 0) p.push(qsTr("%1 graphics memory").arg(Fmt.mb(m.vram_mb)))
        return p.filter(function (s) { return s !== "" }).join(", ")
    }

    TaosText {
        text: qsTr("In memory now (%1)").arg(page.eng.loadedModels.length)
        visible: page.eng.lines.models !== ""
        font.pixelSize: Look.title; font.weight: Font.DemiBold
        Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
    }
    TaosText {
        visible: page.eng.lines.models !== "" && page.eng.loadedModels.length === 0
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        color: Look.textSecondary
        text: qsTr("No models currently loaded. Backends report here when they hold a model in memory, on the controller or any cluster worker.")
        Accessible.ignored: false; Accessible.role: Accessible.StaticText; Accessible.name: text
    }
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 0
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Loaded models")
        Repeater {
            model: page.eng.loadedModels
            WorkRow {
                required property var modelData
                name: modelData.name
                line: page.detail(modelData)
                figure: modelData.size_mb > 0 ? Fmt.mb(modelData.size_mb) : ""
            }
        }
    }
    ModelActivityPanel {
        eng: page.eng
        feed: page.feed
        nowSec: page.eng.now
        compact: page.width < 620
        listHeight: page.phone ? 420 : 340
        Layout.fillWidth: true
        Layout.topMargin: Look.space4
    }
}
