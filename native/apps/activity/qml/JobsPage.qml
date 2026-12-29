// SPDX-License-Identifier: AGPL-3.0-or-later
// Jobs: the scheduler's counters, what it can run on, and the recent jobs.
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0
import Taos.Activity 1.0

PageScroll {
    id: page
    objectName: "page_jobs"
    property var eng
    title: qsTr("Jobs")

    readonly property var st: eng.scheduler
    readonly property var machines: st.resources || []
    readonly property var tiers: ["GPU", "NPU", "CPU", "CLUSTER"]
    // The controller sends the tier as 0..3; accept the names too.
    function tierIndex(t) { return typeof t === "number" ? t : tiers.indexOf(String(t).toUpperCase()) }
    function resourceLabel(r) {
        const kind = ["gpu", "npu", "cpu"][tierIndex(r.tier)]
        const hw = kind ? Fmt.hardwareLabel(kind, eng.hardware) : ""
        return hw || r.name
    }
    function statusTone(s) { return s === "complete" ? "success" : s === "running" ? "accent" : s === "error" ? "danger" : s === "rejected" ? "warning" : "neutral" }

    TaosText {
        visible: !page.eng.hasScheduler
        text: qsTr("%1 has no job scheduler.").arg(page.eng.controllerLabel)
        color: Look.textSecondary
    }
    Flow {
        visible: page.eng.hasScheduler
        Layout.fillWidth: true
        spacing: Look.space6
        Repeater {
            model: [
                { k: qsTr("submitted"), key: "submitted", c: Look.text },
                { k: qsTr("completed"), key: "completed", c: Look.text },
                { k: qsTr("active"), key: "active", c: Look.text },
                { k: qsTr("rejected"), key: "rejected", c: Look.warning },
                { k: qsTr("errors"), key: "errors", c: Look.danger }
            ]
            Column {
                required property var modelData
                readonly property var n: page.st[modelData.key]
                visible: n !== undefined
                Accessible.role: Accessible.StaticText
                Accessible.name: n + " " + modelData.k
                TaosText { text: parent.n === undefined ? "" : parent.n; tabular: true
                           font.pixelSize: Look.heading; font.weight: Font.DemiBold
                           color: parent.n > 0 ? parent.modelData.c : Look.text }
                TaosText { text: parent.modelData.k; font.pixelSize: Look.small; color: Look.textTertiary }
            }
        }
    }
    Repeater {
        model: page.eng.hasScheduler ? page.machines : []
        Panel {
            id: res
            required property var modelData
            readonly property var caps: modelData.capabilities || []
            readonly property var could: (modelData.potential_capabilities || []).filter(function (x) { return caps.indexOf(x) < 0 })
            Accessible.role: Accessible.Grouping
            Accessible.name: page.resourceLabel(modelData)
            RowLayout {
                spacing: Look.space2
                Chip { text: page.tiers[page.tierIndex(res.modelData.tier)] || "?" }
                TaosText { text: page.resourceLabel(res.modelData); font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight }
                TaosText { text: qsTr("%1 active, %2 slots").arg(res.modelData.in_flight).arg(res.modelData.concurrency)
                           font.pixelSize: Look.small; color: Look.textSecondary }
            }
            TaosText {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                font.pixelSize: Look.small; color: Look.textTertiary
                text: [page.eng.controllerLabel, res.modelData.platform,
                       [res.modelData.runtime, res.modelData.runtime_version].filter(function (s) { return !!s }).join(" ")]
                      .filter(function (s) { return !!s }).join(", ")
            }
            Flow {
                Layout.fillWidth: true; spacing: Look.space1 + 2
                Repeater { model: res.caps; Chip { required property var modelData; text: modelData; tone: "success" } }
            }
            Flow {
                visible: res.could.length > 0
                Layout.fillWidth: true; spacing: Look.space1 + 2
                TaosText { text: qsTr("Could also run:"); font.pixelSize: Look.small; color: Look.textTertiary }
                Repeater { model: res.could; Chip { required property var modelData; text: modelData
                                                    accessibleName: qsTr("Potential capability: %1").arg(modelData) } }
            }
        }
    }
    TaosText {
        visible: page.eng.tasks.length > 0
        text: qsTr("Recent jobs")
        font.pixelSize: Look.title; font.weight: Font.DemiBold
        Accessible.ignored: false; Accessible.role: Accessible.Heading; Accessible.name: text
    }
    ListView {
        id: tasks
        visible: page.eng.tasks.length > 0
        Layout.fillWidth: true
        Layout.preferredHeight: contentHeight
        interactive: false
        activeFocusOnTab: true
        keyNavigationEnabled: true
        model: page.eng.tasks
        Accessible.role: Accessible.List
        Accessible.name: qsTr("Recent jobs")
        delegate: Rectangle {
            id: task
            required property var modelData
            required property int index
            readonly property bool timed: modelData.elapsed_seconds !== null && modelData.elapsed_seconds !== undefined
            width: ListView.view.width
            implicitHeight: page.width < 620 ? 46 : 32
            radius: Look.radiusControl
            color: tasks.activeFocus && tasks.currentIndex === index ? Look.selection : "transparent"
            Accessible.role: Accessible.ListItem
            Accessible.name: [modelData.status, modelData.capability, modelData.resource || "", modelData.submitter || "",
                              timed ? qsTr("%1 s").arg(Number(modelData.elapsed_seconds).toFixed(1)) : ""]
                             .filter(function (s) { return s !== "" }).join(", ")
            readonly property bool narrow: page.width < 620
            GridLayout {   // wide: one line in columns; narrow: state, job and time above who and where
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
                columns: task.narrow ? 3 : 5
                columnSpacing: Look.space3
                rowSpacing: 0
                Item {
                    Layout.row: 0; Layout.column: 0; Layout.preferredWidth: 84; implicitHeight: 20
                    Chip { text: task.modelData.status; tone: page.statusTone(task.modelData.status) }
                }
                TaosText { text: task.modelData.capability; font.pixelSize: Look.small; elide: Text.ElideRight
                           Layout.row: 0; Layout.column: 1; Layout.preferredWidth: 140; Layout.fillWidth: task.narrow }
                TaosText { text: task.narrow ? [task.modelData.submitter, task.modelData.resource].filter(function (s) { return !!s }).join(", ")
                                             : task.modelData.resource || ""
                           font.pixelSize: Look.small; color: Look.textSecondary; elide: Text.ElideRight
                           Layout.row: task.narrow ? 1 : 0; Layout.column: task.narrow ? 1 : 2; Layout.columnSpan: task.narrow ? 2 : 1
                           Layout.preferredWidth: 160; Layout.fillWidth: task.narrow }
                TaosText { visible: !task.narrow; text: task.modelData.submitter || ""; font.pixelSize: Look.small; color: Look.textTertiary
                           Layout.row: 0; Layout.column: 3; Layout.fillWidth: true; elide: Text.ElideRight }
                TaosText { text: task.timed ? qsTr("%1 s").arg(Number(task.modelData.elapsed_seconds).toFixed(1)) : ""
                           font.pixelSize: Look.small; color: Look.textTertiary; horizontalAlignment: Text.AlignRight
                           Layout.row: 0; Layout.column: task.narrow ? 2 : 4; Layout.preferredWidth: 56 }
            }
        }
    }
}
