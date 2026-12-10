// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Style 1.0

// The step rail: the first-run steps down the left edge on desktop (msg 10125
// item 5: completed steps carry a check mark, the current one is highlighted,
// and on done every step is complete).
Item {
    id: rail
    height: 64
    signal goTo(string page)
    property string activePage
    property string role: ""

    readonly property var steps: {
        var s = [
            { id: "welcome", label: qsTr("Welcome") },
            { id: "role", label: qsTr("This machine") }
        ];
        if (rail.role === "join" || rail.activePage === "join")
            s.push({ id: "join", label: qsTr("Connect") });
        s.push({ id: "account", label: qsTr("Your account") });
        return s;
    }

    function indexOfStep(stepId) {
        for (var i = 0; i < steps.length; i++) {
            if (steps[i].id === stepId) return i;
        }
        return -1;
    }

    function isCompleted(stepId) {
        if (rail.activePage === "done") return true;
        var mine = rail.indexOfStep(stepId);
        var now = rail.indexOfStep(rail.activePage);
        return mine >= 0 && now >= 0 && mine < now;
    }

    RowLayout {
        anchors { fill: parent; leftMargin: 24; rightMargin: 24 }
        spacing: 8
        Repeater {
            model: rail.steps
            delegate: Item {
                required property var modelData
                required property int index
                readonly property bool current: rail.activePage === modelData.id
                readonly property bool completed: rail.isCompleted(modelData.id)
                Layout.fillWidth: true
                height: 40
                Rectangle {
                    anchors.fill: parent
                    radius: 10
                    color: current ? TaosStyle.selection : "transparent"
                    border.width: current ? 1 : 0
                    border.color: TaosStyle.hairline
                }
                RowLayout {
                    anchors { fill: parent; leftMargin: 12; rightMargin: 12 }
                    spacing: 10
                    // The state mark: a check when complete, the number when
                    // not, the accent fill on the current step.
                    Rectangle {
                        width: 22; height: 22; radius: 11
                        color: current || completed ? TaosStyle.accent : TaosStyle.track
                        Txt {
                            anchors.centerIn: parent
                            objectName: "railStepCheck-" + modelData.id
                            visible: completed
                            text: "\u2713"
                            font.pixelSize: 12
                            font.weight: Font.Bold
                            color: TaosStyle.accentText
                        }
                        Txt {
                            anchors.centerIn: parent
                            visible: !completed
                            text: String(index + 1)
                            font.pixelSize: 12
                            color: current ? TaosStyle.accentText : TaosStyle.textSecondary
                        }
                    }
                    Txt {
                        Layout.fillWidth: true
                        text: modelData.label
                        font.pixelSize: TaosStyle.smallSize
                        color: current ? TaosStyle.text : TaosStyle.textSecondary
                        elide: Text.ElideRight
                    }
                }
                MouseArea {
                    anchors.fill: parent
                    cursorShape: Qt.PointingHandCursor
                    onClicked: rail.goTo(modelData.id)
                }
                Accessible.role: Accessible.Button
                Accessible.name: modelData.label
            }
        }
    }
}