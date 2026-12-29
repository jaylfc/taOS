// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// One session: what it was about, then each event in the order it happened.
ColumnLayout {
    id: root
    objectName: "sessionReader"
    property var engine
    property bool backShown: true
    readonly property var r: engine && engine.reader.open ? engine.reader : ({ events: [] })
    spacing: Look.space4

    PillButton {
        objectName: "readerBack"
        big: true
        glyph: root.backShown ? "chevron-left" : "x"
        text: root.backShown ? qsTr("All sessions") : qsTr("Close")
        onClicked: root.engine.closeSession()
    }
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 2
        TaosText {
            objectName: "sessionTitle"
            Layout.fillWidth: true
            text: root.r.title || ""
            wrapMode: Text.Wrap
            font.pixelSize: Look.heading
            font.weight: Font.Bold
            Accessible.ignored: false
            Accessible.role: Accessible.Heading
            Accessible.name: text
        }
        TaosText {
            Layout.fillWidth: true
            text: [root.r.meta, root.r.category].filter(s => !!s).join(" · ")
            wrapMode: Text.Wrap
            font.pixelSize: Look.line
            color: Look.textSecondary
        }
    }
    TaosText {
        Layout.fillWidth: true
        visible: text !== ""
        text: root.r.description || ""
        wrapMode: Text.Wrap
        color: Look.textSecondary
        Accessible.ignored: false
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }
    NoteCard {
        objectName: "readerError"
        visible: !!root.r.error
        tone: "danger"
        glyph: "wifi-off"
        title: qsTr("This session could not be read")
        detail: root.r.error || ""
        buttonText: qsTr("Try again")
        onPressed: root.engine.openSession(root.r.id)
    }
    Repeater {
        model: root.r.loading && !root.r.loaded ? 3 : 0
        Skeleton { Layout.fillWidth: true; Layout.preferredHeight: 56; radius: Look.radiusRow }
    }
    EmptyState {
        Layout.fillWidth: true
        visible: root.r.loaded === true && root.r.events.length === 0
        glyph: "message"
        title: qsTr("Nothing is kept for this session")
    }
    CardGroup {
        visible: root.r.events.length > 0
        Repeater {
            model: root.r.events
            ColumnLayout {
                id: event
                required property var modelData
                required property int index
                objectName: "event_" + index
                Layout.fillWidth: true
                spacing: 0
                Accessible.ignored: false
                Accessible.role: Accessible.StaticText
                Accessible.name: modelData.who + ", " + modelData.time + ": " + modelData.text
                Rectangle { Layout.fillWidth: true; implicitHeight: 1; visible: event.index > 0; color: Look.hairline }
                RowLayout {
                    Layout.fillWidth: true
                    Layout.topMargin: Look.space3
                    TaosText {
                        Layout.fillWidth: true
                        text: event.modelData.who
                        font.weight: Font.DemiBold
                        font.pixelSize: Look.line
                        color: event.modelData.agent !== "" ? Look.hue(Look.avatarOrder[Look.hashOf(event.modelData.agent) % 8])
                                                            : Look.text
                    }
                    TaosText { text: event.modelData.time; tabular: true; font.pixelSize: Look.small
                               color: Look.textSecondary }
                }
                TaosText {
                    Layout.fillWidth: true
                    Layout.topMargin: 2
                    Layout.bottomMargin: Look.space3
                    text: event.modelData.text
                    wrapMode: Text.WrapAtWordBoundaryOrAnywhere
                }
            }
        }
    }
    TaosText {
        Layout.fillWidth: true
        visible: text !== ""
        text: root.r.note || ""
        wrapMode: Text.Wrap
        font.pixelSize: Look.small
        color: Look.textSecondary
    }
}
