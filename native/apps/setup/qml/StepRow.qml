// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Style 1.0

// The step row: the same steps as a horizontal row on phone width (no side
// rail). Same completion marks as the rail (msg 10125 item 5).
Item {
    id: row
    height: 56
    signal goTo(string page)
    property string activePage
    property string role: ""

    readonly property var steps: {
        var s = [
            { id: "welcome", label: qsTr("Welcome") },
            { id: "role", label: qsTr("Machine") }
        ];
        if (row.role === "join" || row.activePage === "join")
            s.push({ id: "join", label: qsTr("Connect") });
        s.push({ id: "account", label: qsTr("Account") });
        return s;
    }

    function indexOfStep(stepId) {
        for (var i = 0; i < steps.length; i++) {
            if (steps[i].id === stepId) return i;
        }
        return -1;
    }

    function isCompleted(stepId) {
        if (row.activePage === "done") return true;
        var mine = row.indexOfStep(stepId);
        var now = row.indexOfStep(row.activePage);
        return mine >= 0 && now >= 0 && mine < now;
    }

    RowLayout {
        anchors { fill: parent; leftMargin: 16; rightMargin: 16 }
        spacing: 6
        Repeater {
            model: row.steps
            delegate: Item {
                required property var modelData
                required property int index
                readonly property bool current: row.activePage === modelData.id
                readonly property bool completed: row.isCompleted(modelData.id)
                Layout.fillWidth: true
                height: 36
                Rectangle {
                    anchors.fill: parent
                    radius: 8
                    color: current ? TaosStyle.selection : "transparent"
                }
                RowLayout {
                    anchors.centerIn: parent
                    spacing: 6
                    Rectangle {
                        width: 18; height: 18; radius: 9
                        color: current || completed ? TaosStyle.accent : TaosStyle.track
                        Txt {
                            anchors.centerIn: parent
                            objectName: "rowStepCheck-" + modelData.id
                            visible: completed
                            text: "\u2713"
                            font.pixelSize: 10
                            font.weight: Font.Bold
                            color: TaosStyle.accentText
                        }
                        Txt {
                            anchors.centerIn: parent
                            visible: !completed
                            text: String(index + 1)
                            font.pixelSize: 11
                            color: current ? TaosStyle.accentText : TaosStyle.textSecondary
                        }
                    }
                    Txt {
                        text: modelData.label
                        font.pixelSize: TaosStyle.smallSize
                        color: current ? TaosStyle.text : TaosStyle.textSecondary
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: row.goTo(modelData.id)
                    TouchTarget {}
                }
                Accessible.role: Accessible.Button
                Accessible.name: modelData.label
            }
        }
    }
}