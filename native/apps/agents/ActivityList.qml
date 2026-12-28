// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// The last things an agent did: the time at the left, a hairline between lines.
ColumnLayout {
    id: root
    property var dir: null
    spacing: 0

    function today(ms) { return new Date(ms).toDateString() === new Date(Format.tick).toDateString() }
    function timeOf(ms) { return Qt.formatDateTime(new Date(ms), today(ms) ? "HH:mm" : "d MMM HH:mm") }
    // one width for the whole column, so the words line up
    readonly property bool older: dir.activity.some(e => !today(Format.toMillis(e.at)))

    TaosText {
        objectName: "activityHeading"
        Layout.bottomMargin: Look.space1
        text: qsTr("Recent activity")
        font.pixelSize: Look.title
        font.weight: Font.DemiBold
        Accessible.ignored: false
        Accessible.role: Accessible.Heading
        Accessible.name: text
    }
    TaosText {
        Layout.fillWidth: true
        visible: root.dir.activityState !== "ready"
        wrapMode: Text.Wrap
        text: root.dir.activityState === "loading" ? qsTr("Loading...")
            : root.dir.activityState === "forbidden" ? qsTr("You are not allowed to see this agent's activity.")
            : root.dir.activityState === "error" ? qsTr("Could not load the activity.")
            : qsTr("No activity recorded yet.")
        color: Look.textSecondary
        Accessible.ignored: false
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    Repeater {
        model: root.dir.activity
        delegate: ColumnLayout {
            id: line
            objectName: "activityLine"
            required property var modelData
            required property int index
            readonly property string timeText: root.timeOf(Format.toMillis(modelData.at))
            readonly property string words: Tone.activityLabel(modelData.kind) + (modelData.model ? " (" + modelData.model + ")" : "")
                                            + (modelData.error ? ", " + modelData.error : "")
            Layout.fillWidth: true
            spacing: 0
            Accessible.role: Accessible.StaticText
            Accessible.name: qsTr("%1, %2").arg(timeText).arg(words)
            Rectangle { visible: line.index > 0; Layout.fillWidth: true; height: 1; color: Look.hairline }
            RowLayout {
                Layout.fillWidth: true
                Layout.topMargin: 9
                Layout.bottomMargin: 9
                spacing: Look.space4
                TaosText { Layout.preferredWidth: root.older ? 84 : 44; Layout.alignment: Qt.AlignTop; text: line.timeText
                           tabular: true; font.pixelSize: Look.line; font.weight: Font.Medium; color: Look.textTertiary }
                TaosText { Layout.fillWidth: true; text: line.words; wrapMode: Text.Wrap
                           color: line.modelData.error ? Look.danger : Look.text }
            }
        }
    }
}
