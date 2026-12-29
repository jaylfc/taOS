// SPDX-License-Identifier: AGPL-3.0-or-later
import QtQuick
import QtQuick.Layouts
import Taos.Apps 1.0

// Sessions: choose a day or search, then open one and read it. Wide enough, the list stays beside what is read;
// otherwise the reading takes the page, with a way back.
PageFrame {
    id: root
    objectName: "sessionsPage"
    property string view: "calendar"

    readonly property var v: engine ? engine.sessionsView : ({ rows: [] })
    readonly property var r: engine ? engine.reader : ({ open: false })
    readonly property bool reading: r.open === true
    readonly property bool beside: width >= 1080          // list and reading side by side
    readonly property bool twoColumns: width >= 700       // calendar beside the list

    title: qsTr("Sessions")
    headShown: !(compact && reading)
    detail: qsTr("What was talked about and done, by day. Times are UTC.")
    glyph: "calendar"
    discColor: Look.fillHue("purple")
    columnWidth: beside && reading ? 1240 : 880

    RowLayout {
        Layout.fillWidth: true
        visible: !root.reading || root.beside
        spacing: Look.space3
        SearchField {
            id: field
            objectName: "sessionSearch"
            Layout.fillWidth: true
            accessibleName: qsTr("Search sessions")
            placeholderText: qsTr("Search sessions")
            text: root.v.query || ""
            onAccepted: root.engine.search(text)
            onTextChanged: if (text === "" && root.v.query) root.engine.clearSearch()
        }
        PillButton {
            objectName: "searchButton"
            visible: !root.compact
            big: true
            text: qsTr("Search")
            enabled: field.text.trim() !== ""
            onClicked: root.engine.search(field.text)
        }
    }
    Segmented {
        objectName: "viewSwitch"
        visible: (!root.reading || root.beside) && !root.v.query
        Layout.fillWidth: root.compact
        Layout.preferredHeight: root.compact ? Look.minHit : 32
        accessibleName: qsTr("View")
        model: [{ id: "calendar", text: qsTr("Calendar"), glyph: "calendar" }, { id: "list", text: qsTr("List"), glyph: "list" }]
        currentId: root.view
        onActivated: (id) => root.view = id
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: Look.space5

        GridLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            Layout.maximumWidth: root.beside && root.reading ? 420 : -1
            visible: !root.reading || root.beside
            columns: root.twoColumns && !(root.beside && root.reading) ? 2 : 1
            columnSpacing: Look.space5
            rowSpacing: Look.space4

            Rectangle {
                Layout.preferredWidth: 300
                Layout.fillWidth: parent.columns === 1
                Layout.alignment: Qt.AlignTop
                visible: root.view === "calendar" && !root.v.query
                implicitHeight: month.implicitHeight + 2 * Look.space3
                radius: Look.radiusRow
                color: Look.card
                MonthGrid {
                    id: month
                    objectName: "calendar"
                    anchors { left: parent.left; right: parent.right; top: parent.top; margins: Look.space3 }
                    selected: root.v.date || ""
                    today: root.v.today || ""
                    onPicked: (d) => root.engine.showDay(d)
                }
            }

            ColumnLayout {
                objectName: "sessionList"
                Layout.fillWidth: true
                Layout.alignment: Qt.AlignTop
                spacing: Look.space2

                RowLayout {
                    Layout.fillWidth: true
                    TaosText {
                        objectName: "dayHeading"
                        Layout.fillWidth: true
                        text: root.v.heading || ""
                        wrapMode: Text.Wrap
                        font.pixelSize: Look.title
                        font.weight: Font.DemiBold
                        Accessible.ignored: false
                        Accessible.role: Accessible.Heading
                        Accessible.name: text
                    }
                    PillButton {
                        objectName: "clearSearch"
                        visible: !!root.v.query
                        big: true
                        text: qsTr("Clear")
                        onClicked: root.engine.clearSearch()
                    }
                }
                NoteCard {
                    objectName: "sessionsError"
                    visible: !!root.v.error
                    tone: root.v.loaded ? "warning" : "danger"
                    glyph: "wifi-off"
                    title: root.v.loaded ? qsTr("This list may be old") : qsTr("The sessions could not be read")
                    detail: root.v.error || ""
                    buttonText: qsTr("Try again")
                    onPressed: root.v.query ? root.engine.search(root.v.query) : root.engine.showDay(root.v.date)
                }
                Repeater {
                    model: root.v.loading && !root.v.loaded ? 3 : 0
                    Skeleton {
                        objectName: "sessionSkeleton"
                        Layout.fillWidth: true
                        Layout.preferredHeight: 64
                        radius: Look.radiusRow
                    }
                }
                EmptyState {
                    objectName: "noSessions"
                    Layout.fillWidth: true
                    Layout.topMargin: Look.space5
                    visible: root.v.loaded === true && root.v.rows.length === 0 && !root.v.error
                    glyph: root.v.query ? "search" : "calendar"
                    title: root.v.query ? qsTr("Nothing found") : qsTr("No sessions on this day")
                    detail: root.v.query ? qsTr("Try other words. Titles and descriptions are searched.")
                                         : qsTr("Choose another day. A day appears here once it has been sorted.")
                }
                CardGroup {
                    visible: root.v.rows.length > 0
                    Repeater {
                        model: root.v.rows
                        PickRow {
                            required property var modelData
                            objectName: "session_" + modelData.id
                            Layout.leftMargin: -10
                            Layout.rightMargin: -10
                            title: modelData.title || qsTr("Untitled session")
                            detail: [modelData.when, modelData.category, modelData.detail]
                                    .filter(s => !!s).join(" · ")
                            opens: true
                            selected: root.r.id === modelData.id
                            onClicked: root.engine.openSession(modelData.id)
                        }
                    }
                }
                TaosText {
                    Layout.fillWidth: true
                    visible: text !== ""
                    text: root.v.note || ""
                    wrapMode: Text.Wrap
                    font.pixelSize: Look.small
                    color: Look.textSecondary
                }
            }
        }

        SessionReader {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            visible: root.reading
            engine: root.engine
            backShown: !root.beside
        }
    }
}
