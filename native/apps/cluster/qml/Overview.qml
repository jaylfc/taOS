// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos 1.0
import Taos.Style 1.0
import Taos.Apps 1.0

// Overview: one health sentence, machine tiles, the "needs you" list and moves
// in progress. Read only.
ColumnLayout {
    id: root
    property var engine
    property bool compact: false
    Layout.fillWidth: true
    Layout.fillHeight: true
    spacing: Look.space4

    function healthSentence()
    {
        let n = 0, online = 0;
        for (let i = 0; i < engine.model.count; i++) {
            const r = engine.model.get(i);
            n++;
            if (r.online === true) online++;
        }
        if (n === 0) return qsTr("No machines yet");
        if (online === n) return qsTr("All %1 machines online").arg(n);
        return qsTr("%1 of %2 machines online").arg(online).arg(n);
    }

    // Loading skeletons shaped like the result.
    Column {
        objectName: "clusterSkeleton"
        visible: engine.loading && !engine.loaded
        anchors.centerIn: parent
        spacing: Look.space3
        Accessible.role: Accessible.StaticText
        Accessible.name: qsTr("Loading cluster")
        Repeater { model: 3; delegate: Row { spacing: 12; Skeleton { width: 200; height: 16 }; Skeleton { width: 110; height: 16 } } }
    }

    // Empty cluster.
    EmptyState {
        objectName: "clusterEmpty"
        visible: engine.loaded && engine.model.count === 0 && engine.errorText === ""
        anchors.centerIn: parent
        glyph: "server"
        title: qsTr("No machines")
        detail: qsTr("Pair a machine by address and PIN to see it here.")
    }

    // Error: inline, plain words, what to do.
    ColumnLayout {
        objectName: "clusterError"
        visible: engine.errorText !== "" && !engine.loaded
        anchors.centerIn: parent
        spacing: Look.space3
        EmptyState { Layout.fillWidth: true; glyph: "alert"; tone: "danger"; title: qsTr("Could not reach the cluster"); detail: engine.errorText }
        TaosButton { Layout.alignment: Qt.AlignHCenter; text: qsTr("Try again"); onClicked: engine.refresh() }
    }

    ColumnLayout {
        objectName: "clusterContent"
        visible: engine.loaded && engine.model.count > 0 && engine.errorText === ""
        Layout.fillWidth: true
        spacing: Look.space4

        TaosText {
            text: root.healthSentence()
            font.pixelSize: Look.bodyLarge
            font.weight: Font.DemiBold
            Layout.alignment: Qt.AlignHCenter
            Accessible.role: Accessible.StaticText
            Accessible.name: text
        }

        Flow {
            objectName: "machineTiles"
            Layout.fillWidth: true
            spacing: Look.space4
            Repeater {
                model: engine.model
                delegate: MachineTile {
                    name: model.name
                    status: model.status
                    kind: model.kind
                    online: model.online === true
                    asOf: model.asOf
                    compact: root.compact
                    Layout.fillWidth: true
                }
            }
        }

        // Needs you.
        ColumnLayout {
            Layout.fillWidth: true
            spacing: Look.space2
            SectionHeader { title: qsTr("Needs you"); Layout.fillWidth: true }
            ListView {
                objectName: "needsYou"
                Layout.fillWidth: true
                implicitHeight: 200
                model: [
                    { text: qsTr("Desktop is waiting to be unlocked"), tone: "warning", glyph: "lock" },
                    { text: qsTr("A move is paused: Desktop to Laptop"), tone: "warning", glyph: "clock" }
                ]
                delegate: RowLayout {
                    spacing: Look.space3
                    Glyph { name: modelData.glyph; size: 16; color: Look.textSecondary }
                    TaosText { text: modelData.text; font.pixelSize: Look.body; Layout.fillWidth: true }
                }
            }
        }
    }
}
